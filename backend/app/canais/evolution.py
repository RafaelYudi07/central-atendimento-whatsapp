"""Evolution API (v2): WhatsApp pelo protocolo do WhatsApp Web. Grátis e sem aprovação da Meta,
mas não é oficial: use um número dedicado, nunca o principal da empresa."""
import httpx

from app.canais.base import CanalErro, Evento, MensagemRecebida, StatusRecebido, descrever_midia
from app.models import StatusMensagem

EVENTOS = ["MESSAGES_UPSERT", "MESSAGES_UPDATE", "CONNECTION_UPDATE"]

STATUS = {
    "SERVER_ACK": StatusMensagem.enviada,
    "DELIVERY_ACK": StatusMensagem.entregue,
    "READ": StatusMensagem.lida,
    "PLAYED": StatusMensagem.lida,   # áudio ouvido
    "ERROR": StatusMensagem.falhou,
}

MIDIAS = {
    "imageMessage": "📷 Imagem",
    "videoMessage": "🎥 Vídeo",
    "audioMessage": "🎤 Áudio",
    "documentMessage": "📄 Documento",
    "documentWithCaptionMessage": "📄 Documento",
    "stickerMessage": "Figurinha",
    "locationMessage": "📍 Localização",
    "liveLocationMessage": "📍 Localização em tempo real",
    "contactMessage": "👤 Contato",
    "contactsArrayMessage": "👤 Contatos",
}

# conversa individual; grupos (@g.us), status (@broadcast) e canais (@newsletter) ficam de fora
_PESSOA = ("@s.whatsapp.net", "@lid")


class CanalEvolution:
    nome = "evolution"

    def __init__(self, url: str, api_key: str, instancia: str, http: httpx.Client):
        self.url = url.rstrip("/")
        self.instancia = instancia
        self.http = http
        self.cabecalhos = {"apikey": api_key}

    # ---------- saída ----------

    def _chamar(self, metodo: str, caminho: str, corpo: dict | None = None) -> httpx.Response:
        try:
            return self.http.request(metodo, f"{self.url}{caminho}", json=corpo, headers=self.cabecalhos)
        except httpx.HTTPError as e:
            raise CanalErro(f"Evolution API fora do ar: {type(e).__name__}") from e

    def enviar_texto(self, wa_id: str, texto: str) -> str:
        r = self._chamar("POST", f"/message/sendText/{self.instancia}", {"number": wa_id, "text": texto})
        if r.status_code >= 400:
            raise CanalErro(f"Evolution recusou o envio (HTTP {r.status_code})")
        try:
            return r.json()["key"]["id"]
        except (ValueError, KeyError, TypeError) as e:
            raise CanalErro("Resposta inesperada da Evolution") from e

    # ---------- conexão (QR Code) ----------

    def estado(self) -> str:
        """open (conectado), connecting (esperando o QR), close ou inexistente."""
        r = self._chamar("GET", f"/instance/connectionState/{self.instancia}")
        if r.status_code == 404:
            return "inexistente"
        if r.status_code >= 400:
            raise CanalErro(f"Evolution respondeu HTTP {r.status_code}")
        return (r.json().get("instance") or {}).get("state") or "close"

    def _webhook(self, url: str, token: str) -> dict:
        return {"enabled": True, "url": url, "headers": {"X-Central-Token": token},
                "byEvents": False, "base64": False, "events": EVENTOS}

    def conectar(self, webhook_url: str, token: str) -> tuple[str, str | None]:
        """Cria a instância se preciso, garante o webhook e devolve (estado, QR em data URL)."""
        estado = self.estado()
        if estado == "inexistente":
            r = self._chamar("POST", "/instance/create", {
                "instanceName": self.instancia, "integration": "WHATSAPP-BAILEYS", "qrcode": True,
                "webhook": self._webhook(webhook_url, token)})
            if r.status_code >= 400:
                raise CanalErro(f"Não foi possível criar a instância (HTTP {r.status_code})")
            return "connecting", _qr(r.json().get("qrcode"))

        # sempre reaplica o webhook: se alguém mexeu na Evolution, volta ao certo
        r = self._chamar("POST", f"/webhook/set/{self.instancia}", {"webhook": self._webhook(webhook_url, token)})
        if r.status_code >= 400:
            raise CanalErro(f"Não foi possível configurar o webhook (HTTP {r.status_code})")
        if estado == "open":
            return "open", None
        r = self._chamar("GET", f"/instance/connect/{self.instancia}")
        if r.status_code >= 400:
            raise CanalErro(f"Não foi possível gerar o QR Code (HTTP {r.status_code})")
        return "connecting", _qr(r.json())

    def desconectar(self) -> None:
        r = self._chamar("DELETE", f"/instance/logout/{self.instancia}")
        if r.status_code >= 400 and r.status_code != 404:
            raise CanalErro(f"Não foi possível desconectar (HTTP {r.status_code})")


