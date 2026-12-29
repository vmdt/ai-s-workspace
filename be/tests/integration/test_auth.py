import asyncio
import hashlib
import logging
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx2 import ASGITransport, AsyncClient, Response
from sqlalchemy import Row, text

from app.core.config import Settings
from app.db.session import Session
from app.main import create_app
from app.services.accounts import VerifiedUser, reset_password
from app.services.sessions import create_session
from tests.conftest import APP_URL, DATABASE_URL, Account, make_account, make_session

# The `db` fixture empties the tables, including the attempts counted by the previous test.
pytestmark = pytest.mark.usefixtures("db")

IP = "203.0.113.7"
UNKNOWN_EMAIL = "nobody@example.test"
WEEK = 7 * 24 * 60 * 60
COOKIE_ATTRIBUTES = ["HttpOnly", f"Max-Age={WEEK}", "Path=/", "SameSite=lax"]


@pytest.fixture
def account(db: Session) -> Account:
    return make_account(db)


def rows(db: Session, statement: str, **params: object) -> list[Row[Any]]:
    """Read and commit, so that the next statement gets a new `now()` and sees new rows."""
    result = list(db.execute(text(statement), params).all())
    db.commit()
    return result


def run(db: Session, statement: str, **params: object) -> None:
    db.execute(text(statement), params)
    db.commit()


def count(db: Session, table: str) -> int:
    return int(rows(db, f'select count(*) from "{table}"')[0][0])


def error_body(code: str) -> dict[str, dict[str, str | None]]:
    return {"error": {"code": code, "field": None}}


def cookie(token: str) -> dict[str, str]:
    return {"Cookie": f"session={token}"}


def cookie_parts(response: Response) -> tuple[str, list[str]]:
    """The value and the sorted attributes of the only cookie the response sets."""
    [header] = response.headers.get_list("set-cookie")
    pair, *attributes = header.split("; ")
    name, value = pair.split("=", 1)
    assert name == "session"
    return value, sorted(attributes)


def sign_in(
    client: TestClient,
    email: str,
    password: str,
    ip: str | None = IP,
    headers: list[tuple[str, str]] | None = None,
) -> Response:
    sent = list(headers or [])
    if ip is not None:
        sent.append(("X-Real-IP", ip))
    response: Response = client.post(
        "/api/auth/sign-in", json={"email": email, "password": password}, headers=sent
    )
    # Every test says which cookie it sends.
    client.cookies.clear()
    return response


def fail_sign_in(client: TestClient, ip: str | None = IP) -> int:
    return sign_in(client, UNKNOWN_EMAIL, "wrong", ip=ip).status_code


def me(client: TestClient, token: str) -> Response:
    response: Response = client.get("/api/auth/me", headers=cookie(token))
    return response


def times(db: Session) -> list[tuple[Any, ...]]:
    found = rows(db, "select id, renewed_at, expires_at from session order by id")
    return [tuple(row) for row in found]


def set_times(db: Session, renewed_ago: str, expires_in: str) -> None:
    run(
        db,
        "update session set renewed_at = now() - cast(:ago as interval),"
        " expires_at = now() + cast(:left as interval)",
        ago=renewed_ago,
        left=expires_in,
    )


def assert_just_renewed(db: Session) -> None:
    """The only session was renewed within the last minute and lasts a week from then."""
    [row] = rows(
        db,
        'select extract(epoch from expires_at - now()) as "left",'
        " extract(epoch from now() - renewed_at) as age from session",
    )
    assert WEEK - 60 < row.left <= WEEK
    assert 0 <= row.age < 60


def test_the_right_password_signs_in(client: TestClient, account: Account) -> None:
    response = sign_in(client, account.email, account.password)

    assert response.status_code == 200
    assert response.json() == {"id": str(account.id), "name": "Learner", "email": account.email}
    token, attributes = cookie_parts(response)
    assert attributes == sorted(COOKIE_ATTRIBUTES)
    assert me(client, token).json() == response.json()


def test_signing_in_starts_a_session_of_a_week(
    client: TestClient, db: Session, account: Account
) -> None:
    assert sign_in(client, account.email, account.password).status_code == 200

    assert_just_renewed(db)


