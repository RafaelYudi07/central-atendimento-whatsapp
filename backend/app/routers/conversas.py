from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, aliased, joinedload

from app.audit import registrar
from app.canais import Canal, get_canal
from app.db import get_db
from app.deps import exigir_perfil, ip_cliente, usuario_atual
from app.models import (Acompanhamento, Conversa, Direcao, Mensagem, Participante, Perfil, StatusConversa,
                        StatusMensagem, TipoMensagem, Usuario)
from app.schemas import (AcompanharIn, ConversaOut, EnviarMensagemIn, MensagemOut, ParticipanteIn, PessoaOut,
                         TransferirIn)
from app.servicos import conversas as servico

router = APIRouter(prefix="/api/conversas", tags=["conversas"])
so_chefia = exigir_perfil(Perfil.supervisor, Perfil.gestor)


def _conversa_visivel(conversa_id: int, usuario: Usuario, db: Session) -> Conversa:
    """Conversa de outra empresa ou fora do alcance do atendente: 404, sem revelar que existe."""
    conversa = servico.buscar_visivel(db, conversa_id, usuario)
    if conversa is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Conversa não encontrada")
    return conversa


def _conflito(erro: servico.RegraVioladaErro) -> HTTPException:
    return HTTPException(status.HTTP_409_CONFLICT, str(erro))


def mensagem_out(m: Mensagem) -> MensagemOut:
    return MensagemOut(id=m.id, conversa_id=m.conversa_id, tipo=m.tipo, direcao=m.direcao, autor_id=m.autor_id,
                       autor_nome=m.autor.nome if m.autor else None, conteudo=m.conteudo,
                       status=m.status, criado_em=m.criado_em)


def _colega(db: Session, usuario_id: int, empresa_id: int) -> Usuario:
    """Alvo de transferência ou convite: precisa ser da mesma empresa e estar ativo."""
    u = db.get(Usuario, usuario_id)
    if u is None or u.empresa_id != empresa_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Usuário não encontrado")
    if not u.ativo:
        raise HTTPException(status.HTTP_409_CONFLICT, f"{u.nome} está com a conta desativada")
    return u


def _montar(db: Session, conversas: list[Conversa], usuario: Usuario) -> list[ConversaOut]:
    """Junta quem está em cada conversa, do ponto de vista de quem pergunta, sem uma consulta por conversa."""
    ids = [c.id for c in conversas]
    participantes: dict[int, list[PessoaOut]] = {}
    for cid, uid, nome in db.execute(
            select(Participante.conversa_id, Usuario.id, Usuario.nome)
            .join(Usuario, Usuario.id == Participante.usuario_id)
            .where(Participante.conversa_id.in_(ids), Participante.saiu_em.is_(None))
            .order_by(Participante.id)):
        participantes.setdefault(cid, []).append(PessoaOut(id=uid, nome=nome))
    visiveis: dict[int, list[PessoaOut]] = {}
    meus: dict[int, str] = {}
    for cid, oculto, uid, nome in db.execute(
            select(Acompanhamento.conversa_id, Acompanhamento.oculto, Usuario.id, Usuario.nome)
            .join(Usuario, Usuario.id == Acompanhamento.usuario_id)
            .where(Acompanhamento.conversa_id.in_(ids), Acompanhamento.encerrado_em.is_(None))
            .order_by(Acompanhamento.id)):
        if uid == usuario.id:
            meus[cid] = "oculto" if oculto else "visivel"
        if not oculto:
            visiveis.setdefault(cid, []).append(PessoaOut(id=uid, nome=nome))

    saida = []
    for c in conversas:
        item = ConversaOut.model_validate(c)
        item.participantes = participantes.get(c.id, [])
        item.acompanhantes = visiveis.get(c.id, [])
        item.meu_acompanhamento = meus.get(c.id)
        item.pode_ler = (usuario.perfil == Perfil.atendente or c.status == StatusConversa.aguardando
                         or c.responsavel_id == usuario.id or c.id in meus
                         or any(p.id == usuario.id for p in item.participantes))
        saida.append(item)
    return saida


