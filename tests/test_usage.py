import importlib
from types import SimpleNamespace

import pytest
from langchain_core.messages import AIMessage

from research_agent.api.schemas import RunStatus
from research_agent.services import runner
from research_agent.services.run_store import RunStore
from research_agent.services.usage import totals, usage_entry


def test_usage_is_read_from_the_response():
    msg = AIMessage(content="x", usage_metadata={"input_tokens": 120, "output_tokens": 40, "total_tokens": 160},
                    response_metadata={"model_name": "openai/gpt-oss-120b"})
    assert usage_entry("planner", msg) == {"node": "planner", "input": 120, "output": 40, "model": "openai/gpt-oss-120b"}


def test_usage_falls_back_to_the_providers_raw_block():
    msg = AIMessage(content="x", response_metadata={"token_usage": {"prompt_tokens": 7, "completion_tokens": 3}})
    entry = usage_entry("critic", msg)
    assert (entry["input"], entry["output"]) == (7, 3)


def test_a_response_without_usage_counts_as_zero_not_an_error():
    assert usage_entry("critic", AIMessage(content="x")) == {"node": "critic", "input": 0, "output": 0, "model": None}


def test_totals_sum_every_call():
    entries = [{"input": 10, "output": 5}, {"input": 20, "output": 8}, {"input": None, "output": 1}]
    assert totals(entries) == (30, 14)


def test_planner_records_its_tokens_in_the_state(monkeypatch):
    planner_module = importlib.import_module("research_agent.nodes.planner")  # not the re-exported function

    class FakeLLM:
        def invoke(self, messages):
            return AIMessage(content='{"search_queries": ["a"]}',
                             usage_metadata={"input_tokens": 50, "output_tokens": 10, "total_tokens": 60},
                             response_metadata={"model_name": "m"})

    monkeypatch.setattr(planner_module, "llm", FakeLLM())
    first = planner_module.planner({"question": "q"})
    again = planner_module.planner({**first, "human_feedback": "x"})  # a redirect re-plans: one more entry
    assert [e["node"] for e in again["token_usage"]] == ["planner", "planner"]
    assert totals(again["token_usage"]) == (100, 20)


class FakeGraph:
    def __init__(self, values):
        self.snap = SimpleNamespace(next=(), values=values)

    def get_state(self, _config):
        return self.snap


@pytest.fixture
def store(tmp_path, monkeypatch):
    s = RunStore(tmp_path / "runs.db")
    monkeypatch.setattr(runner, "get_store", lambda: s)
    monkeypatch.setattr(runner, "get_checkpointer", lambda: SimpleNamespace(list=lambda c: iter([])))
    return s


def test_run_view_takes_token_totals_from_the_checkpoint(store, monkeypatch):
    usage = [{"node": "planner", "input": 400, "output": 100, "model": "m"},
             {"node": "critic", "input": 500, "output": 120, "model": "m"},
             {"node": "synthesizer", "input": 300, "output": 80, "model": "m"}]
    monkeypatch.setattr(runner, "get_graph", lambda: FakeGraph({"final_answer": "A", "token_usage": usage}))
    tid = runner.create_run("q")
    store.update(tid, status="completed")
    store.add_trace(tid, kind="start", trace_id=None, url=None, status="completed", tokens_in=1, tokens_out=1)  # stale callback numbers

    view = runner.get_run_view(tid)
    assert (view.tokens_in, view.tokens_out, view.tokens) == (1200, 300, 1500)  # the state wins
    assert [c["node"] for c in view.token_usage] == ["planner", "critic", "synthesizer"]

    body = RunStatus.from_view(view)
    assert body.tokens == 1500 and [u.node for u in body.token_usage] == ["planner", "critic", "synthesizer"]


def test_run_view_falls_back_to_the_table_for_older_runs(store, monkeypatch):
    monkeypatch.setattr(runner, "get_graph", lambda: FakeGraph({"final_answer": "A"}))
    tid = runner.create_run("q")
    store.update(tid, status="completed")
    store.add_trace(tid, kind="start", trace_id=None, url=None, status="completed", tokens_in=10, tokens_out=5)
    view = runner.get_run_view(tid)
    assert (view.tokens_in, view.tokens_out, view.tokens) == (10, 5, 15) and view.token_usage == []