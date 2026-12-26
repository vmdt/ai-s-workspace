from starlette.datastructures import Headers
from starlette.types import ASGIApp, Receive, Scope, Send

from app.api.errors import error_response

SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


class OriginMiddleware:
    """Refuses a state-changing request that does not come from the app's own pages."""

    def __init__(self, app: ASGIApp, app_url: str) -> None:
        self.app = app
        self.app_url = app_url

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if (
            scope["type"] == "http"
            and scope["method"] not in SAFE_METHODS
            and Headers(scope=scope).getlist("origin") != [self.app_url]
        ):
            await error_response(403, "FORBIDDEN_ORIGIN")(scope, receive, send)
            return
        await self.app(scope, receive, send)
