import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from starlette.websockets import WebSocketDisconnect

from app.config import settings
from app.db import SessionLocal, engine
from app.eventos import publicar_conversa
from app.main import app
from app.models import Conversa, Perfil
from tests.conftest import SENHA

TEL = "5511900000001"


@pytest.fixture(autouse=True)
def ligar_simulador(monkeypatch):
    monkeypatch.setattr(settings, "simulador_ativo", True)


@pytest.fixture
def servidor():
    with TestClient(app) as c:  # com "with": liga a escuta do banco
        yield c


@pytest.fixture
def abrir(servidor, cliente):
    """Abre um WebSocket como o usuário informado (já consumindo o aviso "pronto")."""
    def _abrir(email=None, navegador=None, **cabecalhos):
        navegador = navegador or cliente(email)
        token = navegador.cookies.get(settings.cookie_nome)
        return servidor.websocket_connect("/api/ws", headers={"cookie": f"{settings.cookie_nome}={token}",
                                                              **cabecalhos})
    return _abrir


@pytest.fixture
def cliente_diz(equipe_a, cliente):
    sim = cliente("gestor@a.example")

    def _diz(texto="oi", telefone=TEL):
        return sim.post("/api/simulador/mensagens", json={"telefone": telefone, "texto": texto}).json()["conversa_id"]
    return _diz


def pronto(ws):
    assert ws.receive_json() == {"tipo": "pronto"}


def evento(nome, cid):
    return {"tipo": "conversa", "evento": nome, "conversa_id": cid}


def test_avisa_ciclo_completo_sem_levar_conteudo(abrir, cliente_diz, cliente):
    with abrir("atend@a.example") as ws:
        pronto(ws)
        cid = cliente_diz("texto sigiloso")
        assert ws.receive_json() == evento("mensagem", cid)  # só o id; nada do texto
        ana = cliente("atend@a.example")
        ana.post(f"/api/conversas/{cid}/assumir")
        assert ws.receive_json() == evento("assumida", cid)
        ana.post(f"/api/conversas/{cid}/mensagens", json={"texto": "olá"})
        assert ws.receive_json() == evento("mensagem", cid)
        ana.post(f"/api/conversas/{cid}/encerrar")
        assert ws.receive_json() == evento("encerrada", cid)


def test_colega_nao_recebe_eventos_da_conversa_alheia(abrir, cliente_diz, cliente):
    with abrir("atend2@a.example") as colega, abrir("super@a.example") as chefe:
        pronto(colega), pronto(chefe)
        cid = cliente_diz()
        ana = cliente("atend@a.example")
        ana.post(f"/api/conversas/{cid}/assumir")
        ana.post(f"/api/conversas/{cid}/mensagens", json={"texto": "particular"})
        ana.post(f"/api/conversas/{cid}/encerrar")
        outro = cliente_diz(telefone="5511900000002")

        # o colega vê entrar e sair da fila, e nada do que houve no meio
        assert [colega.receive_json() for _ in range(3)] == [
            evento("mensagem", cid), evento("assumida", cid), evento("mensagem", outro)]
        assert [chefe.receive_json()["evento"] for _ in range(5)] == [
            "mensagem", "assumida", "mensagem", "encerrada", "mensagem"]


def test_outra_empresa_nao_recebe(abrir, cliente_diz, empresa_b, criar_usuario, cliente):
    criar_usuario(empresa_b, Perfil.gestor, "gestor@b.example")
    b = cliente("gestor@b.example")
    with abrir(navegador=b) as ws:
        pronto(ws)
        cliente_diz()
        proprio = b.post("/api/simulador/mensagens", json={"telefone": TEL, "texto": "oi"}).json()["conversa_id"]
        assert ws.receive_json() == evento("mensagem", proprio)  # o da empresa A não veio antes


def test_transacao_desfeita_nao_avisa(abrir, cliente_diz):
    cid = cliente_diz()
    with abrir("atend@a.example") as ws:
        pronto(ws)
        with SessionLocal() as db:
            publicar_conversa(db, db.get(Conversa, cid), "encerrada")
            db.rollback()
        cliente_diz()
        assert ws.receive_json()["evento"] == "mensagem"


