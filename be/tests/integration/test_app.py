import logging
import uuid
from collections.abc import Iterator

import pytest
from fastapi import FastAPI, Response
from fastapi.testclient import TestClient

from app.api.deps import DbSession
from app.core.config import Settings
from app.db.models import User
from app.db.session import Session
from app.main import create_app
from tests.conftest import APP_URL, make_account, make_session

SECRET_MESSAGE = "token=hunter2-secret-token"
SECRET_EMAIL = "secret-inserted-value@example.test"


def error_body(code: str) -> dict[str, dict[str, str | None]]:
    return {"error": {"code": code, "field": None}}


def test_health_is_ok(client: TestClient) -> None:
    response = client.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_health_without_a_database_is_unavailable() -> None:
    settings = Settings(
        database_url="postgres://app:app@localhost:1/ai_study_test",
        app_url=APP_URL,
        _env_file=None,
    )

    with TestClient(create_app(settings), base_url=APP_URL) as client:
        response = client.get("/api/health")

    assert response.status_code == 503
    assert response.json() == error_body("UNAVAILABLE")
    assert response.headers.get_list("cache-control") == ["no-store"]


def test_an_unknown_path_is_not_found(client: TestClient) -> None:
    response = client.get("/api/nothing")

    assert response.status_code == 404
    assert response.json() == error_body("NOT_FOUND")


def test_a_wrong_method_is_not_allowed(client: TestClient) -> None:
    response = client.post("/api/health")

    assert response.status_code == 405
    assert response.json() == error_body("METHOD_NOT_ALLOWED")
    assert response.headers["allow"] == "GET"


def test_a_trailing_slash_is_not_redirected(client: TestClient) -> None:
    response = client.get("/api/health/", follow_redirects=False)

    assert response.status_code == 404
    assert "location" not in response.headers


@pytest.mark.parametrize(
    "origin",
    [None, "http://evil.test", "null", "http://app.test.evil.test"],
    ids=["missing", "foreign", "null", "lookalike"],
)
def test_a_post_from_another_origin_is_forbidden(client: TestClient, origin: str | None) -> None:
    del client.headers["origin"]
    headers = {} if origin is None else {"Origin": origin}

    response = client.post("/api/health", headers=headers)

    assert response.status_code == 403
    assert response.json() == error_body("FORBIDDEN_ORIGIN")


def test_a_post_from_the_app_origin_is_not_forbidden(client: TestClient) -> None:
    response = client.post("/api/health", headers={"Origin": APP_URL})

    # It gets past the origin check to the router, which has no POST here.
    assert response.status_code == 405


MAX_BODY = 1_048_576


