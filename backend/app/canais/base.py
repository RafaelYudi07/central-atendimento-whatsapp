from typing import Protocol


class CanalErro(Exception):
    """O canal não conseguiu entregar a mensagem (sem conexão, número inválido...)."""


class Canal(Protocol):
    """Porta de saída para o WhatsApp. O resto do sistema não sabe qual canal está em uso:
    hoje é o simulador; depois, Evolution API e Cloud API oficial implementam o mesmo contrato."""

    def enviar_texto(self, wa_id: str, texto: str) -> str:
        """Envia e devolve o id da mensagem no canal. Levanta CanalErro se falhar."""
        ...
