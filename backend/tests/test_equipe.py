"""Etapa 4: transferência, vários atendentes, notas internas e modo oculto."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.canais import get_canal
from app.config import settings
from app.main import app
from app.models import (Acompanhamento, Auditoria, Conversa, Mensagem, Participante, Perfil, StatusMensagem,
                        TipoMensagem)

TEL = "5511900000001"
SEGREDO = "o cliente está inadimplente"


@pytest.fixture(autouse=True)
def ligar_simulador(monkeypatch):
    monkeypatch.setattr(settings, "simulador_ativo", True)
    yield
    app.dependency_overrides.clear()


@pytest.fixture
def cliente_diz(equipe_a, cliente):
    sim = cliente("gestor@a.example")

    def _diz(texto="Olá", telefone=TEL):
        return sim.post("/api/simulador/mensagens", json={"telefone": telefone, "nome": "Cliente Um",
                                                          "texto": texto}).json()["conversa_id"]
    return _diz


@pytest.fixture
def ana(equipe_a, cliente):
    return cliente("atend@a.example")


@pytest.fixture
def bruno(equipe_a, cliente):
    return cliente("atend2@a.example")


@pytest.fixture
def chefe(equipe_a, cliente):
    return cliente("super@a.example")


@pytest.fixture
def cid(cliente_diz, ana):
    """Uma conversa em atendimento com a Ana (Atendente A)."""
    c = cliente_diz("Oi")
    assert ana.post(f"/api/conversas/{c}/assumir").status_code == 200
    return c


def transferir(quem, cid, para, **extra):
    return quem.post(f"/api/conversas/{cid}/transferir",
                     json={"para_usuario_id": para.id if para else None, **extra})


def chamar(quem, cid, alvo):
    return quem.post(f"/api/conversas/{cid}/participantes", json={"usuario_id": alvo.id})


def responder(quem, cid, texto="oi"):
    return quem.post(f"/api/conversas/{cid}/mensagens", json={"texto": texto}).status_code


def anotar(quem, cid, texto=SEGREDO):
    return quem.post(f"/api/conversas/{cid}/notas", json={"texto": texto}).status_code


def acompanhar(quem, cid, oculto):
    return quem.post(f"/api/conversas/{cid}/acompanhar", json={"oculto": oculto}).status_code


def mensagens(quem, cid):
    return quem.get(f"/api/conversas/{cid}/mensagens").json()


def avisos(quem, cid):
    return [m["conteudo"] for m in mensagens(quem, cid) if m["tipo"] == "sistema"]


def ultimo_evento(db, acao):
    return db.scalar(select(Auditoria).where(Auditoria.acao == acao).order_by(Auditoria.id.desc()))


# ---------- transferência ----------

def test_transferir_passa_o_acesso_e_deixa_rastro(db, equipe_a, cid, ana, bruno):
    assert transferir(ana, cid, equipe_a["atendente2"], motivo="Assunto financeiro").status_code == 204

    assert ana.get(f"/api/conversas/{cid}").status_code == 404
    assert responder(ana, cid) == 404
    assert responder(bruno, cid) == 201
    assert avisos(bruno, cid)[-1] == "Atendente A transferiu a conversa para Atendente A2. Motivo: Assunto financeiro"
    e = ultimo_evento(db, "conversa_transferida")
    assert (e.ator_id, e.alvo_id) == (equipe_a["atendente"].id, str(cid))
    assert e.detalhes == {"de": equipe_a["atendente"].id, "para": equipe_a["atendente2"].id,
                          "motivo": "Assunto financeiro", "continuou": False}


def test_transferir_e_continuar_na_conversa(equipe_a, cid, ana, bruno):
    transferir(ana, cid, equipe_a["atendente2"], continuar=True)
    c = ana.get(f"/api/conversas/{cid}").json()
    assert c["responsavel"]["nome"] == "Atendente A2"
    assert [p["nome"] for p in c["participantes"]] == ["Atendente A"]
    assert responder(ana, cid) == 201
    # e volta a ser dona sem ficar duplicada como participante
    transferir(bruno, cid, equipe_a["atendente"])
    c = ana.get(f"/api/conversas/{cid}").json()
    assert (c["responsavel"]["nome"], c["participantes"]) == ("Atendente A", [])


def test_devolver_para_a_fila(db, equipe_a, cid, ana, bruno):
    chamar(ana, cid, equipe_a["atendente2"])
    antes = ana.get(f"/api/conversas/{cid}").json()
    assert transferir(ana, cid, None).status_code == 204

    c = bruno.get(f"/api/conversas/{cid}").json()
    assert (c["status"], c["responsavel"], c["participantes"]) == ("aguardando", None, [])
    assert c["na_fila_desde"] > antes["na_fila_desde"]
    assert c["aberta_em"] == antes["aberta_em"]
    assert responder(bruno, cid) == 409  # quem era participante também precisa assumir
    assert ultimo_evento(db, "conversa_devolvida").detalhes["para"] is None
    r = bruno.post(f"/api/conversas/{cid}/assumir")
    assert r.json()["assumida_em"] == antes["assumida_em"]  # a métrica guarda a primeira vez


def test_devolvida_nao_perde_o_lugar_na_fila(cid, cliente_diz, ana):
    segundo = cliente_diz("cheguei depois", telefone="5511900000002")
    transferir(ana, cid, None)
    fila = ana.get("/api/conversas", params={"status": "aguardando"}).json()
    assert [c["id"] for c in fila] == [cid, segundo]


def test_quem_pode_transferir(equipe_a, cid, cliente_diz, ana, bruno, chefe):
    alvo = equipe_a["atendente2"]
    assert transferir(bruno, cid, alvo).status_code == 404      # nem vê a conversa
    chamar(ana, cid, alvo)
    assert transferir(bruno, cid, alvo).status_code == 409      # participante não transfere
    assert transferir(chefe, cid, alvo).status_code == 204      # supervisor sim
    na_fila = cliente_diz("novo", telefone="5511900000002")
    assert transferir(ana, na_fila, alvo).status_code == 409    # atendente não distribui a fila
    assert transferir(chefe, na_fila, alvo).status_code == 204  # supervisor distribui


def test_transferencias_invalidas(equipe_a, empresa_b, criar_usuario, cid, cliente_diz, ana, chefe):
    de_fora = criar_usuario(empresa_b, Perfil.atendente, "x@b.example")
    inativo = criar_usuario(equipe_a["gestor"].empresa, Perfil.atendente, "inativo@a.example", ativo=False)
    assert transferir(ana, cid, equipe_a["atendente"]).status_code == 409
    assert transferir(ana, cid, de_fora).status_code == 404
    assert transferir(ana, cid, inativo).status_code == 409
    assert transferir(ana, cid, None, motivo="x" * 301).status_code == 422
    assert ana.post(f"/api/conversas/{cid}/transferir", json={}).status_code == 422  # esquecer o destino não é fila
    na_fila = cliente_diz("novo", telefone="5511900000002")
    assert transferir(chefe, na_fila, None).status_code == 409
    ana.post(f"/api/conversas/{cid}/encerrar")
    assert transferir(ana, cid, equipe_a["atendente2"]).status_code == 409
    assert ana.get(f"/api/conversas/{cid}").json()["responsavel"]["nome"] == "Atendente A"


def test_supervisor_puxa_para_si(equipe_a, cid, ana, chefe):
    acompanhar(chefe, cid, True)
    assert transferir(chefe, cid, equipe_a["supervisor"]).status_code == 204
    c = chefe.get(f"/api/conversas/{cid}").json()
    assert (c["responsavel"]["nome"], c["meu_acompanhamento"]) == ("Supervisor A", None)
    assert responder(chefe, cid) == 201
    assert ana.get(f"/api/conversas/{cid}").status_code == 404


def test_duas_transferencias_ao_mesmo_tempo(db, equipe_a, cid, cliente):
    """Responsável transfere e supervisor transfere juntos: a conversa termina com um dono, sem erro."""
    largada = Barrier(2)
    pedidos = [(cliente("atend@a.example"), equipe_a["atendente2"]), (cliente("super@a.example"), equipe_a["gestor"])]

    def disparar(par):
        largada.wait()
        return transferir(par[0], cid, par[1]).status_code

    with ThreadPoolExecutor(2) as pool:
        r = list(pool.map(disparar, pedidos))
    assert r[1] == 204 and r[0] in (204, 404, 409)
    c = cliente("gestor@a.example").get(f"/api/conversas/{cid}").json()
    assert c["responsavel"]["nome"] == "Gestora A"
    assert db.scalar(select(func.count()).select_from(Auditoria)
                     .where(Auditoria.acao == "conversa_transferida")) == r.count(204)


# ---------- vários atendentes ----------

def test_chamado_ve_e_responde_mas_nao_encerra(db, equipe_a, cid, ana, bruno):
    assert bruno.get(f"/api/conversas/{cid}").status_code == 404
    assert chamar(ana, cid, equipe_a["atendente2"]).status_code == 204

    assert [c["id"] for c in bruno.get("/api/conversas").json()] == [cid]
    assert responder(bruno, cid, "sou o Bruno") == 201
    assert bruno.post(f"/api/conversas/{cid}/encerrar").status_code == 409
    assert "Atendente A chamou Atendente A2 para a conversa" in avisos(ana, cid)
    assert [m["autor_nome"] for m in mensagens(ana, cid) if m["direcao"] == "saida"] == ["Atendente A2"]
    assert ultimo_evento(db, "participante_adicionado").detalhes == {"usuario_id": equipe_a["atendente2"].id}


def test_quem_pode_chamar(equipe_a, empresa_b, criar_usuario, cid, cliente_diz, ana, bruno, chefe):
    de_fora = criar_usuario(empresa_b, Perfil.atendente, "x@b.example")
    assert chamar(bruno, cid, equipe_a["atendente2"]).status_code == 404   # não dá para se convidar
    assert chamar(ana, cid, de_fora).status_code == 404
    assert chamar(ana, cid, equipe_a["atendente"]).status_code == 409      # já é a responsável
    chamar(ana, cid, equipe_a["atendente2"])
    assert chamar(ana, cid, equipe_a["atendente2"]).status_code == 409     # já está
    assert chamar(bruno, cid, equipe_a["gestor"]).status_code == 409       # participante não convida
    assert chamar(chefe, cid, equipe_a["supervisor"]).status_code == 204   # supervisor entra sozinho
    assert responder(chefe, cid) == 201
    na_fila = cliente_diz("novo", telefone="5511900000002")
    assert chamar(chefe, na_fila, equipe_a["atendente2"]).status_code == 409


def test_sair_e_tirar(db, equipe_a, cid, ana, bruno, chefe):
    rota = f"/api/conversas/{cid}/participantes"
    chamar(ana, cid, equipe_a["atendente2"])
    assert bruno.delete(f"{rota}/{equipe_a['supervisor'].id}").status_code == 409  # só mexe em si mesmo
    assert bruno.delete(f"{rota}/{equipe_a['atendente2'].id}").status_code == 204
    assert bruno.get(f"/api/conversas/{cid}").status_code == 404
    assert responder(bruno, cid) == 404

    chamar(ana, cid, equipe_a["atendente2"])  # pode voltar
    assert ana.delete(f"{rota}/{equipe_a['atendente2'].id}").status_code == 204
    assert ana.delete(f"{rota}/{equipe_a['atendente2'].id}").status_code == 409
    assert avisos(ana, cid)[-1] == "Atendente A tirou Atendente A2 da conversa"
    assert ultimo_evento(db, "participante_removido")


def test_banco_impede_participante_duplicado(db, equipe_a, cid, ana):
    chamar(ana, cid, equipe_a["atendente2"])
    db.add(Participante(conversa_id=cid, usuario_id=equipe_a["atendente2"].id,
                        adicionado_por_id=equipe_a["atendente"].id))
    with pytest.raises(IntegrityError, match="uq_participantes_ativo"):
        db.flush()
    db.rollback()


def test_desativado_sai_das_conversas(equipe_a, cid, ana, cliente):
    chamar(ana, cid, equipe_a["atendente2"])
    cliente("gestor@a.example").patch(f"/api/usuarios/{equipe_a['atendente2'].id}", json={"ativo": False})
    assert ana.get(f"/api/conversas/{cid}").json()["participantes"] == []


def test_equipe_mostra_carga_e_so_a_propria_empresa(equipe_a, empresa_b, criar_usuario, cid, ana):
    criar_usuario(empresa_b, Perfil.atendente, "x@b.example", "De Fora")
    equipe = {u["nome"]: u for u in ana.get("/api/usuarios/equipe").json()}
    assert "De Fora" not in equipe
    assert (equipe["Atendente A"]["em_atendimento"], equipe["Atendente A2"]["em_atendimento"]) == (1, 0)
    assert "email" not in equipe["Atendente A"]


# ---------- notas internas ----------

def test_nota_nunca_chega_ao_cliente(db, equipe_a, cid, ana, bruno, cliente):
    class CanalEspiao:
        enviados = []

        def enviar_texto(self, wa_id, texto):
            self.enviados.append(texto)
            return f"x{len(self.enviados)}"

    app.dependency_overrides[get_canal] = CanalEspiao
    chamar(ana, cid, equipe_a["atendente2"])
    assert anotar(ana, cid) == 201
    assert responder(ana, cid, "Um momento") == 201

    assert CanalEspiao.enviados == ["Um momento"]
    celular = cliente("gestor@a.example").get(f"/api/simulador/contatos/{TEL}/mensagens").json()
    assert [m["conteudo"] for m in celular] == ["Oi", "Um momento"]  # nem nota, nem "assumiu", nem "chamou"
    assert [m["conteudo"] for m in mensagens(bruno, cid) if m["tipo"] == "nota"] == [SEGREDO]


def test_nota_nao_mexe_em_previa_contador_nem_ordem(cid, ana):
    def item():
        return {k: v for k, v in ana.get("/api/conversas").json()[0].items()
                if k in ("ultima_mensagem", "sem_resposta", "ultima_mensagem_em", "primeira_resposta_em")}
    antes = item()
    anotar(ana, cid)
    assert item() == antes
    assert antes["sem_resposta"] == 1  # o cliente continua sem resposta


def test_quem_pode_anotar(equipe_a, cid, cliente_diz, ana, bruno, chefe):
    assert anotar(bruno, cid) == 404
    assert anotar(chefe, cid) == 409                     # nem acompanha
    acompanhar(chefe, cid, oculto=True)
    assert anotar(chefe, cid) == 409                     # oculto não escreve
    acompanhar(chefe, cid, oculto=False)
    assert anotar(chefe, cid) == 201                     # visível pode orientar
    assert responder(chefe, cid) == 409                  # mas não fala com o cliente
    assert anotar(ana, cliente_diz("novo", telefone="5511900000002")) == 409
    ana.post(f"/api/conversas/{cid}/encerrar")
    assert anotar(ana, cid) == 409


@pytest.mark.parametrize("campos", [{"direcao": "saida"}, {"status": StatusMensagem.enviada}, {"id_externo": "w1"}])
def test_banco_impede_nota_com_cara_de_mensagem(db, cid, campos):
    c = db.get(Conversa, cid)
    db.add(Mensagem(empresa_id=c.empresa_id, conversa_id=cid, tipo=TipoMensagem.nota, conteudo="x", **campos))
    with pytest.raises(IntegrityError, match="ck_mensagens_internas"):
        db.flush()
    db.rollback()


# ---------- modo oculto ----------

def test_chefia_nao_le_sem_deixar_rastro(db, equipe_a, cid, chefe):
    """O ponto do modo oculto auditado: não existe caminho de leitura que não passe pelo registro."""
    item = chefe.get("/api/conversas").json()[0]
    assert (item["pode_ler"], item["ultima_mensagem"]) == (False, None)
    assert chefe.get(f"/api/conversas/{cid}/mensagens").status_code == 403

    assert acompanhar(chefe, cid, oculto=True) == 204
    e = ultimo_evento(db, "acompanhamento_iniciado")
    assert (e.ator_id, e.alvo_id) == (equipe_a["supervisor"].id, str(cid))
    assert e.detalhes == {"oculto": True, "status": "em_atendimento"}
    item = chefe.get("/api/conversas").json()[0]
    assert (item["pode_ler"], item["ultima_mensagem"], item["meu_acompanhamento"]) == (True, "Oi", "oculto")
    assert mensagens(chefe, cid)[0]["conteudo"] == "Oi"

    assert chefe.delete(f"/api/conversas/{cid}/acompanhar").status_code == 204
    assert chefe.get(f"/api/conversas/{cid}/mensagens").status_code == 403
    assert ultimo_evento(db, "acompanhamento_encerrado").detalhes == {"oculto": True}


def test_oculto_e_invisivel_para_todos_os_outros(cid, ana, chefe, cliente):
    gestor = cliente("gestor@a.example")

    def retrato():
        return [(n.get("/api/conversas").json(), n.get(f"/api/conversas/{cid}").json()) for n in (ana, gestor)
                ] + [mensagens(ana, cid)]
    antes = retrato()
    acompanhar(chefe, cid, oculto=True)
    mensagens(chefe, cid)
    assert retrato() == antes          # nenhum campo, horário ou aviso mudou
    chefe.delete(f"/api/conversas/{cid}/acompanhar")
    assert retrato() == antes


def test_visivel_aparece_para_a_equipe(cid, ana, chefe):
    acompanhar(chefe, cid, oculto=False)
    assert [p["nome"] for p in ana.get(f"/api/conversas/{cid}").json()["acompanhantes"]] == ["Supervisor A"]
    acompanhar(chefe, cid, oculto=True)  # passar para oculto some da lista
    assert ana.get(f"/api/conversas/{cid}").json()["acompanhantes"] == []


def test_repetir_o_mesmo_modo_nao_polui_a_auditoria(db, cid, chefe):
    for _ in range(3):
        acompanhar(chefe, cid, oculto=True)
    assert db.scalar(select(func.count()).select_from(Auditoria)
                     .where(Auditoria.acao == "acompanhamento_iniciado")) == 1


def test_historico_encerrado_tambem_exige_registro(db, cid, ana, chefe):
    ana.post(f"/api/conversas/{cid}/encerrar")
    assert chefe.get(f"/api/conversas/{cid}/mensagens").status_code == 403
    acompanhar(chefe, cid, oculto=True)
    assert chefe.get(f"/api/conversas/{cid}/mensagens").status_code == 200
    assert ultimo_evento(db, "acompanhamento_iniciado").detalhes["status"] == "encerrada"
    assert ana.get(f"/api/conversas/{cid}/mensagens").status_code == 200  # a própria Ana não precisa


def test_atendente_nao_acompanha(equipe_a, cid, ana, bruno):
    chamar(ana, cid, equipe_a["atendente2"])
    for quem in (ana, bruno):
        assert acompanhar(quem, cid, oculto=True) == 403
        assert quem.delete(f"/api/conversas/{cid}/acompanhar").status_code == 403


def test_gestor_de_outra_empresa_nao_acompanha(db, cid, empresa_b, criar_usuario, cliente):
    criar_usuario(empresa_b, Perfil.gestor, "gestor@b.example")
    b = cliente("gestor@b.example")
    assert acompanhar(b, cid, oculto=True) == 404
    assert anotar(b, cid) == 404
    assert b.post(f"/api/conversas/{cid}/participantes", json={"usuario_id": 1}).status_code == 404
    assert b.post(f"/api/conversas/{cid}/transferir", json={"para_usuario_id": None}).status_code == 404
    assert db.scalar(select(func.count()).select_from(Acompanhamento)) == 0


def test_entrar_de_verdade_encerra_o_oculto(equipe_a, cid, ana, chefe):
    acompanhar(chefe, cid, oculto=True)
    chamar(chefe, cid, equipe_a["supervisor"])
    c = chefe.get(f"/api/conversas/{cid}").json()
    assert (c["meu_acompanhamento"], [p["nome"] for p in c["participantes"]]) == (None, ["Supervisor A"])
    assert "Supervisor A entrou na conversa" in avisos(ana, cid)
    assert acompanhar(chefe, cid, oculto=True) == 409  # já está dentro: não dá para sumir


def test_rebaixado_perde_o_acompanhamento(db, equipe_a, cid, chefe, cliente):
    acompanhar(chefe, cid, oculto=False)
    cliente("gestor@a.example").patch(f"/api/usuarios/{equipe_a['supervisor'].id}", json={"perfil": "atendente"})
    assert chefe.get(f"/api/conversas/{cid}").status_code == 404
    assert db.scalar(select(func.count()).select_from(Acompanhamento)
                     .where(Acompanhamento.encerrado_em.is_(None))) == 0


# ---------- lida ----------

def test_cliente_leu_marca_so_as_respostas_dele(cid, cliente_diz, ana, cliente):
    outra = cliente_diz("oi", telefone="5511900000002")
    ana.post(f"/api/conversas/{outra}/assumir")
    for c in (cid, outra):
        responder(ana, c, "resposta")
    cliente("gestor@a.example").post(f"/api/simulador/contatos/{TEL}/lidas")

    def status(c):
        return [m["status"] for m in mensagens(ana, c) if m["direcao"] == "saida"]
    assert (status(cid), status(outra)) == (["lida"], ["enviada"])


# ---------- tempo real ----------

@pytest.fixture
def abrir(cliente):
    with TestClient(app) as servidor:
        def _abrir(nav):
            ws = servidor.websocket_connect(
                "/api/ws", headers={"cookie": f"{settings.cookie_nome}={nav.cookies.get(settings.cookie_nome)}"})
            return ws
        yield _abrir


def ate(ws, conversa_final):
    """Avisos até o da conversa nova, que todos recebem: se faltar algum, o teste falha em vez de travar."""
    vistos = []
    while (e := ws.receive_json())["conversa_id"] != conversa_final:
        vistos.append(e["evento"])
    return vistos


def test_quem_perde_e_quem_ganha_a_conversa_sao_avisados(equipe_a, cid, cliente_diz, ana, bruno, abrir):
    with abrir(ana) as wa, abrir(bruno) as wb:
        wa.receive_json(), wb.receive_json()
        transferir(ana, cid, equipe_a["atendente2"])
        responder(bruno, cid)                      # a Ana já não recebe mais
        chamar(bruno, cid, equipe_a["atendente"])  # agora sim
        bruno.delete(f"/api/conversas/{cid}/participantes/{equipe_a['atendente'].id}")  # avisada de que saiu
        fim = cliente_diz("fim", telefone="5511900000009")
        assert ate(wa, fim) == ["transferida", "equipe", "equipe"]
        assert ate(wb, fim) == ["transferida", "mensagem", "equipe", "equipe"]


def test_modo_oculto_nao_gera_evento_para_ninguem(cid, cliente_diz, ana, chefe, cliente, abrir):
    gestor = cliente("gestor@a.example")
    with abrir(ana) as wa, abrir(gestor) as wg, abrir(chefe) as wc:
        for w in (wa, wg, wc):
            w.receive_json()
        acompanhar(chefe, cid, oculto=True)
        chefe.delete(f"/api/conversas/{cid}/acompanhar")
        fim = cliente_diz("fim", telefone="5511900000009")
        assert ate(wa, fim) == ate(wg, fim) == []
        assert ate(wc, fim) == ["equipe", "equipe"]  # só as abas da própria pessoa


def test_online_aparece_na_equipe(ana, bruno, abrir):
    def online():
        return [u["nome"] for u in bruno.get("/api/usuarios/equipe").json() if u["online"]]
    assert online() == []
    with abrir(ana) as ws:
        ws.receive_json()
        assert online() == ["Atendente A"]
