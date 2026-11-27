from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.audit import registrar
from app.db import get_db
from app.deps import exigir_perfil, ip_cliente, usuario_atual
from app.eventos import central, publicar_sessoes
from app.models import Acompanhamento, Conversa, Participante, Perfil, Sessao, StatusConversa, Usuario
from app.schemas import (ColegaOut, RedefinirSenhaIn, UsuarioAdminOut, UsuarioAtualizarIn, UsuarioCriarIn,
                         UsuarioOut)
from app.security import hash_senha

router = APIRouter(prefix="/api/usuarios", tags=["usuários"])
so_gestor = exigir_perfil(Perfil.gestor)


def _buscar_da_empresa(db: Session, usuario_id: int, empresa_id: int) -> Usuario:
    """Usuário de outra empresa é tratado como inexistente (404), sem vazar que existe."""
    alvo = db.get(Usuario, usuario_id)
    if alvo is None or alvo.empresa_id != empresa_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Usuário não encontrado")
    return alvo


def _revogar_sessoes(db: Session, usuario_id: int) -> int:
    """Encerra as sessões abertas e devolve quantas eram (as já vencidas não contam)."""
    return len(db.execute(update(Sessao)
                          .where(Sessao.usuario_id == usuario_id, Sessao.revogada_em.is_(None),
                                 Sessao.expira_em > func.now())
                          .values(revogada_em=func.now())
                          .returning(Sessao.id)).all())


def _sair_das_conversas(db: Session, usuario_id: int) -> None:
    db.execute(update(Participante)
               .where(Participante.usuario_id == usuario_id, Participante.saiu_em.is_(None))
               .values(saiu_em=func.now()))


def _parar_de_acompanhar(db: Session, usuario_id: int) -> None:
    db.execute(update(Acompanhamento)
               .where(Acompanhamento.usuario_id == usuario_id, Acompanhamento.encerrado_em.is_(None))
               .values(encerrado_em=func.now()))


@router.get("", response_model=list[UsuarioOut])
def listar(usuario: Usuario = Depends(usuario_atual), db: Session = Depends(get_db)):
    """Todos veem a equipe (para transferir e chamar colegas). Inativos, só o gestor."""
    consulta = select(Usuario).where(Usuario.empresa_id == usuario.empresa_id).order_by(Usuario.nome)
    if usuario.perfil != Perfil.gestor:
        consulta = consulta.where(Usuario.ativo.is_(True))
    return db.scalars(consulta).all()


@router.get("/equipe", response_model=list[ColegaOut])
def equipe(usuario: Usuario = Depends(usuario_atual), db: Session = Depends(get_db)):
    """Colegas ativos, com quem está online e quantas conversas cada um tem."""
    carga = (select(func.count()).select_from(Conversa)
             .where(Conversa.responsavel_id == Usuario.id, Conversa.status == StatusConversa.em_atendimento)
             .correlate(Usuario).scalar_subquery())
    online = central.online(usuario.empresa_id)
    return [ColegaOut(id=u.id, nome=u.nome, perfil=u.perfil, online=u.id in online, em_atendimento=n)
            for u, n in db.execute(select(Usuario, carga).where(Usuario.empresa_id == usuario.empresa_id,
                                                                Usuario.ativo.is_(True)).order_by(Usuario.nome))]


@router.get("/admin", response_model=list[UsuarioAdminOut])
def listar_para_gestao(gestor: Usuario = Depends(so_gestor), db: Session = Depends(get_db)):
    """Todos da empresa, inclusive inativos, com último acesso e sessões abertas."""
    agora = datetime.now(timezone.utc)
    ultimo = (select(func.max(Sessao.criado_em)).where(Sessao.usuario_id == Usuario.id)
              .correlate(Usuario).scalar_subquery())
    abertas = (select(func.count()).select_from(Sessao)
               .where(Sessao.usuario_id == Usuario.id, Sessao.revogada_em.is_(None), Sessao.expira_em > agora)
               .correlate(Usuario).scalar_subquery())
    online = central.online(gestor.empresa_id)
    linhas = db.execute(select(Usuario, ultimo, abertas).where(Usuario.empresa_id == gestor.empresa_id)
                        .order_by(Usuario.ativo.desc(), Usuario.nome))
    return [UsuarioAdminOut(id=u.id, empresa_id=u.empresa_id, nome=u.nome, email=u.email, perfil=u.perfil,
                            ativo=u.ativo, ultimo_acesso=ua, sessoes_ativas=n, online=u.id in online)
            for u, ua, n in linhas]


