"""Run orchestration: the only module the UI talks to.

The UI never touches the graph or the database directly. State (current node,
visited nodes, confidence, answer, human decisions) is read from the LangGraph
checkpoint; the `runs` table only adds what a checkpoint can't hold: the sidebar
list, duration, tokens and trace links.
"""

import time
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any, Iterator

from langgraph.types import Command

from research_agent.services.database import db_path, get_checkpointer
from research_agent.services.run_store import RunStore


def checkpoint_backend() -> str:
    return f"SQLite · {db_path().name}"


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
    error: str | None = None
    duration_s: float = 0.0
    tokens: int | None = None
    langsmith_url: str | None = None


@lru_cache(maxsize=1)
def get_store() -> RunStore:
    store = RunStore()
    store.fail_stale_running()
    return store


@lru_cache(maxsize=1)
def get_graph():
    # Imported lazily so the UI can show a friendly error if env vars are missing
    from research_agent.graph import build_graph

    return build_graph(checkpointer=get_checkpointer())


def _config(thread_id: str) -> dict[str, Any]:
    # tags/metadata/run_name become LangSmith trace fields once tracing is enabled
    return {
        "configurable": {"thread_id": thread_id},
        "run_name": "research_run",
        "tags": ["research-agent"],
        "metadata": {"thread_id": thread_id},
    }


# ---------- queries ----------

def list_runs(limit: int = 50) -> list[dict[str, Any]]:
    return get_store().list_runs(limit)


def _resolve_status(row_status: str, next_nodes: tuple, values: dict) -> str:
    if row_status == "failed":
        return "failed"  # the checkpoint can't tell us about a crash
    if "human_review" in next_nodes:
        return "awaiting_review"
    if values.get("final_answer") and not next_nodes:
        return "completed"
    if row_status == "running":
        return "running"
    if row_status == "awaiting_review":
        return "expired"  # the table says paused, but the checkpoint is gone
    return row_status


def _checkpoint_count(thread_id: str) -> int | None:
    try:
        return sum(1 for _ in get_checkpointer().list(_config(thread_id)))
    except Exception:  # noqa: BLE001 - purely informational
        return None


def get_run_view(thread_id: str) -> RunView | None:
    row = get_store().get(thread_id)
    if row is None:
        return None

    snapshot = get_graph().get_state(_config(thread_id))
    values = snapshot.values or {}
    next_nodes = tuple(snapshot.next or ())
    status = _resolve_status(row["status"], next_nodes, values)

    evaluations = values.get("source_evaluations") or []
    return RunView(
        thread_id=row["thread_id"],
        question=row["question"],
        status=status,
        created_at=row["created_at"],
        current_node=next_nodes[0] if next_nodes else values.get("current_node"),
        resumable=status == "failed" and bool(next_nodes),
        visited=values.get("visited_nodes") or row["visited"],
        confidence=values["confidence"] if "confidence" in values else row["confidence"],
        reasoning=evaluations[-1].get("reasoning", "") if evaluations else (row["reasoning"] or ""),
        sources=values.get("sources") or row["sources"],
        final_answer=values.get("final_answer") or row["final_answer"] or "",
        decisions=values.get("human_decisions") or [],
        checkpoint_count=_checkpoint_count(thread_id),
        error=row["error"],
        duration_s=row["duration_s"] or 0.0,
        tokens=row["tokens"],
        langsmith_url=row["langsmith_url"],
    )


# ---------- commands ----------

def create_run(question: str) -> str:
    return get_store().create(question.strip())


def stream_run(thread_id: str) -> Iterator[str]:
    """Start a run. Yields node names as they finish."""
    row = get_store().get(thread_id)
    if row is None:
        raise KeyError(f"Unknown run: {thread_id}")
    yield from _drive(thread_id, {"question": row["question"], "run_id": thread_id})


def stream_resume(thread_id: str, decision: dict[str, Any]) -> Iterator[str]:
    """Resume a paused run with {'decision': 'approve'|'redirect', 'feedback': ...}."""
    yield from _drive(thread_id, Command(resume=decision))


def stream_retry(thread_id: str) -> Iterator[str]:
    """Continue a failed run from its last checkpoint (input=None means 'carry on')."""
    yield from _drive(thread_id, None)


def mark_interrupted(thread_id: str) -> None:
    get_store().update(
        thread_id,
        status="failed",
        error="The run was interrupted before it finished (the page was reloaded or changed).",
    )


def delete_run(thread_id: str) -> None:
    get_checkpointer().delete_thread(thread_id)
    get_store().delete(thread_id)


# ---------- internals ----------

def _drive(thread_id: str, graph_input: Any) -> Iterator[str]:
    store = get_store()
    graph = get_graph()
    started = time.monotonic()
    store.update(thread_id, status="running", error=None)

    try:
        for chunk in graph.stream(graph_input, config=_config(thread_id), stream_mode="updates"):
            for node in chunk:
                if node != "__interrupt__":
                    yield node
    except Exception as exc:  # noqa: BLE001 - surfaced to the user via the run row
        store.update(
            thread_id,
            status="failed",
            error=f"{type(exc).__name__}: {str(exc)[:400]}",
            duration_add=time.monotonic() - started,
        )
        return

    _finalize(thread_id, started)


def _finalize(thread_id: str, started: float) -> None:
    snapshot = get_graph().get_state(_config(thread_id))
    values = snapshot.values or {}
    evaluations = values.get("source_evaluations") or []

    fields: dict[str, Any] = {
        "confidence": values.get("confidence"),
        "reasoning": evaluations[-1].get("reasoning", "") if evaluations else "",
        "final_answer": values.get("final_answer"),
    }
    if "human_review" in (snapshot.next or ()):
        fields["status"] = "awaiting_review"
    elif values.get("final_answer"):
        fields["status"] = "completed"
    else:
        fields["status"] = "failed"
        fields["error"] = values.get("error") or "The run ended without producing an answer."

    get_store().update(
        thread_id,
        sources=values.get("sources", []),
        visited=values.get("visited_nodes", []),
        duration_add=time.monotonic() - started,
        **fields,
    )