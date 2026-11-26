"""Os testes rodam num PostgreSQL de verdade (o gatilho da auditoria e o JSONB
precisam dele). DATABASE_URL tem que apontar para um banco terminado em _test,
que é recriado do zero a cada execução."""
import os
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

URL = os.environ.get("DATABASE_URL", "")
BASE, NOME_BANCO = URL.rsplit("/", 1)
if not NOME_BANCO.endswith("_test"):
    raise RuntimeError(f"Por segurança, os testes só rodam num banco *_test (recebido: {NOME_BANCO!r})")

from app.db import SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Empresa, Perfil, Usuario  # noqa: E402
from app.security import hash_senha  # noqa: E402

SENHA = "senha-de-teste-123"
_HASH = hash_senha(SENHA)  # argon2 é lento de propósito: calcula uma vez só


@pytest.fixture(scope="session", autouse=True)
def banco():
    admin = create_engine(f"{BASE}/postgres", isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        if not c.scalar(text("SELECT 1 FROM pg_database WHERE datname = :n"), {"n": NOME_BANCO}):
            c.execute(text(f'CREATE DATABASE "{NOME_BANCO}"'))
    admin.dispose()

    with engine.begin() as c:
        c.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public"))
    command.upgrade(Config(str(Path(__file__).parents[1] / "alembic.ini")), "head")
    yield


@pytest.fixture(autouse=True)
def limpar_tabelas():
    # TRUNCATE não dispara o gatilho de linha da auditoria (só UPDATE/DELETE).
    with engine.begin() as c:
        c.execute(text("TRUNCATE participantes, acompanhamentos, mensagens, conversas, contatos, auditoria, sessoes, usuarios, empresas RESTART IDENTITY CASCADE"))
    yield


@pytest.fixture
def db():
    with SessionLocal() as sessao:
        yield sessao


@pytest.fixture
def criar_usuario(db):
    def _criar(empresa: Empresa, perfil: Perfil, email: str, nome: str = "Fulano", ativo: bool = True) -> Usuario:
        u = Usuario(empresa_id=empresa.id, nome=nome, email=email, senha_hash=_HASH, perfil=perfil, ativo=ativo)
        db.add(u)
        db.commit()
        return u
    return _criar


@pytest.fixture
def empresa_a(db):
    e = Empresa(nome="Empresa A")
    db.add(e)
    db.commit()
    return e


@pytest.fixture
def empresa_b(db):
    e = Empresa(nome="Empresa B")
    db.add(e)
    db.commit()
    return e


@pytest.fixture
def cliente():
    """Fábrica de clientes HTTP: cada um tem seus próprios cookies (um "navegador")."""
    def _novo(email: str | None = None, senha: str = SENHA) -> TestClient:
        c = TestClient(app)
        if email:
            r = c.post("/api/auth/login", json={"email": email, "senha": senha})
            assert r.status_code == 200, r.text
        return c
    return _novo


@pytest.fixture
def equipe_a(empresa_a, criar_usuario):
    return {
        "gestor": criar_usuario(empresa_a, Perfil.gestor, "gestor@a.example", "Gestora A"),
        "supervisor": criar_usuario(empresa_a, Perfil.supervisor, "super@a.example", "Supervisor A"),
        "atendente": criar_usuario(empresa_a, Perfil.atendente, "atend@a.example", "Atendente A"),
        "atendente2": criar_usuario(empresa_a, Perfil.atendente, "atend2@a.example", "Atendente A2"),
    }
