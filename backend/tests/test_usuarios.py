import pytest
from sqlalchemy import select

from app.models import Auditoria, Perfil

NOVO = {"nome": "Carla Nova", "email": "carla@a.example", "senha": "senha-forte-1", "perfil": "atendente"}


@pytest.mark.parametrize("perfil", ["atendente", "supervisor"])
def test_so_gestor_cria_usuario(equipe_a, cliente, perfil):
    email = {"atendente": "atend@a.example", "supervisor": "super@a.example"}[perfil]
    assert cliente(email).post("/api/usuarios", json=NOVO).status_code == 403


def test_gestor_cria_usuario_e_fica_na_auditoria(db, equipe_a, cliente):
    r = cliente("gestor@a.example").post("/api/usuarios", json=NOVO)

    assert r.status_code == 201
    assert r.json()["empresa_id"] == equipe_a["gestor"].empresa_id
    evento = db.scalar(select(Auditoria).where(Auditoria.acao == "usuario_criado"))
    assert evento.ator_id == equipe_a["gestor"].id
    assert evento.detalhes == {"email": "carla@a.example", "perfil": "atendente"}
    # e o novo usuário consegue entrar
    assert cliente().post("/api/auth/login",
                          json={"email": "carla@a.example", "senha": "senha-forte-1"}).status_code == 200


def test_email_duplicado(equipe_a, cliente):
    r = cliente("gestor@a.example").post("/api/usuarios", json={**NOVO, "email": "atend@a.example"})
    assert r.status_code == 409


@pytest.mark.parametrize("campo,valor", [("senha", "curta"), ("email", "sem-arroba"), ("perfil", "dono")])
def test_validacao_de_entrada(equipe_a, cliente, campo, valor):
    r = cliente("gestor@a.example").post("/api/usuarios", json={**NOVO, campo: valor})
    assert r.status_code == 422


def test_empresas_nao_enxergam_umas_as_outras(equipe_a, empresa_b, criar_usuario, cliente):
    criar_usuario(empresa_b, Perfil.gestor, "gestor@b.example")
    gestor_b = cliente("gestor@b.example")

    emails = [u["email"] for u in gestor_b.get("/api/usuarios").json()]
    assert emails == ["gestor@b.example"]
    alvo = equipe_a["atendente"].id
    assert gestor_b.patch(f"/api/usuarios/{alvo}", json={"ativo": False}).status_code == 404
    assert gestor_b.post(f"/api/usuarios/{alvo}/redefinir-senha",
                         json={"nova_senha": "invadido123"}).status_code == 404


def test_atendente_nao_ve_inativos(empresa_a, equipe_a, criar_usuario, cliente):
    criar_usuario(empresa_a, Perfil.atendente, "inativo@a.example", ativo=False)
    da_equipe = [u["email"] for u in cliente("atend@a.example").get("/api/usuarios").json()]
    do_gestor = [u["email"] for u in cliente("gestor@a.example").get("/api/usuarios").json()]
    assert "inativo@a.example" not in da_equipe
    assert "inativo@a.example" in do_gestor


def test_desativar_derruba_as_sessoes_na_hora(db, equipe_a, cliente):
    atendente = cliente("atend@a.example")
    assert atendente.get("/api/auth/me").status_code == 200

    r = cliente("gestor@a.example").patch(f"/api/usuarios/{equipe_a['atendente'].id}", json={"ativo": False})
    assert r.status_code == 200
    assert atendente.get("/api/auth/me").status_code == 401
    evento = db.scalar(select(Auditoria).where(Auditoria.acao == "usuario_atualizado"))
    assert evento.detalhes == {"ativo": [True, False]}


def test_mudanca_de_perfil_registra_antes_e_depois(db, equipe_a, cliente):
    cliente("gestor@a.example").patch(f"/api/usuarios/{equipe_a['atendente'].id}", json={"perfil": "supervisor"})
    evento = db.scalar(select(Auditoria).where(Auditoria.acao == "usuario_atualizado"))
    assert evento.detalhes == {"perfil": ["atendente", "supervisor"]}


def test_gestor_nao_se_tranca_para_fora(equipe_a, cliente):
    gestor = cliente("gestor@a.example")
    eu = equipe_a["gestor"].id
    assert gestor.patch(f"/api/usuarios/{eu}", json={"ativo": False}).status_code == 400
    assert gestor.patch(f"/api/usuarios/{eu}", json={"perfil": "atendente"}).status_code == 400


def test_redefinir_senha_derruba_sessoes(equipe_a, cliente):
    atendente = cliente("atend@a.example")
    r = cliente("gestor@a.example").post(f"/api/usuarios/{equipe_a['atendente'].id}/redefinir-senha",
                                         json={"nova_senha": "temporaria-99"})
    assert r.status_code == 204
    assert atendente.get("/api/auth/me").status_code == 401
    assert cliente().post("/api/auth/login",
                          json={"email": "atend@a.example", "senha": "temporaria-99"}).status_code == 200