@pytest.mark.parametrize(("scheme", "secure"), [("https", True), ("http", False)])
def test_the_cookie_is_secure_only_for_an_https_app(
    account: Account, scheme: str, secure: bool
) -> None:
    url = f"{scheme}://app.test"
    app = create_app(Settings(database_url=DATABASE_URL, app_url=url, _env_file=None))

    with TestClient(app, base_url=url, headers={"Origin": url}) as client:
        response = sign_in(client, account.email, account.password)
        token, attributes = cookie_parts(response)
        signed_out = client.post("/api/auth/sign-out", headers=cookie(token))

    assert attributes == sorted(COOKIE_ATTRIBUTES + (["Secure"] if secure else []))
    assert ("Secure" in cookie_parts(signed_out)[1]) is secure


def test_the_email_may_have_capitals_and_spaces(client: TestClient, account: Account) -> None:
    response = sign_in(client, "  Learner@EXAMPLE.test ", account.password)

    assert response.status_code == 200
    assert response.json()["email"] == account.email


def test_a_wrong_password_and_an_unknown_email_look_the_same(
    client: TestClient, account: Account, verifications: list[str | bytes]
) -> None:
    wrong = sign_in(client, account.email, "not-the-password")
    wrong_checks = len(verifications)
    unknown = sign_in(client, UNKNOWN_EMAIL, "not-the-password")
    unknown_checks = len(verifications) - wrong_checks

    def visible(response: Response) -> tuple[int, bytes, list[tuple[str, str]]]:
        headers = [item for item in response.headers.multi_items() if item[0] != "date"]
        return response.status_code, response.content, sorted(headers)

    assert visible(wrong) == visible(unknown)
    assert wrong.status_code == 401
    assert wrong.json() == error_body("INVALID_CREDENTIALS")
    assert "set-cookie" not in wrong.headers
    assert (wrong_checks, unknown_checks) == (1, 1)


@pytest.mark.parametrize(
    ("body", "field"),
    [
        ({"email": "not-an-email", "password": "secret"}, "email"),
        ({"email": "learner@example.test", "password": ""}, "password"),
    ],
    ids=["email", "password"],
)
def test_a_malformed_request_is_refused_and_not_counted(
    client: TestClient, db: Session, account: Account, body: dict[str, str], field: str
) -> None:
    for _ in range(6):
        response = client.post("/api/auth/sign-in", json=body, headers={"X-Real-IP": IP})

        assert response.status_code == 422
        assert response.json()["error"]["field"] == field

    assert count(db, "rate_limit") == 0
    assert sign_in(client, account.email, account.password).status_code == 200


@pytest.mark.parametrize("content", ["", "[]", "null", "not json"])
def test_a_body_that_is_not_an_object_names_no_field(client: TestClient, content: str) -> None:
    response = client.post(
        "/api/auth/sign-in", content=content, headers={"Content-Type": "application/json"}
    )

    assert response.status_code == 422
    assert response.json() == error_body("INVALID_INPUT")


@pytest.mark.parametrize("character", [r"\ud800", r"\udfff", r"\u0000"], ids=["hi", "lo", "nul"])
@pytest.mark.parametrize("field", ["email", "password"])
def test_an_odd_character_is_not_a_server_error(
    client: TestClient, account: Account, field: str, character: str
) -> None:
    values = {"email": account.email, "password": "secret"}
    values[field] = character + values[field]
    # Written by hand: the escape has to reach the server as JSON.
    body = f'{{"email": "{values["email"]}", "password": "{values["password"]}"}}'

    response = client.post(
        "/api/auth/sign-in", content=body, headers={"Content-Type": "application/json"}
    )

    # A password is not checked for its form, so an odd one may reach the password check.
    assert response.status_code in ([422] if field == "email" else [401, 422])


@pytest.mark.parametrize("path", ["sign-up", "sign-up/email", "register"])
def test_no_endpoint_creates_an_account(client: TestClient, db: Session, path: str) -> None:
    body = {"email": "new@example.test", "password": "a-long-password-1", "name": "New"}

    response = client.post(f"/api/auth/{path}", json=body)

    assert response.status_code == 404
    assert count(db, "user") == 0


def test_the_sixth_attempt_in_a_minute_is_refused(client: TestClient, account: Account) -> None:
    for _ in range(5):
        assert sign_in(client, account.email, account.password).status_code == 200

    refused = sign_in(client, account.email, account.password)

    assert refused.status_code == 429
    assert refused.json() == error_body("RATE_LIMITED")
    assert "set-cookie" not in refused.headers
    other = sign_in(client, account.email, account.password, ip="203.0.113.8")
    assert other.status_code == 200


