from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.canais import CanalErro, get_canal
from app.config import settings
from app.main import app
from app.models import Auditoria, Contato, Conversa, Mensagem, Perfil, StatusConversa
from app.servicos.conversas import receber_mensagem

TEL = "5511900000001"


@pytest.fixture(autouse=True)
def ligar_simulador(monkeypatch):
    monkeypatch.setattr(settings, "simulador_ativo", True)
    yield
    app.dependency_overrides.clear()


@pytest.fixture
def cliente_diz(equipe_a, cliente):
    """Simula um cliente escrevendo para a empresa A. Devolve o id da conversa."""
    sim = cliente("gestor@a.example")

    def _diz(texto="Olá", telefone=TEL, nome="Cliente Um"):
        r = sim.post("/api/simulador/mensagens", json={"telefone": telefone, "nome": nome, "texto": texto})
        assert r.status_code == 201, r.text
        return r.json()["conversa_id"]
    return _diz


def contar(db, modelo):
    return db.scalar(select(func.count()).select_from(modelo))


# ---------- fila ----------

def test_mensagem_do_cliente_cai_na_fila(cliente_diz, cliente):
    cid = cliente_diz("Preciso de ajuda")
    fila = cliente("atend@a.example").get("/api/conversas", params={"status": "aguardando"}).json()

    assert [c["id"] for c in fila] == [cid]
    assert fila[0]["contato"]["nome"] == "Cliente Um"
    assert fila[0]["responsavel"] is None
    assert fila[0]["ultima_mensagem"] == "Preciso de ajuda"


def test_mensagens_seguidas_ficam_na_mesma_conversa(db, cliente_diz):
    assert cliente_diz("oi") == cliente_diz("tudo bem?")
    assert contar(db, Conversa) == contar(db, Contato) == 1
    assert contar(db, Mensagem) == 2


def test_fila_por_ordem_de_chegada(cliente_diz, cliente):
    primeiro = cliente_diz("a", telefone="5511900000001")
    segundo = cliente_diz("b", telefone="5511900000002")
    cliente_diz("a de novo", telefone="5511900000001")  # insistir não muda o lugar na fila
    fila = cliente("atend@a.example").get("/api/conversas", params={"status": "aguardando"}).json()
    assert [c["id"] for c in fila] == [primeiro, segundo]


def test_webhook_repetido_nao_duplica(db, empresa_a):
    for _ in range(2):
        receber_mensagem(db, empresa_id=empresa_a.id, wa_id=TEL, texto="oi", id_externo="wamid-1")
        db.commit()
    assert contar(db, Mensagem) == 1


def test_mesmo_id_externo_em_empresas_diferentes(db, empresa_a, empresa_b):
    for e in (empresa_a, empresa_b):
        receber_mensagem(db, empresa_id=e.id, wa_id=TEL, texto="oi", id_externo="wamid-1")
        db.commit()
    assert contar(db, Mensagem) == contar(db, Conversa) == 2


def test_banco_impede_duas_conversas_abertas_do_mesmo_contato(db, cliente_diz):
    cliente_diz()
    c = db.scalar(select(Conversa))
    db.add(Conversa(empresa_id=c.empresa_id, contato_id=c.contato_id, status=StatusConversa.aguardando))
    with pytest.raises(IntegrityError, match="uq_conversas_contato_aberta"):
        db.flush()
    db.rollback()


# ---------- assumir ----------

def test_assumir_tira_da_fila_e_audita(db, equipe_a, cliente_diz, cliente):
    cid = cliente_diz()
    ana = cliente("atend@a.example")
    r = ana.post(f"/api/conversas/{cid}/assumir")

    assert r.status_code == 200
    assert r.json()["status"] == "em_atendimento"
    assert r.json()["responsavel"]["nome"] == "Atendente A"
    assert ana.get("/api/conversas", params={"status": "aguardando"}).json() == []
    assert [c["id"] for c in ana.get("/api/conversas", params={"minhas": True}).json()] == [cid]
    evento = db.scalar(select(Auditoria).where(Auditoria.acao == "conversa_assumida"))
    assert (evento.ator_id, evento.alvo_id) == (equipe_a["atendente"].id, str(cid))


def test_segundo_a_assumir_recebe_409_com_o_nome(cliente_diz, cliente):
    cid = cliente_diz()
    cliente("atend@a.example").post(f"/api/conversas/{cid}/assumir")
    r = cliente("atend2@a.example").post(f"/api/conversas/{cid}/assumir")
    assert r.status_code == 409
    assert "Atendente A" in r.json()["detail"]


