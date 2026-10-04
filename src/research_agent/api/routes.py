from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.responses import JSONResponse

from research_agent.api.deps import get_manager, require_api_key, valid_run_id
from research_agent.api.manager import RunManager
from research_agent.api.schemas import (
    ApproveResponse,
    ErrorResponse,
    HealthResponse,
    HumanDecision,
    RunCreated,
    RunRequest,
    RunStatus,
    RunSummary,
)
from research_agent.services import runner, tracing
from research_agent.services.errors import RunNotFound

public = APIRouter()
protected = APIRouter(dependencies=[Depends(require_api_key)])

_ERRORS = {
    401: {"model": ErrorResponse, "description": "Missing or invalid API key"},
    404: {"model": ErrorResponse, "description": "Unknown run"},
    409: {"model": ErrorResponse, "description": "The run is in the wrong state for this action"},
}


def _status_url(run_id: str) -> str:
    return f"/status/{run_id}"


@public.get("/health", response_model=HealthResponse, tags=["system"])
def health(request: Request):
    database_ok = True
    try:
        runner.get_store().ping()
    except Exception:  # noqa: BLE001
        database_ok = False

    body = HealthResponse(
        status="ok" if database_ok else "degraded",
        database="ok" if database_ok else "error",
        tracing=tracing.tracing_enabled(),
        active_runs=runner.active_count(),
        version=request.app.state.settings.version,
    )
    return JSONResponse(status_code=200 if database_ok else 503, content=body.model_dump())


@protected.post("/run", status_code=202, response_model=RunCreated, tags=["runs"], responses=_ERRORS)
def start_run(body: RunRequest, manager: RunManager = Depends(get_manager)):
    """Create a run and start it in the background. Poll `status_url` for progress."""
    run_id = runner.create_run(body.question)
    manager.start(run_id)
    return RunCreated(run_id=run_id, thread_id=run_id, status="running", status_url=_status_url(run_id))


@protected.get("/runs", response_model=list[RunSummary], tags=["runs"], responses=_ERRORS)
def list_runs(limit: int = Query(default=50, ge=1, le=200)):
    return [
        RunSummary(run_id=r["thread_id"], question=r["question"], status=r["status"], created_at=r["created_at"])
        for r in runner.list_runs(limit)
    ]


@protected.get("/status/{run_id}", response_model=RunStatus, tags=["runs"], responses=_ERRORS)
def get_status(run_id: str = Depends(valid_run_id)):
    """Current state of a run. A failed run is a normal 200 with `status: failed`."""
    view = runner.get_run_view(run_id)
    if view is None:
        raise RunNotFound(run_id)
    return RunStatus.from_view(view)


@protected.post("/approve/{run_id}", status_code=202, response_model=ApproveResponse, tags=["runs"], responses=_ERRORS)
def approve(body: HumanDecision, run_id: str = Depends(valid_run_id), manager: RunManager = Depends(get_manager)):
    """Give the human decision for a paused run and resume it in the background."""
    runner.prepare_resume(run_id)  # 404 / 409 before anything is started
    manager.resume(run_id, body.model_dump(exclude_none=True))
    return ApproveResponse(run_id=run_id, decision=body.decision, status="running", status_url=_status_url(run_id))


@protected.post("/retry/{run_id}", status_code=202, response_model=RunCreated, tags=["runs"], responses=_ERRORS)
def retry(run_id: str = Depends(valid_run_id), manager: RunManager = Depends(get_manager)):
    """Resume a failed run from its last checkpoint."""
    runner.prepare_retry(run_id)
    manager.retry(run_id)
    return RunCreated(run_id=run_id, thread_id=run_id, status="running", status_url=_status_url(run_id))


@protected.delete("/runs/{run_id}", status_code=204, tags=["runs"], responses=_ERRORS)
def delete_run(run_id: str = Depends(valid_run_id)):
    runner.delete_run(run_id)
    return Response(status_code=204)