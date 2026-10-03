"""Tracing tests use a stub LangSmith client: nothing leaves the machine."""

import importlib
import sqlite3

import pytest
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command
from langsmith import Client

from research_agent.graph import builder
from research_agent.graph.builder import build_graph
from research_agent.services import tracing
from research_agent.services.run_store import RunStore


class StubClient(Client):
    """Records every run the tracer would upload."""

    def __init__(self):
        super().__init__(api_key="x", auto_batch_tracing=False, api_url="http://127.0.0.1:9")
        self.captured: dict[str, dict] = {}

    def create_run(self, name, inputs, run_type, **kw):
        self.captured[str(kw["id"])] = {
            "name": name, "inputs": inputs, "type": run_type,
            "parent": str(kw["parent_run_id"]) if kw.get("parent_run_id") else None,
            "tags": kw.get("tags") or [], "extra": kw.get("extra") or {},
        }

    def update_run(self, run_id, **kw):
        run = self.captured.setdefault(str(run_id), {})
        run.update({k: v for k, v in kw.items() if k in ("outputs", "error", "extra", "tags")})

    def flush(self):
        pass

    def named(self, name):
        return [r for r in self.captured.values() if r.get("name") == name]

    def parent_name(self, run):
        return self.captured.get(run["parent"], {}).get("name")


class UsageChat(BaseChatModel):
    """A model that reports token usage, like ChatGroq does."""

    @property
    def _llm_type(self):
        return "usage-chat"

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        msg = AIMessage(
            content="hi",
            usage_metadata={"input_tokens": 10, "output_tokens": 5, "total_tokens": 15},
            response_metadata={"model_name": "fake-model"},
        )
        return ChatResult(generations=[ChatGeneration(message=msg)])


@pytest.fixture(autouse=True)
def no_network_url(monkeypatch):
    monkeypatch.setattr(tracing, "_resolve_url", lambda root: f"https://smith.test/r/{root.id}")


@pytest.fixture
def tracing_on(monkeypatch):
    monkeypatch.setenv("LANGSMITH_TRACING", "true")
    monkeypatch.setenv("LANGSMITH_API_KEY", "test-key")
    monkeypatch.setenv("GROQ_MODEL", "test-model")


@pytest.fixture
def stub():
    return StubClient()


@pytest.fixture
def stubbed_nodes(monkeypatch):
    model = UsageChat()

    def planner(state):
        model.invoke("plan")  # one LLM call per planning pass
        return {**state, "search_queries": ["a"], "visited_nodes": state.get("visited_nodes", []) + ["planner"]}

    def researcher(state):
        return {**state, "sources": [{"url": "u", "title": "t", "score": 0.5}],
                "visited_nodes": state.get("visited_nodes", []) + ["researcher"]}

    def critic(state):
        return {**state, "confidence": 0.4, "needs_human": not state.get("human_decisions"),
                "source_evaluations": [{"reasoning": "few strong sources"}],
                "visited_nodes": state.get("visited_nodes", []) + ["critic"]}

    def synthesizer(state):
        return {**state, "final_answer": "done",
                "visited_nodes": state.get("visited_nodes", []) + ["synthesizer"]}

    for name, fn in (("planner", planner), ("researcher", researcher),
                     ("critic", critic), ("synthesizer", synthesizer)):
        monkeypatch.setattr(builder, name, fn)


@pytest.fixture
def graph(tmp_path, stubbed_nodes):
    conn = sqlite3.connect(tmp_path / "c.db", check_same_thread=False)
    yield build_graph(SqliteSaver(conn))
    conn.close()


CFG = {"configurable": {"thread_id": "t1"}}


def segment(stub, graph, graph_input, kind, **kw):
    with tracing.trace_segment(kind=kind, thread_id="t1", question="What is X?", client=stub, **kw) as seg:
        list(graph.stream(graph_input, CFG, stream_mode="updates"))
    return seg


def test_graph_nests_under_a_root_trace_with_run_metadata(tracing_on, stub, graph):
    seg = segment(stub, graph, {"question": "What is X?"}, "start")

    (root,) = stub.named("research_run")
    meta = root["extra"]["metadata"]
    assert meta["thread_id"] == "t1" and meta["run_id"] == "t1"
    assert meta["question"] == "What is X?" and meta["model"] == "test-model"
    assert meta["segment"] == "start" and "started_at" in meta
    assert "segment:start" in root["tags"]

    for node in ("planner", "researcher", "critic", "human_review"):
        assert stub.named(node), node
    assert stub.parent_name(stub.named("planner")[0]) == "LangGraph"
    assert stub.parent_name(stub.named("LangGraph")[0]) == "research_run"
    assert seg.trace_id == next(k for k, v in stub.captured.items() if v is root)


