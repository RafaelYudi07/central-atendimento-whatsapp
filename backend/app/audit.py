from sqlalchemy.orm import Session

from app.models import Auditoria


def registrar(
    db: Session,
    acao: str,
    *,
    empresa_id: int | None = None,
    ator_id: int | None = None,
    alvo_tipo: str | None = None,
    alvo_id: int | str | None = None,
    detalhes: dict | None = None,
    ip: str | None = None,
) -> None:
    """Adiciona um evento de auditoria na transação atual (quem chama faz o commit)."""
    db.add(
        Auditoria(
            empresa_id=empresa_id,
            ator_id=ator_id,
            acao=acao,
            alvo_tipo=alvo_tipo,
            alvo_id=str(alvo_id) if alvo_id is not None else None,
            detalhes=detalhes or {},
            ip=ip,
        )
    )
