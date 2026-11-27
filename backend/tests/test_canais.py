"""Tradução dos formatos de cada provedor e chamadas HTTP de saída, sem banco nem rede.

Os payloads seguem o que a Evolution 2.3.8 e a Cloud API realmente mandam."""
import json

import httpx
import pytest

from app.canais import CanalErro, MensagemRecebida, StatusRecebido, cloud_api, evolution
from app.canais.cloud_api import CanalCloudApi, assinatura_valida
from app.canais.evolution import CanalEvolution
from app.models import StatusMensagem


def upsert(**dados):
    base = {"key": {"remoteJid": "5511988887777@s.whatsapp.net", "fromMe": False, "id": "3EB0AAA"},
            "pushName": "Maria", "message": {"conversation": "Oi, tudo bem?"}, "messageType": "conversation"}
    base.update(dados)
    return {"event": "messages.upsert", "instance": "central", "data": base, "apikey": "segredo-da-instancia"}


# ---------- Evolution: entrada ----------

def test_evolution_texto_simples():
    assert evolution.interpretar(upsert()) == [MensagemRecebida(
        wa_id="5511988887777", texto="Oi, tudo bem?", id_externo="3EB0AAA", nome="Maria", telefone="5511988887777")]


def test_evolution_texto_com_link_ou_resposta():
    [m] = evolution.interpretar(upsert(message={"extendedTextMessage": {"text": "veja isso"}}))
    assert m.texto == "veja isso"


def test_evolution_lid_usa_o_numero_alternativo():
    [m] = evolution.interpretar(upsert(key={"remoteJid": "123456789@lid", "remoteJidAlt": "5511977776666@s.whatsapp.net",
                                            "fromMe": False, "id": "X1"}))
    assert (m.wa_id, m.telefone) == ("5511977776666", "5511977776666")


def test_evolution_lid_sem_numero_fica_com_o_lid():
    [m] = evolution.interpretar(upsert(key={"remoteJid": "123456789@lid", "fromMe": False, "id": "X2"}))
    assert (m.wa_id, m.telefone) == ("123456789@lid", None)


@pytest.mark.parametrize("chave", [
    {"remoteJid": "5511988887777@s.whatsapp.net", "fromMe": True, "id": "A"},   # enviada por nós
    {"remoteJid": "120363000@g.us", "fromMe": False, "id": "B"},               # grupo
    {"remoteJid": "status@broadcast", "fromMe": False, "id": "C"},             # status
    {"remoteJid": "1203630@newsletter", "fromMe": False, "id": "D"},           # canal
    {"remoteJid": "5511988887777@s.whatsapp.net", "fromMe": False},            # sem id
])
def test_evolution_ignora_o_que_nao_e_conversa_com_cliente(chave):
    assert evolution.interpretar(upsert(key=chave)) == []


def test_evolution_ignora_reacao_e_mensagem_apagada():
    assert evolution.interpretar(upsert(message={"reactionMessage": {"text": "👍"}}, messageType="reactionMessage")) == []
    assert evolution.interpretar(upsert(message={"protocolMessage": {"type": 0}}, messageType="protocolMessage")) == []


def test_evolution_midia_avisa_o_atendente_com_a_legenda():
    [m] = evolution.interpretar(upsert(message={"imageMessage": {"caption": "foto do defeito", "url": "x"}},
                                       messageType="imageMessage"))
    assert m.texto.startswith("📷 Imagem (a central ainda não mostra arquivos)")
    assert m.texto.endswith("foto do defeito")
    [d] = evolution.interpretar(upsert(message={"documentMessage": {"fileName": "boleto.pdf"}}))
    assert "boleto.pdf" in d.texto and d.texto.startswith("📄 Documento")


@pytest.mark.parametrize("bruto,status", [
    ("SERVER_ACK", StatusMensagem.enviada), ("DELIVERY_ACK", StatusMensagem.entregue),
    ("READ", StatusMensagem.lida), ("PLAYED", StatusMensagem.lida), ("ERROR", StatusMensagem.falhou)])
