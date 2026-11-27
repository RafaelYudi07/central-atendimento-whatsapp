import csv
import io
import json
from dataclasses import asdict, dataclass
from datetime import datetime

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import Response
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session, joinedload

from app.audit import registrar
from app.db import get_db
from app.deps import exigir_perfil, ip_cliente
from app.models import Auditoria, Perfil, Usuario
from app.schemas import AuditoriaOut

router = APIRouter(prefix="/api/auditoria", tags=["auditoria"])
so_gestor = exigir_perfil(Perfil.gestor)

LIMITE_EXPORTACAO = 10_000


@dataclass
class Filtros:
    acao: str | None = None
    ator_id: int | None = None
    pessoa_id: int | None = Query(None, description="Quem fez OU com quem aconteceu (usuário alvo)")
    alvo_tipo: str | None = None
    alvo_id: str | None = None
    desde: datetime | None = None
    ate: datetime | None = None

    def aplicar(self, consulta, empresa_id: int):
        consulta = consulta.where(Auditoria.empresa_id == empresa_id)
        if self.acao:
            consulta = consulta.where(Auditoria.acao == self.acao)
        if self.ator_id:
            consulta = consulta.where(Auditoria.ator_id == self.ator_id)
        if self.pessoa_id:
            consulta = consulta.where(or_(
                Auditoria.ator_id == self.pessoa_id,
                and_(Auditoria.alvo_tipo == "usuario", Auditoria.alvo_id == str(self.pessoa_id))))
        if self.alvo_tipo:
            consulta = consulta.where(Auditoria.alvo_tipo == self.alvo_tipo)
        if self.alvo_id:
            consulta = consulta.where(Auditoria.alvo_id == self.alvo_id)
        if self.desde:
            consulta = consulta.where(Auditoria.criado_em >= self.desde)
        if self.ate:
            consulta = consulta.where(Auditoria.criado_em <= self.ate)
        return consulta

    def preenchidos(self) -> dict:
        return {k: (v.isoformat() if isinstance(v, datetime) else v) for k, v in asdict(self).items() if v is not None}


def _saida(e: Auditoria) -> AuditoriaOut:
    return AuditoriaOut(id=e.id, acao=e.acao, ator_id=e.ator_id, ator_nome=e.ator.nome if e.ator else None,
                        alvo_tipo=e.alvo_tipo, alvo_id=e.alvo_id, detalhes=e.detalhes, ip=e.ip,
                        criado_em=e.criado_em)


@router.get("", response_model=list[AuditoriaOut])
def listar(
    filtros: Filtros = Depends(),
    antes_de_id: int | None = Query(None, description="Paginação: devolve eventos com id menor que este"),
    limite: int = Query(50, ge=1, le=200),
    gestor: Usuario = Depends(so_gestor),
    db: Session = Depends(get_db),
):
    """Linha do tempo da empresa, do mais recente para o mais antigo."""
    consulta = filtros.aplicar(select(Auditoria).options(joinedload(Auditoria.ator)), gestor.empresa_id)
    if antes_de_id:
        consulta = consulta.where(Auditoria.id < antes_de_id)
    return [_saida(e) for e in db.scalars(consulta.order_by(Auditoria.id.desc()).limit(limite))]


def _celula(valor) -> str:
    """Planilhas executam células que começam com = + - @ (injeção de fórmula). Neutraliza com aspas."""
    texto = "" if valor is None else str(valor)
    return "'" + texto if texto[:1] in ("=", "+", "-", "@", "\t", "\r") else texto


@router.get("/exportar", response_class=Response,
            responses={200: {"content": {"text/csv": {}}, "description": "Planilha CSV (UTF-8, separada por ;)"}})
def exportar(request: Request, filtros: Filtros = Depends(), gestor: Usuario = Depends(so_gestor),
             db: Session = Depends(get_db)):
    """Os mesmos filtros da tela, em CSV para abrir no Excel. Exportar também fica registrado."""
    consulta = filtros.aplicar(select(Auditoria).options(joinedload(Auditoria.ator)), gestor.empresa_id)
    eventos = db.scalars(consulta.order_by(Auditoria.id.desc()).limit(LIMITE_EXPORTACAO)).all()

    saida = io.StringIO()
    planilha = csv.writer(saida, delimiter=";")
    planilha.writerow(["id", "data_hora_utc", "quem", "quem_id", "acao", "alvo_tipo", "alvo_id", "detalhes", "ip"])
    for e in eventos:
        planilha.writerow([_celula(v) for v in (
            e.id, e.criado_em.isoformat(), e.ator.nome if e.ator else "", e.ator_id, e.acao, e.alvo_tipo,
            e.alvo_id, json.dumps(e.detalhes, ensure_ascii=False) if e.detalhes else "", e.ip)])

    registrar(db, "auditoria_exportada", empresa_id=gestor.empresa_id, ator_id=gestor.id,
              detalhes={"filtros": filtros.preenchidos(), "linhas": len(eventos)}, ip=ip_cliente(request))
    db.commit()
    return Response("﻿" + saida.getvalue(), media_type="text/csv; charset=utf-8", headers={
        "Content-Disposition": f'attachment; filename="auditoria-{datetime.now():%Y-%m-%d}.csv"',
        "X-Linhas": str(len(eventos)), "X-Truncado": str(len(eventos) == LIMITE_EXPORTACAO).lower()})
