from types import SimpleNamespace

import pytest

from research_agent.services import runner
from research_agent.services.run_store import RunStore


class FakeGraph:
    def __init__(self, chunks, snapshot, boom=False):
        self.chunks, self.snapshot, self.boom = chunks, snapshot, boom

    def stream(self, *_a, **_k):
        for c in self.chunks:
            yield c
        if self.boom:
            raise RuntimeError("groq down")

    def get_state(self, _config):
        return self.snapshot


class FakeSaver:
    def list(self, _config):
        return iter([1, 2, 3])


@pytest.fixture
def setup(tmp_path, monkeypatch):
    store = RunStore(tmp_path / "runs.db")
    monkeypatch.setattr(runner, "get_store", lambda: store)
    monkeypatch.setattr(runner, "get_checkpointer", lambda: FakeSaver())
    return store


def use_graph(monkeypatch, graph):
    monkeypatch.setattr(runner, "get_graph", lambda: graph)


def test_completed_run_is_stored(setup, monkeypatch):
    snap = SimpleNamespace(next=(), values={
        "final_answer": "Answer [1]", "confidence": 0.86, "sources": [{"url": "u", "title": "t", "score": 0.9}],
        "visited_nodes": ["planner", "researcher", "critic", "synthesizer"],
        "source_evaluations": [{"reasoning": "solid"}],
    })
    use_graph(monkeypatch, FakeGraph([{"planner": {}}, {"critic": {}}], snap))
    tid = runner.create_run("q")
    assert list(runner.stream_run(tid)) == ["planner", "critic"]

    view = runner.get_run_view(tid)
    assert view.status == "completed"
    assert view.final_answer == "Answer [1]"
    assert view.confidence == 0.86 and view.reasoning == "solid"
    assert len(view.sources) == 1


def test_interrupt_leaves_run_awaiting_review(setup, monkeypatch):
    snap = SimpleNamespace(next=("human_review",), values={"confidence": 0.5, "sources": []})
    use_graph(monkeypatch, FakeGraph([{"__interrupt__": ()}], snap))
    tid = runner.create_run("q")
    assert list(runner.stream_run(tid)) == []
    assert runner.get_run_view(tid).status == "awaiting_review"


def test_missing_checkpoint_marks_run_expired(setup, monkeypatch):
    use_graph(monkeypatch, FakeGraph([], SimpleNamespace(next=(), values={})))
    tid = runner.create_run("q")
    setup.update(tid, status="awaiting_review")
    assert runner.get_run_view(tid).status == "expired"


def test_exception_is_recorded_not_raised(setup, monkeypatch):
    use_graph(monkeypatch, FakeGraph([], SimpleNamespace(next=(), values={}), boom=True))
    tid = runner.create_run("q")
    list(runner.stream_run(tid))
    view = runner.get_run_view(tid)
    assert view.status == "failed" and "groq down" in view.error


def test_failed_run_with_pending_node_is_resumable(setup, monkeypatch):
    snap = SimpleNamespace(next=("researcher",), values={"visited_nodes": ["planner"]})
    use_graph(monkeypatch, FakeGraph([], snap, boom=True))
    tid = runner.create_run("q")
    list(runner.stream_run(tid))
    view = runner.get_run_view(tid)
    assert view.status == "failed"
    assert view.resumable is True
    assert view.current_node == "researcher"
    assert view.checkpoint_count == 3