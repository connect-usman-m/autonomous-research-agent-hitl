import pytest

from research_agent.services.run_store import RunStore


@pytest.fixture
def store(tmp_path):
    return RunStore(tmp_path / "runs.db")


def test_create_and_get(store):
    tid = store.create("What is RAG?")
    row = store.get(tid)
    assert row["question"] == "What is RAG?"
    assert row["status"] == "running"
    assert row["sources"] == [] and row["visited"] == []


def test_update_roundtrip_and_duration_accumulates(store):
    tid = store.create("q")
    store.update(tid, status="completed", confidence=0.8, sources=[{"url": "u"}],
                 visited=["planner"], duration_add=2.0)
    store.update(tid, duration_add=3.0)
    row = store.get(tid)
    assert row["status"] == "completed"
    assert row["sources"] == [{"url": "u"}]
    assert row["visited"] == ["planner"]
    assert row["duration_s"] == pytest.approx(5.0)


def test_update_rejects_unknown_columns(store):
    tid = store.create("q")
    with pytest.raises(ValueError):
        store.update(tid, question="x; DROP TABLE runs")


def test_list_is_newest_first(store):
    a, b = store.create("first"), store.create("second")
    assert [r["thread_id"] for r in store.list_runs()] == [b, a]


def test_fail_stale_running(store):
    tid = store.create("q")
    store.fail_stale_running()
    assert store.get(tid)["status"] == "failed"
