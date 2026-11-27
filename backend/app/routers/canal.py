"""Situação do número de WhatsApp e, na Evolution, conexão por QR Code (só o gestor)."""
from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.audit import registrar
from app.canais import Canal, CanalErro, get_canal
from app.config import settings
from app.db import get_db
from app.deps import exigir_perfil, ip_cliente, usuario_atual
from app.models import Perfil, Usuario

router = APIRouter(prefix="/api/canal", tags=["whatsapp"])
so_gestor = exigir_perfil(Perfil.gestor)


class CanalOut(BaseModel):
    provedor: str
    # simulador | configurado (Cloud API) | open | connecting | close | inexistente | erro
    estado: str
    qr: str | None = None


def _da_empresa(usuario: Usuario) -> None:
    # o número pertence a uma empresa só; as outras nem sabem que ele existe
    if settings.canal != "simulador" and usuario.empresa_id != settings.whatsapp_empresa_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not Found")


def _evolution(canal: Canal):
    if getattr(canal, "nome", "") != "evolution":
        raise HTTPException(status.HTTP_409_CONFLICT, "Só a Evolution API conecta por QR Code")
    return canal


@router.get("", response_model=CanalOut)
def situacao(usuario: Usuario = Depends(usuario_atual), canal: Canal = Depends(get_canal)):
    _da_empresa(usuario)
    if canal.nome == "evolution":
        try:
            return CanalOut(provedor=canal.nome, estado=canal.estado())
        except CanalErro:
            return CanalOut(provedor=canal.nome, estado="erro")
    return CanalOut(provedor=canal.nome, estado="simulador" if canal.nome == "simulador" else "configurado")


@router.post("/conectar", response_model=CanalOut)
def conectar(request: Request, gestor: Usuario = Depends(so_gestor), canal: Canal = Depends(get_canal),
             db: Session = Depends(get_db)):
    """Gera o QR Code para ler no celular. Chamar de novo renova o QR (ele expira em ~40s)."""
    _da_empresa(gestor)
    evo = _evolution(canal)
    if not settings.webhook_token:
        raise HTTPException(status.HTTP_409_CONFLICT, "Defina WEBHOOK_TOKEN antes de conectar")
    try:
        antes = evo.estado()
        estado, qr = evo.conectar(settings.evolution_webhook_url, settings.webhook_token)
    except CanalErro as e:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, f"Não foi possível falar com a Evolution API: {e}") from e
    if antes in ("inexistente", "close"):  # renovar o QR não enche a auditoria
        registrar(db, "whatsapp_conexao_iniciada", empresa_id=gestor.empresa_id, ator_id=gestor.id,
                  alvo_tipo="canal", alvo_id=evo.instancia, ip=ip_cliente(request))
        db.commit()
    return CanalOut(provedor=evo.nome, estado=estado, qr=qr)


@router.post("/desconectar", status_code=status.HTTP_204_NO_CONTENT)
def desconectar(request: Request, gestor: Usuario = Depends(so_gestor), canal: Canal = Depends(get_canal),
                db: Session = Depends(get_db)):
    _da_empresa(gestor)
    evo = _evolution(canal)
    try:
        evo.desconectar()
    except CanalErro as e:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, f"Não foi possível falar com a Evolution API: {e}") from e
    registrar(db, "whatsapp_desconectado", empresa_id=gestor.empresa_id, ator_id=gestor.id,
              alvo_tipo="canal", alvo_id=evo.instancia, ip=ip_cliente(request))
    db.commit()
