import uuid

from fastapi import APIRouter
from pydantic import BaseModel

from app.api.deps import CurrentUser, DbSession
from app.api.errors import ErrorResponse
from app.services.enrichment import Enrichment, RunError, RunState, RunStep, list_progress

router = APIRouter(prefix="/api/enrichment-status")


class EnrichmentResponse(BaseModel):
    state: RunState
    step: RunStep | None
    error_code: RunError | None


class ProgressResponse(BaseModel):
    keyword_id: uuid.UUID
    keyword_text: str
    state: RunState
    step: RunStep | None
    error_code: RunError | None


class ProgressListResponse(BaseModel):
    items: list[ProgressResponse]


def enrichment_response(enrichment: Enrichment | None) -> EnrichmentResponse | None:
    if enrichment is None:
        return None
    return EnrichmentResponse(
        state=enrichment.state, step=enrichment.step, error_code=enrichment.error_code
    )


@router.get("", responses={401: {"model": ErrorResponse}})
def read_enrichment_status(user: CurrentUser, db: DbSession) -> ProgressListResponse:
    return ProgressListResponse(
        items=[
            ProgressResponse(
                keyword_id=item.keyword_id,
                keyword_text=item.keyword_text,
                state=item.enrichment.state,
                step=item.enrichment.step,
                error_code=item.enrichment.error_code,
            )
            for item in list_progress(db, user.id)
        ]
    )
