"""HTTP client for the research agent API. The UI talks to nothing else."""

from dataclasses import dataclass, field
from typing import Any

import httpx


class ApiError(Exception):
    """The API answered with an error status."""

    def __init__(self, status_code: int, detail: str, code: str = "error"):
        super().__init__(detail)
        self.status_code, self.detail, self.code = status_code, detail, code


class ApiUnavailable(ApiError):
    """The API could not be reached at all."""

    def __init__(self, base_url: str):
        super().__init__(0, f"Cannot reach the API at {base_url}.", "unavailable")


@dataclass
class RunView:
    thread_id: str
    question: str
    status: str  # running | awaiting_review | expired | completed | failed
    created_at: str
    current_node: str | None = None
    resumable: bool = False
    visited: list[str] = field(default_factory=list)
    confidence: float | None = None
    reasoning: str = ""
    sources: list[dict[str, Any]] = field(default_factory=list)
    final_answer: str = ""
    decisions: list[dict[str, Any]] = field(default_factory=list)
    checkpoint_count: int | None = None
    checkpoint_store: str = ""
    error: str | None = None
    duration_s: float = 0.0
    tokens: int | None = None
    tokens_in: int | None = None
    tokens_out: int | None = None
    token_usage: list[dict[str, Any]] = field(default_factory=list)
    langsmith_url: str | None = None
    traces: list[dict[str, Any]] = field(default_factory=list)


def to_view(data: dict[str, Any]) -> RunView:
    """Map the API's /status payload onto the names the UI components use."""
    return RunView(
        thread_id=data["run_id"],
        question=data["question"],
        status=data["status"],
        created_at=data["created_at"],
        current_node=data.get("current_node"),
        resumable=data.get("resumable", False),
        visited=data.get("visited_nodes", []),
        confidence=data.get("confidence"),
        reasoning=data.get("reasoning", ""),
        sources=data.get("sources", []),
        final_answer=data.get("final_answer", ""),
        decisions=data.get("decisions", []),
        checkpoint_count=data.get("checkpoint_count"),
        checkpoint_store=data.get("checkpoint_store", ""),
        error=data.get("error"),
        duration_s=data.get("duration_s", 0.0),
        tokens=data.get("tokens"),
        tokens_in=data.get("tokens_in"),
        tokens_out=data.get("tokens_out"),
        token_usage=data.get("token_usage", []),
        langsmith_url=data.get("trace_url"),
        traces=data.get("traces", []),
    )


class ApiClient:
    def __init__(
        self,
        base_url: str,
        api_key: str | None = None,
        timeout: float = 15.0,
        transport: httpx.BaseTransport | None = None,
    ):
        self.base_url = base_url.rstrip("/")
        headers = {"X-API-Key": api_key} if api_key else {}
        self._http = httpx.Client(
            base_url=self.base_url, headers=headers, timeout=timeout, transport=transport
        )

    def _request(self, method: str, path: str, **kwargs) -> httpx.Response:
        try:
            response = self._http.request(method, path, **kwargs)
        except httpx.TransportError as exc:
            raise ApiUnavailable(self.base_url) from exc
        if response.status_code >= 400:
            try:
                body = response.json()
                detail, code = str(body.get("detail", response.text)), body.get("code", "error")
            except ValueError:
                detail, code = response.text or f"HTTP {response.status_code}", "error"
            raise ApiError(response.status_code, detail, code)
        return response

    def health(self) -> dict[str, Any]:
        return self._request("GET", "/health").json()

    def list_runs(self, limit: int = 50) -> list[dict[str, Any]]:
        rows = self._request("GET", "/runs", params={"limit": limit}).json()
        return [
            {"thread_id": r["run_id"], "question": r["question"], "status": r["status"], "created_at": r["created_at"]}
            for r in rows
        ]

    def get_run(self, run_id: str) -> RunView | None:
        try:
            return to_view(self._request("GET", f"/status/{run_id}").json())
        except ApiError as exc:
            if exc.status_code == 404:
                return None
            raise

    def start_run(self, question: str) -> str:
        return self._request("POST", "/run", json={"question": question}).json()["run_id"]

    def approve(self, run_id: str, decision: str, feedback: str | None = None) -> None:
        payload: dict[str, Any] = {"decision": decision}
        if feedback:
            payload["feedback"] = feedback
        self._request("POST", f"/approve/{run_id}", json=payload)

    def retry(self, run_id: str) -> None:
        self._request("POST", f"/retry/{run_id}")

    def delete(self, run_id: str) -> None:
        self._request("DELETE", f"/runs/{run_id}")