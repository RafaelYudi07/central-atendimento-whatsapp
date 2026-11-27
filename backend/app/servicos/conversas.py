"""Regras de atendimento. As rotas cuidam de HTTP; aqui fica o que pode e o que não pode."""
from datetime import datetime, timezone

from sqlalchemy import func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.canais import Canal, CanalErro
from app.eventos import publicar_conversa, publicar_so_para
from app.models import (Acompanhamento, Contato, Conversa, Direcao, Mensagem, Participante, Perfil,
                        StatusConversa, StatusMensagem, TipoMensagem, Usuario)


class RegraVioladaErro(Exception):
    """A ação não é possível no estado atual da conversa (vira HTTP 409)."""


def _agora() -> datetime:
    return datetime.now(timezone.utc)


def _travar(db: Session, conversa: Conversa) -> None:
    """Relê com trava: ninguém muda a conversa enquanto esta ação acontece."""
    db.refresh(conversa, with_for_update=True)
    db.expire(conversa, ["responsavel"])


def _aviso(db: Session, conversa: Conversa, ator: Usuario, texto: str) -> None:
    """Linha do tempo da conversa. Só a equipe vê e não conta como mensagem."""
    db.add(Mensagem(empresa_id=conversa.empresa_id, conversa_id=conversa.id, tipo=TipoMensagem.sistema,
                    autor_id=ator.id, conteudo=texto))
    db.flush()


# ---------- visibilidade ----------

def _participa(usuario_id: int):
    return (select(Participante.id)
            .where(Participante.conversa_id == Conversa.id, Participante.usuario_id == usuario_id,
                   Participante.saiu_em.is_(None))
            .correlate(Conversa).exists())


def filtro_visiveis(usuario: Usuario):
    """Atendente: fila, as próprias e aquelas em que foi chamado. Supervisor e gestor: todas da empresa."""
    da_empresa = Conversa.empresa_id == usuario.empresa_id
    if usuario.perfil == Perfil.atendente:
        return da_empresa & or_(Conversa.status == StatusConversa.aguardando,
                                Conversa.responsavel_id == usuario.id, _participa(usuario.id))
    return da_empresa


def buscar_visivel(db: Session, conversa_id: int, usuario: Usuario) -> Conversa | None:
    return db.scalar(select(Conversa).where(Conversa.id == conversa_id, filtro_visiveis(usuario)))


def eh_participante(db: Session, conversa_id: int, usuario_id: int) -> bool:
    return db.scalar(select(Participante.id).where(Participante.conversa_id == conversa_id,
                                                   Participante.usuario_id == usuario_id,
                                                   Participante.saiu_em.is_(None))) is not None


def acompanhamento_ativo(db: Session, conversa_id: int, usuario_id: int) -> Acompanhamento | None:
    return db.scalar(select(Acompanhamento).where(Acompanhamento.conversa_id == conversa_id,
                                                  Acompanhamento.usuario_id == usuario_id,
                                                  Acompanhamento.encerrado_em.is_(None)))


def pode_ler(db: Session, conversa: Conversa, usuario: Usuario) -> bool:
    """Supervisor e gestor sabem que a conversa do colega existe, mas para LER precisam declarar que
    estão acompanhando (visível ou oculto), e isso vai para a auditoria. Não há leitura sem rastro."""
    return (usuario.perfil == Perfil.atendente  # para ele, ver já é ler (filtro_visiveis)
            or conversa.status == StatusConversa.aguardando
            or conversa.responsavel_id == usuario.id
            or eh_participante(db, conversa.id, usuario.id)
            or acompanhamento_ativo(db, conversa.id, usuario.id) is not None)


# ---------- entrada (cliente -> empresa) ----------

