import uuid
from datetime import datetime

from fastapi import APIRouter
from pydantic import BaseModel

from app.api.deps import AppSettings, CurrentUser, DbSession
from app.api.enrichment import EnrichmentResponse, enrichment_response
from app.api.errors import ApiError, ErrorResponse
from app.services.keyword_labels import add_tag, remove_tag, set_category
from app.services.keywords import (
    InvalidKeywordText,
    Keyword,
    KeywordDetail,
    Label,
    StudyStatus,
    Summary,
    create_keyword,
    get_keyword,
    list_keywords,
)

router = APIRouter(prefix="/api/keywords")


class AddKeywordRequest(BaseModel):
    text: str


class SetCategoryRequest(BaseModel):
    # Required: null takes the keyword out of its category, and leaving the field out is an error.
    category_id: str | None


class KeywordResponse(BaseModel):
    id: uuid.UUID
    text: str
    created_at: datetime
    study_status: StudyStatus
    enrichment: EnrichmentResponse | None


class LabelResponse(BaseModel):
    id: uuid.UUID
    name: str


class SummarySourceResponse(BaseModel):
    title: str
    url: str


class SummaryResponse(BaseModel):
    definition: str
    sources: list[SummarySourceResponse]


class KeywordDetailResponse(KeywordResponse):
    category: LabelResponse | None
    tags: list[LabelResponse]
    summary: SummaryResponse | None


class KeywordListResponse(BaseModel):
    items: list[KeywordResponse]


def _keyword_response(keyword: Keyword) -> KeywordResponse:
    return KeywordResponse(
        id=keyword.id,
        text=keyword.text,
        created_at=keyword.created_at,
        study_status=keyword.study_status,
        enrichment=enrichment_response(keyword.enrichment),
    )


def _label_response(label: Label) -> LabelResponse:
    return LabelResponse(id=label.id, name=label.name)


def _summary_response(summary: Summary) -> SummaryResponse:
    return SummaryResponse(
        definition=summary.definition,
        sources=[
            SummarySourceResponse(title=source.title, url=source.url) for source in summary.sources
        ],
    )


def _detail_response(keyword: KeywordDetail) -> KeywordDetailResponse:
    return KeywordDetailResponse(
        id=keyword.id,
        text=keyword.text,
        created_at=keyword.created_at,
        study_status=keyword.study_status,
        enrichment=enrichment_response(keyword.enrichment),
        category=None if keyword.category is None else _label_response(keyword.category),
        tags=[_label_response(tag) for tag in keyword.tags],
        summary=None if keyword.summary is None else _summary_response(keyword.summary),
    )


@router.get("", responses={401: {"model": ErrorResponse}})
def read_keywords(user: CurrentUser, db: DbSession) -> KeywordListResponse:
    return KeywordListResponse(
        items=[_keyword_response(keyword) for keyword in list_keywords(db, user.id)]
    )


@router.post(
    "",
    status_code=201,
    responses={status: {"model": ErrorResponse} for status in (401, 403, 413)},
)
def add_keyword(
    body: AddKeywordRequest, user: CurrentUser, db: DbSession, settings: AppSettings
) -> KeywordResponse:
    try:
        keyword = create_keyword(db, user.id, body.text, enrich=settings.enrichment_enabled)
    except InvalidKeywordText:
        raise ApiError(422, "INVALID_INPUT", "text") from None
    return _keyword_response(keyword)


@router.get("/{keyword_id}", responses={status: {"model": ErrorResponse} for status in (401, 404)})
def read_keyword(keyword_id: str, user: CurrentUser, db: DbSession) -> KeywordDetailResponse:
    keyword = get_keyword(db, user.id, keyword_id)
    if keyword is None:
        raise ApiError(404, "NOT_FOUND")
    return _detail_response(keyword)


@router.put(
    "/{keyword_id}/category",
    status_code=204,
    responses={status: {"model": ErrorResponse} for status in (401, 403, 404, 413)},
)
def set_keyword_category(
    keyword_id: str, body: SetCategoryRequest, user: CurrentUser, db: DbSession
) -> None:
    if not set_category(db, user.id, keyword_id, body.category_id):
        raise ApiError(404, "NOT_FOUND")


@router.put(
    "/{keyword_id}/tags/{tag_id}",
    status_code=204,
    responses={status: {"model": ErrorResponse} for status in (401, 403, 404, 413)},
)
def add_keyword_tag(keyword_id: str, tag_id: str, user: CurrentUser, db: DbSession) -> None:
    if not add_tag(db, user.id, keyword_id, tag_id):
        raise ApiError(404, "NOT_FOUND")


@router.delete(
    "/{keyword_id}/tags/{tag_id}",
    status_code=204,
    responses={status: {"model": ErrorResponse} for status in (401, 403, 404, 413)},
)
def remove_keyword_tag(keyword_id: str, tag_id: str, user: CurrentUser, db: DbSession) -> None:
    if not remove_tag(db, user.id, keyword_id, tag_id):
        raise ApiError(404, "NOT_FOUND")