def test_pause_is_recorded_once_and_the_decision_on_resume(tracing_on, stub, graph):
    segment(stub, graph, {"question": "q"}, "start")
    (interrupt,) = stub.named("human_interrupt")
    assert interrupt["outputs"]["why_approval_is_required"] == "few strong sources"
    assert interrupt["outputs"]["confidence"] == 0.4
    assert stub.parent_name(interrupt) == "human_review"
    assert not stub.named("human_decision")

    segment(stub, graph, Command(resume={"decision": "approve", "feedback": None}), "resume")
    (decision,) = stub.named("human_decision")
    assert decision["outputs"]["decision"] == "approve"
    assert len(stub.named("human_interrupt")) == 1  # not logged again on resume


def test_root_outputs_status_and_node_path(tracing_on, stub):
    with tracing.trace_segment(kind="start", thread_id="t2", question="q", client=stub) as seg:
        seg.set_outcome(status="completed", node_path=["planner", "critic"], confidence=0.9)
    (root,) = stub.named("research_run")
    assert root["outputs"]["status"] == "completed"
    assert root["outputs"]["node_path"] == "planner → critic"
    assert root["outputs"]["confidence"] == 0.9
    assert root["extra"]["metadata"]["final_status"] == "completed"
    assert not root.get("error")


def test_tokens_are_counted_across_llm_calls(tracing_on, stub, graph):
    seg = segment(stub, graph, {"question": "q"}, "start")
    assert (seg.tokens_in, seg.tokens_out) == (10, 5)


def test_tokens_are_counted_even_with_tracing_off(stub, graph):
    seg = segment(stub, graph, {"question": "q"}, "start")
    assert seg.trace_id is None and not stub.captured
    assert (seg.tokens_in, seg.tokens_out) == (10, 5)


def test_exceptions_end_the_root_trace_as_an_error(tracing_on, stub):
    with pytest.raises(RuntimeError):
        with tracing.trace_segment(kind="start", thread_id="t3", question="q", client=stub):
            raise RuntimeError("groq down")
    (root,) = stub.named("research_run")
    assert "groq down" in root["error"]
    assert root["outputs"]["status"] == "failed"


def test_abandoned_stream_is_recorded_as_interrupted(tracing_on, stub):
    def stream():
        with tracing.trace_segment(kind="start", thread_id="t4", question="q", client=stub):
            yield "planner"
            yield "researcher"

    gen = stream()
    next(gen)
    gen.close()  # e.g. the page was reloaded mid-run
    (root,) = stub.named("research_run")
    assert root["outputs"]["status"] == "interrupted" and root["error"]


def test_on_close_receives_the_finished_segment(tracing_on, stub):
    seen = []
    with tracing.trace_segment(kind="resume", thread_id="t5", question="q", client=stub,
                               on_close=seen.append) as seg:
        seg.set_outcome(status="completed")
    assert seen and seen[0].url.startswith("https://smith.test/r/")


def test_missing_api_key_disables_tracing(monkeypatch):
    monkeypatch.setenv("LANGSMITH_TRACING", "true")
    monkeypatch.delenv("LANGSMITH_API_KEY", raising=False)
    tracing.configure()
    assert not tracing.tracing_enabled()


# ---------- traced helpers ----------

def test_replan_records_feedback_and_new_queries(tracing_on, stub, monkeypatch):
    planner_module = importlib.import_module("research_agent.nodes.planner")  # not the re-exported function

    class FakeLLM:
        def invoke(self, messages):
            self.prompt = messages[-1].content
            return AIMessage(content='{"search_queries": ["peer reviewed AI diagnosis"]}')

    fake = FakeLLM()
    monkeypatch.setattr(planner_module, "llm", fake)
    state = {"question": "q", "search_queries": ["old query"], "human_feedback": "peer reviewed only"}

    with tracing.trace_segment(kind="resume", thread_id="t6", question="q", client=stub):
        out = planner_module.planner(state)

    assert out["search_queries"] == ["peer reviewed AI diagnosis"]
    assert "old query" in fake.prompt and "peer reviewed only" in fake.prompt
    (replan,) = stub.named("replan")
    assert replan["outputs"]["new_queries"] == ["peer reviewed AI diagnosis"]
    assert "replan" in replan["tags"]