def receber_mensagem(db: Session, *, empresa_id: int, wa_id: str, texto: str, nome: str | None = None,
                     telefone: str | None = None, id_externo: str | None = None) -> Mensagem:
    """Grava uma mensagem do cliente, criando contato e conversa se preciso.

    Idempotente por id_externo: o mesmo webhook recebido duas vezes não duplica a mensagem.
    Quem chama faz o commit.
    """
    if id_externo:
        repetida = db.scalar(select(Mensagem).where(Mensagem.empresa_id == empresa_id,
                                                    Mensagem.id_externo == id_externo))
        if repetida:
            return repetida

    contato = db.scalar(select(Contato).where(Contato.empresa_id == empresa_id, Contato.wa_id == wa_id))
    if contato is None:
        contato = Contato(empresa_id=empresa_id, wa_id=wa_id, nome=nome, telefone=telefone)
        db.add(contato)
        db.flush()
    elif nome and contato.nome != nome:
        contato.nome = nome

    # trava a conversa aberta para não ser encerrada no meio do recebimento
    conversa = db.scalar(select(Conversa)
                         .where(Conversa.contato_id == contato.id, Conversa.status != StatusConversa.encerrada)
                         .with_for_update())
    if conversa is None:
        conversa = Conversa(empresa_id=empresa_id, contato_id=contato.id, status=StatusConversa.aguardando)
        db.add(conversa)
        db.flush()

    mensagem = Mensagem(empresa_id=empresa_id, conversa_id=conversa.id, direcao=Direcao.entrada,
                        conteudo=texto, id_externo=id_externo, status=StatusMensagem.recebida)
    db.add(mensagem)
    conversa.ultima_mensagem_em = _agora()
    db.flush()
    publicar_conversa(db, conversa, "mensagem")
    return mensagem


def receber_e_gravar(db: Session, **dados) -> Mensagem:
    """receber_mensagem + commit. Se duas mensagens do mesmo contato novo (ou o mesmo webhook
    duas vezes) chegarem juntas, o banco recusa a segunda e ela tenta de novo, já achando o que existe."""
    for tentativa in (1, 2):
        try:
            mensagem = receber_mensagem(db, **dados)
            db.commit()
            return mensagem
        except IntegrityError:
            db.rollback()
            if tentativa == 2:
                raise


# ordem dos risquinhos: um aviso atrasado nunca faz a mensagem "voltar" (lida não vira entregue)
_ANTES_DE = {
    StatusMensagem.enviada: [],
    StatusMensagem.entregue: [StatusMensagem.enviada],
    StatusMensagem.lida: [StatusMensagem.enviada, StatusMensagem.entregue],
    StatusMensagem.falhou: [StatusMensagem.enviada],
}


def atualizar_status(db: Session, *, empresa_id: int, id_externo: str, status: StatusMensagem) -> bool:
    """Recibo do canal para uma mensagem nossa. Lida vale também para as anteriores da conversa,
    como no WhatsApp. Devolve False se não mudou nada (desconhecida ou aviso velho)."""
    alvo = db.scalar(select(Mensagem).where(Mensagem.empresa_id == empresa_id, Mensagem.id_externo == id_externo,
                                            Mensagem.direcao == Direcao.saida))
    if alvo is None or alvo.status not in _ANTES_DE[status]:
        return False
    if status == StatusMensagem.lida:
        db.execute(update(Mensagem)
                   .where(Mensagem.conversa_id == alvo.conversa_id, Mensagem.direcao == Direcao.saida,
                          Mensagem.id <= alvo.id, Mensagem.status.in_(_ANTES_DE[status]))
                   .values(status=status))
    else:
        alvo.status = status
    db.flush()
    publicar_conversa(db, db.get(Conversa, alvo.conversa_id), "status")
    return True


