from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, Request

from app.db.session import Session


def get_db(request: Request) -> Iterator[Session]:
    # Never commit here: code after `yield` runs after the response is sent, so a failed commit
    # would come after the user was told it worked. Services commit themselves.
    with request.app.state.session_factory() as db:
        yield db


DbSession = Annotated[Session, Depends(get_db)]
