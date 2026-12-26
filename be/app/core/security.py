import hashlib
import secrets
import string
import threading

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

MAX_PASSWORD_LENGTH = 128
GENERATED_PASSWORD_LENGTH = 20
PASSWORD_ALPHABET = string.ascii_letters + string.digits

_hasher = PasswordHasher()
# Each hash takes 64 MiB, so a burst of sign-ins could otherwise use up the memory.
_hashing_slots = threading.BoundedSemaphore(4)


def _encode(value: str) -> bytes:
    # A lone surrogate is a valid `str` that plain UTF-8 refuses to encode.
    return value.encode("utf-8", "surrogatepass")


def hash_password(password: str) -> str:
    with _hashing_slots:
        return _hasher.hash(_encode(password))


# Checked when there is no account, so that the answer takes as long as for a real one.
_DUMMY_HASH = hash_password(secrets.token_urlsafe(32))


def verify_password(password_hash: str | None, password: str) -> bool:
    if len(password) > MAX_PASSWORD_LENGTH:
        return False
    checked_hash = _DUMMY_HASH if password_hash is None else password_hash
    try:
        with _hashing_slots:
            _hasher.verify(checked_hash, _encode(password))
    except VerifyMismatchError:
        return False
    return password_hash is not None


def generate_password() -> str:
    return "".join(secrets.choice(PASSWORD_ALPHABET) for _ in range(GENERATED_PASSWORD_LENGTH))


def new_token() -> str:
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    return hashlib.sha256(_encode(token)).hexdigest()
