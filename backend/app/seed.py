"""Cria uma empresa de demonstração com um usuário de cada perfil.

Uso: python -m app.seed   (não faz nada se a empresa demo já existir)
"""
import os

from sqlalchemy import select

from app.db import SessionLocal
from app.models import Empresa, Perfil, Usuario
from app.security import hash_senha

EMPRESA_DEMO = "Empresa Demo"
USUARIOS_DEMO = [
    ("Gabriela Gestora", "gestor@demo.example", Perfil.gestor),
    ("Sérgio Supervisor", "supervisor@demo.example", Perfil.supervisor),
    ("Ana Atendente", "ana@demo.example", Perfil.atendente),
    ("Bruno Atendente", "bruno@demo.example", Perfil.atendente),
]


def main() -> None:
    senha = os.environ.get("SEED_SENHA", "demo12345")
    with SessionLocal() as db:
        if db.scalar(select(Empresa).where(Empresa.nome == EMPRESA_DEMO)):
            print("seed: empresa demo já existe, nada a fazer")
            return
        empresa = Empresa(nome=EMPRESA_DEMO)
        db.add(empresa)
        db.flush()
        senha_hash = hash_senha(senha)
        for nome, email, perfil in USUARIOS_DEMO:
            db.add(Usuario(empresa_id=empresa.id, nome=nome, email=email, senha_hash=senha_hash, perfil=perfil))
        db.commit()
        print(f"seed: empresa demo criada com {len(USUARIOS_DEMO)} usuários (senha: {senha})")


if __name__ == "__main__":
    main()
