"""WhatsApp de verdade chegando pelos webhooks e conexão por QR Code."""
import hashlib
import hmac
import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.canais import CanalErro, get_canal
from app.config import settings
from app.main import app
from app.models import Auditoria, Conversa, Mensagem, Perfil, StatusConversa, StatusMensagem

TOKEN = "token-do-webhook-de-teste"
TEL = "5511988887777"


@pytest.fixture(autouse=True)
def restaurar():
    yield
    app.dependency_overrides.clear()


@pytest.fixture
def com_evolution(monkeypatch, equipe_a):
    monkeypatch.setattr(settings, "canal", "evolution")
    monkeypatch.setattr(settings, "webhook_token", TOKEN)
    monkeypatch.setattr(settings, "whatsapp_empresa_id", equipe_a["gestor"].empresa_id)


@pytest.fixture
def com_meta(monkeypatch, equipe_a):
    monkeypatch.setattr(settings, "canal", "cloud_api")
    monkeypatch.setattr(settings, "meta_app_secret", "app-secret")
    monkeypatch.setattr(settings, "meta_verify_token", "verifica-123")
    monkeypatch.setattr(settings, "whatsapp_empresa_id", equipe_a["gestor"].empresa_id)


def evo(dados, evento="messages.upsert", token=TOKEN):
    cabecalhos = {"X-Central-Token": token} if token else {}
    return TestClient(app).post("/api/webhooks/evolution", json={"event": evento, "instance": "central", "data": dados},
                                headers=cabecalhos)


def msg(id_externo="3EB0AAA", texto="Oi", tel=TEL, nome="Maria"):
    return {"key": {"remoteJid": f"{tel}@s.whatsapp.net", "fromMe": False, "id": id_externo},
            "pushName": nome, "message": {"conversation": texto}}


def recibo(id_externo, status):
    return {"keyId": id_externo, "remoteJid": f"{TEL}@s.whatsapp.net", "fromMe": True, "status": status}


def mensagens(db, **filtro):
    db.expire_all()
    return db.scalars(select(Mensagem).filter_by(**filtro).order_by(Mensagem.id)).all()


# ---------- Evolution: segurança ----------

def test_webhook_sem_token_ou_com_token_errado_e_recusado(com_evolution, db):
    assert evo(msg(), token=None).status_code == 401
    assert evo(msg(), token="chute").status_code == 401
    assert mensagens(db) == []


def test_webhook_fica_desligado_sem_token_configurado(com_evolution, monkeypatch):
    monkeypatch.setattr(settings, "webhook_token", "")
    assert evo(msg(), token="").status_code == 404


def test_webhook_de_canal_que_nao_esta_em_uso_nao_existe(equipe_a, monkeypatch):
    monkeypatch.setattr(settings, "canal", "simulador")
    monkeypatch.setattr(settings, "webhook_token", TOKEN)
    assert evo(msg()).status_code == 404
    assert TestClient(app).post("/api/webhooks/meta", content=b"{}").status_code == 404


def test_webhook_com_corpo_invalido(com_evolution):
    r = TestClient(app).post("/api/webhooks/evolution", content=b"nao-json", headers={"X-Central-Token": TOKEN})
    assert r.status_code == 400


# ---------- Evolution: mensagens ----------

def test_mensagem_do_cliente_cai_na_fila(com_evolution, db, cliente):
    r = evo(msg(texto="Quero um orçamento"))
    assert r.status_code == 200 and r.json() == {"mensagens": 1, "recibos": 0}
    [m] = mensagens(db)
    assert (m.conteudo, m.id_externo, m.status) == ("Quero um orçamento", "3EB0AAA", StatusMensagem.recebida)
    conversa = db.get(Conversa, m.conversa_id)
    assert conversa.status == StatusConversa.aguardando
    assert (conversa.contato.wa_id, conversa.contato.nome) == (TEL, "Maria")
    # e aparece na fila da equipe
    fila = cliente("atend@a.example").get("/api/conversas?status=aguardando").json()
    assert [c["id"] for c in fila] == [conversa.id]