def test_evolution_recibos(bruto, status):
    corpo = {"event": "messages.update", "data": {"keyId": "3EB0OUT", "remoteJid": "5511988887777@s.whatsapp.net",
                                                  "fromMe": True, "status": bruto}}
    assert evolution.interpretar(corpo) == [StatusRecebido("3EB0OUT", status)]


def test_evolution_ignora_recibo_de_mensagem_do_cliente_e_evento_desconhecido():
    assert evolution.interpretar({"event": "messages.update",
                                  "data": {"keyId": "Z", "fromMe": False, "status": "READ"}}) == []
    assert evolution.interpretar({"event": "connection.update", "data": {"state": "open"}}) == []
    assert evolution.interpretar({"event": "MESSAGES_UPSERT", "data": None}) == []
    assert evolution.interpretar({}) == []


def test_evolution_aceita_nome_do_evento_em_maiusculas_e_lista():
    corpo = upsert()
    corpo["event"] = "MESSAGES_UPSERT"
    corpo["data"] = [corpo["data"], {**corpo["data"], "key": {**corpo["data"]["key"], "id": "3EB0BBB"}}]
    assert [m.id_externo for m in evolution.interpretar(corpo)] == ["3EB0AAA", "3EB0BBB"]


# ---------- Evolution: saída ----------

def evolution_com(responder):
    pedidos = []

    def tratar(req: httpx.Request):
        pedidos.append(req)
        return responder(req)
    canal = CanalEvolution("http://evo:8080/", "chave-123", "central", httpx.Client(transport=httpx.MockTransport(tratar)))
    return canal, pedidos


def test_evolution_envia_texto_e_devolve_o_id():
    canal, pedidos = evolution_com(lambda r: httpx.Response(201, json={"key": {"id": "3EB0NEW", "fromMe": True}}))
    assert canal.enviar_texto("5511988887777", "Olá!") == "3EB0NEW"
    [p] = pedidos
    assert str(p.url) == "http://evo:8080/message/sendText/central"
    assert p.headers["apikey"] == "chave-123"
    assert json.loads(p.content) == {"number": "5511988887777", "text": "Olá!"}


@pytest.mark.parametrize("responder", [
    lambda r: httpx.Response(400, json={"response": {"message": [{"exists": False}]}}),  # número sem WhatsApp
    lambda r: httpx.Response(500),
    lambda r: httpx.Response(201, text="não é json"),
    lambda r: (_ for _ in ()).throw(httpx.ConnectError("recusada")),
    lambda r: (_ for _ in ()).throw(httpx.ReadTimeout("demorou")),
])
def test_evolution_falha_vira_canal_erro(responder):
    canal, _ = evolution_com(responder)
    with pytest.raises(CanalErro):
        canal.enviar_texto("5511988887777", "Olá!")


def test_evolution_conectar_cria_instancia_com_webhook_e_devolve_qr():
    def responder(r: httpx.Request):
        if r.url.path.startswith("/instance/connectionState"):
            return httpx.Response(404, json={"error": "not found"})
        return httpx.Response(201, json={"qrcode": {"base64": "data:image/png;base64,AAAA", "code": "2@x"}})
    canal, pedidos = evolution_com(responder)
    assert canal.conectar("http://api:8000/api/webhooks/evolution", "tok") == ("connecting", "data:image/png;base64,AAAA")
    criar = json.loads(pedidos[1].content)
    assert criar["instanceName"] == "central" and criar["integration"] == "WHATSAPP-BAILEYS"
    assert criar["webhook"]["headers"] == {"X-Central-Token": "tok"}
    assert set(criar["webhook"]["events"]) >= {"MESSAGES_UPSERT", "MESSAGES_UPDATE"}


def test_evolution_conectar_ja_conectado_so_reaplica_o_webhook():
    def responder(r: httpx.Request):
        if r.url.path.startswith("/instance/connectionState"):
            return httpx.Response(200, json={"instance": {"instanceName": "central", "state": "open"}})
        return httpx.Response(201, json={})
    canal, pedidos = evolution_com(responder)
    assert canal.conectar("http://api/x", "tok") == ("open", None)
    assert [p.url.path for p in pedidos] == ["/instance/connectionState/central", "/webhook/set/central"]


