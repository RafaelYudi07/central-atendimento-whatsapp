import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.models import Perfil


@pytest.mark.parametrize("sql", [
    "UPDATE auditoria SET acao = 'adulterado'",
    "DELETE FROM auditoria",
])
def test_auditoria_nao_pode_ser_alterada_nem_apagada(db, equipe_a, cliente, sql):
    cliente("gestor@a.example")  # gera um evento de login
    with pytest.raises(DBAPIError, match="somente inserção"):
        db.execute(text(sql))
    db.rollback()
    assert db.scalar(text("SELECT count(*) FROM auditoria")) == 1


@pytest.mark.parametrize("email", ["atend@a.example", "super@a.example"])
def test_so_gestor_ve_a_auditoria(equipe_a, cliente, email):
    assert cliente(email).get("/api/auditoria").status_code == 403


def test_linha_do_tempo_com_filtros_e_nome_do_ator(equipe_a, cliente):
    gestor = cliente("gestor@a.example")
    gestor.patch(f"/api/usuarios/{equipe_a['atendente'].id}", json={"nome": "Atendente Renomeado"})

    eventos = gestor.get("/api/auditoria").json()
    assert [e["acao"] for e in eventos] == ["usuario_atualizado", "login"]  # mais recente primeiro
    assert eventos[0]["ator_nome"] == "Gestora A"

    so_logins = gestor.get("/api/auditoria", params={"acao": "login"}).json()
    assert [e["acao"] for e in so_logins] == ["login"]

    pagina2 = gestor.get("/api/auditoria", params={"antes_de_id": eventos[0]["id"]}).json()
    assert [e["id"] for e in pagina2] == [eventos[1]["id"]]


def test_auditoria_isolada_por_empresa(equipe_a, empresa_b, criar_usuario, cliente):
    cliente("gestor@a.example")
    criar_usuario(empresa_b, Perfil.gestor, "gestor@b.example")
    eventos_b = cliente("gestor@b.example").get("/api/auditoria").json()
    assert len(eventos_b) == 1 and eventos_b[0]["ator_nome"] == "Fulano"