def test_mesmo_webhook_duas_vezes_nao_duplica(com_evolution, db):
    assert evo(msg()).status_code == 200
    assert evo(msg()).status_code == 200  # a Evolution reenvia quando acha que falhou
    assert len(mensagens(db)) == 1


def test_mensagens_seguidas_do_mesmo_cliente_ficam_na_mesma_conversa(com_evolution, db):
    evo(msg("A", "Oi"))
    evo(msg("B", "Tem alguém aí?"))
    a, b = mensagens(db)
    assert a.conversa_id == b.conversa_id


def test_grupo_e_mensagem_propria_nao_viram_conversa(com_evolution, db):
    grupo = msg()
    grupo["key"]["remoteJid"] = "120363000@g.us"
    propria = msg("P")
    propria["key"]["fromMe"] = True
    assert evo(grupo).json() == {"mensagens": 0, "recibos": 0}
    assert evo(propria).json() == {"mensagens": 0, "recibos": 0}
    assert mensagens(db) == []


def test_mensagem_vai_para_a_empresa_do_numero_e_nao_para_outra(com_evolution, db, empresa_b, criar_usuario, cliente):
    criar_usuario(empresa_b, Perfil.gestor, "gestor@b.example")
    evo(msg())
    assert cliente("gestor@b.example").get("/api/conversas?status=aguardando").json() == []
    [m] = mensagens(db)
    assert m.empresa_id == settings.whatsapp_empresa_id


def test_empresa_inexistente_nao_perde_em_silencio(com_evolution, monkeypatch, db):
    monkeypatch.setattr(settings, "whatsapp_empresa_id", 999)
    assert evo(msg()).status_code == 503  # a Evolution tenta de novo depois
    assert mensagens(db) == []


# ---------- Evolution: responder e risquinhos ----------

class EvolutionFalsa:
    """Faz o papel da Evolution na saída: guarda o que foi enviado e devolve ids."""
    nome = "evolution"
    instancia = "central"

    def __init__(self):
        self.enviados: list[tuple[str, str]] = []

    def enviar_texto(self, wa_id, texto):
        self.enviados.append((wa_id, texto))
        return f"3EB0OUT{len(self.enviados)}"


@pytest.fixture
def respondida(com_evolution, db, cliente):
    """Cliente escreve pelo WhatsApp, atendente assume e responde duas vezes."""
    falsa = EvolutionFalsa()
    app.dependency_overrides[get_canal] = lambda: falsa
    evo(msg())
    conversa_id = mensagens(db)[0].conversa_id
    atendente = cliente("atend@a.example")
    assert atendente.post(f"/api/conversas/{conversa_id}/assumir").status_code == 200
    for texto in ("Olá, Maria!", "Como posso ajudar?"):
        assert atendente.post(f"/api/conversas/{conversa_id}/mensagens", json={"texto": texto}).status_code == 201
    return falsa


def status_saida(db):
    return [m.status for m in mensagens(db, direcao="saida")]


def test_resposta_sai_pelo_numero_do_cliente(respondida, db):
    assert respondida.enviados == [(TEL, "Olá, Maria!"), (TEL, "Como posso ajudar?")]
    assert [m.id_externo for m in mensagens(db, direcao="saida")] == ["3EB0OUT1", "3EB0OUT2"]
    assert status_saida(db) == [StatusMensagem.enviada] * 2


def test_risquinhos_avancam_com_os_recibos(respondida, db):
    assert evo(recibo("3EB0OUT1", "DELIVERY_ACK"), "messages.update").json()["recibos"] == 1
    assert status_saida(db) == [StatusMensagem.entregue, StatusMensagem.enviada]
    evo(recibo("3EB0OUT2", "READ"), "messages.update")
    # leu a última: as anteriores também foram lidas, como no WhatsApp
    assert status_saida(db) == [StatusMensagem.lida, StatusMensagem.lida]


