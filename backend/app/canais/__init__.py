from app.canais.base import Canal, CanalErro
from app.canais.simulador import CanalSimulador
from app.config import settings

__all__ = ["Canal", "CanalErro", "get_canal"]


def get_canal() -> Canal:
    if settings.canal == "simulador":
        return CanalSimulador()
    raise RuntimeError(f"Canal desconhecido: {settings.canal}")