def test_simultaneous_attempts_cannot_pass_the_limit(
    client: TestClient, db: Session, verifications: list[str | bytes]
) -> None:
    attempts = 8
    key = f"sign-in:{IP}"
    run(db, "insert into rate_limit (key, window_start, count) values (:key, now(), 0)", key=key)
    waiting = (
        "select count(*) from pg_stat_activity"
        " where datname = current_database() and wait_event_type = 'Lock'"
    )

    with ThreadPoolExecutor(attempts) as pool:
        # Hold the counter until every attempt is waiting to write it, so that they really overlap.
        with Session(db.get_bind()) as holder:
            holder.execute(
                text("select 1 from rate_limit where key = :key for update"), {"key": key}
            )
            futures = [pool.submit(fail_sign_in, client) for _ in range(attempts)]
            deadline = time.monotonic() + 10
            while rows(db, waiting)[0][0] < attempts:
                assert time.monotonic() < deadline, "the attempts did not all reach the counter"
                time.sleep(0.01)
            holder.commit()
        statuses = sorted(future.result() for future in futures)

    assert statuses == [401] * 5 + [429] * 3
    assert len(verifications) == 5


def test_a_forwarded_for_header_does_not_reset_the_limit(client: TestClient) -> None:
    statuses = [
        sign_in(
            client,
            UNKNOWN_EMAIL,
            "wrong",
            headers=[("X-Forwarded-For", f"198.51.100.{number}")],
        ).status_code
        for number in range(6)
    ]

    assert statuses == [401] * 5 + [429]


def test_callers_without_one_valid_address_share_a_limit(client: TestClient) -> None:
    def attempt(*addresses: str) -> int:
        headers = [("X-Real-IP", address) for address in addresses]
        return sign_in(client, UNKNOWN_EMAIL, "wrong", ip=None, headers=headers).status_code

    two = ("198.51.100.1", "198.51.100.2")
    shared = [attempt(), attempt(), attempt("not-an-address"), attempt("999.1.1.1"), attempt(*two)]

    assert shared == [401] * 5
    assert [attempt(), attempt("nonsense"), attempt(*two)] == [429] * 3
    assert attempt(two[0]) == 401


@pytest.mark.parametrize(
    ("first", "second"),
    [
        ("2001:db8:1:2::1", "2001:db8:1:2:ffff:ffff:ffff:ffff"),
        ("::ffff:1.2.3.4", "1.2.3.4"),
        ("1.2.3.4", "::ffff:1.2.3.4"),
    ],
    ids=["same-64", "mapped-first", "plain-first"],
)
def test_addresses_of_one_caller_share_a_limit(client: TestClient, first: str, second: str) -> None:
    for _ in range(5):
        assert fail_sign_in(client, first) == 401

    assert fail_sign_in(client, second) == 429


@pytest.mark.parametrize(
    ("first", "second"),
    [("2001:db8:1:2::1", "2001:db8:1:3::1"), ("::ffff:1.2.3.4", "::ffff:1.2.3.5")],
    ids=["other-64", "other-mapped"],
)
def test_other_callers_have_their_own_limit(client: TestClient, first: str, second: str) -> None:
    for _ in range(5):
        assert fail_sign_in(client, first) == 401

    assert fail_sign_in(client, second) == 401


def test_a_refused_attempt_does_not_extend_the_minute(client: TestClient, db: Session) -> None:
    # Moved back rather than set, so that a window restarted by a refusal stays too young.
    def age(seconds: int) -> None:
        run(
            db,
            "update rate_limit set window_start = window_start - make_interval(secs => :seconds)",
            seconds=seconds,
        )

    assert [fail_sign_in(client) for _ in range(5)] == [401] * 5
    started = rows(db, "select window_start from rate_limit")
    assert [fail_sign_in(client) for _ in range(2)] == [429] * 2
    assert rows(db, "select window_start from rate_limit") == started

    age(50)
    assert fail_sign_in(client) == 429
    age(11)
    assert fail_sign_in(client) == 401


def test_only_the_hash_of_the_token_is_stored(
    client: TestClient, db: Session, account: Account
) -> None:
    token, _ = cookie_parts(sign_in(client, account.email, account.password))

    [(stored,)] = rows(db, "select token_hash from session")

    assert stored == hashlib.sha256(token.encode()).hexdigest()
    assert stored != token
    assert me(client, stored).status_code == 401
    assert me(client, token).status_code == 200


