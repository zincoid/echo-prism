"""FastAPI application entrypoint with trace-id middleware and domain exception mapping."""

from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app import __version__
from app.api import admin, auth, datasets, tasks
from app.api.deps import AppContainer
from app.config import Settings, get_settings
from app.domain.errors import (
    AuthenticationError,
    AuthorizationError,
    EchoPrismError,
    PermanentError,
    RateLimitExceededError,
    ResourceNotFoundError,
    TransientError,
    ValidationFailedError,
)
from app.logging import clear_trace_context, configure_logging, restore_trace_from_headers

_STATUS_MAP: tuple[tuple[type[EchoPrismError], int], ...] = (
    (ValidationFailedError, status.HTTP_422_UNPROCESSABLE_CONTENT),
    (AuthenticationError, status.HTTP_401_UNAUTHORIZED),
    (AuthorizationError, status.HTTP_403_FORBIDDEN),
    (ResourceNotFoundError, status.HTTP_404_NOT_FOUND),
    (RateLimitExceededError, status.HTTP_429_TOO_MANY_REQUESTS),
    (PermanentError, status.HTTP_400_BAD_REQUEST),
    (TransientError, status.HTTP_503_SERVICE_UNAVAILABLE),
)


def create_app(
    settings: Settings | None = None,
    *,
    container: AppContainer | None = None,
) -> FastAPI:
    """Create and wire the FastAPI application instance."""
    cfg = settings or get_settings()
    configure_logging(cfg.log_level, json_logs=cfg.app_env == "production")

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        owns_container = container is None
        active = container or AppContainer(cfg)
        app.state.container = active
        if owns_container and cfg.bootstrap_admin_password:
            await active.auth_service.bootstrap_admin(
                username=cfg.bootstrap_admin_username,
                password=cfg.bootstrap_admin_password,
            )
        try:
            yield
        finally:
            if owns_container:
                await active.shutdown()

    app = FastAPI(
        title=cfg.app_name,
        version=__version__,
        description="Multi-source content metrics & interactive comment attribution Agent platform",
        lifespan=lifespan,
    )
    if container is not None:
        app.state.container = container
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def trace_context_middleware(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        trace_id = restore_trace_from_headers(request.headers)
        try:
            response = await call_next(request)
            response.headers["X-Trace-Id"] = trace_id
            return response
        finally:
            clear_trace_context()

    @app.exception_handler(EchoPrismError)
    async def handle_domain_error(_: Request, exc: EchoPrismError) -> JSONResponse:
        code_status = status.HTTP_400_BAD_REQUEST
        for err_cls, http_status in _STATUS_MAP:
            if isinstance(exc, err_cls):
                code_status = http_status
                break
        return JSONResponse(
            status_code=code_status,
            content={"error": {"code": exc.code, "message": exc.message}},
        )

    @app.get("/healthz", tags=["system"])
    async def healthz(request: Request) -> JSONResponse:
        active: AppContainer = request.app.state.container
        checks = await active.health_status()
        healthy = all(checks.values())
        return JSONResponse(
            status_code=status.HTTP_200_OK if healthy else status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"status": "ok" if healthy else "degraded", "checks": checks},
        )

    app.include_router(auth.router)
    app.include_router(datasets.router)
    app.include_router(tasks.router)
    app.include_router(admin.router)
    return app


app = create_app()
