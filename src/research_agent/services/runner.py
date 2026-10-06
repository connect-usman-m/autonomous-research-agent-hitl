"""Run orchestration: the only module the API talks to.

Nothing outside this module touches the graph or the database. State (current
node, visited nodes, confidence, answer, human decisions) is read from the
LangGraph checkpoint; the `runs` table only adds what a checkpoint can't hold:
the run list, duration, token totals and trace links.
"""

import threading
import time
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any, Iterator

from langgraph.types import Command

from research_agent.services import tracing
from research_agent.services.database import db_path, get_checkpointer
from research_agent.services.errors import RunConflict, RunNotFound
from research_agent.services.run_store import RunStore
from research_agent.services.usage import totals as usage_totals

INTERRUPTED_MESSAGE = "The run was interrupted before it finished."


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
    checkpoint_store: str = ""
    error: str | None = None
    duration_s: float = 0.0
    tokens: int | None = None
    tokens_in: int | None = None
    tokens_out: int | None = None
    token_usage: list[dict[str, Any]] = field(default_factory=list)
    langsmith_url: str | None = None
    traces: list[dict[str, Any]] = field(default_factory=list)


# ---------- which runs are executing in this process ----------

_active: set[str] = set()
_active_lock = threading.Lock()


def mark_active(thread_id: str) -> None:
    with _active_lock:
        _active.add(thread_id)


def mark_inactive(thread_id: str) -> None:
    with _active_lock:
        _active.discard(thread_id)


def is_active(thread_id: str) -> bool:
    with _active_lock:
        return thread_id in _active


def active_count() -> int:
    with _active_lock:
        return len(_active)


# ---------- shared resources ----------

@lru_cache(maxsize=1)
def get_store() -> RunStore:
    store = RunStore()
    store.fail_stale_running()  # only this process runs graphs, so 'running' rows are dead
    return store


@lru_cache(maxsize=1)
def get_graph():
    # Imported lazily so the API can report missing env vars clearly
    from research_agent.graph import build_graph

    return build_graph(checkpointer=get_checkpointer())


def _config(thread_id: str) -> dict[str, Any]:
    return {
        "configurable": {"thread_id": thread_id},
        "run_name": "research_graph",
        "tags": ["research-agent"],
        "metadata": {"thread_id": thread_id, "run_id": thread_id},
    }


# ---------- queries ----------

def list_runs(limit: int = 50) -> list[dict[str, Any]]:
    return get_store().list_runs(limit)


def _resolve_status(row_status: str, next_nodes: tuple, values: dict, active: bool) -> str:
    if row_status == "failed":
        return "failed"  # the checkpoint can't tell us about a crash
    if row_status == "running":
        # While a run executes, the checkpoint still points at human_review right
        # after a resume, so the row (not the checkpoint) is the source of truth here
        return "running" if active else "failed"
    if "human_review" in next_nodes:
        return "awaiting_review"
    if values.get("final_answer") and not next_nodes:
        return "completed"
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
    status = _resolve_status(row["status"], next_nodes, values, is_active(thread_id))

    error = row["error"]
    if status == "failed" and not error:
        error = INTERRUPTED_MESSAGE

    # Token counts come from the checkpoint (one entry per LLM call); the table is the fallback
    usage_entries = values.get("token_usage") or []
    if usage_entries:
        tokens_in, tokens_out = usage_totals(usage_entries)
        tokens = tokens_in + tokens_out
    else:
        tokens_in, tokens_out, tokens = row["tokens_in"], row["tokens_out"], row["tokens"]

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
        checkpoint_store=checkpoint_backend(),
        error=error,
        duration_s=row["duration_s"] or 0.0,
        # tokens=row["tokens"],
        # tokens_in=row["tokens_in"],
        # tokens_out=row["tokens_out"],
        tokens=tokens,
        tokens_in=tokens_in,
        tokens_out=tokens_out,
        token_usage=usage_entries,
        langsmith_url=row["langsmith_url"],
        traces=row["traces"],
    )


# ---------- commands ----------
# prepare_* run synchronously inside the HTTP request, so the caller gets 404/409
# immediately. stream_* then do the long work (in a background thread).

def create_run(question: str) -> str:
    return get_store().create(question.strip())


def prepare_resume(thread_id: str) -> None:
    """Validate and claim a paused run for resuming."""
    store = get_store()
    row = store.get(thread_id)
    if row is None:
        raise RunNotFound(thread_id)
    if row["status"] == "running":
        raise RunConflict("This run is already running.")
    if row["status"] != "awaiting_review":
        raise RunConflict(f"This run is {row['status']}, not waiting for a human decision.")
    if "human_review" not in (get_graph().get_state(_config(thread_id)).next or ()):
        raise RunConflict("This run's saved state is no longer available, so it cannot be resumed.")
    if not store.claim(thread_id, ("awaiting_review",)):
        raise RunConflict("This run was already resumed by another request.")


