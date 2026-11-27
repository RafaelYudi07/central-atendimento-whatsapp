"""Cloud API oficial da Meta. É o caminho para uso real: sem risco de bloqueio por usar
WhatsApp Web, mas exige conta verificada no Meta for Developers e cobra por conversa
iniciada pela empresa (respostas dentro da janela de 24h do cliente são gratuitas)."""
import hashlib
import hmac

import httpx

from app.canais.base import CanalErro, Evento, MensagemRecebida, StatusRecebido, descrever_midia
from app.models import StatusMensagem

STATUS = {
    "sent": StatusMensagem.enviada,
    "delivered": StatusMensagem.entregue,
    "read": StatusMensagem.lida,
    "failed": StatusMensagem.falhou,
}

MIDIAS = {
    "image": "📷 Imagem", "video": "🎥 Vídeo", "audio": "🎤 Áudio", "document": "📄 Documento",
    "sticker": "Figurinha", "location": "📍 Localização", "contacts": "👤 Contato",
}


class CanalCloudApi:
    nome = "cloud_api"

    def __init__(self, token: str, phone_number_id: str, versao: str, http: httpx.Client):
        self.url = f"https://graph.facebook.com/{versao}/{phone_number_id}/messages"
        self.http = http
        self.cabecalhos = {"Authorization": f"Bearer {token}"}

    def enviar_texto(self, wa_id: str, texto: str) -> str:
        try:
            r = self.http.post(self.url, headers=self.cabecalhos, json={
                "messaging_product": "whatsapp", "recipient_type": "individual", "to": wa_id,
                "type": "text", "text": {"body": texto, "preview_url": False}})
        except httpx.HTTPError as e:
            raise CanalErro(f"Cloud API fora do ar: {type(e).__name__}") from e
        if r.status_code >= 400:
            raise CanalErro(f"Cloud API recusou o envio (HTTP {r.status_code})")
        try:
            return r.json()["messages"][0]["id"]
        except (ValueError, KeyError, IndexError, TypeError) as e:
            raise CanalErro("Resposta inesperada da Cloud API") from e


def assinatura_valida(segredo: str, corpo: bytes, cabecalho: str | None) -> bool:
    """A Meta assina cada webhook com HMAC-SHA256 do corpo usando o App Secret."""
    if not segredo or not cabecalho or not cabecalho.startswith("sha256="):
        return False
    esperado = hmac.new(segredo.encode(), corpo, hashlib.sha256).hexdigest()
    return hmac.compare_digest(esperado, cabecalho.removeprefix("sha256="))


def _texto(m: dict) -> str | None:
    tipo = m.get("type")
    if tipo == "text":
        return (m.get("text") or {}).get("body") or None
    if tipo == "button":
        return (m.get("button") or {}).get("text") or None
    if tipo == "interactive":
        resposta = m.get("interactive") or {}
        escolha = resposta.get("button_reply") or resposta.get("list_reply") or {}
        return escolha.get("title") or None
    if tipo in MIDIAS:
        corpo = m.get(tipo) or {}
        return descrever_midia(MIDIAS[tipo], corpo.get("caption") or corpo.get("filename") or None)
    return None  # reação, mensagem desconhecida...


def interpretar(corpo: dict) -> list[Evento]:
    eventos: list[Evento] = []
    for entrada in corpo.get("entry") or []:
        for mudanca in entrada.get("changes") or []:
            valor = mudanca.get("value") or {}
            nomes = {c.get("wa_id"): (c.get("profile") or {}).get("name") for c in valor.get("contacts") or []}
            for m in valor.get("messages") or []:
                texto = _texto(m)
                if texto and m.get("from") and m.get("id"):
                    eventos.append(MensagemRecebida(wa_id=m["from"], texto=texto, id_externo=m["id"],
                                                    nome=nomes.get(m["from"]) or None, telefone=m["from"]))
            for s in valor.get("statuses") or []:
                status = STATUS.get(s.get("status") or "")
                if status and s.get("id"):
                    eventos.append(StatusRecebido(s["id"], status))
    return eventos