def marcar_lidas(db: Session, *, empresa_id: int, wa_id: str) -> int:
    """O cliente abriu a conversa no celular: as respostas viram "lida"."""
    ids = set(db.scalars(
        update(Mensagem)
        .where(Mensagem.empresa_id == empresa_id, Mensagem.direcao == Direcao.saida,
               Mensagem.status.in_([StatusMensagem.enviada, StatusMensagem.entregue]),
               Mensagem.conversa_id.in_(select(Conversa.id).join(Contato, Contato.id == Conversa.contato_id)
                                        .where(Contato.empresa_id == empresa_id, Contato.wa_id == wa_id)))
        .values(status=StatusMensagem.lida)
        .returning(Mensagem.conversa_id)))
    for conversa in db.scalars(select(Conversa).where(Conversa.id.in_(ids))).all():
        publicar_conversa(db, conversa, "status")
    return len(ids)


# ---------- atendimento ----------

def assumir(db: Session, conversa_id: int, usuario: Usuario) -> Conversa:
    """Pega a conversa da fila. O UPDATE condicional é atômico: se dois atendentes
    clicarem ao mesmo tempo, o banco garante que só um consegue."""
    pegou = db.execute(
        update(Conversa)
        .where(Conversa.id == conversa_id, Conversa.empresa_id == usuario.empresa_id,
               Conversa.status == StatusConversa.aguardando)
        .values(status=StatusConversa.em_atendimento, responsavel_id=usuario.id,
                assumida_em=func.coalesce(Conversa.assumida_em, _agora()))
        .returning(Conversa.id)
    ).first()
    db.expire_all()
    conversa = db.scalar(select(Conversa).where(Conversa.id == conversa_id,
                                                Conversa.empresa_id == usuario.empresa_id))
    if conversa is None:
        raise LookupError
    if not pegou:
        if conversa.status == StatusConversa.encerrada:
            raise RegraVioladaErro("Esta conversa já foi encerrada")
        raise RegraVioladaErro(f"Conversa já assumida por {conversa.responsavel.nome}")
    _fim_acompanhamento(db, conversa.id, usuario.id)
    _aviso(db, conversa, usuario, f"{usuario.nome} assumiu a conversa")
    publicar_conversa(db, conversa, "assumida", mexeu_na_fila=True)
    return conversa


def _exigir_atendimento(conversa: Conversa) -> None:
    if conversa.status == StatusConversa.encerrada:
        raise RegraVioladaErro("Esta conversa já foi encerrada")
    if conversa.status == StatusConversa.aguardando:
        raise RegraVioladaErro("Assuma a conversa primeiro")


def enviar(db: Session, conversa: Conversa, usuario: Usuario, texto: str, canal: Canal) -> Mensagem:
    _travar(db, conversa)
    _exigir_atendimento(conversa)
    if conversa.responsavel_id != usuario.id and not eh_participante(db, conversa.id, usuario.id):
        raise RegraVioladaErro(f"Você não está nesta conversa (responsável: {conversa.responsavel.nome})")

    try:
        id_externo, status = canal.enviar_texto(conversa.contato.wa_id, texto), StatusMensagem.enviada
    except CanalErro:
        id_externo, status = None, StatusMensagem.falhou

    agora = _agora()
    mensagem = Mensagem(empresa_id=conversa.empresa_id, conversa_id=conversa.id, direcao=Direcao.saida,
                        autor_id=usuario.id, conteudo=texto, id_externo=id_externo, status=status)
    db.add(mensagem)
    conversa.ultima_mensagem_em = agora
    if conversa.primeira_resposta_em is None and status != StatusMensagem.falhou:
        conversa.primeira_resposta_em = agora
    db.flush()
    publicar_conversa(db, conversa, "mensagem")
    return mensagem


def anotar(db: Session, conversa: Conversa, usuario: Usuario, texto: str) -> Mensagem:
    """Nota interna. Não passa pelo canal: não existe caminho daqui até o cliente."""
    _travar(db, conversa)
    _exigir_atendimento(conversa)
    if conversa.responsavel_id != usuario.id and not eh_participante(db, conversa.id, usuario.id):
        acompanha = acompanhamento_ativo(db, conversa.id, usuario.id)
        if acompanha is None:
            raise RegraVioladaErro("Você não está nesta conversa")
        if acompanha.oculto:
            raise RegraVioladaErro("No modo oculto você não escreve: a nota revelaria que está aqui")
    nota = Mensagem(empresa_id=conversa.empresa_id, conversa_id=conversa.id, tipo=TipoMensagem.nota,
                    autor_id=usuario.id, conteudo=texto)
    db.add(nota)
    db.flush()
    publicar_conversa(db, conversa, "mensagem")
    return nota


