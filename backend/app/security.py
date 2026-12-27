import hashlib
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

password_hasher = PasswordHasher()


def hash_password(password: str) -> str:
    """Turn a password into a one-way Argon2 hash. A random salt is added each time."""
    return password_hasher.hash(password)


# Checked when an email is unknown, so that reply takes as long as a wrong password.
UNKNOWN_USER_HASH = hash_password(secrets.token_urlsafe(32))


def verify_password(password: str, password_hash: str | None) -> bool:
    try:
        password_hasher.verify(password_hash or UNKNOWN_USER_HASH, password)
    except (VerificationError, InvalidHashError):
        return False
    return password_hash is not None


def new_token() -> str:
    """Make a random token that is far too long to guess."""
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    """A fast hash is enough here, because the token is random and cannot be guessed."""
    return hashlib.sha256(token.encode()).hexdigest()