@router.post("", response_model=UsuarioOut, status_code=status.HTTP_201_CREATED)
def criar(dados: UsuarioCriarIn, request: Request, gestor: Usuario = Depends(so_gestor),
          db: Session = Depends(get_db)):
    if db.scalar(select(Usuario.id).where(Usuario.email == dados.email)):
        raise HTTPException(status.HTTP_409_CONFLICT, "Já existe um usuário com este e-mail")
    novo = Usuario(empresa_id=gestor.empresa_id, nome=dados.nome, email=dados.email,
                   senha_hash=hash_senha(dados.senha), perfil=dados.perfil)
    db.add(novo)
    db.flush()
    registrar(db, "usuario_criado", empresa_id=gestor.empresa_id, ator_id=gestor.id,
              alvo_tipo="usuario", alvo_id=novo.id,
              detalhes={"email": novo.email, "perfil": novo.perfil.value}, ip=ip_cliente(request))
    db.commit()
    return novo


@router.patch("/{usuario_id}", response_model=UsuarioOut)
def atualizar(usuario_id: int, dados: UsuarioAtualizarIn, request: Request,
              gestor: Usuario = Depends(so_gestor), db: Session = Depends(get_db)):
    alvo = _buscar_da_empresa(db, usuario_id, gestor.empresa_id)

    if alvo.id == gestor.id and (dados.ativo is False or (dados.perfil and dados.perfil != Perfil.gestor)):
        raise HTTPException(status.HTTP_400_BAD_REQUEST,
                            "Você não pode desativar nem rebaixar a própria conta")

    mudancas = {}
    for campo in ("nome", "perfil", "ativo"):
        novo_valor = getattr(dados, campo)
        antigo = getattr(alvo, campo)
        if novo_valor is not None and novo_valor != antigo:
            setattr(alvo, campo, novo_valor)
            mudancas[campo] = [getattr(antigo, "value", antigo), getattr(novo_valor, "value", novo_valor)]

    if mudancas:
        if dados.ativo is False:
            _revogar_sessoes(db, alvo.id)  # desativado sai na hora de todos os dispositivos
            _sair_das_conversas(db, alvo.id)
        if alvo.perfil == Perfil.atendente or not alvo.ativo:
            _parar_de_acompanhar(db, alvo.id)
        publicar_sessoes(db, alvo.id)  # derruba ou atualiza o perfil das conexões em tempo real
        registrar(db, "usuario_atualizado", empresa_id=gestor.empresa_id, ator_id=gestor.id,
                  alvo_tipo="usuario", alvo_id=alvo.id, detalhes=mudancas, ip=ip_cliente(request))
        db.commit()
    return alvo


@router.post("/{usuario_id}/redefinir-senha", status_code=status.HTTP_204_NO_CONTENT)
def redefinir_senha(usuario_id: int, dados: RedefinirSenhaIn, request: Request,
                    gestor: Usuario = Depends(so_gestor), db: Session = Depends(get_db)):
    alvo = _buscar_da_empresa(db, usuario_id, gestor.empresa_id)
    alvo.senha_hash = hash_senha(dados.nova_senha)
    _revogar_sessoes(db, alvo.id)
    publicar_sessoes(db, alvo.id)
    registrar(db, "senha_redefinida", empresa_id=gestor.empresa_id, ator_id=gestor.id,
              alvo_tipo="usuario", alvo_id=alvo.id, ip=ip_cliente(request))
    db.commit()


@router.post("/{usuario_id}/encerrar-sessoes", status_code=status.HTTP_204_NO_CONTENT)
def encerrar_sessoes(usuario_id: int, request: Request, gestor: Usuario = Depends(so_gestor),
                     db: Session = Depends(get_db)):
    """Desloga a pessoa de todos os dispositivos (celular perdido, computador compartilhado...)."""
    alvo = _buscar_da_empresa(db, usuario_id, gestor.empresa_id)
    if alvo.id == gestor.id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Para sair da sua conta, use o botão Sair")
    quantas = _revogar_sessoes(db, alvo.id)
    publicar_sessoes(db, alvo.id)
    registrar(db, "sessoes_encerradas", empresa_id=gestor.empresa_id, ator_id=gestor.id,
              alvo_tipo="usuario", alvo_id=alvo.id, detalhes={"quantidade": quantas}, ip=ip_cliente(request))
    db.commit()
