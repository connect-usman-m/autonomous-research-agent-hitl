"""Single SQLite file for the whole app: LangGraph checkpoints + run metadata."""

import os
import sqlite3
from functools import lru_cache
from pathlib import Path

from langgraph.checkpoint.sqlite import SqliteSaver

DEFAULT_DB_PATH = "data/ara_database.db"
PROJECT_ROOT = Path(__file__).resolve().parents[3]  # services -> research_agent -> src -> root


def db_path() -> Path:
    """Resolve the database file. Relative paths are anchored to the project root."""
    path = Path(os.environ.get("ARA_DB_PATH", DEFAULT_DB_PATH))
    if not path.is_absolute():
        path = PROJECT_ROOT / path
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


@lru_cache(maxsize=1)
def get_checkpointer() -> SqliteSaver:
    """Process-wide checkpointer. SqliteSaver serialises access with an internal lock,
    so one connection can be shared across Streamlit's threads."""
    conn = sqlite3.connect(db_path(), check_same_thread=False)
    saver = SqliteSaver(conn)
    saver.setup()  # creates the checkpoint tables and enables WAL mode
    return saver


def compact_thread(saver: SqliteSaver, thread_id: str) -> None:
    """Keep only the newest checkpoint (and its writes) of a thread.

    SqliteSaver.prune() is not implemented in langgraph-checkpoint-sqlite, so this
    does the equivalent with SQL. Only use it on finished runs: older checkpoints
    are what a failed or paused run would resume from.
    """
    thread_id = str(thread_id)
    with saver.cursor() as cur:
        cur.execute(
            "SELECT checkpoint_ns, MAX(checkpoint_id) FROM checkpoints "
            "WHERE thread_id = ? GROUP BY checkpoint_ns",
            (thread_id,),
        )
        for namespace, latest in cur.fetchall():
            for table in ("checkpoints", "writes"):
                cur.execute(
                    f"DELETE FROM {table} "
                    "WHERE thread_id = ? AND checkpoint_ns = ? AND checkpoint_id <> ?",
                    (thread_id, namespace, latest),
                )