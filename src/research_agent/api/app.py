"""FastAPI application: research agent as an HTTP service.

Run with:  uv run python -m research_agent.api
(keep a single worker: runs execute in-process and share one SQLite file)
"""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.encoders import jsonable_encoder
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

import research_agent  # noqa: F401  (loads .env)
from research_agent.api.manager import RunManager
from research_agent.api.routes import protected, public
from research_agent.api.settings import Settings, get_settings, missing_env
from research_agent.services import maintenance, runner
from research_agent.services.errors import RunConflict, RunNotFound

log = logging.getLogger("research_agent.api")

_HTTP_CODES = {401: "unauthorized", 404: "not_found", 405: "method_not_allowed"}


def _error(status: int, code: str, detail: str, **extra) -> JSONResponse:
    return JSONResponse(status_code=status, content={"code": code, "detail": detail, **extra})


def create_app(settings: Settings | None = None, *, warm_up: bool = True) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if warm_up:
            missing = missing_env()
            if missing:
                raise RuntimeError(f"Missing environment variables: {', '.join(missing)}. Add them to .env.")
            runner.get_store()  # also marks runs left 'running' by a previous process as failed
            runner.get_graph()
            maintenance.run_once()
        app.state.manager = RunManager(settings.max_concurrent_runs)
        app.state.settings = settings
        log.info("Research agent API ready (max %d concurrent runs)", settings.max_concurrent_runs)
        yield
        app.state.manager.shutdown()

    app = FastAPI(
        title="Autonomous Research Agent API",
        version=settings.version,
        description="Start a research run, poll its status, and give the human decision when it pauses.",
        lifespan=lifespan,
    )
    # Also set here so dependencies work even before the lifespan has run (e.g. in tests)
    app.state.settings = settings

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["GET", "POST", "DELETE"],
        allow_headers=["Content-Type", "X-API-Key"],
    )

    @app.exception_handler(RunNotFound)
    async def _not_found(_: Request, exc: RunNotFound):
        return _error(404, "run_not_found", f"No run with id '{exc}'.")

    @app.exception_handler(RunConflict)
    async def _conflict(_: Request, exc: RunConflict):
        return _error(409, "run_conflict", str(exc))

    @app.exception_handler(RequestValidationError)
    async def _invalid(_: Request, exc: RequestValidationError):
        first = exc.errors()[0] if exc.errors() else {}
        where = ".".join(str(p) for p in first.get("loc", ()) if p != "body")
        message = str(first.get("msg", "Invalid request.")).removeprefix("Value error, ")
        detail = f"{where}: {message}" if where else message
        return _error(422, "validation_error", detail, errors=jsonable_encoder(exc.errors()))

    @app.exception_handler(StarletteHTTPException)
    async def _http(_: Request, exc: StarletteHTTPException):
        return _error(exc.status_code, _HTTP_CODES.get(exc.status_code, "http_error"), str(exc.detail))

    @app.exception_handler(Exception)
    async def _unexpected(_: Request, exc: Exception):
        log.exception("Unhandled error", exc_info=exc)
        return _error(500, "internal_error", "Something went wrong on the server.")

    @app.get("/", include_in_schema=False)
    def root():
        return RedirectResponse("/docs")
    
    app.include_router(public)
    app.include_router(protected)
    return app


app = create_app()