import uuid
from datetime import datetime

from fastapi import APIRouter
from pydantic import BaseModel

from app.api.deps import CurrentUser, DbSession
from app.api.errors import ApiError, ErrorResponse
from app.api.names import NameRequest, name_errors
from app.services.categories import (
    Category,
    create_category,
    delete_category,
    get_category,
    list_categories,
    rename_category,
)

router = APIRouter(prefix="/api/categories")


class CategoryResponse(BaseModel):
    id: uuid.UUID
    name: str
    keyword_count: int


class CategoryListResponse(BaseModel):
    items: list[CategoryResponse]
    uncategorized_count: int


class CategoryKeywordResponse(BaseModel):
    id: uuid.UUID
    text: str
    created_at: datetime


class CategoryDetailResponse(BaseModel):
    id: uuid.UUID
    name: str
    keywords: list[CategoryKeywordResponse]


def _category_response(category: Category) -> CategoryResponse:
    return CategoryResponse(
        id=category.id, name=category.name, keyword_count=category.keyword_count
    )


@router.get("", responses={401: {"model": ErrorResponse}})
def read_categories(user: CurrentUser, db: DbSession) -> CategoryListResponse:
    categories = list_categories(db, user.id)
    return CategoryListResponse(
        items=[_category_response(category) for category in categories.items],
        uncategorized_count=categories.uncategorized_count,
    )


@router.post(
    "",
    status_code=201,
    responses={status: {"model": ErrorResponse} for status in (401, 403, 409, 413)},
)
def add_category(body: NameRequest, user: CurrentUser, db: DbSession) -> CategoryResponse:
    with name_errors():
        category = create_category(db, user.id, body.name)
    return _category_response(category)


@router.get("/{category_id}", responses={status: {"model": ErrorResponse} for status in (401, 404)})
def read_category(category_id: str, user: CurrentUser, db: DbSession) -> CategoryDetailResponse:
    category = get_category(db, user.id, category_id)
    if category is None:
        raise ApiError(404, "NOT_FOUND")
    return CategoryDetailResponse(
        id=category.id,
        name=category.name,
        keywords=[
            CategoryKeywordResponse(id=keyword.id, text=keyword.text, created_at=keyword.created_at)
            for keyword in category.keywords
        ],
    )


@router.patch(
    "/{category_id}",
    responses={status: {"model": ErrorResponse} for status in (401, 403, 404, 409, 413)},
)
def change_category(
    category_id: str, body: NameRequest, user: CurrentUser, db: DbSession
) -> CategoryResponse:
    with name_errors():
        category = rename_category(db, user.id, category_id, body.name)
    if category is None:
        raise ApiError(404, "NOT_FOUND")
    return _category_response(category)


@router.delete(
    "/{category_id}",
    status_code=204,
    responses={status: {"model": ErrorResponse} for status in (401, 403, 404, 413)},
)
def remove_category(category_id: str, user: CurrentUser, db: DbSession) -> None:
    if not delete_category(db, user.id, category_id):
        raise ApiError(404, "NOT_FOUND")