@pytest.mark.parametrize(
    ("renewed_ago", "expires_in", "extended"),
    [
        ("2 days", "5 days", True),
        ("25 hours", "5 days 23 hours", True),
        ("23 hours", "6 days 1 hour", False),
        ("1 hour", "6 days 23 hours", False),
    ],
    ids=["two-days", "25-hours", "23-hours", "one-hour"],
)
def test_renew_extends_a_session_once_a_day(
    client: TestClient,
    db: Session,
    account: Account,
    renewed_ago: str,
    expires_in: str,
    extended: bool,
) -> None:
    token = make_session(db, account)
    set_times(db, renewed_ago, expires_in)
    before = times(db)

    response = client.post("/api/auth/renew", headers=cookie(token))

    assert response.status_code == 204
    assert cookie_parts(response) == (token, sorted(COOKIE_ATTRIBUTES))
    if extended:
        assert_just_renewed(db)
    else:
        assert times(db) == before


def test_renew_refuses_an_expired_session(
    client: TestClient, db: Session, account: Account
) -> None:
    token = make_session(db, account)
    set_times(db, "8 days", "-1 second")
    before = times(db)

    response = client.post("/api/auth/renew", headers=cookie(token))

    assert response.status_code == 401
    assert response.json() == error_body("UNAUTHENTICATED")
    assert "set-cookie" not in response.headers
    assert times(db) == before


@pytest.mark.parametrize("renewed_ago", ["1 hour", "2 days"])
def test_me_never_extends_a_session(
    client: TestClient, db: Session, account: Account, renewed_ago: str
) -> None:
    token = make_session(db, account)
    set_times(db, renewed_ago, "5 days")
    before = times(db)

    response = me(client, token)

    assert response.status_code == 200
    assert response.json() == {"id": str(account.id), "name": "Learner", "email": account.email}
    assert "set-cookie" not in response.headers
    assert times(db) == before


@pytest.mark.parametrize(
    "header",
    [
        None,
        b"session=",
        b"session=unknown-token",
        b"session=" + b"a" * 5000,
        b"session=\xc3\xa9\xff",
    ],
    ids=["none", "empty", "unknown", "huge", "non-ascii"],
)
def test_me_refuses_a_missing_or_bad_cookie(
    client: TestClient, db: Session, account: Account, header: bytes | None
) -> None:
    make_session(db, account)
    headers = [] if header is None else [(b"cookie", header)]

    response = client.get("/api/auth/me", headers=headers)

    assert response.status_code == 401
    assert response.json() == error_body("UNAUTHENTICATED")


def test_many_simultaneous_requests_are_all_answered(
    settings: Settings, db: Session, account: Account
) -> None:
    token = make_session(db, account)
    app = create_app(settings)

    async def request_all() -> list[Response]:
        # One event loop and its real thread pool, as in the server.
        async with (
            app.router.lifespan_context(app),
            AsyncClient(
                transport=ASGITransport(app), base_url=APP_URL, headers=cookie(token), timeout=None
            ) as client,
        ):
            return await asyncio.gather(*(client.get("/api/auth/me") for _ in range(100)))

    started = time.monotonic()
    responses = asyncio.run(request_all())

    assert [response.status_code for response in responses] == [200] * 100
    assert time.monotonic() - started < 4


@pytest.mark.parametrize(
    "end",
    ["update session set expires_at = now() - interval '1 second'", "delete from session"],
    ids=["expired", "deleted"],
)
def test_me_refuses_an_ended_session(
    client: TestClient, db: Session, account: Account, end: str
) -> None:
    token = make_session(db, account)
    assert me(client, token).status_code == 200

    run(db, end)
    response = me(client, token)

    assert response.status_code == 401
    assert response.json() == error_body("UNAUTHENTICATED")


def test_sign_out_ends_this_session_only(client: TestClient, db: Session, account: Account) -> None:
    leaving = make_session(db, account)
    staying = make_session(db, account)

    response = client.post("/api/auth/sign-out", headers=cookie(leaving))

    assert response.status_code == 204
    value, attributes = cookie_parts(response)
    assert value == '""'
    assert "Max-Age=0" in attributes
    assert "Path=/" in attributes
    assert me(client, leaving).status_code == 401
    assert me(client, staying).status_code == 200
    assert count(db, "session") == 1