def _qr(dados) -> str | None:
    base64 = (dados or {}).get("base64") if isinstance(dados, dict) else None
    if not base64:
        return None
    return base64 if base64.startswith("data:image/") else f"data:image/png;base64,{base64}"


# ---------- entrada (webhook) ----------

def _texto(msg: dict, tipo: str | None) -> str | None:
    if not isinstance(msg, dict):
        return None
    if msg.get("conversation"):
        return msg["conversation"]
    if (msg.get("extendedTextMessage") or {}).get("text"):
        return msg["extendedTextMessage"]["text"]
    for chave, rotulo in MIDIAS.items():
        if chave in msg or tipo == chave:
            corpo = msg.get(chave) or {}
            if chave == "documentWithCaptionMessage":
                corpo = ((corpo.get("message") or {}).get("documentMessage")) or {}
            legenda = corpo.get("caption") or corpo.get("fileName") or None
            return descrever_midia(rotulo, legenda)
    return None  # reação, enquete, mensagem apagada...: nada para o atendente


def _mensagem(dados: dict) -> MensagemRecebida | None:
    chave = dados.get("key") or {}
    if chave.get("fromMe"):
        return None  # enviada por nós (pela central ou pelo próprio celular)
    jid = chave.get("remoteJid") or ""
    if jid.endswith("@lid") and (chave.get("remoteJidAlt") or "").endswith("@s.whatsapp.net"):
        jid = chave["remoteJidAlt"]
    if not jid.endswith(_PESSOA) or not chave.get("id"):
        return None
    texto = _texto(dados.get("message"), dados.get("messageType"))
    if not texto:
        return None
    numero = jid.split("@")[0] if jid.endswith("@s.whatsapp.net") else None
    return MensagemRecebida(wa_id=numero or jid, texto=texto, id_externo=chave["id"],
                            nome=(dados.get("pushName") or None), telefone=numero)


def _status(dados: dict) -> StatusRecebido | None:
    id_externo = dados.get("keyId") or (dados.get("key") or {}).get("id")
    status = STATUS.get(dados.get("status") or "")
    if not dados.get("fromMe") and not (dados.get("key") or {}).get("fromMe"):
        return None  # recibo de mensagem do cliente: não interessa
    return StatusRecebido(id_externo, status) if id_externo and status else None


def interpretar(corpo: dict) -> list[Evento]:
    """Traduz o webhook da Evolution. Qualquer coisa que não seja mensagem de texto de
    pessoa ou recibo das nossas mensagens é ignorada sem erro."""
    evento = str(corpo.get("event") or "").lower().replace("_", ".")
    dados = corpo.get("data")
    itens = dados if isinstance(dados, list) else [dados]
    traduzir = {"messages.upsert": _mensagem, "messages.update": _status}.get(evento)
    if traduzir is None:
        return []
    return [e for d in itens if isinstance(d, dict) and (e := traduzir(d))]
