import re
import secrets

from fastapi import Header, HTTPException, Request

from research_agent.api.manager import RunManager
from research_agent.services.errors import RunNotFound

RUN_ID_PATTERN = re.compile(r"^[0-9a-f]{12}$")


def get_manager(request: Request) -> RunManager:
    return request.app.state.manager


def valid_run_id(run_id: str) -> str:
    """A malformed id can't exist, so it is reported the same way as an unknown one."""
    if not RUN_ID_PATTERN.fullmatch(run_id):
        raise RunNotFound(run_id)
    return run_id


def require_api_key(request: Request, x_api_key: str | None = Header(default=None)) -> None:
    expected = request.app.state.settings.api_key
    if expected is None:
        return  # authentication is off
    if not x_api_key or not secrets.compare_digest(x_api_key, expected):
        raise HTTPException(status_code=401, detail="Missing or invalid API key.")