@pytest.mark.parametrize("headers", [{}, cookie("unknown-token")], ids=["none", "unknown"])
def test_sign_out_without_a_session_succeeds(
    client: TestClient, db: Session, account: Account, headers: dict[str, str]
) -> None:
    make_session(db, account)

    response = client.post("/api/auth/sign-out", headers=headers)

    assert response.status_code == 204
    assert "Max-Age=0" in cookie_parts(response)[1]
    assert count(db, "session") == 1


@pytest.mark.parametrize("succeeds", [True, False], ids=["success", "failure"])
def test_signing_in_again_replaces_only_the_presented_session(
    client: TestClient, db: Session, account: Account, succeeds: bool
) -> None:
    presented = make_session(db, account)
    other_device = make_session(db, account)

    response = sign_in(
        client,
        account.email,
        account.password if succeeds else "wrong",
        headers=list(cookie(presented).items()),
    )

    assert response.status_code == (200 if succeeds else 401)
    assert me(client, presented).status_code == (401 if succeeds else 200)
    assert me(client, other_device).status_code == 200
    if succeeds:
        assert me(client, cookie_parts(response)[0]).status_code == 200


def test_signing_in_clears_out_expired_rows(
    client: TestClient, db: Session, account: Account
) -> None:
    other = make_account(db, "other@example.test")
    make_session(db, account)
    make_session(db, other)
    run(db, "update session set expires_at = now() - interval '1 second'")
    run(
        db,
        "insert into rate_limit (key, window_start, count) values"
        " ('sign-in:old', now() - interval '2 minutes', 5), ('sign-in:recent', now(), 5)",
    )

    token, _ = cookie_parts(sign_in(client, account.email, account.password))

    sessions = rows(db, "select user_id, expires_at > now() from session")
    assert sorted(tuple(row) for row in sessions) == sorted([(account.id, True), (other.id, False)])
    keys = [row.key for row in rows(db, "select key from rate_limit order by key")]
    assert keys == [f"sign-in:{IP}", "sign-in:recent"]
    assert me(client, token).status_code == 200


def test_a_reset_during_sign_in_leaves_no_session(
    client: TestClient, db: Session, account: Account, monkeypatch: pytest.MonkeyPatch
) -> None:
    create = create_session
    resets: list[str] = []

    def reset_first(session: Session, verified: VerifiedUser) -> str | None:
        with Session(db.get_bind()) as other:
            resets.append(reset_password(other, account.email))
        return create(session, verified)

    monkeypatch.setattr("app.api.auth.create_session", reset_first)

    response = sign_in(client, account.email, account.password)

    assert len(resets) == 1
    assert response.status_code == 401
    assert response.json() == error_body("INVALID_CREDENTIALS")
    assert "set-cookie" not in response.headers
    assert count(db, "session") == 0


@pytest.fixture
def foreign_client(client: TestClient) -> Iterator[TestClient]:
    client.headers["Origin"] = "http://evil.test"
    yield client


@pytest.mark.parametrize("origin", ["foreign", "missing"])
@pytest.mark.parametrize("path", ["sign-in", "sign-out", "renew"])
def test_a_post_from_another_origin_changes_nothing(
    foreign_client: TestClient, db: Session, account: Account, path: str, origin: str
) -> None:
    token = make_session(db, account)
    set_times(db, "2 days", "5 days")
    before = times(db)
    if origin == "missing":
        del foreign_client.headers["Origin"]
    body = {"email": account.email, "password": account.password}

    response = foreign_client.post(
        f"/api/auth/{path}",
        json=body if path == "sign-in" else None,
        headers={**cookie(token), "X-Real-IP": IP},
    )

    assert response.status_code == 403
    assert response.json() == error_body("FORBIDDEN_ORIGIN")
    assert "set-cookie" not in response.headers
    assert times(db) == before
    assert count(db, "rate_limit") == 0
    assert me(foreign_client, token).status_code == 200


def test_signing_in_and_out_logs_no_secret(
    client: TestClient, account: Account, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)

    token, _ = cookie_parts(sign_in(client, account.email, account.password))
    failed = sign_in(client, account.email, "wrong-but-secret-password")
    signed_out = client.post("/api/auth/sign-out", headers=cookie(token))

    assert (failed.status_code, signed_out.status_code) == (401, 204)
    for secret in (account.password, "wrong-but-secret-password", token):
        assert secret not in caplog.text
