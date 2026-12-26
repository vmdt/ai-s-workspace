from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, Request

from app.api.errors import ApiError
from app.core.config import Settings
from app.db.session import Session
from app.services.accounts import SignedInUser
from app.services.sessions import find_user

SESSION_COOKIE = "session"


def get_settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


AppSettings = Annotated[Settings, Depends(get_settings)]


def get_db(request: Request) -> Iterator[Session]:
    # Never commit here: code after `yield` runs after the response is sent, so a failed commit
    # would come after the user was told it worked. Services commit themselves.
    # Every service function ends its transaction before it returns, reads included. An open one
    # keeps its connection while the request waits for a thread, and a burst of requests then
    # takes all connections and all threads.
    with request.app.state.session_factory() as db:
        yield db


DbSession = Annotated[Session, Depends(get_db)]


def get_session_token(request: Request) -> str | None:
    return request.cookies.get(SESSION_COOKIE)


SessionToken = Annotated[str | None, Depends(get_session_token)]


def get_current_user(db: DbSession, token: SessionToken) -> SignedInUser:
    user = find_user(db, token) if token else None
    if user is None:
        raise ApiError(401, "UNAUTHENTICATED")
    return user


CurrentUser = Annotated[SignedInUser, Depends(get_current_user)]
