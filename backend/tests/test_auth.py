from datetime import datetime, timedelta, timezone

from sqlalchemy import select, update

from app.config import settings
from app.models import Auditoria, Perfil, Sessao
from tests.conftest import SENHA


def acoes(db):
    return [a.acao for a in db.scalars(select(Auditoria).order_by(Auditoria.id))]


def test_login_ok_cria_cookie_httponly_e_audita(db, equipe_a, cliente):
    c = cliente()
    r = c.post("/api/auth/login", json={"email": "GESTOR@a.example ", "senha": SENHA})

    assert r.status_code == 200
    assert r.json()["perfil"] == "gestor"
    assert "senha_hash" not in r.json()
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie
    assert c.get("/api/auth/me").json()["email"] == "gestor@a.example"
    assert acoes(db) == ["login"]


def test_token_nao_fica_salvo_em_texto_puro(db, equipe_a, cliente):
    c = cliente("atend@a.example")
    token = c.cookies.get(settings.cookie_nome)
    assert token and db.scalar(select(Sessao.token_hash)) != token


def test_senha_errada_e_email_inexistente_dao_a_mesma_resposta(db, equipe_a, cliente):
    c = cliente()
    errada = c.post("/api/auth/login", json={"email": "gestor@a.example", "senha": "errada!!"})
    inexistente = c.post("/api/auth/login", json={"email": "ninguem@a.example", "senha": "errada!!"})

    assert errada.status_code == inexistente.status_code == 401
    assert errada.json() == inexistente.json()
    assert acoes(db) == ["login_falhou", "login_falhou"]


def test_usuario_inativo_nao_entra(empresa_a, criar_usuario, cliente):
    criar_usuario(empresa_a, Perfil.atendente, "inativo@a.example", ativo=False)
    r = cliente().post("/api/auth/login", json={"email": "inativo@a.example", "senha": SENHA})
    assert r.status_code == 401


def test_rotas_protegidas_sem_login(cliente):
    c = cliente()
    assert c.get("/api/auth/me").status_code == 401
    assert c.get("/api/usuarios").status_code == 401


def test_logout_invalida_o_token(equipe_a, cliente):
    c = cliente("atend@a.example")
    token = c.cookies.get(settings.cookie_nome)
    assert c.post("/api/auth/logout").status_code == 204

    # mesmo guardando o token antigo, ele não vale mais
    outro = cliente()
    outro.cookies.set(settings.cookie_nome, token)
    assert outro.get("/api/auth/me").status_code == 401


def test_sessao_expirada(db, equipe_a, cliente):
    c = cliente("atend@a.example")
    db.execute(update(Sessao).values(expira_em=datetime.now(timezone.utc) - timedelta(minutes=1)))
    db.commit()
    assert c.get("/api/auth/me").status_code == 401


def test_bloqueia_apos_muitas_falhas_mesmo_com_senha_certa(db, equipe_a, cliente):
    c = cliente()
    for _ in range(settings.login_max_falhas):
        assert c.post("/api/auth/login", json={"email": "gestor@a.example", "senha": "xxxxxxxx"}).status_code == 401

    r = c.post("/api/auth/login", json={"email": "gestor@a.example", "senha": SENHA})
    assert r.status_code == 429
    assert acoes(db)[-1] == "login_bloqueado"
    # outro e-mail não é afetado
    assert c.post("/api/auth/login", json={"email": "atend@a.example", "senha": SENHA}).status_code == 200


def test_trocar_senha_encerra_as_outras_sessoes(equipe_a, cliente):
    notebook = cliente("atend@a.example")
    celular = cliente("atend@a.example")

    r = notebook.post("/api/auth/senha", json={"senha_atual": SENHA, "nova_senha": "nova-senha-456"})
    assert r.status_code == 204
    assert notebook.get("/api/auth/me").status_code == 200   # a sessão atual continua
    assert celular.get("/api/auth/me").status_code == 401    # as outras caem
    assert cliente().post("/api/auth/login",
                          json={"email": "atend@a.example", "senha": "nova-senha-456"}).status_code == 200


def test_trocar_senha_exige_a_senha_atual(equipe_a, cliente):
    c = cliente("atend@a.example")
    r = c.post("/api/auth/senha", json={"senha_atual": "errada", "nova_senha": "nova-senha-456"})
    assert r.status_code == 400
