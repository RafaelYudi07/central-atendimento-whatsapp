"""WhatsApp de mentira para testar e demonstrar o sistema sem um número real.

Só existe com SIMULADOR_ATIVO=true. Age sempre na empresa de quem está logado.
"""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.config import settings
from app.db import get_db
from app.deps import usuario_atual
from app.models import Contato, Conversa, Mensagem, StatusMensagem, TipoMensagem, Usuario
from app.routers.conversas import mensagem_out
from app.schemas import ContatoOut, MensagemOut, MensagemSimuladaOut, SimularMensagemIn
from app.servicos.conversas import marcar_lidas, receber_mensagem


def simulador_ligado() -> None:
    if not settings.simulador_ativo:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not Found")


router = APIRouter(prefix="/api/simulador", tags=["simulador"], dependencies=[Depends(simulador_ligado)])


@router.post("/mensagens", response_model=MensagemSimuladaOut, status_code=status.HTTP_201_CREATED)
def cliente_escreve(dados: SimularMensagemIn, usuario: Usuario = Depends(usuario_atual),
                    db: Session = Depends(get_db)):
    """Finge que um cliente mandou uma mensagem para o WhatsApp da empresa."""
    empresa_id = usuario.empresa_id
    for tentativa in (1, 2):
        try:
            m = receber_mensagem(db, empresa_id=empresa_id, wa_id=dados.telefone, texto=dados.texto,
                                 nome=dados.nome, telefone=dados.telefone)
            db.commit()
            return MensagemSimuladaOut(conversa_id=m.conversa_id, mensagem_id=m.id)
        except IntegrityError:
            # duas mensagens do mesmo contato novo ao mesmo tempo: a segunda tenta de novo
            db.rollback()
            if tentativa == 2:
                raise


@router.get("/contatos", response_model=list[ContatoOut])
def contatos(usuario: Usuario = Depends(usuario_atual), db: Session = Depends(get_db)):
    return db.scalars(select(Contato).where(Contato.empresa_id == usuario.empresa_id)
                      .order_by(Contato.id)).all()


@router.get("/contatos/{telefone}/mensagens", response_model=list[MensagemOut])
def celular_do_cliente(telefone: str, usuario: Usuario = Depends(usuario_atual), db: Session = Depends(get_db)):
    """O que o cliente vê no celular dele: um fio só, mesmo que tenham sido vários atendimentos."""
    return [mensagem_out(m) for m in db.scalars(
        select(Mensagem).options(joinedload(Mensagem.autor))
        .join(Conversa, Conversa.id == Mensagem.conversa_id)
        .join(Contato, Contato.id == Conversa.contato_id)
        .where(Contato.empresa_id == usuario.empresa_id, Contato.wa_id == telefone,
               Mensagem.tipo == TipoMensagem.texto,       # nota e aviso interno não existem para o cliente
               Mensagem.status != StatusMensagem.falhou)  # o que falhou nunca chegou ao cliente
        .order_by(Mensagem.id))]


@router.post("/contatos/{telefone}/lidas", status_code=status.HTTP_204_NO_CONTENT)
def cliente_leu(telefone: str, usuario: Usuario = Depends(usuario_atual), db: Session = Depends(get_db)):
    marcar_lidas(db, empresa_id=usuario.empresa_id, wa_id=telefone)
    db.commit()
