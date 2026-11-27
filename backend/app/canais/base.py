from dataclasses import dataclass
from typing import Protocol

from app.models import StatusMensagem


class CanalErro(Exception):
    """O canal não conseguiu entregar a mensagem (sem conexão, número inválido...)."""


@dataclass(frozen=True)
class MensagemRecebida:
    """Um cliente escreveu. Cada canal traduz o seu formato para isto."""
    wa_id: str
    texto: str
    id_externo: str
    nome: str | None = None
    telefone: str | None = None


@dataclass(frozen=True)
class StatusRecebido:
    """O canal avisou que uma mensagem nossa foi entregue, lida ou falhou."""
    id_externo: str
    status: StatusMensagem


Evento = MensagemRecebida | StatusRecebido


class Canal(Protocol):
    """Porta de saída para o WhatsApp. O resto do sistema não sabe qual canal está em uso:
    simulador, Evolution API ou Cloud API oficial implementam o mesmo contrato.

    A entrada (webhooks) fica em routers/webhooks.py: cada canal traduz o próprio formato
    para MensagemRecebida / StatusRecebido e daí em diante o caminho é o mesmo."""

    nome: str

    def enviar_texto(self, wa_id: str, texto: str) -> str:
        """Envia e devolve o id da mensagem no canal. Levanta CanalErro se falhar."""
        ...


# Prefixo que aparece no lugar de arquivos: a central ainda não mostra mídia.
SEM_SUPORTE = "a central ainda não mostra arquivos"


def descrever_midia(rotulo: str, legenda: str | None = None) -> str:
    """Ex.: "📷 Imagem (a central ainda não mostra arquivos)" + a legenda, se o cliente escreveu uma."""
    texto = f"{rotulo} ({SEM_SUPORTE})"
    return f"{texto}\n{legenda}" if legenda else texto