def encerrar(db: Session, conversa: Conversa, usuario: Usuario) -> Conversa:
    _travar(db, conversa)
    if conversa.status == StatusConversa.encerrada:
        raise RegraVioladaErro("Esta conversa já foi encerrada")
    if usuario.perfil == Perfil.atendente and conversa.responsavel_id != usuario.id:
        raise RegraVioladaErro("Só o responsável encerra a conversa")
    conversa.status = StatusConversa.encerrada
    conversa.encerrada_em = _agora()
    _aviso(db, conversa, usuario, f"{usuario.nome} encerrou a conversa")
    publicar_conversa(db, conversa, "encerrada")
    return conversa


# ---------- equipe ----------

def transferir(db: Session, conversa: Conversa, ator: Usuario, para: Usuario | None, *, motivo: str = "",
               continuar: bool = False) -> dict:
    """Passa a conversa para um colega ou, com para=None, devolve para a fila. Retorna o resumo da auditoria."""
    _travar(db, conversa)
    if conversa.status == StatusConversa.encerrada:
        raise RegraVioladaErro("Esta conversa já foi encerrada")
    if ator.perfil == Perfil.atendente and conversa.responsavel_id != ator.id:
        raise RegraVioladaErro("Só o responsável transfere a conversa")
    if para is None and conversa.status == StatusConversa.aguardando:
        raise RegraVioladaErro("A conversa já está na fila")
    if para is not None and para.id == conversa.responsavel_id:
        raise RegraVioladaErro(f"A conversa já está com {para.nome}")

    antigo = conversa.responsavel
    veio_da_fila = conversa.status == StatusConversa.aguardando
    perderam = [antigo.id] if antigo else []
    if para is None:
        perderam += db.scalars(update(Participante)
                               .where(Participante.conversa_id == conversa.id, Participante.saiu_em.is_(None))
                               .values(saiu_em=_agora()).returning(Participante.usuario_id)).all()
        conversa.status, conversa.responsavel_id, conversa.na_fila_desde = StatusConversa.aguardando, None, _agora()
        texto = f"{ator.nome} devolveu a conversa para a fila"
    else:
        _fim_participacao(db, conversa.id, para.id)
        _fim_acompanhamento(db, conversa.id, para.id)
        conversa.status, conversa.responsavel_id = StatusConversa.em_atendimento, para.id
        conversa.assumida_em = conversa.assumida_em or _agora()
        texto = (f"{ator.nome} assumiu a conversa no lugar de {antigo.nome}" if para.id == ator.id and antigo
                 else f"{ator.nome} assumiu a conversa" if para.id == ator.id
                 else f"{ator.nome} transferiu a conversa para {para.nome}")
        continuar = continuar and antigo is not None and antigo.id == ator.id
        if continuar:
            db.add(Participante(conversa_id=conversa.id, usuario_id=ator.id, adicionado_por_id=ator.id))
            texto += " e continua acompanhando"
    db.flush()
    db.expire(conversa, ["responsavel"])
    _aviso(db, conversa, ator, texto + (f". Motivo: {motivo}" if motivo else ""))
    publicar_conversa(db, conversa, "transferida", extras=tuple(perderam), mexeu_na_fila=veio_da_fila)
    return {"de": antigo.id if antigo else None, "para": para.id if para else None, "motivo": motivo,
            "continuou": bool(para and continuar)}