def prepare_retry(thread_id: str) -> None:
    """Validate and claim a failed run for resuming from its last checkpoint."""
    store = get_store()
    row = store.get(thread_id)
    if row is None:
        raise RunNotFound(thread_id)
    if row["status"] != "failed":
        raise RunConflict(f"Only failed runs can be retried; this run is {row['status']}.")
    if not (get_graph().get_state(_config(thread_id)).next or ()):
        raise RunConflict("There is no checkpoint to resume from. Start a new run instead.")
    if not store.claim(thread_id, ("failed",)):
        raise RunConflict("This run was already retried by another request.")


def stream_run(thread_id: str) -> Iterator[str]:
    """Start a run. Yields node names as they finish."""
    row = get_store().get(thread_id)
    if row is None:
        raise RunNotFound(thread_id)
    yield from _drive(
        thread_id,
        {"question": row["question"], "run_id": thread_id},
        kind="start",
        trace_inputs={"question": row["question"]},
    )


def stream_resume(thread_id: str, decision: dict[str, Any]) -> Iterator[str]:
    """Resume a paused run with {'decision': 'approve'|'redirect', 'feedback': ...}."""
    yield from _drive(
        thread_id,
        Command(resume=decision),
        kind="resume",
        trace_inputs={"decision": decision.get("decision"), "feedback": decision.get("feedback")},
    )


def stream_retry(thread_id: str) -> Iterator[str]:
    """Continue a failed run from its last checkpoint (input=None means 'carry on')."""
    yield from _drive(thread_id, None, kind="retry")


def fail_run(thread_id: str, message: str) -> None:
    get_store().update(thread_id, status="failed", error=message)


def delete_run(thread_id: str) -> None:
    row = get_store().get(thread_id)
    if row is None:
        raise RunNotFound(thread_id)
    if row["status"] == "running" or is_active(thread_id):
        raise RunConflict("A running run cannot be deleted. Wait for it to finish.")
    get_checkpointer().delete_thread(thread_id)
    get_store().delete(thread_id)


# ---------- internals ----------

def _record_segment(thread_id: str, segment: tracing.Segment) -> None:
    """Called when a segment closes: stores its trace link and token usage."""
    get_store().add_trace(
        thread_id,
        kind=segment.kind,
        trace_id=segment.trace_id,
        url=segment.url,
        status=segment.status,
        tokens_in=segment.tokens_in,
        tokens_out=segment.tokens_out,
    )


def _drive(
    thread_id: str,
    graph_input: Any,
    *,
    kind: str,
    trace_inputs: dict | None = None,
) -> Iterator[str]:
    store = get_store()
    graph = get_graph()
    question = (store.get(thread_id) or {}).get("question", "")
    started = time.monotonic()
    store.update(thread_id, status="running", error=None)

    with tracing.trace_segment(
        kind=kind,
        thread_id=thread_id,
        question=question,
        inputs=trace_inputs,
        on_close=lambda seg: _record_segment(thread_id, seg),
    ) as segment:
        try:
            for chunk in graph.stream(graph_input, config=_config(thread_id), stream_mode="updates"):
                for node in chunk:
                    if node != "__interrupt__":
                        yield node
        except Exception as exc:  # noqa: BLE001 - surfaced to the user via the run row
            message = f"{type(exc).__name__}: {str(exc)[:400]}"
            segment.set_outcome(status="failed", error=message, node_path=_visited(graph, thread_id))
            store.update(
                thread_id,
                status="failed",
                error=message,
                duration_add=time.monotonic() - started,
            )
        else:
            _finalize(thread_id, started, segment)


def _visited(graph, thread_id: str) -> list[str]:
    try:
        return list((graph.get_state(_config(thread_id)).values or {}).get("visited_nodes", []))
    except Exception:  # noqa: BLE001
        return []


def _finalize(thread_id: str, started: float, segment: tracing.Segment) -> None:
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

    segment.set_outcome(
        status=fields["status"],
        node_path=values.get("visited_nodes", []),
        confidence=values.get("confidence"),
        error=fields.get("error"),
    )
    get_store().update(
        thread_id,
        sources=values.get("sources", []),
        visited=values.get("visited_nodes", []),
        duration_add=time.monotonic() - started,
        **fields,
    )