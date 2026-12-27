"""What the category and tag endpoints share."""

from collections.abc import Iterator
from contextlib import contextmanager

from pydantic import BaseModel

from app.api.errors import ApiError
from app.services.names import DuplicateName, InvalidName


class NameRequest(BaseModel):
    name: str


@contextmanager
def name_errors() -> Iterator[None]:
    """Turn a refused name into the API's error answer."""
    try:
        yield
    except InvalidName:
        raise ApiError(422, "INVALID_INPUT", "name") from None
    except DuplicateName:
        raise ApiError(409, "DUPLICATE", "name") from None
