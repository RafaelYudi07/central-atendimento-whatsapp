"""Entrada do WhatsApp de verdade. Não usa sessão de usuário: quem chama é o provedor, e cada um
prova quem é do seu jeito (segredo no cabeçalho na Evolution, assinatura HMAC na Meta).

Daqui em diante os dois caminhos são iguais: viram MensagemRecebida / StatusRecebido e passam pelas
mesmas regras do simulador (fila, dedup por id_externo, tempo real)."""
import hmac
import json
import logging

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from fastapi.responses import PlainTextResponse
from sqlalchemy.orm import Session

from app.canais import Evento, MensagemRecebida, StatusRecebido, cloud_api, evolution
from app.config import settings
from app.db import get_db
from app.models import Empresa
from app.servicos.conversas import atualizar_status, receber_e_gravar

log = logging.getLogger("central.webhooks")
router = APIRouter(prefix="/api/webhooks", tags=["webhooks"])


async def corpo_bruto(request: Request) -> bytes:
    return await request.body()


def _exigir_canal(nome: str) -> None:
    # canal desligado = rota inexistente (não revela o que está configurado)
    if settings.canal != nome:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not Found")


def _json(corpo: bytes) -> dict:
    try:
        dados = json.loads(corpo)
    except ValueError:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "JSON inválido") from None
    if not isinstance(dados, dict):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "JSON inválido")
    return dados


def _processar(db: Session, eventos: list[Evento]) -> dict:
    empresa_id = settings.whatsapp_empresa_id
    if db.get(Empresa, empresa_id) is None:
        log.error("WHATSAPP_EMPRESA_ID=%s não existe: webhook descartado", empresa_id)
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Empresa do WhatsApp não configurada")
    mensagens = recibos = 0
    for e in eventos:
        if isinstance(e, MensagemRecebida):
            receber_e_gravar(db, empresa_id=empresa_id, wa_id=e.wa_id, texto=e.texto, nome=e.nome,
                             telefone=e.telefone, id_externo=e.id_externo)
            mensagens += 1
        elif isinstance(e, StatusRecebido):
            recibos += atualizar_status(db, empresa_id=empresa_id, id_externo=e.id_externo, status=e.status)
            db.commit()
    return {"mensagens": mensagens, "recibos": recibos}


# ---------- Evolution API ----------

@router.post("/evolution", include_in_schema=False)
def evolution_webhook(corpo: bytes = Depends(corpo_bruto), db: Session = Depends(get_db),
                      x_central_token: str | None = Header(default=None)):
    _exigir_canal("evolution")
    if not settings.webhook_token:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not Found")
    if not x_central_token or not hmac.compare_digest(x_central_token, settings.webhook_token):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Token inválido")
    return _processar(db, evolution.interpretar(_json(corpo)))


# ---------- Cloud API (Meta) ----------

@router.get("/meta", include_in_schema=False, response_class=PlainTextResponse)
def meta_verificar(modo: str = Query("", alias="hub.mode"), token: str = Query("", alias="hub.verify_token"),
                   desafio: str = Query("", alias="hub.challenge")):
    """A Meta chama isto uma vez ao cadastrar a URL e espera receber o desafio de volta."""
    _exigir_canal("cloud_api")
    if (modo != "subscribe" or not settings.meta_verify_token
            or not hmac.compare_digest(token, settings.meta_verify_token)):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Token de verificação inválido")
    return desafio


@router.post("/meta", include_in_schema=False)
def meta_webhook(corpo: bytes = Depends(corpo_bruto), db: Session = Depends(get_db),
                 x_hub_signature_256: str | None = Header(default=None)):
    _exigir_canal("cloud_api")
    if not cloud_api.assinatura_valida(settings.meta_app_secret, corpo, x_hub_signature_256):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Assinatura inválida")
    return _processar(db, cloud_api.interpretar(_json(corpo)))
