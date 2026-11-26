from datetime import datetime, timezone

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.db import get_db
from app.models import Perfil, Sessao, Usuario
from app.security import hash_token


def ip_cliente(request: Request) -> str | None:
    return request.client.host if request.client else None


def usuario_do_token(db: Session, token: str) -> tuple[Usuario, Sessao] | None:
    """Usado pelas rotas HTTP e pelo WebSocket: uma regra só para dizer se a sessão vale."""
    sessao = db.scalar(select(Sessao).where(Sessao.token_hash == hash_token(token)))
    agora = datetime.now(timezone.utc)
    if sessao is None or sessao.revogada_em is not None or sessao.expira_em <= agora:
        return None
    usuario = db.get(Usuario, sessao.usuario_id)
    if usuario is None or not usuario.ativo:
        return None
    return usuario, sessao


def usuario_atual(request: Request, db: Session = Depends(get_db)) -> Usuario:
    token = request.cookies.get(settings.cookie_nome)
    if not token:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Não autenticado")
    achado = usuario_do_token(db, token)
    if achado is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Sessão inválida ou expirada")
    usuario, request.state.sessao = achado
    return usuario


def exigir_perfil(*perfis: Perfil):
    """Dependência que só deixa passar os perfis informados (checagem no servidor)."""

    def verificar(usuario: Usuario = Depends(usuario_atual)) -> Usuario:
        if usuario.perfil not in perfis:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Sem permissão para esta ação")
        return usuario

    return verificar
