"""Tempo real: publica eventos no PostgreSQL (NOTIFY) e entrega aos navegadores (WebSocket).

O NOTIFY faz parte da transação: só sai se houver commit. Os eventos levam apenas ids;
o conteúdo é buscado pela API, que checa as permissões de novo.
"""
import asyncio
import json
import logging
from dataclasses import dataclass, field

import psycopg
from fastapi import WebSocket
from sqlalchemy import select, text
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.config import settings
from app.db import SessionLocal
from app.deps import usuario_do_token
from app.models import Conversa, Participante, Perfil, StatusConversa

log = logging.getLogger("central.eventos")
CANAL_PG = "central_eventos"
FECHAR_SEM_SESSAO = 4401
INTERVALO_REVALIDAR = 30.0
TEMPO_MAX_ENVIO = 5.0


# ---------- publicar (dentro da transação de quem chama) ----------

def _notificar(db: Session, dados: dict) -> None:
    db.execute(text("SELECT pg_notify(:canal, :dados)"), {"canal": CANAL_PG, "dados": json.dumps(dados)})


def publicar_conversa(db: Session, conversa: Conversa, evento: str, *, extras: tuple = (),
                      mexeu_na_fila: bool = False) -> None:
    """evento: mensagem | status | assumida | transferida | equipe | encerrada

    extras: quem acabou de perder o acesso e também precisa saber.
    """
    envolvidos = {conversa.responsavel_id, *extras, *db.scalars(
        select(Participante.usuario_id).where(Participante.conversa_id == conversa.id,
                                              Participante.saiu_em.is_(None)))}
    na_fila = conversa.status == StatusConversa.aguardando or conversa.responsavel_id is None
    _notificar(db, {"tipo": "conversa", "evento": evento, "empresa_id": conversa.empresa_id,
                    "conversa_id": conversa.id, "fila": mexeu_na_fila or na_fila,
                    "envolvidos": sorted(envolvidos - {None})})


def publicar_so_para(db: Session, conversa: Conversa, usuario_id: int) -> None:
    """Modo oculto: avisa apenas as outras abas da própria pessoa."""
    _notificar(db, {"tipo": "conversa", "evento": "equipe", "empresa_id": conversa.empresa_id,
                    "conversa_id": conversa.id, "so_usuario": usuario_id})


def publicar_sessoes(db: Session, usuario_id: int) -> None:
    """As sessões ou o perfil deste usuário mudaram: reavaliar as conexões dele agora."""
    _notificar(db, {"tipo": "sessoes", "usuario_id": usuario_id})


# ---------- entregar ----------

@dataclass(eq=False)
class Conexao:
    ws: WebSocket
    token: str
    usuario_id: int
    empresa_id: int
    perfil: Perfil
    trava: asyncio.Lock = field(default_factory=asyncio.Lock)


def pode_receber(c: Conexao, e: dict) -> bool:
    """Atendente só é avisado do que entra e sai da fila e das conversas em que está."""
    if e["empresa_id"] != c.empresa_id:
        return False
    if "so_usuario" in e:
        return c.usuario_id == e["so_usuario"]
    return c.perfil != Perfil.atendente or e["fila"] or c.usuario_id in e["envolvidos"]


def _validar(token: str) -> tuple[int, int, Perfil] | None:
    with SessionLocal() as db:
        achado = usuario_do_token(db, token)
        return (achado[0].id, achado[0].empresa_id, achado[0].perfil) if achado else None


