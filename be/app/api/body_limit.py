from starlette.datastructures import Headers
from starlette.exceptions import HTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.api.errors import error_response

MAX_BODY_SIZE = 1_048_576


class BodyLimitMiddleware:
    """Refuses a request body over the limit, without holding more than that in memory.

    FastAPI's own `max_body_size` answers in plain text when Content-Length is over the limit.
    """

    def __init__(self, app: ASGIApp, max_size: int = MAX_BODY_SIZE) -> None:
        self.app = app
        self.max_size = max_size

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        length = Headers(scope=scope).get("content-length", "")
        if length.isdecimal() and int(length) > self.max_size:
            await error_response(413, "BODY_TOO_LARGE")(scope, receive, send)
            return

        received = 0

        async def limited_receive() -> Message:
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > self.max_size:
                    # The error handler turns this into the same answer.
                    raise HTTPException(413)
            return message

        await self.app(scope, limited_receive, send)
