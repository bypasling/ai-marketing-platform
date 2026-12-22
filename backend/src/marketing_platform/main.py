from contextlib import asynccontextmanager
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.exc import SQLAlchemyError

from marketing_platform import __version__
from marketing_platform.api.dependencies import Problem
from marketing_platform.api.routes import (
    acquisition,
    auth,
    configuration,
    extensions,
    feature_flags,
    health,
    hooks,
    workspaces,
)
from marketing_platform.db import engine_for
from marketing_platform.domain.feature_flags import FeatureFlagEvaluator
from marketing_platform.settings import Settings, get_settings


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    if settings.instance_flags.keys() - FeatureFlagEvaluator.requirements.keys():
        raise ValueError("Unknown instance feature")
    engine = engine_for(settings.database_url) if settings.database_url else None

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        try:
            yield
        finally:
            if engine is not None:
                await engine.dispose()

    app = FastAPI(title=settings.app_name, version=__version__, lifespan=lifespan)
    app.state.settings = settings
    app.state.engine = engine

    @app.middleware("http")
    async def trace(request: Request, call_next):
        request.state.trace_id = uuid4().hex
        response = await call_next(request)
        response.headers["X-Request-ID"] = request.state.trace_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "same-origin"
        response.headers["X-Frame-Options"] = "DENY"
        if request.url.path.startswith(("/api/", "/hooks/")):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(Problem)
    async def problem(request: Request, exc: Problem):
        return JSONResponse(
            {"code": exc.code, "message": exc.message, "trace_id": request.state.trace_id},
            status_code=exc.status,
            headers=exc.headers,
        )

    @app.exception_handler(RequestValidationError)
    async def invalid(request: Request, exc: RequestValidationError):
        return await problem(
            request, Problem(422, "INVALID_INPUT", "输入或请求头有误，请检查后再试。")
        )

    @app.exception_handler(SQLAlchemyError)
    @app.exception_handler(OSError)
    async def unavailable(request: Request, exc: Exception):
        return await problem(request, Problem(503, "DATABASE_UNAVAILABLE", "数据库暂时无法访问。"))

    app.include_router(health.router)
    app.include_router(feature_flags.router)
    app.include_router(extensions.router)
    app.include_router(auth.router)
    app.include_router(workspaces.router)
    app.include_router(configuration.router)
    app.include_router(acquisition.router)
    app.include_router(hooks.router)
    if settings.web_dist:
        dist = settings.web_dist.resolve()
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="console-assets")

        @app.get("/", include_in_schema=False)
        async def console() -> FileResponse:
            return FileResponse(
                dist / "index.html",
                headers={
                    "Cache-Control": "no-cache",
                    "Content-Security-Policy": "default-src 'self'; img-src 'self' data:; "
                    "frame-ancestors 'none'; object-src 'none'; base-uri 'none'; form-action 'self'",
                },
            )

    return app


app = create_app()
