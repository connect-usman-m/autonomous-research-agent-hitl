"""Run metadata store (SQLite).

One row per research run. This is the data behind the sidebar history and the
answer view. It is separate from LangGraph's checkpoint tables: checkpoints hold
resumable graph state, this table holds what the UI needs to display.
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

_PLAIN_COLUMNS = {
    "status", "confidence", "reasoning", "final_answer",
    "error", "tokens", "langsmith_url",
}


class RunStore:
    def __init__(self, path: str | os.PathLike | None = None):
        self.path = Path(path) if path else db_path()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._conn() as conn:
            conn.executescript(SCHEMA)

    @contextmanager
    def _conn(self):
        conn = sqlite3.connect(self.path)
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
                (thread_id, question, datetime.now(timezone.utc).isoformat(timespec="seconds")),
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

    def delete(self, thread_id: str) -> None:
        with self._conn() as conn:
            conn.execute("DELETE FROM runs WHERE thread_id = ?", (thread_id,))
    
    def fail_stale_running(self) -> None:
        """Runs still marked 'running' at startup were killed mid-flight."""
        with self._conn() as conn:
            conn.execute(
                "UPDATE runs SET status = 'failed', error = 'Interrupted by a server restart.' "
                "WHERE status = 'running'"
            )

    @staticmethod
    def _decode(row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["sources"] = json.loads(data.pop("sources_json") or "[]")
        data["visited"] = json.loads(data.pop("visited_json") or "[]")
        return data