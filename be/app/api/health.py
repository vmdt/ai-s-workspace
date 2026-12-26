from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel

from app.api.deps import DbSession
from app.api.errors import ApiError, ErrorResponse
from app.db.session import ping

router = APIRouter()


class HealthResponse(BaseModel):
    status: Literal["ok"]


@router.get("/api/health", responses={503: {"model": ErrorResponse}})
def health(db: DbSession) -> HealthResponse:
    if not ping(db):
        raise ApiError(503, "UNAVAILABLE")
    return HealthResponse(status="ok")
