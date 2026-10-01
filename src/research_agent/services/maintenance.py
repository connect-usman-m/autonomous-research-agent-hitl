"""Retention: delete old runs, cap total runs, compact finished runs.

Rules (defaults overridable by environment variables):
  1. Runs older than ARA_RETENTION_DAYS (30) are deleted.
  2. Beyond ARA_MAX_RUNS (100), the oldest runs are deleted. Runs waiting for a
     human decision are never removed by this rule.
  3. Completed runs older than ARA_COMPACT_AFTER_DAYS (7) keep only their latest
     checkpoint; the per-node history is no longer needed.

Run manually:  python -m research_agent.services.maintenance
"""

import os
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from functools import lru_cache

from research_agent.services.database import compact_thread, db_path, get_checkpointer
from research_agent.services.runner import get_store


@dataclass
class CleanupReport:
    deleted: list[str] = field(default_factory=list)
    compacted: list[str] = field(default_factory=list)

    def __str__(self) -> str:
        return f"deleted {len(self.deleted)} run(s), compacted {len(self.compacted)} run(s)"


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


def cleanup(
    store=None,
    checkpointer=None,
    *,
    retention_days: int | None = None,
    max_runs: int | None = None,
    compact_after_days: int | None = None,
    now: datetime | None = None,
) -> CleanupReport:
    store = store or get_store()
    checkpointer = checkpointer or get_checkpointer()
    retention_days = _env_int("ARA_RETENTION_DAYS", 30) if retention_days is None else retention_days
    max_runs = _env_int("ARA_MAX_RUNS", 100) if max_runs is None else max_runs
    compact_after_days = (
        _env_int("ARA_COMPACT_AFTER_DAYS", 7) if compact_after_days is None else compact_after_days
    )
    now = now or datetime.now(timezone.utc)

    report = CleanupReport()
    runs = store.list_runs(limit=1_000_000)  # newest first
    created = {r["thread_id"]: datetime.fromisoformat(r["created_at"]) for r in runs}

    def delete(thread_id: str) -> None:
        checkpointer.delete_thread(thread_id)
        store.delete(thread_id)
        report.deleted.append(thread_id)

    # 1. Age rule
    cutoff = now - timedelta(days=retention_days)
    for run in list(runs):
        if created[run["thread_id"]] < cutoff:
            delete(run["thread_id"])
            runs.remove(run)

    # 2. Count rule (oldest first, never touching runs awaiting review)
    excess = len(runs) - max_runs
    for run in list(reversed(runs)):
        if excess <= 0:
            break
        if run["status"] == "awaiting_review":
            continue
        delete(run["thread_id"])
        runs.remove(run)
        excess -= 1

    # 3. Compaction of finished runs
    compact_cutoff = now - timedelta(days=compact_after_days)
    for run in runs:
        if run["status"] == "completed" and created[run["thread_id"]] < compact_cutoff:
            compact_thread(checkpointer, run["thread_id"])
            report.compacted.append(run["thread_id"])

    if report.deleted:
        _vacuum()
    return report


def _vacuum() -> None:
    """Return freed pages to the OS. Best effort: skipped if the file is busy."""
    try:
        conn = sqlite3.connect(db_path(), isolation_level=None, timeout=5)
        try:
            conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            conn.execute("VACUUM")
        finally:
            conn.close()
    except sqlite3.Error:
        pass


@lru_cache(maxsize=1)
def run_once() -> CleanupReport | None:
    """Startup hook: runs at most once per process and never breaks the app."""
    try:
        return cleanup()
    except Exception:  # noqa: BLE001
        return None


if __name__ == "__main__":
    import research_agent  # noqa: F401  (loads .env)

    print(cleanup())