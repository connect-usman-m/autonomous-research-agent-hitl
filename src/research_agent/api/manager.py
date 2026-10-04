"""Runs research jobs in a bounded thread pool, so POST /run returns immediately."""

import logging
import threading
from concurrent.futures import Future, ThreadPoolExecutor, wait
from typing import Any, Callable, Iterator

from research_agent.services import runner

log = logging.getLogger("research_agent.api")


class RunManager:
    def __init__(self, max_workers: int = 2):
        self._pool = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="research-run")
        self._futures: set[Future] = set()
        self._lock = threading.Lock()

    # Each job drains the runner's generator inside one worker thread, so the
    # tracing and token-counting contexts never cross threads.
    def start(self, run_id: str) -> None:
        self._submit(run_id, runner.stream_run)

    def resume(self, run_id: str, decision: dict[str, Any]) -> None:
        self._submit(run_id, lambda rid: runner.stream_resume(rid, decision))

    def retry(self, run_id: str) -> None:
        self._submit(run_id, runner.stream_retry)

    def _submit(self, run_id: str, make_stream: Callable[[str], Iterator[str]]) -> None:
        runner.mark_active(run_id)
        try:
            future = self._pool.submit(self._run, run_id, make_stream)
        except Exception:
            runner.mark_inactive(run_id)
            raise
        with self._lock:
            self._futures.add(future)
        future.add_done_callback(self._forget)

    def _run(self, run_id: str, make_stream: Callable[[str], Iterator[str]]) -> None:
        try:
            for _ in make_stream(run_id):
                pass
        except Exception as exc:  # noqa: BLE001 - graph errors are already recorded by the runner
            log.exception("Run %s crashed outside the graph", run_id)
            try:
                runner.fail_run(run_id, f"{type(exc).__name__}: {str(exc)[:400]}")
            except Exception:  # noqa: BLE001
                pass
        finally:
            runner.mark_inactive(run_id)

    def _forget(self, future: Future) -> None:
        with self._lock:
            self._futures.discard(future)

    def wait_all(self, timeout: float | None = None) -> None:
        """Block until all submitted jobs finish (used by tests)."""
        with self._lock:
            pending = list(self._futures)
        wait(pending, timeout=timeout)

    def shutdown(self) -> None:
        self._pool.shutdown(wait=False, cancel_futures=True)