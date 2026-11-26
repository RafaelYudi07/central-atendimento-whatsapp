import hashlib
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

_ph = PasswordHasher()

# Usado quando o e-mail não existe, para o login levar o mesmo tempo
# e não revelar quais e-mails estão cadastrados.
HASH_FALSO = _ph.hash("senha-falsa-para-tempo-constante")


def hash_senha(senha: str) -> str:
    return _ph.hash(senha)


def verificar_senha(senha_hash: str, senha: str) -> bool:
    try:
        return _ph.verify(senha_hash, senha)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def novo_token() -> str:
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()
