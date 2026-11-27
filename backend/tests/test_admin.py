"""Etapa 5: tela de usuários do gestor, derrubar sessões e exportação da auditoria."""
import csv
import io

import pytest
from sqlalchemy import func, select

from app.models import Auditoria, Perfil


def auditorias(db, acao):
    db.expire_all()
    return db.scalars(select(Auditoria).where(Auditoria.acao == acao)).all()


# ---------- usuários ----------

@pytest.mark.parametrize("email", ["atend@a.example", "super@a.example"])
def test_so_gestor_ve_a_gestao_de_usuarios(equipe_a, cliente, email):
    c = cliente(email)
    assert c.get("/api/usuarios/admin").status_code == 403
    assert c.post(f"/api/usuarios/{equipe_a['atendente2'].id}/encerrar-sessoes").status_code == 403
    assert c.get("/api/auditoria/exportar").status_code == 403


def test_gestao_mostra_inativos_ultimo_acesso_e_sessoes(equipe_a, empresa_a, criar_usuario, cliente):
    criar_usuario(empresa_a, Perfil.atendente, "saiu@a.example", "Zé Desligado", ativo=False)
    cliente("atend@a.example")
    cliente("atend@a.example")  # dois aparelhos
    lista = {u["email"]: u for u in cliente("gestor@a.example").get("/api/usuarios/admin").json()}

    assert lista["atend@a.example"]["sessoes_ativas"] == 2 and lista["atend@a.example"]["ultimo_acesso"]
    assert lista["atend2@a.example"]["sessoes_ativas"] == 0 and lista["atend2@a.example"]["ultimo_acesso"] is None
    assert lista["saiu@a.example"]["ativo"] is False
    assert list(lista)[-1] == "saiu@a.example"  # inativos no fim
    assert "senha_hash" not in lista["gestor@a.example"]


def test_gestao_nao_mostra_outra_empresa(equipe_a, empresa_b, criar_usuario, cliente):
    criar_usuario(empresa_b, Perfil.atendente, "x@b.example")
    emails = {u["email"] for u in cliente("gestor@a.example").get("/api/usuarios/admin").json()}
    assert "x@b.example" not in emails and len(emails) == 4


def test_encerrar_sessoes_desloga_em_todo_lugar(equipe_a, cliente, db):
    celular, computador = cliente("atend@a.example"), cliente("atend@a.example")
    gestor = cliente("gestor@a.example")
    assert gestor.post(f"/api/usuarios/{equipe_a['atendente'].id}/encerrar-sessoes").status_code == 204
    assert celular.get("/api/auth/me").status_code == 401
    assert computador.get("/api/auth/me").status_code == 401
    [evento] = auditorias(db, "sessoes_encerradas")
    assert (evento.alvo_id, evento.detalhes) == (str(equipe_a["atendente"].id), {"quantidade": 2})
    # a pessoa continua ativa: pode entrar de novo
    assert cliente("atend@a.example").get("/api/auth/me").status_code == 200


def test_gestor_nao_derruba_a_propria_sessao_por_aqui(equipe_a, cliente):
    gestor = cliente("gestor@a.example")
    assert gestor.post(f"/api/usuarios/{equipe_a['gestor'].id}/encerrar-sessoes").status_code == 400
    assert gestor.get("/api/auth/me").status_code == 200


def test_encerrar_sessoes_de_outra_empresa_e_404(equipe_a, empresa_b, criar_usuario, cliente):
    de_fora = criar_usuario(empresa_b, Perfil.atendente, "x@b.example")
    assert cliente("gestor@a.example").post(f"/api/usuarios/{de_fora.id}/encerrar-sessoes").status_code == 404


# ---------- auditoria ----------

def test_filtro_por_pessoa_pega_o_que_ela_fez_e_o_que_fizeram_com_ela(equipe_a, cliente):
    gestor = cliente("gestor@a.example")
    alvo = equipe_a["atendente"]
    gestor.patch(f"/api/usuarios/{alvo.id}", json={"nome": "Novo Nome"})      # com ela
    cliente("atend@a.example")                                                 # ela fez (login)
    gestor.patch(f"/api/usuarios/{equipe_a['atendente2'].id}", json={"nome": "Outro"})  # nada a ver
    eventos = gestor.get("/api/auditoria", params={"pessoa_id": alvo.id}).json()
    assert [e["acao"] for e in eventos] == ["login", "usuario_atualizado"]


def test_filtro_por_periodo(equipe_a, cliente):
    gestor = cliente("gestor@a.example")
    assert gestor.get("/api/auditoria", params={"desde": "2999-01-01T00:00:00Z"}).json() == []
    assert len(gestor.get("/api/auditoria", params={"ate": "2999-01-01T00:00:00Z"}).json()) == 1


def ler_csv(r):
    assert r.status_code == 200, r.text
    assert r.headers["content-type"].startswith("text/csv")
    assert "attachment" in r.headers["content-disposition"]
    texto = r.content.decode("utf-8-sig")  # com BOM: o Excel abre os acentos certo
    return list(csv.reader(io.StringIO(texto), delimiter=";"))


def test_exportar_csv_com_filtros_e_fica_registrado(equipe_a, cliente, db):
    gestor = cliente("gestor@a.example")
    gestor.patch(f"/api/usuarios/{equipe_a['atendente'].id}", json={"nome": "Atendente Ãção"})
    linhas = ler_csv(gestor.get("/api/auditoria/exportar", params={"acao": "usuario_atualizado"}))
    assert linhas[0][:5] == ["id", "data_hora_utc", "quem", "quem_id", "acao"]
    assert [l[4] for l in linhas[1:]] == ["usuario_atualizado"]
    assert "Atendente Ãção" in linhas[1][7]
    [exportou] = auditorias(db, "auditoria_exportada")
    assert exportou.detalhes == {"filtros": {"acao": "usuario_atualizado"}, "linhas": 1}


def test_exportar_neutraliza_formula_de_planilha(equipe_a, cliente):
    gestor = cliente("gestor@a.example")
    maldoso = '=HYPERLINK("http://mal.example")'
    gestor.post("/api/usuarios", json={"nome": maldoso, "email": "f@a.example",
                                       "senha": "senha-forte-123", "perfil": "atendente"})
    cliente("f@a.example", "senha-forte-123")  # o login põe o nome na coluna "quem", no começo da célula
    texto = gestor.get("/api/auditoria/exportar").content.decode("utf-8-sig")
    celulas = [c for linha in csv.reader(io.StringIO(texto), delimiter=";") for c in linha]
    assert "'" + maldoso in celulas  # o nome está lá, neutralizado
    for celula in celulas:
        assert celula[:1] not in ("=", "+", "-", "@"), celula


def test_exportar_so_a_propria_empresa(equipe_a, empresa_b, criar_usuario, cliente):
    criar_usuario(empresa_b, Perfil.gestor, "gestor@b.example", "Gestor B")
    cliente("gestor@b.example")
    linhas = ler_csv(cliente("gestor@a.example").get("/api/auditoria/exportar"))
    assert all(l[2] != "Gestor B" for l in linhas[1:])


def test_exportacoes_nao_somem_da_auditoria(equipe_a, cliente, db):
    gestor = cliente("gestor@a.example")
    for _ in range(2):
        gestor.get("/api/auditoria/exportar")
    db.expire_all()
    assert db.scalar(select(func.count()).select_from(Auditoria)
                     .where(Auditoria.acao == "auditoria_exportada")) == 2