def test_clique_simultaneo_so_um_assume(db, empresa_a, criar_usuario, cliente_diz, cliente):
    n = 6
    for i in range(n):
        criar_usuario(empresa_a, Perfil.atendente, f"corrida{i}@a.example")
    navegadores = [cliente(f"corrida{i}@a.example") for i in range(n)]
    cid = cliente_diz()
    largada = Barrier(n)

    def clicar(c):
        largada.wait()
        return c.post(f"/api/conversas/{cid}/assumir").status_code

    with ThreadPoolExecutor(n) as pool:
        resultados = list(pool.map(clicar, navegadores))

    assert sorted(resultados) == [200] + [409] * (n - 1)
    assert db.scalar(select(func.count()).select_from(Auditoria)
                     .where(Auditoria.acao == "conversa_assumida")) == 1


# ---------- permissões ----------

def test_atendente_nao_ve_conversa_do_colega(cliente_diz, cliente):
    cid = cliente_diz()
    cliente("atend@a.example").post(f"/api/conversas/{cid}/assumir")
    colega = cliente("atend2@a.example")

    assert colega.get("/api/conversas").json() == []
    assert colega.get(f"/api/conversas/{cid}").status_code == 404
    assert colega.get(f"/api/conversas/{cid}/mensagens").status_code == 404
    assert colega.post(f"/api/conversas/{cid}/mensagens", json={"texto": "oi"}).status_code == 404
    assert colega.post(f"/api/conversas/{cid}/encerrar").status_code == 404


@pytest.mark.parametrize("email", ["super@a.example", "gestor@a.example"])
def test_supervisor_e_gestor_veem_todas(cliente_diz, cliente, email):
    cid = cliente_diz()
    cliente("atend@a.example").post(f"/api/conversas/{cid}/assumir")
    chefe = cliente(email)
    assert [c["id"] for c in chefe.get("/api/conversas").json()] == [cid]
    assert chefe.get(f"/api/conversas/{cid}").json()["responsavel"]["nome"] == "Atendente A"


def test_outra_empresa_nao_acessa_nada(cliente_diz, empresa_b, criar_usuario, cliente):
    cid = cliente_diz()
    criar_usuario(empresa_b, Perfil.gestor, "gestor@b.example")
    b = cliente("gestor@b.example")

    assert b.get("/api/conversas").json() == []
    assert b.get(f"/api/conversas/{cid}").status_code == 404
    assert b.post(f"/api/conversas/{cid}/assumir").status_code == 404
    assert b.post(f"/api/conversas/{cid}/encerrar").status_code == 404
    assert b.get(f"/api/simulador/contatos/{TEL}/mensagens").json() == []
    # e as tentativas não mudaram nada na conversa da empresa A
    intacta = cliente("gestor@a.example").get(f"/api/conversas/{cid}").json()
    assert (intacta["status"], intacta["responsavel"]) == ("aguardando", None)


def test_conversas_exigem_login(cliente):
    assert cliente().get("/api/conversas").status_code == 401
    assert cliente().post("/api/simulador/mensagens", json={}).status_code == 401


# ---------- responder ----------

def test_resposta_chega_ao_cliente_e_marca_primeira_resposta(cliente_diz, cliente):
    cid = cliente_diz("Oi")
    ana = cliente("atend@a.example")
    ana.post(f"/api/conversas/{cid}/assumir")

    r = ana.post(f"/api/conversas/{cid}/mensagens", json={"texto": "Olá! Como posso ajudar?"})
    assert r.status_code == 201
    assert (r.json()["autor_nome"], r.json()["status"]) == ("Atendente A", "enviada")
    primeira = ana.get(f"/api/conversas/{cid}").json()["primeira_resposta_em"]
    assert primeira

    ana.post(f"/api/conversas/{cid}/mensagens", json={"texto": "Ainda está aí?"})
    assert ana.get(f"/api/conversas/{cid}").json()["primeira_resposta_em"] == primeira

    celular = cliente("gestor@a.example").get(f"/api/simulador/contatos/{TEL}/mensagens").json()
    assert [(m["direcao"], m["conteudo"]) for m in celular] == [
        ("entrada", "Oi"), ("saida", "Olá! Como posso ajudar?"), ("saida", "Ainda está aí?")]


def test_precisa_assumir_antes_de_responder(cliente_diz, cliente):
    cid = cliente_diz()
    r = cliente("atend@a.example").post(f"/api/conversas/{cid}/mensagens", json={"texto": "oi"})
    assert r.status_code == 409


def test_supervisor_ve_mas_nao_responde_no_lugar_do_responsavel(cliente_diz, cliente):
    cid = cliente_diz()
    cliente("atend@a.example").post(f"/api/conversas/{cid}/assumir")
    r = cliente("super@a.example").post(f"/api/conversas/{cid}/mensagens", json={"texto": "oi"})
    assert r.status_code == 409


