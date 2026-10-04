"""Run metadata store (SQLite).

One row per research run. This is the data behind the sidebar history, the answer
view and the REST API. It is separate from LangGraph's checkpoint tables:
checkpoints hold resumable graph state, this table holds what the front ends need
to display, plus the run's lifecycle status.
"""

import json
import os
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from research_agent.services.database import db_path

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    thread_id     TEXT PRIMARY KEY,
    question      TEXT NOT NULL,
    status        TEXT NOT NULL,
    created_at    TEXT NOT NULL,
    confidence    REAL,
    reasoning     TEXT,
    sources_json  TEXT,
    visited_json  TEXT,
    final_answer  TEXT,
    error         TEXT,
    duration_s    REAL NOT NULL DEFAULT 0,
    tokens        INTEGER,
    langsmith_url TEXT
);
"""

# Added after the first release; applied to existing databases by _migrate()
_ADDED_COLUMNS = {
    "tokens_in": "INTEGER",
    "tokens_out": "INTEGER",
    "traces_json": "TEXT",
}

_PLAIN_COLUMNS = {
    "status", "confidence", "reasoning", "final_answer",
    "error", "tokens", "langsmith_url",
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class RunStore:
    def __init__(self, path: str | os.PathLike | None = None):
        self.path = Path(path) if path else db_path()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._conn() as conn:
            conn.executescript(SCHEMA)
            self._migrate(conn)

    @staticmethod
    def _migrate(conn: sqlite3.Connection) -> None:
        existing = {row["name"] for row in conn.execute("PRAGMA table_info(runs)")}
        for column, sql_type in _ADDED_COLUMNS.items():
            if column not in existing:
                conn.execute(f"ALTER TABLE runs ADD COLUMN {column} {sql_type}")

    @contextmanager
    def _conn(self):
        conn = sqlite3.connect(self.path, timeout=10)
        conn.row_factory = sqlite3.Row
        try:
            with conn:  # commit on success, roll back on error
                yield conn
        finally:
            conn.close()

    def create(self, question: str) -> str:
        thread_id = uuid.uuid4().hex[:12]
        with self._conn() as conn:
            conn.execute(
                "INSERT INTO runs (thread_id, question, status, created_at) VALUES (?, ?, 'running', ?)",
                (thread_id, question, _now()),
            )
        return thread_id

    def get(self, thread_id: str) -> dict[str, Any] | None:
        with self._conn() as conn:
            row = conn.execute("SELECT * FROM runs WHERE thread_id = ?", (thread_id,)).fetchone()
        return self._decode(row) if row else None

    def list_runs(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT thread_id, question, status, created_at FROM runs "
                "ORDER BY created_at DESC, rowid DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]

    def update(
        self,
        thread_id: str,
        *,
        sources: list[dict] | None = None,
        visited: list[str] | None = None,
        duration_add: float = 0.0,
        **fields: Any,
    ) -> None:
        unknown = set(fields) - _PLAIN_COLUMNS
        if unknown:
            raise ValueError(f"Unknown run fields: {sorted(unknown)}")

        sets = [f"{k} = ?" for k in fields]
        values: list[Any] = list(fields.values())
        if sources is not None:
            sets.append("sources_json = ?")
            values.append(json.dumps(sources))
        if visited is not None:
            sets.append("visited_json = ?")
            values.append(json.dumps(visited))
        if duration_add:
            sets.append("duration_s = duration_s + ?")
            values.append(duration_add)
        if not sets:
            return

        with self._conn() as conn:
            conn.execute(f"UPDATE runs SET {', '.join(sets)} WHERE thread_id = ?", (*values, thread_id))

    # ---------- lifecycle ----------

    def claim(self, thread_id: str, expected: tuple[str, ...], new_status: str = "running") -> bool:
        """Atomically move a run from one of the expected statuses to a new one.

        Returns False if the run was not in an expected status, so two callers
        (a double-click on Approve, two browser tabs, an API client) can never
        both take the same run.
        """
        marks = ",".join("?" * len(expected))
        with self._conn() as conn:
            cursor = conn.execute(
                f"UPDATE runs SET status = ?, error = NULL WHERE thread_id = ? AND status IN ({marks})",
                (new_status, thread_id, *expected),
            )
            return cursor.rowcount == 1

    def fail_stale_running(self) -> None:
        """At startup, any run still marked 'running' lost its process. Only one
        process executes graphs, so none of them can still be alive."""
        with self._conn() as conn:
            conn.execute(
                "UPDATE runs SET status = 'failed', error = 'Interrupted by a server restart.' "
                "WHERE status = 'running'"
            )

    def ping(self) -> None:
        """Raises if the database can't be queried (used by the health check)."""
        with self._conn() as conn:
            conn.execute("SELECT 1").fetchone()

    # ---------- traces ----------

    def add_trace(
        self,
        thread_id: str,
        *,
        kind: str,
        trace_id: str | None,
        url: str | None,
        status: str | None,
        tokens_in: int = 0,
        tokens_out: int = 0,
    ) -> None:
        """Record one execution segment: its trace link and its token usage."""
        if not trace_id and not (tokens_in or tokens_out):
            return
        with self._conn() as conn:
            row = conn.execute(
                "SELECT traces_json, tokens_in, tokens_out FROM runs WHERE thread_id = ?", (thread_id,)
            ).fetchone()
            if row is None:
                return

            traces = json.loads(row["traces_json"] or "[]")
            if trace_id:
                traces.append(
                    {"kind": kind, "trace_id": trace_id, "url": url, "status": status, "at": _now()}
                )
            total_in = (row["tokens_in"] or 0) + tokens_in
            total_out = (row["tokens_out"] or 0) + tokens_out

            conn.execute(
                "UPDATE runs SET traces_json = ?, tokens_in = ?, tokens_out = ?, tokens = ?, "
                "langsmith_url = COALESCE(?, langsmith_url) WHERE thread_id = ?",
                (json.dumps(traces), total_in, total_out, total_in + total_out, url, thread_id),
            )

    def delete(self, thread_id: str) -> None:
        with self._conn() as conn:
            conn.execute("DELETE FROM runs WHERE thread_id = ?", (thread_id,))

    @staticmethod
    def _decode(row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["sources"] = json.loads(data.pop("sources_json") or "[]")
        data["visited"] = json.loads(data.pop("visited_json") or "[]")
        data["traces"] = json.loads(data.pop("traces_json") or "[]")
        return data