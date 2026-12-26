import uuid
from datetime import datetime

from fastapi import APIRouter
from pydantic import BaseModel

from app.api.deps import CurrentUser, DbSession
from app.api.errors import ApiError, ErrorResponse
from app.services.keywords import Keyword, get_keyword, list_keywords

router = APIRouter(prefix="/api/keywords")


class KeywordResponse(BaseModel):
    id: uuid.UUID
    text: str
    created_at: datetime


class KeywordListResponse(BaseModel):
    items: list[KeywordResponse]


def _keyword_response(keyword: Keyword) -> KeywordResponse:
    return KeywordResponse(id=keyword.id, text=keyword.text, created_at=keyword.created_at)


@router.get("", responses={401: {"model": ErrorResponse}})
def read_keywords(user: CurrentUser, db: DbSession) -> KeywordListResponse:
    return KeywordListResponse(
        items=[_keyword_response(keyword) for keyword in list_keywords(db, user.id)]
    )


@router.get("/{keyword_id}", responses={status: {"model": ErrorResponse} for status in (401, 404)})
def read_keyword(keyword_id: str, user: CurrentUser, db: DbSession) -> KeywordResponse:
    keyword = get_keyword(db, user.id, keyword_id)
    if keyword is None:
        raise ApiError(404, "NOT_FOUND")
    return _keyword_response(keyword)
