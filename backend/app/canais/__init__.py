import httpx

from app.canais.base import Canal, CanalErro, Evento, MensagemRecebida, StatusRecebido
from app.canais.cloud_api import CanalCloudApi
from app.canais.evolution import CanalEvolution
from app.canais.simulador import CanalSimulador
from app.config import settings

__all__ = ["Canal", "CanalErro", "Evento", "MensagemRecebida", "StatusRecebido", "get_canal"]

_http: httpx.Client | None = None


def _cliente_http() -> httpx.Client:
    """Um cliente só para o processo todo: reaproveita as conexões com o provedor."""
    global _http
    if _http is None:
        _http = httpx.Client(timeout=httpx.Timeout(15, connect=5))
    return _http


def get_canal() -> Canal:
    if settings.canal == "simulador":
        return CanalSimulador()
    if settings.canal == "evolution":
        return CanalEvolution(settings.evolution_url, settings.evolution_api_key,
                              settings.evolution_instancia, _cliente_http())
    if settings.canal == "cloud_api":
        return CanalCloudApi(settings.meta_token, settings.meta_phone_number_id,
                             settings.meta_api_versao, _cliente_http())
    raise RuntimeError(f"Canal desconhecido: {settings.canal}")