def test_planner_without_feedback_does_not_replan(tracing_on, stub, monkeypatch):
    planner_module = importlib.import_module("research_agent.nodes.planner")  # not the re-exported function

    class FakeLLM:
        def invoke(self, messages):
            return AIMessage(content='{"search_queries": ["x"]}')

    monkeypatch.setattr(planner_module, "llm", FakeLLM())
    with tracing.trace_segment(kind="start", thread_id="t7", question="q", client=stub):
        planner_module.planner({"question": "q"})
    assert not stub.named("replan")


def test_tavily_search_is_traced_with_trimmed_excerpts(tracing_on, stub, monkeypatch):
    from research_agent.tools import search

    class FakeTavily:
        def search(self, **kw):
            return {"results": [{"title": "T", "url": "u", "content": "x" * 5000, "score": 0.9}]}

    monkeypatch.setattr(search, "get_tavily_client", lambda: FakeTavily())
    with tracing.trace_segment(kind="start", thread_id="t8", question="q", client=stub):
        sources = search.search_web("my query")

    assert len(sources[0]["content"]) == 5000  # the agent still gets the full text
    (call,) = stub.named("tavily_search")
    assert call["type"] == "tool" and call["inputs"]["query"] == "my query"
    assert call["outputs"]["count"] == 1
    assert len(call["outputs"]["results"][0]["excerpt"]) == 300


def test_tavily_failure_is_traced_as_an_error(tracing_on, stub, monkeypatch):
    from research_agent.tools import search

    class Boom:
        def search(self, **kw):
            raise ConnectionError("tavily down")

    monkeypatch.setattr(search, "get_tavily_client", lambda: Boom())
    with tracing.trace_segment(kind="start", thread_id="t9", question="q", client=stub):
        with pytest.raises(ConnectionError):
            search.search_web("q")
    assert "tavily down" in stub.named("tavily_search")[0]["error"]


def test_parse_failure_is_traced_with_the_raw_text(tracing_on, stub):
    from research_agent.services.parsing import parse_json_response

    with tracing.trace_segment(kind="start", thread_id="t10", question="q", client=stub):
        with pytest.raises(ValueError):
            parse_json_response("not json at all")
    call = stub.named("parse_json_response")[0]
    assert call["type"] == "parser" and call["inputs"]["text"] == "not json at all" and call["error"]


# ---------- store ----------

def test_add_trace_accumulates_tokens_and_links(tmp_path):
    store = RunStore(tmp_path / "r.db")
    tid = store.create("q")
    store.add_trace(tid, kind="start", trace_id="a", url="https://x/a", status="awaiting_review",
                    tokens_in=10, tokens_out=5)
    store.add_trace(tid, kind="resume", trace_id="b", url=None, status="completed",
                    tokens_in=20, tokens_out=8)
    row = store.get(tid)
    assert (row["tokens_in"], row["tokens_out"], row["tokens"]) == (30, 13, 43)
    assert [t["kind"] for t in row["traces"]] == ["start", "resume"]
    assert row["langsmith_url"] == "https://x/a"  # a missing URL never erases the last good one


def test_old_databases_are_migrated(tmp_path):
    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE runs (thread_id TEXT PRIMARY KEY, question TEXT NOT NULL, status TEXT NOT NULL, "
                 "created_at TEXT NOT NULL, confidence REAL, reasoning TEXT, sources_json TEXT, visited_json TEXT, "
                 "final_answer TEXT, error TEXT, duration_s REAL NOT NULL DEFAULT 0, tokens INTEGER, langsmith_url TEXT)")
    conn.execute("INSERT INTO runs (thread_id, question, status, created_at) VALUES ('old1','q','completed','2026-01-01')")
    conn.commit()
    conn.close()

    store = RunStore(path)
    row = store.get("old1")
    assert row["traces"] == [] and row["tokens_in"] is None
    store.add_trace("old1", kind="start", trace_id="a", url=None, status="completed", tokens_in=1, tokens_out=1)
    assert store.get("old1")["tokens"] == 2