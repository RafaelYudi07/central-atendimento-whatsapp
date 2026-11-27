import uuid


class CanalSimulador:
    """WhatsApp de mentira: a mensagem já fica no banco e o "cliente" a lê pela API do simulador."""

    nome = "simulador"

    def enviar_texto(self, wa_id: str, texto: str) -> str:
        return f"sim-{uuid.uuid4()}"