@router.get("", response_model=list[ConversaOut])
def listar(
    status_: StatusConversa | None = Query(None, alias="status"),
    minhas: bool = False,
    limite: int = Query(100, ge=1, le=200),
    usuario: Usuario = Depends(usuario_atual),
    db: Session = Depends(get_db),
):
    """Atendente vê a fila e as próprias; supervisor e gestor veem todas.
    A fila sai por ordem de chegada; as demais, da mensagem mais recente para a mais antiga."""
    ultima_id = (select(func.max(Mensagem.id))
                 .where(Mensagem.conversa_id == Conversa.id, Mensagem.tipo == TipoMensagem.texto)
                 .correlate(Conversa).scalar_subquery())
    ultima = aliased(Mensagem)
    resposta = aliased(Mensagem)
    ultima_resposta = (select(func.coalesce(func.max(resposta.id), 0))
                       .where(resposta.conversa_id == Conversa.id, resposta.direcao == Direcao.saida,
                              resposta.status != StatusMensagem.falhou)
                       .correlate(Conversa).scalar_subquery())
    sem_resposta = (select(func.count()).select_from(Mensagem)
                    .where(Mensagem.conversa_id == Conversa.id, Mensagem.direcao == Direcao.entrada,
                           Mensagem.id > ultima_resposta)
                    .correlate(Conversa).scalar_subquery())
    consulta = (select(Conversa, ultima.conteudo, ultima.direcao, sem_resposta)
                .outerjoin(ultima, ultima.id == ultima_id)
                .options(joinedload(Conversa.contato), joinedload(Conversa.responsavel))
                .where(servico.filtro_visiveis(usuario)))
    if status_:
        consulta = consulta.where(Conversa.status == status_)
    if minhas:
        consulta = consulta.where(Conversa.responsavel_id == usuario.id)
    ordem = (Conversa.aberta_em.asc() if status_ == StatusConversa.aguardando
             else Conversa.ultima_mensagem_em.desc())

    linhas = db.execute(consulta.order_by(ordem, Conversa.id).limit(limite)).all()
    saida = _montar(db, [linha[0] for linha in linhas], usuario)
    for item, (_, texto, direcao, pendentes) in zip(saida, linhas):
        item.ultima_mensagem = texto if item.pode_ler else None  # a prévia também é conteúdo
        item.ultima_direcao, item.sem_resposta = direcao, pendentes
    return saida


@router.get("/{conversa_id}", response_model=ConversaOut)
def detalhar(conversa_id: int, usuario: Usuario = Depends(usuario_atual), db: Session = Depends(get_db)):
    return _montar(db, [_conversa_visivel(conversa_id, usuario, db)], usuario)[0]


@router.get("/{conversa_id}/mensagens", response_model=list[MensagemOut])
def mensagens(
    conversa_id: int,
    antes_de_id: int | None = Query(None, description="Paginação: mensagens mais antigas que esta"),
    limite: int = Query(50, ge=1, le=200),
    usuario: Usuario = Depends(usuario_atual),
    db: Session = Depends(get_db),
):
    """As últimas `limite` mensagens, em ordem cronológica."""
    conversa = _conversa_visivel(conversa_id, usuario, db)
    if not servico.pode_ler(db, conversa, usuario):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Comece a acompanhar a conversa para ler as mensagens")
    consulta = (select(Mensagem).options(joinedload(Mensagem.autor))
                .where(Mensagem.conversa_id == conversa.id))
    if antes_de_id:
        consulta = consulta.where(Mensagem.id < antes_de_id)
    recentes = db.scalars(consulta.order_by(Mensagem.id.desc()).limit(limite)).all()
    return [mensagem_out(m) for m in reversed(recentes)]


@router.post("/{conversa_id}/assumir", response_model=ConversaOut)
def assumir(conversa_id: int, request: Request, usuario: Usuario = Depends(usuario_atual),
            db: Session = Depends(get_db)):
    try:
        conversa = servico.assumir(db, conversa_id, usuario)
    except LookupError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Conversa não encontrada") from None
    except servico.RegraVioladaErro as e:
        raise _conflito(e) from None
    registrar(db, "conversa_assumida", empresa_id=usuario.empresa_id, ator_id=usuario.id,
              alvo_tipo="conversa", alvo_id=conversa.id, ip=ip_cliente(request))
    db.commit()
    return _montar(db, [conversa], usuario)[0]


@router.post("/{conversa_id}/mensagens", response_model=MensagemOut, status_code=status.HTTP_201_CREATED)
def enviar(conversa_id: int, dados: EnviarMensagemIn, usuario: Usuario = Depends(usuario_atual),
           db: Session = Depends(get_db), canal: Canal = Depends(get_canal)):
    conversa = _conversa_visivel(conversa_id, usuario, db)
    try:
        mensagem = servico.enviar(db, conversa, usuario, dados.texto, canal)
    except servico.RegraVioladaErro as e:
        raise _conflito(e) from None
    db.commit()
    return mensagem_out(mensagem)


@router.post("/{conversa_id}/encerrar", response_model=ConversaOut)
def encerrar(conversa_id: int, request: Request, usuario: Usuario = Depends(usuario_atual),
             db: Session = Depends(get_db)):
    conversa = _conversa_visivel(conversa_id, usuario, db)
    try:
        servico.encerrar(db, conversa, usuario)
    except servico.RegraVioladaErro as e:
        raise _conflito(e) from None
    registrar(db, "conversa_encerrada", empresa_id=usuario.empresa_id, ator_id=usuario.id,
              alvo_tipo="conversa", alvo_id=conversa.id, ip=ip_cliente(request))
    db.commit()
    return _montar(db, [conversa], usuario)[0]


# ---------- equipe ----------

