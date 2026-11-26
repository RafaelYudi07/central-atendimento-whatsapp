from datetime import datetime

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.db import get_db
from app.deps import exigir_perfil
from app.models import Auditoria, Perfil, Usuario
from app.schemas import AuditoriaOut

router = APIRouter(prefix="/api/auditoria", tags=["auditoria"])


@router.get("", response_model=list[AuditoriaOut])
def listar(
    acao: str | None = None,
    ator_id: int | None = None,
    alvo_tipo: str | None = None,
    alvo_id: str | None = None,
    desde: datetime | None = None,
    ate: datetime | None = None,
    antes_de_id: int | None = Query(None, description="Paginação: devolve eventos com id menor que este"),
    limite: int = Query(50, ge=1, le=200),
    gestor: Usuario = Depends(exigir_perfil(Perfil.gestor)),
    db: Session = Depends(get_db),
):
    """Linha do tempo da empresa, do mais recente para o mais antigo."""
    consulta = (select(Auditoria).options(joinedload(Auditoria.ator))
                .where(Auditoria.empresa_id == gestor.empresa_id))
    if acao:
        consulta = consulta.where(Auditoria.acao == acao)
    if ator_id:
        consulta = consulta.where(Auditoria.ator_id == ator_id)
    if alvo_tipo:
        consulta = consulta.where(Auditoria.alvo_tipo == alvo_tipo)
    if alvo_id:
        consulta = consulta.where(Auditoria.alvo_id == alvo_id)
    if desde:
        consulta = consulta.where(Auditoria.criado_em >= desde)
    if ate:
        consulta = consulta.where(Auditoria.criado_em <= ate)
    if antes_de_id:
        consulta = consulta.where(Auditoria.id < antes_de_id)

    eventos = db.scalars(consulta.order_by(Auditoria.id.desc()).limit(limite)).all()
    return [
        AuditoriaOut(id=e.id, acao=e.acao, ator_id=e.ator_id, ator_nome=e.ator.nome if e.ator else None,
                     alvo_tipo=e.alvo_tipo, alvo_id=e.alvo_id, detalhes=e.detalhes, ip=e.ip,
                     criado_em=e.criado_em)
        for e in eventos
    ]
