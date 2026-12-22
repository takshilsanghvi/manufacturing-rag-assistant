"""Password hashing stays in the backend; plaintext is never stored in SQLite."""

import secrets

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

_hasher = PasswordHasher()  # Argon2id with the library's supported defaults.
_dummy_hash = _hasher.hash(secrets.token_urlsafe(24))


def hash_password(password: str) -> str:
    if not password or len(password) > 1024:
        raise ValueError("Password must contain between 1 and 1024 characters.")
    if not password.isascii():
        # FastAPI's Basic auth parser expects ASCII for this local MVP.
        raise ValueError("Use ASCII characters for this prototype's password.")
    return _hasher.hash(password)


def verify_password(password: str, stored_hash: str | None) -> bool:
    # Unknown users also perform a hash verification, reducing timing differences.
    if len(password) > 1024:
        return False
    try:
        valid = _hasher.verify(stored_hash or _dummy_hash, password)
        return bool(stored_hash) and valid
    except (VerificationError, InvalidHashError):
        return False


