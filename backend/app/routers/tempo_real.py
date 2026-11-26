from urllib.parse import urlsplit

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.config import settings
from app.eventos import central

router = APIRouter()
FECHAR_ORIGEM = 4403


def mesma_origem(ws: WebSocket) -> bool:
    """WebSocket não passa por CORS: sem isto, outro site poderia abrir um usando o cookie do usuário."""
    origem = ws.headers.get("origin")
    return origem is None or urlsplit(origem).netloc.lower() == ws.headers.get("host", "").lower()


@router.websocket("/api/ws")
async def tempo_real(ws: WebSocket):
    await ws.accept()
    if not mesma_origem(ws):
        await ws.close(FECHAR_ORIGEM)
        return
    conexao = await central.conectar(ws, ws.cookies.get(settings.cookie_nome))
    if conexao is None:
        return
    try:
        while True:
            await ws.receive_text()  # o navegador não manda nada; serve para perceber a desconexão
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        central.desconectar(conexao)
