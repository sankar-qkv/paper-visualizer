from argon2 import PasswordHasher

password_hasher = PasswordHasher()


def hash_password(password: str) -> str:
    """Turn a password into a one-way Argon2 hash. A random salt is added each time."""
    return password_hasher.hash(password)