def test_recibo_atrasado_nao_faz_o_risquinho_voltar(respondida, db):
    evo(recibo("3EB0OUT1", "READ"), "messages.update")
    r = evo(recibo("3EB0OUT1", "DELIVERY_ACK"), "messages.update")
    assert r.json()["recibos"] == 0
    assert status_saida(db)[0] == StatusMensagem.lida


def test_recibo_de_mensagem_desconhecida_ou_de_outra_empresa_e_ignorado(respondida, db):
    assert evo(recibo("NAO-EXISTE", "READ"), "messages.update").json()["recibos"] == 0
    assert status_saida(db) == [StatusMensagem.enviada] * 2


def test_falha_avisada_depois_marca_nao_enviada(respondida, db):
    evo(recibo("3EB0OUT2", "ERROR"), "messages.update")
    assert status_saida(db) == [StatusMensagem.enviada, StatusMensagem.falhou]


def test_recibo_avisa_a_tela_em_tempo_real(respondida, db, monkeypatch):
    import app.servicos.conversas as servico
    avisos = []
    monkeypatch.setattr(servico, "publicar_conversa", lambda db, c, evento, **_: avisos.append((c.id, evento)))
    evo(recibo("3EB0OUT1", "READ"), "messages.update")
    evo(recibo("3EB0OUT1", "READ"), "messages.update")  # repetido: não muda nada, não avisa
    assert avisos == [(mensagens(db)[0].conversa_id, "status")]


# ---------- Cloud API (Meta) ----------

def meta_post(corpo: dict, segredo="app-secret"):
    bruto = json.dumps(corpo).encode()
    assinatura = "sha256=" + hmac.new(segredo.encode(), bruto, hashlib.sha256).hexdigest()
    return TestClient(app).post("/api/webhooks/meta", content=bruto,
                                headers={"X-Hub-Signature-256": assinatura, "Content-Type": "application/json"})


def meta_msg(id_externo="wamid.A", texto="Bom dia"):
    return {"object": "whatsapp_business_account", "entry": [{"changes": [{"field": "messages", "value": {
        "contacts": [{"profile": {"name": "João"}, "wa_id": "5511966665555"}],
        "messages": [{"from": "5511966665555", "id": id_externo, "type": "text", "text": {"body": texto}}]}}]}]}


def test_meta_valida_a_url_do_webhook(com_meta):
    c = TestClient(app)
    ok = c.get("/api/webhooks/meta", params={"hub.mode": "subscribe", "hub.verify_token": "verifica-123",
                                            "hub.challenge": "1158201444"})
    assert (ok.status_code, ok.text) == (200, "1158201444")
    assert c.get("/api/webhooks/meta", params={"hub.mode": "subscribe", "hub.verify_token": "errado",
                                              "hub.challenge": "1"}).status_code == 403


def test_meta_recusa_assinatura_errada(com_meta, db):
    assert meta_post(meta_msg(), segredo="segredo-falso").status_code == 401
    r = TestClient(app).post("/api/webhooks/meta", json=meta_msg())  # sem assinatura
    assert r.status_code == 401
    assert mensagens(db) == []


def test_meta_mensagem_cai_na_fila_sem_duplicar(com_meta, db):
    assert meta_post(meta_msg()).json() == {"mensagens": 1, "recibos": 0}
    assert meta_post(meta_msg()).status_code == 200
    [m] = mensagens(db)
    assert (m.conteudo, m.id_externo) == ("Bom dia", "wamid.A")
    assert db.get(Conversa, m.conversa_id).contato.nome == "João"


# ---------- conexão por QR Code ----------

