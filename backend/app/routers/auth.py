from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.audit import registrar
from app.config import settings
from app.db import get_db
from app.deps import ip_cliente, usuario_atual
from app.eventos import publicar_sessoes
from app.models import Auditoria, Sessao, Usuario
from app.schemas import LoginIn, TrocarSenhaIn, UsuarioOut
from app.security import HASH_FALSO, hash_senha, hash_token, novo_token, verificar_senha

router = APIRouter(prefix="/api/auth", tags=["autenticação"])


@router.post("/login", response_model=UsuarioOut)
def login(dados: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)):
    agora = datetime.now(timezone.utc)
    ip = ip_cliente(request)

    # Bloqueio por força bruta: N falhas para o mesmo e-mail dentro da janela.
    falhas = db.scalar(
        select(func.count())
        .select_from(Auditoria)
        .where(
            Auditoria.acao == "login_falhou",
            Auditoria.detalhes["email"].astext == dados.email,
            Auditoria.criado_em >= agora - timedelta(minutes=settings.login_janela_min),
        )
    )
    if falhas >= settings.login_max_falhas:
        registrar(db, "login_bloqueado", detalhes={"email": dados.email}, ip=ip)
        db.commit()
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS,
                            "Muitas tentativas. Tente novamente em alguns minutos.")

    usuario = db.scalar(select(Usuario).where(Usuario.email == dados.email))
    senha_ok = verificar_senha(usuario.senha_hash if usuario else HASH_FALSO, dados.senha)

    if usuario is None or not senha_ok or not usuario.ativo:
        motivo = "usuario_inativo" if (usuario and senha_ok) else "credenciais_invalidas"
        registrar(db, "login_falhou",
                  empresa_id=usuario.empresa_id if usuario else None,
                  alvo_tipo="usuario" if usuario else None,
                  alvo_id=usuario.id if usuario else None,
                  detalhes={"email": dados.email, "motivo": motivo}, ip=ip)
        db.commit()
        # Mesma mensagem para todos os casos: não revela se o e-mail existe.
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "E-mail ou senha inválidos")

    token = novo_token()
    db.add(Sessao(
        usuario_id=usuario.id,
        token_hash=hash_token(token),
        expira_em=agora + timedelta(hours=settings.sessao_horas),
        ip=ip,
        user_agent=(request.headers.get("user-agent") or "")[:255],
    ))
    registrar(db, "login", empresa_id=usuario.empresa_id, ator_id=usuario.id, ip=ip)
    db.commit()

    response.set_cookie(
        settings.cookie_nome, token,
        httponly=True, secure=settings.cookie_seguro, samesite="lax",
        max_age=settings.sessao_horas * 3600, path="/",
    )
    return usuario


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(request: Request, response: Response, usuario: Usuario = Depends(usuario_atual),
           db: Session = Depends(get_db)):
    sessao: Sessao = request.state.sessao
    db.execute(update(Sessao).where(Sessao.id == sessao.id).values(revogada_em=func.now()))
    publicar_sessoes(db, usuario.id)
    registrar(db, "logout", empresa_id=usuario.empresa_id, ator_id=usuario.id, ip=ip_cliente(request))
    db.commit()
    response.delete_cookie(settings.cookie_nome, path="/")


@router.get("/me", response_model=UsuarioOut)
def me(usuario: Usuario = Depends(usuario_atual)):
    return usuario


@router.post("/senha", status_code=status.HTTP_204_NO_CONTENT)
def trocar_senha(dados: TrocarSenhaIn, request: Request, usuario: Usuario = Depends(usuario_atual),
                 db: Session = Depends(get_db)):
    if not verificar_senha(usuario.senha_hash, dados.senha_atual):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Senha atual incorreta")
    sessao_atual: Sessao = request.state.sessao
    db.execute(update(Usuario).where(Usuario.id == usuario.id)
               .values(senha_hash=hash_senha(dados.nova_senha)))
    # Encerra as outras sessões (outro computador, celular perdido...).
    db.execute(update(Sessao)
               .where(Sessao.usuario_id == usuario.id, Sessao.id != sessao_atual.id,
                      Sessao.revogada_em.is_(None))
               .values(revogada_em=func.now()))
    publicar_sessoes(db, usuario.id)
    registrar(db, "senha_alterada", empresa_id=usuario.empresa_id, ator_id=usuario.id,
              alvo_tipo="usuario", alvo_id=usuario.id, ip=ip_cliente(request))
    db.commit()
