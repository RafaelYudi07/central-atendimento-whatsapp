from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import settings
from app.db import get_db
from app.eventos import central
from app.routers import auditoria, auth, canal, conversas, simulador, tempo_real, usuarios, webhooks


@asynccontextmanager
async def ciclo_de_vida(_: FastAPI):
    await central.iniciar()
    yield
    await central.parar()


app = FastAPI(
    title="Central de Atendimento WhatsApp",
    version="0.5.0",
    description="Atendimento multiatendente sobre WhatsApp: perfis de acesso, filas, transferência e auditoria.",
    docs_url="/api/docs",
    openapi_url="/api/openapi.json",
    redoc_url=None,
    lifespan=ciclo_de_vida,
)

for modulo in (auth, usuarios, auditoria, conversas, simulador, tempo_real, canal, webhooks):
    app.include_router(modulo.router)


@app.get("/api/saude", tags=["infra"])
def saude(db: Session = Depends(get_db)):
    db.execute(text("SELECT 1"))
    return {"status": "ok"}


@app.get("/api/config", tags=["infra"])
def config_publica():
    """O que a tela precisa saber antes do login."""
    return {"simulador": settings.simulador_ativo}