@pytest.mark.parametrize("has_length", [True, False], ids=["length", "chunked"])
@pytest.mark.parametrize(
    ("size", "status", "code"),
    [(MAX_BODY, 422, "INVALID_INPUT"), (MAX_BODY + 1, 413, "BODY_TOO_LARGE")],
    ids=["at the limit", "over"],
)
def test_a_body_over_one_mebibyte_is_refused(
    client: TestClient,
    caplog: pytest.LogCaptureFixture,
    has_length: bool,
    size: int,
    status: int,
    code: str,
) -> None:
    half = b"x" * (size // 2)
    chunks = [half, b"x" * (size - len(half))]

    response = client.post(
        "/api/auth/sign-in",
        content=b"".join(chunks) if has_length else iter(chunks),
        headers={"Content-Type": "application/json"},
    )

    assert ("content-length" in response.request.headers) is has_length
    assert response.status_code == status
    assert response.json() == error_body(code)
    assert "Unexpected" not in caplog.text


@pytest.mark.parametrize("path", ["/docs", "/redoc", "/openapi.json"])
def test_the_api_description_is_not_served(client: TestClient, path: str) -> None:
    assert client.get(path).status_code == 404


@pytest.fixture
def failing_client(settings: Settings) -> Iterator[TestClient]:
    app: FastAPI = create_app(settings)

    @app.get("/api/test/cacheable")
    def cacheable(response: Response) -> None:
        response.headers["Cache-Control"] = "public, max-age=60"

    @app.get("/api/test/raise")
    @app.get("/test/raise")
    def raise_error() -> None:
        raise RuntimeError(SECRET_MESSAGE)

    @app.get("/test/insert")
    def insert_twice(db: DbSession) -> None:
        # Postgres quotes the duplicate email in its message.
        for _ in range(2):
            db.add(User(name="Learner", email=SECRET_EMAIL, password_hash="not-a-real-hash"))
        db.commit()

    # Server exceptions are raised here: one that escapes the app would be logged by uvicorn.
    with TestClient(app, base_url=APP_URL) as client:
        yield client


@pytest.mark.parametrize(
    ("path", "secret", "type_names"),
    [
        ("/test/raise", SECRET_MESSAGE, ["builtins.RuntimeError"]),
        (
            "/test/insert",
            SECRET_EMAIL,
            ["sqlalchemy.exc.IntegrityError", "psycopg.errors.UniqueViolation"],
        ),
    ],
    ids=["raise", "insert"],
)
def test_an_unexpected_error_reveals_no_message(
    failing_client: TestClient,
    caplog: pytest.LogCaptureFixture,
    path: str,
    secret: str,
    type_names: list[str],
) -> None:
    caplog.set_level(logging.DEBUG)

    response = failing_client.get(path)

    assert response.status_code == 500
    assert response.json() == error_body("INTERNAL")
    assert secret not in response.text
    assert secret not in caplog.text
    for type_name in type_names:
        assert type_name in caplog.text


@pytest.mark.parametrize(
    ("method", "path", "signed_in", "status"),
    [
        ("GET", "/api/health", False, 200),
        ("GET", "/api/auth/me", True, 200),
        ("GET", "/api/keywords", True, 200),
        ("POST", "/api/keywords", True, 201),
        ("GET", "/api/categories", True, 200),
        ("GET", "/api/tags", True, 200),
        ("GET", "/api/enrichment-status", True, 200),
        ("GET", "/api/enrichment-status", False, 401),
        ("GET", "/api/test/cacheable", False, 200),
        ("POST", "/api/auth/sign-out", True, 204),
        ("GET", "/api/auth/me", False, 401),
        ("GET", "/api/keywords", False, 401),
        ("GET", f"/api/keywords/{uuid.UUID(int=0)}", True, 404),
        ("GET", "/api/nothing", False, 404),
        ("POST", "/api/health", False, 405),
        ("GET", "/api/test/raise", False, 500),
    ],
)
def test_an_answer_is_never_stored(
    failing_client: TestClient, db: Session, method: str, path: str, signed_in: bool, status: int
) -> None:
    headers = {"Origin": APP_URL}
    if signed_in:
        headers["Cookie"] = f"session={make_session(db, make_account(db))}"

    # Only adding a keyword needs a body.
    adds_keyword = (method, path) == ("POST", "/api/keywords")
    body = {"text": "photosynthesis"} if adds_keyword else None

    response = failing_client.request(method, path, headers=headers, json=body)

    assert response.status_code == status
    assert response.headers.get_list("cache-control") == ["no-store"]


@pytest.mark.parametrize(
    ("origin", "size", "status"),
    [("http://evil.test", 1, 403), (APP_URL, MAX_BODY + 1, 413), (APP_URL, 1, 422)],
    ids=["origin", "too large", "invalid"],
)
def test_a_refusal_of_a_post_is_never_stored(
    client: TestClient, origin: str, size: int, status: int
) -> None:
    response = client.post(
        "/api/auth/sign-in",
        content=b"x" * size,
        headers={"Origin": origin, "Content-Type": "application/json"},
    )

    assert response.status_code == status
    assert response.headers.get_list("cache-control") == ["no-store"]
