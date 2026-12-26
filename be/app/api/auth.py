import uuid
from ipaddress import IPv6Address, IPv6Network, ip_address
from typing import Annotated

from fastapi import APIRouter, Request, Response
from pydantic import AfterValidator, BaseModel, Field

from app.api.deps import SESSION_COOKIE, AppSettings, CurrentUser, DbSession, SessionToken
from app.api.errors import ApiError, ErrorResponse
from app.core.config import Settings
from app.services.accounts import SignedInUser, authenticate, is_valid_email, normalize_email
from app.services.rate_limit import allow_attempt
from app.services.sessions import (
    SESSION_LIFETIME,
    create_session,
    delete_session,
    renew_session,
)

router = APIRouter(prefix="/api/auth")


def _checked_email(value: str) -> str:
    email = normalize_email(value)
    if not is_valid_email(email):
        raise ValueError("must be an email address")
    return email


class SignInRequest(BaseModel):
    email: Annotated[str, AfterValidator(_checked_email)]
    password: Annotated[str, Field(min_length=1, repr=False)]


class UserResponse(BaseModel):
    id: uuid.UUID
    name: str
    email: str


def _user_response(user: SignedInUser) -> UserResponse:
    return UserResponse(id=user.id, name=user.name, email=user.email)


def _set_session_cookie(response: Response, settings: Settings, token: str) -> None:
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=int(SESSION_LIFETIME.total_seconds()),
        path="/",
        secure=settings.app_url.startswith("https://"),
        httponly=True,
        samesite="lax",
    )


def _clear_session_cookie(response: Response, settings: Settings) -> None:
    response.delete_cookie(
        SESSION_COOKIE,
        path="/",
        secure=settings.app_url.startswith("https://"),
        httponly=True,
        samesite="lax",
    )


def _caller(request: Request) -> str:
    values = request.headers.getlist("x-real-ip")
    if len(values) != 1:
        return "unknown"
    try:
        address = ip_address(values[0])
    except ValueError:
        return "unknown"
    if isinstance(address, IPv6Address):
        if address.scope_id is not None:
            return "unknown"
        if address.ipv4_mapped is None:
            # One subscriber controls a whole /64.
            return str(IPv6Network((address, 64), strict=False))
        address = address.ipv4_mapped
    return str(address)


def _attempt_key(request: Request) -> str:
    """Name the caller by the address the proxy reports. Without one, callers share a limit."""
    return f"sign-in:{_caller(request)}"


@router.post(
    "/sign-in",
    responses={status: {"model": ErrorResponse} for status in (401, 403, 413, 429)},
)
def sign_in(
    body: SignInRequest,
    request: Request,
    response: Response,
    db: DbSession,
    presented: SessionToken,
    settings: AppSettings,
) -> UserResponse:
    if not allow_attempt(db, _attempt_key(request)):
        raise ApiError(429, "RATE_LIMITED")
    verified = authenticate(db, body.email, body.password)
    token = create_session(db, verified) if verified else None
    if verified is None or token is None:
        raise ApiError(401, "INVALID_CREDENTIALS")
    if presented:
        # The browser is about to replace this cookie, so nothing could sign its session out.
        delete_session(db, presented)
    _set_session_cookie(response, settings, token)
    return _user_response(verified.user)


@router.post("/sign-out", status_code=204, responses={403: {"model": ErrorResponse}})
def sign_out(response: Response, db: DbSession, token: SessionToken, settings: AppSettings) -> None:
    if token:
        delete_session(db, token)
    _clear_session_cookie(response, settings)


@router.post(
    "/renew",
    status_code=204,
    responses={status: {"model": ErrorResponse} for status in (401, 403)},
)
def renew(response: Response, db: DbSession, token: SessionToken, settings: AppSettings) -> None:
    if not token or not renew_session(db, token):
        raise ApiError(401, "UNAUTHENTICATED")
    _set_session_cookie(response, settings, token)


@router.get("/me", responses={401: {"model": ErrorResponse}})
def me(user: CurrentUser) -> UserResponse:
    return _user_response(user)
