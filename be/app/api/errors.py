import logging
import traceback

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from starlette.exceptions import HTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

logger = logging.getLogger(__name__)


class ErrorDetail(BaseModel):
    code: str
    field: str | None


class ErrorResponse(BaseModel):
    error: ErrorDetail


class ApiError(Exception):
    def __init__(self, status: int, code: str, field: str | None = None) -> None:
        super().__init__(code)
        self.status = status
        self.code = code
        self.field = field


def error_response(status: int, code: str, field: str | None = None) -> JSONResponse:
    body = ErrorResponse(error=ErrorDetail(code=code, field=field))
    return JSONResponse(body.model_dump(), status_code=status)


def add_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def api_error(request: Request, error: ApiError) -> JSONResponse:
        return error_response(error.status, error.code, error.field)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request: Request, error: RequestValidationError) -> JSONResponse:
        location = error.errors()[0]["loc"]
        # The body as a whole is located by "body" alone, and malformed JSON by a character
        # position. Neither names a field.
        field = location[-1] if len(location) > 1 and isinstance(location[-1], str) else None
        return error_response(422, "INVALID_INPUT", field)

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, error: HTTPException) -> JSONResponse:
        if error.status_code == 404:
            return error_response(404, "NOT_FOUND")
        if error.status_code == 405:
            response = error_response(405, "METHOD_NOT_ALLOWED")
            response.headers.update(error.headers or {})
            return response
        if error.status_code == 413:
            return error_response(413, "BODY_TOO_LARGE")
        if error.status_code == 400:
            # FastAPI's answer to a body it cannot decode.
            return error_response(422, "INVALID_INPUT")
        raise error


def _type_names(error: BaseException) -> str:
    names: list[str] = []
    seen: set[int] = set()
    current: BaseException | None = error
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        names.append(f"{type(current).__module__}.{type(current).__qualname__}")
        hidden = current.__suppress_context__
        current = current.__cause__ or (None if hidden else current.__context__)
    return " caused by ".join(names)


def _stack_frames(error: BaseException) -> str:
    frames = traceback.extract_tb(error.__traceback__)
    return "\n".join(f"  {frame.filename}:{frame.lineno} in {frame.name}" for frame in frames)


class UnexpectedErrorMiddleware:
    """Answers 500 for anything unexpected. Must enclose every middleware that can fail.

    It logs types and stack frames but never an exception's message, because Postgres puts row
    values in it. It does not re-raise, because uvicorn would log the message.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        started = False

        async def track_start(message: Message) -> None:
            nonlocal started
            started = started or message["type"] == "http.response.start"
            await send(message)

        try:
            await self.app(scope, receive, track_start)
        except Exception as error:
            # %r keeps a line break in the path from forging a log line.
            logger.error(
                "Unexpected %s in %s %r\n%s",
                _type_names(error),
                scope["method"],
                scope["path"],
                _stack_frames(error),
            )
            if not started:
                await error_response(500, "INTERNAL")(scope, receive, send)