def test_falha_do_canal_fica_registrada_e_nao_conta_como_resposta(cliente_diz, cliente):
    class CanalForaDoAr:
        def enviar_texto(self, wa_id, texto):
            raise CanalErro("sem conexão")

    cid = cliente_diz()
    ana = cliente("atend@a.example")
    ana.post(f"/api/conversas/{cid}/assumir")
    app.dependency_overrides[get_canal] = CanalForaDoAr

    r = ana.post(f"/api/conversas/{cid}/mensagens", json={"texto": "oi"})
    assert r.json()["status"] == "falhou"
    assert ana.get(f"/api/conversas/{cid}").json()["primeira_resposta_em"] is None
    celular = cliente("gestor@a.example").get(f"/api/simulador/contatos/{TEL}/mensagens").json()
    assert [m["direcao"] for m in celular] == ["entrada"]


@pytest.mark.parametrize("texto", ["", "   ", "x" * 4097])
def test_texto_invalido(cliente_diz, cliente, texto):
    cid = cliente_diz()
    ana = cliente("atend@a.example")
    ana.post(f"/api/conversas/{cid}/assumir")
    assert ana.post(f"/api/conversas/{cid}/mensagens", json={"texto": texto}).status_code == 422


def test_paginacao_das_mensagens(cliente_diz, cliente):
    for i in range(5):
        cid = cliente_diz(f"m{i}")
    ana = cliente("atend@a.example")
    ultimas = ana.get(f"/api/conversas/{cid}/mensagens", params={"limite": 2}).json()
    assert [m["conteudo"] for m in ultimas] == ["m3", "m4"]
    antes = ana.get(f"/api/conversas/{cid}/mensagens",
                    params={"limite": 2, "antes_de_id": ultimas[0]["id"]}).json()
    assert [m["conteudo"] for m in antes] == ["m1", "m2"]


# ---------- encerrar ----------

def test_encerrar_e_cliente_voltar_abre_nova_conversa(db, cliente_diz, cliente):
    cid = cliente_diz("primeiro assunto")
    ana = cliente("atend@a.example")
    ana.post(f"/api/conversas/{cid}/assumir")
    r = ana.post(f"/api/conversas/{cid}/encerrar")
    assert r.status_code == 200 and r.json()["encerrada_em"]
    assert db.scalar(select(Auditoria).where(Auditoria.acao == "conversa_encerrada")).alvo_id == str(cid)

    nova = cliente_diz("outro assunto")
    assert nova != cid
    assert ana.get(f"/api/conversas/{nova}").json()["status"] == "aguardando"
    # para o cliente continua sendo um fio só
    celular = cliente("gestor@a.example").get(f"/api/simulador/contatos/{TEL}/mensagens").json()
    assert [m["conteudo"] for m in celular] == ["primeiro assunto", "outro assunto"]


def test_conversa_encerrada_nao_aceita_mais_nada(cliente_diz, cliente):
    cid = cliente_diz()
    ana = cliente("atend@a.example")
    ana.post(f"/api/conversas/{cid}/assumir")
    ana.post(f"/api/conversas/{cid}/encerrar")
    assert ana.post(f"/api/conversas/{cid}/mensagens", json={"texto": "oi"}).status_code == 409
    assert ana.post(f"/api/conversas/{cid}/assumir").status_code == 409
    assert ana.post(f"/api/conversas/{cid}/encerrar").status_code == 409


def test_atendente_nao_encerra_direto_da_fila_mas_supervisor_sim(cliente_diz, cliente):
    cid = cliente_diz()
    assert cliente("atend@a.example").post(f"/api/conversas/{cid}/encerrar").status_code == 409
    assert cliente("super@a.example").post(f"/api/conversas/{cid}/encerrar").status_code == 200


def test_assumir_encerrada_direto_da_fila_pelo_supervisor(cliente_diz, cliente):
    """Encerrada sem responsável: não pode quebrar ao montar a mensagem de erro."""
    cid = cliente_diz()
    cliente("super@a.example").post(f"/api/conversas/{cid}/encerrar")
    assert cliente("atend@a.example").post(f"/api/conversas/{cid}/assumir").status_code == 409


# ---------- simulador ----------

def test_simulador_desligado_nao_existe(equipe_a, cliente, monkeypatch):
    c = cliente("gestor@a.example")
    monkeypatch.setattr(settings, "simulador_ativo", False)
    r = c.post("/api/simulador/mensagens", json={"telefone": TEL, "texto": "oi"})
    assert r.status_code == 404


def test_contato_novo_escrevendo_em_rajada_gera_uma_conversa(db, equipe_a, cliente):
    n = 5
    navegadores = [cliente("gestor@a.example") for _ in range(n)]
    largada = Barrier(n)

    def escrever(c):
        largada.wait()
        return c.post("/api/simulador/mensagens", json={"telefone": TEL, "texto": "oi"}).status_code

    with ThreadPoolExecutor(n) as pool:
        assert list(pool.map(escrever, navegadores)) == [201] * n
    assert contar(db, Contato) == contar(db, Conversa) == 1
    assert contar(db, Mensagem) == n
