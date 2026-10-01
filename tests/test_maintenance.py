from datetime import datetime, timedelta, timezone

import pytest

from research_agent.services import maintenance
from research_agent.services.maintenance import cleanup
from research_agent.services.run_store import RunStore

NOW = datetime(2026, 10, 1, tzinfo=timezone.utc)


class FakeSaver:
    def __init__(self):
        self.deleted = []

    def delete_thread(self, tid):
        self.deleted.append(tid)


@pytest.fixture(autouse=True)
def stub_compaction(monkeypatch):
    compacted = []
    monkeypatch.setattr(maintenance, "compact_thread", lambda saver, tid: compacted.append(tid))
    return compacted


@pytest.fixture
def store(tmp_path):
    return RunStore(tmp_path / "runs.db")


def add(store, status, days_old):
    tid = store.create("q")
    store.update(tid, status=status)
    created = (NOW - timedelta(days=days_old)).isoformat(timespec="seconds")
    with store._conn() as conn:
        conn.execute("UPDATE runs SET created_at = ? WHERE thread_id = ?", (created, tid))
    return tid


def test_age_rule_deletes_old_runs_only(store):
    old, fresh = add(store, "completed", 40), add(store, "completed", 1)
    saver = FakeSaver()
    report = cleanup(store, saver, retention_days=30, max_runs=100, compact_after_days=7, now=NOW)
    assert report.deleted == [old]
    assert store.get(old) is None and store.get(fresh) is not None
    assert saver.deleted == [old]


def test_count_rule_drops_oldest_but_never_paused_runs(store):
    paused = add(store, "awaiting_review", 10)  # oldest, but paused
    done_old = add(store, "completed", 5)
    done_new = add(store, "completed", 1)
    report = cleanup(store, FakeSaver(), retention_days=30, max_runs=2, compact_after_days=99, now=NOW)
    assert report.deleted == [done_old]
    assert store.get(paused) is not None and store.get(done_new) is not None


def test_old_completed_runs_are_compacted_not_deleted(store, stub_compaction):
    week_old, recent = add(store, "completed", 10), add(store, "completed", 2)
    report = cleanup(store, FakeSaver(), retention_days=30, max_runs=100, compact_after_days=7, now=NOW)
    assert report.compacted == [week_old]
    assert stub_compaction == [week_old] and not report.deleted