@pytest.mark.parametrize("cookie", [None, "token-invalido"])
def test_sem_sessao_nao_conecta(servidor, cookie):
    cab = {"cookie": f"{settings.cookie_nome}={cookie}"} if cookie else {}
    with servidor.websocket_connect("/api/ws", headers=cab) as ws, pytest.raises(WebSocketDisconnect) as e:
        ws.receive_json()
    assert e.value.code == 4401


def test_outro_site_nao_conecta(abrir, equipe_a):
    with abrir("atend@a.example", origin="https://site-malicioso.example") as ws, \
            pytest.raises(WebSocketDisconnect) as e:
        ws.receive_json()
    assert e.value.code == 4403


def test_mesma_origem_conecta(abrir, equipe_a):
    with abrir("atend@a.example", origin="http://testserver") as ws:
        pronto(ws)


def _logout(nav, equipe, cliente):
    nav.post("/api/auth/logout")


def _desativar(nav, equipe, cliente):
    cliente("gestor@a.example").patch(f"/api/usuarios/{equipe['atendente'].id}", json={"ativo": False})


def _redefinir(nav, equipe, cliente):
    cliente("gestor@a.example").post(f"/api/usuarios/{equipe['atendente'].id}/redefinir-senha",
                                     json={"nova_senha": "temporaria-99"})


def _trocar_em_outro(nav, equipe, cliente):
    cliente("atend@a.example").post("/api/auth/senha", json={"senha_atual": SENHA, "nova_senha": "nova-senha-456"})


@pytest.mark.parametrize("acao", [_logout, _desativar, _redefinir, _trocar_em_outro])
def test_perder_a_sessao_derruba_o_tempo_real_na_hora(abrir, equipe_a, cliente, acao):
    nav = cliente("atend@a.example")
    with abrir(navegador=nav) as ws:
        pronto(ws)
        acao(nav, equipe_a, cliente)
        with pytest.raises(WebSocketDisconnect) as e:
            ws.receive_json()
    assert e.value.code == 4401


def test_rebaixar_perfil_vale_na_conexao_aberta(abrir, equipe_a, cliente_diz, cliente):
    cid = cliente_diz()
    ana = cliente("atend@a.example")
    ana.post(f"/api/conversas/{cid}/assumir")
    with abrir("super@a.example") as ws:
        pronto(ws)
        cliente("gestor@a.example").patch(f"/api/usuarios/{equipe_a['supervisor'].id}", json={"perfil": "atendente"})
        assert ws.receive_json() == {"tipo": "perfil"}
        ana.post(f"/api/conversas/{cid}/mensagens", json={"texto": "oi"})  # não pode mais ver
        novo = cliente_diz(telefone="5511900000002")
        assert ws.receive_json() == evento("mensagem", novo)


def test_queda_da_escuta_recupera_e_manda_recarregar(abrir, cliente_diz):
    with abrir("atend@a.example") as ws:
        pronto(ws)
        with engine.begin() as c:
            caiu = c.scalar(text("SELECT count(pg_terminate_backend(pid)) FROM pg_stat_activity "
                                 "WHERE datname = current_database() AND query LIKE 'LISTEN%'"))
        assert caiu == 1
        pronto(ws)  # religou e mandou todo mundo recarregar
        cid = cliente_diz()
        assert ws.receive_json() == evento("mensagem", cid)


def test_contador_sem_resposta_e_previa(cliente_diz, cliente):
    for t in ("a", "b"):
        cid = cliente_diz(t)
    ana = cliente("atend@a.example")

    def item():
        i = ana.get("/api/conversas").json()[0]
        return i["sem_resposta"], i["ultima_mensagem"], i["ultima_direcao"]

    assert item() == (2, "b", "entrada")
    ana.post(f"/api/conversas/{cid}/assumir")
    ana.post(f"/api/conversas/{cid}/mensagens", json={"texto": "olá"})
    assert item() == (0, "olá", "saida")
    cliente_diz("c")
    assert item() == (1, "c", "entrada")


def test_config_publica(cliente, monkeypatch):
    assert cliente().get("/api/config").json() == {"simulador": True}
