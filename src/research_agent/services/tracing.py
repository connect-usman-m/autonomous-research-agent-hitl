"""LangSmith tracing for research runs.

Every execution segment of a run (start, resume after review, retry after a
failure) becomes one root trace named `research_run`. LangGraph's nodes, the LLM
calls and the traced tools nest under it. All segments of one research run share
the same `thread_id`, so LangSmith's Threads view stitches them into one
end-to-end conversation, even when the server restarted between them.

Tracing is optional: with it off, the app behaves the same, and a tracing failure
never breaks a research run.
"""

import logging
import os
import threading
from contextlib import ExitStack, contextmanager
from datetime import datetime, timezone
from typing import Any, Callable, Iterator, Sequence

from langchain_core.callbacks import get_usage_metadata_callback
from langsmith import tracing_context
from langsmith.run_trees import RunTree

DEFAULT_PROJECT = "autonomous-research-agent"
URL_TIMEOUT_S = 6.0
FAILED_STATUSES = {"failed", "interrupted"}

log = logging.getLogger("research_agent.tracing")


def configure() -> None:
    """Call once at startup, after .env is loaded and before anything is traced."""
    if os.environ.get("LANGSMITH_TRACING", "").lower() != "true":
        return
    if not os.environ.get("LANGSMITH_API_KEY"):
        os.environ["LANGSMITH_TRACING"] = "false"
        print("[tracing] LANGSMITH_TRACING=true but LANGSMITH_API_KEY is missing; tracing disabled.")
        return
    os.environ.setdefault("LANGSMITH_PROJECT", DEFAULT_PROJECT)


def tracing_enabled() -> bool:
    return (
        os.environ.get("LANGSMITH_TRACING", "").lower() == "true"
        and bool(os.environ.get("LANGSMITH_API_KEY"))
    )


class Segment:
    """One execution segment: a root trace plus token accounting."""

    def __init__(self, kind: str, thread_id: str, root: RunTree | None, on_close: Callable | None):
        self.kind = kind
        self.thread_id = thread_id
        self.trace_id: str | None = str(root.id) if root is not None else None
        self.url: str | None = None
        self.status: str | None = None
        self.node_path: list[str] = []
        self.confidence: float | None = None
        self.error: str | None = None
        self._root = root
        self._on_close = on_close
        self._usage = None
        self._closed = False

    # ----- tokens -----
    @property
    def tokens_in(self) -> int:
        return sum(m.get("input_tokens", 0) for m in self._usage_by_model().values())

    @property
    def tokens_out(self) -> int:
        return sum(m.get("output_tokens", 0) for m in self._usage_by_model().values())

    def _usage_by_model(self) -> dict:
        return dict(getattr(self._usage, "usage_metadata", None) or {})

    # ----- outcome -----
    def set_outcome(
        self,
        *,
        status: str,
        node_path: Sequence[str] = (),
        confidence: float | None = None,
        error: str | None = None,
    ) -> None:
        self.status, self.node_path = status, list(node_path)
        self.confidence, self.error = confidence, error

    def _record_exception(self, exc: BaseException) -> None:
        if self.status is not None:
            return
        if isinstance(exc, Exception):
            self.set_outcome(status="failed", error=f"{type(exc).__name__}: {str(exc)[:400]}")
        else:  # GeneratorExit, KeyboardInterrupt: the consumer walked away mid-run
            self.set_outcome(status="interrupted", error="The run was interrupted before it finished.")

    # ----- closing -----
    def _close(self) -> None:
        if self._closed:
            return
        self._closed = True

        status = self.status or "interrupted"
        error = self.error if status in FAILED_STATUSES else None
        if status in FAILED_STATUSES and not error:
            error = "The run was interrupted before it finished."

        if self._root is not None:
            try:
                self._root.end(
                    outputs={
                        "status": status,
                        "node_path": " → ".join(self.node_path),
                        "confidence": self.confidence,
                        "tokens": {
                            "input": self.tokens_in,
                            "output": self.tokens_out,
                            "total": self.tokens_in + self.tokens_out,
                        },
                    },
                    error=error,
                    metadata={
                        "final_status": status,
                        "segment": self.kind,
                        "tokens_total": self.tokens_in + self.tokens_out,
                    },
                )
                self._root.patch()
                self.url = _resolve_url(self._root)
            except Exception:  # noqa: BLE001 - tracing must never break a run
                pass

        if self._on_close is not None:
            try:
                self._on_close(self)
            except Exception:  # noqa: BLE001
                pass


def _resolve_url(root: RunTree) -> str | None:
    """Flush pending uploads and ask LangSmith for the trace URL, within a time limit."""
    found: dict[str, str] = {}

    def work() -> None:
        try:
            root.client.flush()
            found["url"] = root.get_url()
        except Exception as exc:  # noqa: BLE001
            log.warning("Could not upload the trace or resolve its URL: %s: %s", type(exc).__name__, exc)

    worker = threading.Thread(target=work, daemon=True)
    worker.start()
    worker.join(URL_TIMEOUT_S)
    return found.get("url")


def _open_root(kind: str, thread_id: str, question: str, inputs: dict, client: Any) -> RunTree:
    kwargs: dict[str, Any] = {}
    if client is not None:
        kwargs["client"] = client
    root = RunTree(
        name="research_run",
        run_type="chain",
        inputs=inputs,
        project_name=os.environ.get("LANGSMITH_PROJECT") or DEFAULT_PROJECT,
        tags=["research-agent", f"segment:{kind}"],
        extra={
            "metadata": {
                "thread_id": thread_id,  # LangSmith groups traces into a thread by this key
                "run_id": thread_id,
                "question": question,
                "model": os.environ.get("GROQ_MODEL"),
                "started_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "segment": kind,
            }
        },
        **kwargs,
    )
    root.post()
    return root


@contextmanager
def trace_segment(
    *,
    kind: str,
    thread_id: str,
    question: str,
    inputs: dict | None = None,
    on_close: Callable[[Segment], None] | None = None,
    client: Any = None,
) -> Iterator[Segment]:
    """Trace one execution segment and count its tokens.

    Wrap the graph call in this. Call `segment.set_outcome(...)` when the segment
    ends normally; an exception or an abandoned generator is recorded automatically.
    """
    root = None
    if tracing_enabled():
        try:
            root = _open_root(kind, thread_id, question, inputs or {"question": question}, client)
        except Exception as exc:  # noqa: BLE001
            log.warning("Could not start a LangSmith trace: %s: %s", type(exc).__name__, exc)
            root = None

    segment = Segment(kind, thread_id, root, on_close)
    stack = ExitStack()
    try:
        segment._usage = stack.enter_context(get_usage_metadata_callback())
        if root is not None:
            stack.enter_context(tracing_context(parent=root, enabled=True, client=client))
        yield segment
    except BaseException as exc:
        segment._record_exception(exc)
        raise
    finally:
        segment._close()
        try:
            stack.close()
        except Exception as exc:  # noqa: BLE001 - tracing must never break a run
            log.warning("Could not finish the LangSmith trace: %s: %s", type(exc).__name__, exc)