def test_evolution_conectar_desconectado_gera_novo_qr():
    def responder(r: httpx.Request):
        if r.url.path.startswith("/instance/connectionState"):
            return httpx.Response(200, json={"instance": {"state": "close"}})
        if r.url.path.startswith("/instance/connect/"):
            return httpx.Response(200, json={"base64": "BBBB", "count": 1})
        return httpx.Response(201, json={})
    canal, _ = evolution_com(responder)
    assert canal.conectar("http://api/x", "tok") == ("connecting", "data:image/png;base64,BBBB")


# ---------- Cloud API ----------

def meta(valor):
    return {"object": "whatsapp_business_account",
            "entry": [{"id": "WABA", "changes": [{"field": "messages", "value": {"messaging_product": "whatsapp", **valor}}]}]}


def test_cloud_api_mensagem_com_nome_do_contato():
    corpo = meta({"contacts": [{"profile": {"name": "João"}, "wa_id": "5511966665555"}],
                  "messages": [{"from": "5511966665555", "id": "wamid.A", "type": "text", "text": {"body": "Bom dia"}}]})
    assert cloud_api.interpretar(corpo) == [MensagemRecebida(
        wa_id="5511966665555", texto="Bom dia", id_externo="wamid.A", nome="João", telefone="5511966665555")]


def test_cloud_api_botao_midia_e_recibos():
    corpo = meta({"messages": [
        {"from": "55", "id": "w1", "type": "interactive", "interactive": {"button_reply": {"id": "b", "title": "Sim"}}},
        {"from": "55", "id": "w2", "type": "image", "image": {"caption": "nota fiscal"}},
        {"from": "55", "id": "w3", "type": "reaction", "reaction": {"emoji": "👍"}},
    ], "statuses": [{"id": "wamid.OUT", "status": "delivered"}, {"id": "wamid.OUT", "status": "read"},
                    {"id": "wamid.X", "status": "desconhecido"}]})
    eventos = cloud_api.interpretar(corpo)
    assert [e.texto for e in eventos if isinstance(e, MensagemRecebida)][0] == "Sim"
    assert "nota fiscal" in eventos[1].texto
    assert eventos[2:] == [StatusRecebido("wamid.OUT", StatusMensagem.entregue),
                           StatusRecebido("wamid.OUT", StatusMensagem.lida)]


def test_cloud_api_assinatura():
    import hashlib
    import hmac
    corpo = b'{"entry": []}'
    certa = "sha256=" + hmac.new(b"segredo", corpo, hashlib.sha256).hexdigest()
    assert assinatura_valida("segredo", corpo, certa)
    assert not assinatura_valida("segredo", corpo + b" ", certa)       # corpo adulterado
    assert not assinatura_valida("outro", corpo, certa)
    assert not assinatura_valida("segredo", corpo, None)
    assert not assinatura_valida("", corpo, certa)                     # sem segredo configurado, nada passa


def test_cloud_api_envia_texto():
    pedidos = []

    def tratar(r):
        pedidos.append(r)
        return httpx.Response(200, json={"messages": [{"id": "wamid.NEW"}]})
    canal = CanalCloudApi("tk", "1234", "v21.0", httpx.Client(transport=httpx.MockTransport(tratar)))
    assert canal.enviar_texto("5511966665555", "Olá") == "wamid.NEW"
    assert str(pedidos[0].url) == "https://graph.facebook.com/v21.0/1234/messages"
    assert pedidos[0].headers["authorization"] == "Bearer tk"
    assert json.loads(pedidos[0].content)["text"]["body"] == "Olá"

    recusa = CanalCloudApi("tk", "1234", "v21.0", httpx.Client(transport=httpx.MockTransport(
        lambda r: httpx.Response(401, json={"error": {"message": "token expirado"}}))))
    with pytest.raises(CanalErro):
        recusa.enviar_texto("55", "x")