class Central:
    def __init__(self) -> None:
        self.conexoes: set[Conexao] = set()
        self._tarefas: list[asyncio.Task] = []

    async def iniciar(self) -> None:
        pronto = asyncio.Event()
        self._tarefas = [asyncio.create_task(self._escutar(pronto)), asyncio.create_task(self._vigiar())]
        try:
            await asyncio.wait_for(pronto.wait(), 5)
        except TimeoutError:
            log.warning("ainda sem conexão com o banco para o tempo real; tentando em segundo plano")

    async def parar(self) -> None:
        for t in self._tarefas:
            t.cancel()
        await asyncio.gather(*self._tarefas, return_exceptions=True)

    async def conectar(self, ws: WebSocket, token: str | None) -> Conexao | None:
        quem = await run_in_threadpool(_validar, token) if token else None
        if quem is None:
            await ws.close(FECHAR_SEM_SESSAO)
            return None
        c = Conexao(ws, token, *quem)
        self.conexoes.add(c)
        # Revalida depois de registrar: cobre a sessão revogada entre as duas etapas.
        if not await self._revalidar(c):
            return None
        # "pronto" depois de registrar: o navegador recarrega tudo e não perde nada no intervalo.
        await self._enviar(c, {"tipo": "pronto"})
        return c

    def online(self, empresa_id: int) -> set[int]:
        """Quem está com o sistema aberto (nesta instância da API)."""
        return {c.usuario_id for c in list(self.conexoes) if c.empresa_id == empresa_id}

    def desconectar(self, c: Conexao) -> None:
        self.conexoes.discard(c)

    async def _enviar(self, c: Conexao, dados: dict) -> None:
        try:
            async with c.trava:
                await asyncio.wait_for(c.ws.send_json(dados), TEMPO_MAX_ENVIO)
        except Exception:  # navegador caiu ou travou: não pode segurar os outros
            self.desconectar(c)

    async def _revalidar(self, c: Conexao) -> bool:
        try:
            quem = await run_in_threadpool(_validar, c.token)
        except Exception:
            log.exception("falha ao revalidar sessão; encerrando a conexão por segurança")
            quem = None
        if quem is None:
            self.desconectar(c)
            try:
                await asyncio.wait_for(c.ws.close(FECHAR_SEM_SESSAO), TEMPO_MAX_ENVIO)
            except Exception:
                pass
            return False
        _, _, perfil = quem
        if perfil != c.perfil:
            c.perfil = perfil
            await self._enviar(c, {"tipo": "perfil"})
        return True

    async def _tratar(self, e: dict) -> None:
        if e["tipo"] == "sessoes":
            alvos = [c for c in self.conexoes if c.usuario_id == e["usuario_id"]]
            await asyncio.gather(*(self._revalidar(c) for c in alvos))
            return
        publico = {k: e[k] for k in ("tipo", "evento", "conversa_id")}
        alvos = [c for c in self.conexoes if pode_receber(c, e)]
        await asyncio.gather(*(self._enviar(c, publico) for c in alvos))

    async def _escutar(self, pronto: asyncio.Event) -> None:
        url = settings.database_url.replace("postgresql+psycopg://", "postgresql://", 1)
        espera, primeira = 1, True
        while True:
            try:
                async with await psycopg.AsyncConnection.connect(url, autocommit=True) as conn:
                    await conn.execute(f"LISTEN {CANAL_PG}")
                    if not primeira:
                        # o que aconteceu com a escuta caída se perdeu: todos recarregam e revalidam
                        for c in list(self.conexoes):
                            if await self._revalidar(c):
                                await self._enviar(c, {"tipo": "pronto"})
                    espera, primeira = 1, False
                    pronto.set()
                    async for n in conn.notifies():
                        try:
                            await self._tratar(json.loads(n.payload))
                        except Exception:
                            log.exception("evento ignorado")
            except asyncio.CancelledError:
                raise
            except Exception as erro:
                log.warning("escuta do banco caiu (%s); nova tentativa em %ss", erro, espera)
                await asyncio.sleep(espera)
                espera = min(espera * 2, 30)

    async def _vigiar(self) -> None:
        """Sessões também expiram sozinhas: confere todas de tempos em tempos."""
        while True:
            await asyncio.sleep(INTERVALO_REVALIDAR)
            for c in list(self.conexoes):
                await self._revalidar(c)


central = Central()
