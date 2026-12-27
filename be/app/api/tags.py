import uuid

from fastapi import APIRouter
from pydantic import BaseModel

from app.api.deps import CurrentUser, DbSession
from app.api.errors import ApiError, ErrorResponse
from app.api.names import NameRequest, name_errors
from app.services.tags import Tag, create_tag, delete_tag, list_tags, rename_tag

router = APIRouter(prefix="/api/tags")


class TagResponse(BaseModel):
    id: uuid.UUID
    name: str
    keyword_count: int


class TagListResponse(BaseModel):
    items: list[TagResponse]


def _tag_response(tag: Tag) -> TagResponse:
    return TagResponse(id=tag.id, name=tag.name, keyword_count=tag.keyword_count)


@router.get("", responses={401: {"model": ErrorResponse}})
def read_tags(user: CurrentUser, db: DbSession) -> TagListResponse:
    return TagListResponse(items=[_tag_response(tag) for tag in list_tags(db, user.id)])


@router.post(
    "",
    status_code=201,
    responses={status: {"model": ErrorResponse} for status in (401, 403, 409, 413)},
)
def add_tag(body: NameRequest, user: CurrentUser, db: DbSession) -> TagResponse:
    with name_errors():
        tag = create_tag(db, user.id, body.name)
    return _tag_response(tag)


@router.patch(
    "/{tag_id}",
    responses={status: {"model": ErrorResponse} for status in (401, 403, 404, 409, 413)},
)
def change_tag(tag_id: str, body: NameRequest, user: CurrentUser, db: DbSession) -> TagResponse:
    with name_errors():
        tag = rename_tag(db, user.id, tag_id, body.name)
    if tag is None:
        raise ApiError(404, "NOT_FOUND")
    return _tag_response(tag)


@router.delete(
    "/{tag_id}",
    status_code=204,
    responses={status: {"model": ErrorResponse} for status in (401, 403, 404, 413)},
)
def remove_tag(tag_id: str, user: CurrentUser, db: DbSession) -> None:
    if not delete_tag(db, user.id, tag_id):
        raise ApiError(404, "NOT_FOUND")
