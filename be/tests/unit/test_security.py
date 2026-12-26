import base64
import string
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from argon2 import PasswordHasher

from app.core.security import (
    generate_password,
    hash_password,
    hash_token,
    new_token,
    verify_password,
)


def test_generated_passwords_are_long_alphanumeric_and_different() -> None:
    passwords = [generate_password() for _ in range(200)]

    assert {len(password) for password in passwords} == {20}
    assert set("".join(passwords)) <= set(string.ascii_letters + string.digits)
    assert len(set(passwords)) == len(passwords)


def test_a_hashed_password_verifies() -> None:
    password_hash = hash_password("correct horse")

    assert password_hash.startswith("$argon2id$")
    assert verify_password(password_hash, "correct horse") is True
    assert verify_password(password_hash, "wrong horse") is False


def test_a_missing_hash_is_refused_after_one_verification(
    verifications: list[str | bytes],
) -> None:
    assert verify_password(None, "anything") is False
    assert len(verifications) == 1


@pytest.mark.parametrize(("length", "accepted"), [(128, True), (129, False)])
def test_a_password_over_the_limit_never_reaches_the_hasher(
    verifications: list[str | bytes], length: int, accepted: bool
) -> None:
    password = "a" * length
    password_hash = hash_password(password)

    assert verify_password(password_hash, password) is accepted
    assert len(verifications) == int(accepted)


@pytest.mark.parametrize(
    "token", ["plain-token", "mật-khẩu-😀", "\ud800", "a\udfffb"], ids=["ascii", "utf8", "hi", "lo"]
)
def test_a_token_hash_is_not_the_token(token: str) -> None:
    digest = hash_token(token)

    assert digest != token
    assert len(digest) == 64
    assert set(digest) <= set("0123456789abcdef")
    assert hash_token(token) == digest


def test_tokens_are_different_and_hold_32_random_bytes() -> None:
    tokens = [new_token() for _ in range(100)]

    assert len(set(tokens)) == len(tokens)
    for token in tokens:
        assert len(base64.urlsafe_b64decode(token + "=" * (-len(token) % 4))) == 32


def test_at_most_four_passwords_are_hashed_at_once(monkeypatch: pytest.MonkeyPatch) -> None:
    lock = threading.Lock()
    running = 0
    peak = 0

    def slow(*args: object) -> str:
        nonlocal running, peak
        with lock:
            running += 1
            peak = max(peak, running)
        time.sleep(0.05)
        with lock:
            running -= 1
        return "hash"

    monkeypatch.setattr(PasswordHasher, "hash", slow)
    monkeypatch.setattr(PasswordHasher, "verify", slow)

    # Both kinds of work share the limit.
    with ThreadPoolExecutor(16) as pool:
        for number in range(16):
            if number % 2:
                pool.submit(hash_password, "secret")
            else:
                pool.submit(verify_password, "hash", "secret")

    assert peak == 4