def adicionar_participante(db: Session, conversa: Conversa, ator: Usuario, novo: Usuario) -> None:
    _travar(db, conversa)
    _exigir_atendimento(conversa)
    if ator.perfil == Perfil.atendente and conversa.responsavel_id != ator.id:
        raise RegraVioladaErro("Só o responsável chama outras pessoas")
    if novo.id == conversa.responsavel_id or eh_participante(db, conversa.id, novo.id):
        raise RegraVioladaErro(f"{novo.nome} já está na conversa")
    _fim_acompanhamento(db, conversa.id, novo.id)
    db.add(Participante(conversa_id=conversa.id, usuario_id=novo.id, adicionado_por_id=ator.id))
    _aviso(db, conversa, ator, f"{novo.nome} entrou na conversa" if novo.id == ator.id
           else f"{ator.nome} chamou {novo.nome} para a conversa")
    publicar_conversa(db, conversa, "equipe")


def remover_participante(db: Session, conversa: Conversa, ator: Usuario, quem: Usuario) -> None:
    _travar(db, conversa)
    if conversa.status == StatusConversa.encerrada:
        raise RegraVioladaErro("Esta conversa já foi encerrada")
    if ator.perfil == Perfil.atendente and ator.id not in (conversa.responsavel_id, quem.id):
        raise RegraVioladaErro("Só o responsável tira pessoas da conversa")
    if not _fim_participacao(db, conversa.id, quem.id):
        raise RegraVioladaErro(f"{quem.nome} não está na conversa")
    _aviso(db, conversa, ator, f"{quem.nome} saiu da conversa" if quem.id == ator.id
           else f"{ator.nome} tirou {quem.nome} da conversa")
    publicar_conversa(db, conversa, "equipe", extras=(quem.id,))


def _fim_participacao(db: Session, conversa_id: int, usuario_id: int) -> bool:
    return db.execute(update(Participante)
                      .where(Participante.conversa_id == conversa_id, Participante.usuario_id == usuario_id,
                             Participante.saiu_em.is_(None))
                      .values(saiu_em=_agora())).rowcount > 0


# ---------- acompanhamento (supervisor e gestor) ----------

def _fim_acompanhamento(db: Session, conversa_id: int, usuario_id: int) -> Acompanhamento | None:
    atual = acompanhamento_ativo(db, conversa_id, usuario_id)
    if atual:
        atual.encerrado_em = _agora()
        db.flush()
    return atual


def _avisar_acompanhamento(db: Session, conversa: Conversa, usuario: Usuario, *ocultos: bool) -> None:
    if all(ocultos):
        publicar_so_para(db, conversa, usuario.id)
    else:
        publicar_conversa(db, conversa, "equipe")


def acompanhar(db: Session, conversa: Conversa, usuario: Usuario, oculto: bool) -> bool:
    """Devolve False se já acompanhava desse jeito (nada a auditar).

    No modo oculto nada muda para a equipe: nem aviso na conversa, nem evento, nem ordem da lista.
    """
    _travar(db, conversa)
    if conversa.responsavel_id == usuario.id or eh_participante(db, conversa.id, usuario.id):
        raise RegraVioladaErro("Você já está nesta conversa")
    atual = acompanhamento_ativo(db, conversa.id, usuario.id)
    if atual and atual.oculto == oculto:
        return False
    anterior = _fim_acompanhamento(db, conversa.id, usuario.id)
    db.add(Acompanhamento(conversa_id=conversa.id, usuario_id=usuario.id, oculto=oculto))
    db.flush()
    _avisar_acompanhamento(db, conversa, usuario, oculto, *([anterior.oculto] if anterior else []))
    return True


def parar_de_acompanhar(db: Session, conversa: Conversa, usuario: Usuario) -> Acompanhamento | None:
    _travar(db, conversa)
    atual = _fim_acompanhamento(db, conversa.id, usuario.id)
    if atual:
        _avisar_acompanhamento(db, conversa, usuario, atual.oculto)
    return atual