class EvolutionConexao(EvolutionFalsa):
    def __init__(self, estado="inexistente", falhar=False):
        super().__init__()
        self._estado, self.falhar, self.pedidos = estado, falhar, []

    def estado(self):
        if self.falhar:
            raise CanalErro("fora do ar")
        return self._estado

    def conectar(self, url, token):
        self.pedidos.append((url, token))
        return ("connecting", "data:image/png;base64,QR")

    def desconectar(self):
        self.pedidos.append("logout")


def auditorias(db, acao):
    db.expire_all()
    return db.scalar(select(func.count()).select_from(Auditoria).where(Auditoria.acao == acao))


def test_so_o_gestor_conecta_o_whatsapp(com_evolution, cliente):
    app.dependency_overrides[get_canal] = lambda: EvolutionConexao()
    for email in ("super@a.example", "atend@a.example"):
        assert cliente(email).post("/api/canal/conectar").status_code == 403
        assert cliente(email).post("/api/canal/desconectar").status_code == 403


def test_gestor_recebe_o_qr_e_fica_auditado(com_evolution, cliente, db):
    falsa = EvolutionConexao()
    app.dependency_overrides[get_canal] = lambda: falsa
    r = cliente("gestor@a.example").post("/api/canal/conectar")
    assert r.status_code == 200
    assert r.json() == {"provedor": "evolution", "estado": "connecting", "qr": "data:image/png;base64,QR"}
    assert falsa.pedidos == [(settings.evolution_webhook_url, TOKEN)]
    assert auditorias(db, "whatsapp_conexao_iniciada") == 1


def test_renovar_o_qr_nao_enche_a_auditoria(com_evolution, cliente, db):
    app.dependency_overrides[get_canal] = lambda: EvolutionConexao(estado="connecting")
    gestor = cliente("gestor@a.example")
    for _ in range(3):
        assert gestor.post("/api/canal/conectar").status_code == 200
    assert auditorias(db, "whatsapp_conexao_iniciada") == 0


def test_desconectar_fica_auditado(com_evolution, cliente, db):
    falsa = EvolutionConexao(estado="open")
    app.dependency_overrides[get_canal] = lambda: falsa
    assert cliente("gestor@a.example").post("/api/canal/desconectar").status_code == 204
    assert falsa.pedidos == ["logout"] and auditorias(db, "whatsapp_desconectado") == 1


def test_situacao_do_whatsapp_para_a_equipe(com_evolution, cliente):
    app.dependency_overrides[get_canal] = lambda: EvolutionConexao(estado="open")
    assert cliente("atend@a.example").get("/api/canal").json() == {"provedor": "evolution", "estado": "open", "qr": None}
    app.dependency_overrides[get_canal] = lambda: EvolutionConexao(falhar=True)
    assert cliente("atend@a.example").get("/api/canal").json()["estado"] == "erro"


def test_evolution_fora_do_ar_ao_conectar(com_evolution, cliente):
    app.dependency_overrides[get_canal] = lambda: EvolutionConexao(falhar=True)
    assert cliente("gestor@a.example").post("/api/canal/conectar").status_code == 502


def test_outra_empresa_nao_ve_nem_mexe_no_numero(com_evolution, empresa_b, criar_usuario, cliente):
    app.dependency_overrides[get_canal] = lambda: EvolutionConexao(estado="open")
    criar_usuario(empresa_b, Perfil.gestor, "gestor@b.example")
    gestor_b = cliente("gestor@b.example")
    assert gestor_b.get("/api/canal").status_code == 404
    assert gestor_b.post("/api/canal/conectar").status_code == 404
    assert gestor_b.post("/api/canal/desconectar").status_code == 404


def test_simulador_nao_conecta_por_qr(equipe_a, cliente, monkeypatch):
    monkeypatch.setattr(settings, "canal", "simulador")
    gestor = cliente("gestor@a.example")
    assert gestor.get("/api/canal").json() == {"provedor": "simulador", "estado": "simulador", "qr": None}
    assert gestor.post("/api/canal/conectar").status_code == 409
