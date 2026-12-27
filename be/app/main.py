from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api import auth, categories, enrichment, health, keywords, tags
from app.api.body_limit import BodyLimitMiddleware
from app.api.errors import ErrorResponse, UnexpectedErrorMiddleware, add_error_handlers
from app.api.no_store import NoStoreMiddleware
from app.api.origin import OriginMiddleware
from app.core.config import Settings, load_settings
from app.db.session import make_engine, make_session_factory


def create_app(settings: Settings) -> FastAPI:
    engine = make_engine(settings.database_url)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        yield
        engine.dispose()

    app = FastAPI(
        title="AI Study Workspace",
        lifespan=lifespan,
        # A redirect would expose the backend's internal address.
        redirect_slashes=False,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        responses={422: {"model": ErrorResponse}},
        # FastAPI's telemetry logs record exception messages, which can hold row values.
        telemetry={"logs": False},
    )
    app.state.settings = settings
    app.state.session_factory = make_session_factory(engine)

    add_error_handlers(app)
    app.include_router(health.router)
    app.include_router(auth.router)
    app.include_router(keywords.router)
    app.include_router(categories.router)
    app.include_router(tags.router)
    app.include_router(enrichment.router)

    # The last one added is the outermost.
    app.add_middleware(BodyLimitMiddleware)
    app.add_middleware(OriginMiddleware, app_url=settings.app_url)
    app.add_middleware(UnexpectedErrorMiddleware)
    app.add_middleware(NoStoreMiddleware)
    return app


def app_from_env() -> FastAPI:
    return create_app(load_settings())