@router.post("/{conversa_id}/notas", response_model=MensagemOut, status_code=status.HTTP_201_CREATED)
def anotar(conversa_id: int, dados: EnviarMensagemIn, usuario: Usuario = Depends(usuario_atual),
           db: Session = Depends(get_db)):
    """Nota interna: só a equipe vê."""
    conversa = _conversa_visivel(conversa_id, usuario, db)
    try:
        nota = servico.anotar(db, conversa, usuario, dados.texto)
    except servico.RegraVioladaErro as e:
        raise _conflito(e) from None
    db.commit()
    return mensagem_out(nota)


@router.post("/{conversa_id}/transferir", status_code=status.HTTP_204_NO_CONTENT)
def transferir(conversa_id: int, dados: TransferirIn, request: Request,
               usuario: Usuario = Depends(usuario_atual), db: Session = Depends(get_db)):
    """Não devolve a conversa: quem transferiu pode ter acabado de perder o acesso a ela."""
    conversa = _conversa_visivel(conversa_id, usuario, db)
    para = _colega(db, dados.para_usuario_id, usuario.empresa_id) if dados.para_usuario_id is not None else None
    try:
        resumo = servico.transferir(db, conversa, usuario, para, motivo=dados.motivo, continuar=dados.continuar)
    except servico.RegraVioladaErro as e:
        raise _conflito(e) from None
    registrar(db, "conversa_transferida" if para else "conversa_devolvida", empresa_id=usuario.empresa_id,
              ator_id=usuario.id, alvo_tipo="conversa", alvo_id=conversa.id, detalhes=resumo,
              ip=ip_cliente(request))
    db.commit()


@router.post("/{conversa_id}/participantes", status_code=status.HTTP_204_NO_CONTENT)
def adicionar_participante(conversa_id: int, dados: ParticipanteIn, request: Request,
                           usuario: Usuario = Depends(usuario_atual), db: Session = Depends(get_db)):
    """Chama um colega. Supervisor e gestor podem informar o próprio id para entrar."""
    conversa = _conversa_visivel(conversa_id, usuario, db)
    novo = _colega(db, dados.usuario_id, usuario.empresa_id)
    try:
        servico.adicionar_participante(db, conversa, usuario, novo)
    except servico.RegraVioladaErro as e:
        raise _conflito(e) from None
    registrar(db, "participante_adicionado", empresa_id=usuario.empresa_id, ator_id=usuario.id,
              alvo_tipo="conversa", alvo_id=conversa.id, detalhes={"usuario_id": novo.id}, ip=ip_cliente(request))
    db.commit()


@router.delete("/{conversa_id}/participantes/{usuario_id}", status_code=status.HTTP_204_NO_CONTENT)
def remover_participante(conversa_id: int, usuario_id: int, request: Request,
                         usuario: Usuario = Depends(usuario_atual), db: Session = Depends(get_db)):
    conversa = _conversa_visivel(conversa_id, usuario, db)
    quem = db.get(Usuario, usuario_id)
    if quem is None or quem.empresa_id != usuario.empresa_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Usuário não encontrado")
    try:
        servico.remover_participante(db, conversa, usuario, quem)
    except servico.RegraVioladaErro as e:
        raise _conflito(e) from None
    registrar(db, "participante_removido", empresa_id=usuario.empresa_id, ator_id=usuario.id,
              alvo_tipo="conversa", alvo_id=conversa.id, detalhes={"usuario_id": quem.id}, ip=ip_cliente(request))
    db.commit()


@router.post("/{conversa_id}/acompanhar", status_code=status.HTTP_204_NO_CONTENT)
def acompanhar(conversa_id: int, dados: AcompanharIn, request: Request,
               usuario: Usuario = Depends(so_chefia), db: Session = Depends(get_db)):
    """Lê a conversa de outra pessoa. Oculto: a equipe não vê, mas a auditoria sempre registra."""
    conversa = _conversa_visivel(conversa_id, usuario, db)
    try:
        mudou = servico.acompanhar(db, conversa, usuario, dados.oculto)
    except servico.RegraVioladaErro as e:
        raise _conflito(e) from None
    if mudou:
        registrar(db, "acompanhamento_iniciado", empresa_id=usuario.empresa_id, ator_id=usuario.id,
                  alvo_tipo="conversa", alvo_id=conversa.id,
                  detalhes={"oculto": dados.oculto, "status": conversa.status.value}, ip=ip_cliente(request))
    db.commit()


@router.delete("/{conversa_id}/acompanhar", status_code=status.HTTP_204_NO_CONTENT)
def parar_de_acompanhar(conversa_id: int, request: Request, usuario: Usuario = Depends(so_chefia),
                        db: Session = Depends(get_db)):
    conversa = _conversa_visivel(conversa_id, usuario, db)
    anterior = servico.parar_de_acompanhar(db, conversa, usuario)
    if anterior:
        registrar(db, "acompanhamento_encerrado", empresa_id=usuario.empresa_id, ator_id=usuario.id,
                  alvo_tipo="conversa", alvo_id=conversa.id, detalhes={"oculto": anterior.oculto},
                  ip=ip_cliente(request))
    db.commit()
