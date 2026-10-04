"""API tests: FastAPI TestClient + a scripted graph. Nothing touches the network."""

from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from langgraph.types import Command

from research_agent.api.app import create_app
from research_agent.api.settings import Settings
from research_agent.services import runner
from research_agent.services.run_store import RunStore

PAUSED = SimpleNamespace(
    next=("human_review",),
    values={
        "confidence": 0.55, "visited_nodes": ["planner", "researcher", "critic"],
        "sources": [{"title": "A", "url": "https://a.com", "score": 0.9, "content": "text"}],
        "source_evaluations": [{"reasoning": "few strong sources"}],
    },
)
DONE = SimpleNamespace(
    next=(),
    values={
        "confidence": 0.55, "final_answer": "The answer [1]",
        "visited_nodes": ["planner", "researcher", "critic", "human_review", "synthesizer"],
        "sources": PAUSED.values["sources"],
        "human_decisions": [{"decision": "approve", "feedback": None, "confidence": 0.55, "at": "t"}],
    },
)
FAILED_AT_RESEARCHER = SimpleNamespace(next=("researcher",), values={"visited_nodes": ["planner"]})


class ScriptedGraph:
    def __init__(self):
        self.snap = SimpleNamespace(next=(), values={})
        self.fail = False
        self.inputs = []

    def stream(self, graph_input, config=None, stream_mode=None):
        self.inputs.append(graph_input)
        if self.fail:
            self.snap = FAILED_AT_RESEARCHER
            raise RuntimeError("groq down")
        if isinstance(graph_input, Command) or graph_input is None:
            self.snap = DONE
            yield {"human_review": {}}
            yield {"synthesizer": {}}
        else:
            self.snap = PAUSED
            yield {"planner": {}}
            yield {"researcher": {}}
            yield {"critic": {}}

    def get_state(self, _config):
        return self.snap


class FakeSaver:
    def __init__(self):
        self.deleted = []

    def list(self, _config):
        return iter([1, 2])

    def delete_thread(self, tid):
        self.deleted.append(tid)


def make_settings(**overrides):
    base = dict(host="127.0.0.1", port=8000, cors_origins=["http://localhost:8501"],
                max_concurrent_runs=2, api_key=None, version="test")
    return Settings(**{**base, **overrides})


@pytest.fixture
def graph(monkeypatch, tmp_path):
    store = RunStore(tmp_path / "runs.db")
    scripted = ScriptedGraph()
    monkeypatch.setattr(runner, "get_store", lambda: store)
    monkeypatch.setattr(runner, "get_graph", lambda: scripted)
    monkeypatch.setattr(runner, "get_checkpointer", lambda: FakeSaver())
    scripted.store = store
    return scripted


def build_client(settings=None, **kw):
    return TestClient(create_app(settings or make_settings(), warm_up=False), **kw)


@pytest.fixture
def client(graph):
    with build_client() as c:
        yield c


def settle(client):
    client.app.state.manager.wait_all(timeout=10)


def start(client, question="What is retrieval augmented generation?"):
    resp = client.post("/run", json={"question": question})
    assert resp.status_code == 202, resp.text
    settle(client)
    return resp.json()["run_id"]


# ---------- health ----------

def test_health_reports_ok(client):
    body = client.get("/health").json()
    assert body == {"status": "ok", "database": "ok", "tracing": False, "active_runs": 0, "version": "test"}


def test_health_is_503_when_the_database_is_down(client, graph, monkeypatch):
    def boom():
        raise RuntimeError("disk gone")
    monkeypatch.setattr(graph.store, "ping", boom)
    resp = client.get("/health")
    assert resp.status_code == 503 and resp.json()["database"] == "error"

def test_the_root_url_redirects_to_the_docs(client):
    resp = client.get("/", follow_redirects=False)
    assert resp.status_code in (302, 307) and resp.headers["location"] == "/docs"

# ---------- POST /run and GET /status ----------

def test_run_returns_202_then_pauses_for_review(client):
    resp = client.post("/run", json={"question": "  What is RAG?  "})
    assert resp.status_code == 202
    body = resp.json()
    assert body["run_id"] == body["thread_id"] and len(body["run_id"]) == 12
    assert body["status_url"] == f"/status/{body['run_id']}"
    settle(client)

    status = client.get(body["status_url"]).json()
    assert status["status"] == "awaiting_review" and status["requires_human_input"] is True
    assert status["question"] == "What is RAG?"  # trimmed
    assert status["visited_nodes"] == ["planner", "researcher", "critic"]
    assert status["current_node"] == "human_review"
    assert status["confidence"] == 0.55 and status["reasoning"] == "few strong sources"
    assert status["sources"][0]["url"] == "https://a.com"


def test_status_of_a_running_run_is_running(client, graph):
    run_id = graph.store.create("q")
    runner.mark_active(run_id)
    try:
        status = client.get(f"/status/{run_id}").json()
        assert status["status"] == "running" and status["requires_human_input"] is False
    finally:
        runner.mark_inactive(run_id)


def test_a_run_row_nobody_is_executing_shows_as_failed(client, graph):
    run_id = graph.store.create("q")  # status 'running' but no worker has it
    status = client.get(f"/status/{run_id}").json()
    assert status["status"] == "failed" and "interrupted" in status["error"]


def test_unknown_and_malformed_ids_are_404(client):
    for bad in ("0123456789ab", "nope", "../../etc"):
        resp = client.get(f"/status/{bad}")
        assert resp.status_code == 404, bad
        assert resp.json()["code"] in ("run_not_found", "not_found")


@pytest.mark.parametrize("question", ["", "  ", "hi", "x" * 2001])
def test_bad_questions_are_422(client, question):
    resp = client.post("/run", json={"question": question})
    assert resp.status_code == 422 and resp.json()["code"] == "validation_error"
    assert resp.json()["detail"].startswith("question")


def test_failed_run_is_a_200_with_the_error(client, graph):
    graph.fail = True
    run_id = start(client)
    resp = client.get(f"/status/{run_id}")
    body = resp.json()
    assert resp.status_code == 200 and body["status"] == "failed"
    assert "groq down" in body["error"] and body["resumable"] is True and body["current_node"] == "researcher"


# ---------- POST /approve ----------

def test_approve_resumes_and_completes(client, graph):
    run_id = start(client)
    resp = client.post(f"/approve/{run_id}", json={"decision": "approve"})
    assert resp.status_code == 202 and resp.json()["status"] == "running"
    settle(client)

    body = client.get(f"/status/{run_id}").json()
    assert body["status"] == "completed" and body["final_answer"] == "The answer [1]"
    assert body["decisions"][0]["decision"] == "approve"
    assert graph.inputs[-1].resume == {"decision": "approve"}


def test_redirect_passes_the_feedback_to_the_graph(client, graph):
    run_id = start(client)
    resp = client.post(f"/approve/{run_id}", json={"decision": "redirect", "feedback": "  peer reviewed only "})
    assert resp.status_code == 202
    settle(client)
    assert graph.inputs[-1].resume == {"decision": "redirect", "feedback": "peer reviewed only"}


def test_redirect_without_feedback_is_422(client):
    run_id = start(client)
    resp = client.post(f"/approve/{run_id}", json={"decision": "redirect"})
    assert resp.status_code == 422 and "feedback" in resp.json()["detail"]


def test_unknown_decision_is_422(client):
    run_id = start(client)
    assert client.post(f"/approve/{run_id}", json={"decision": "maybe"}).status_code == 422


def test_approving_twice_is_a_409(client):
    run_id = start(client)
    assert client.post(f"/approve/{run_id}", json={"decision": "approve"}).status_code == 202
    settle(client)
    second = client.post(f"/approve/{run_id}", json={"decision": "approve"})
    assert second.status_code == 409 and second.json()["code"] == "run_conflict"


def test_two_simultaneous_approvals_cannot_both_win(client, graph):
    run_id = start(client)
    assert graph.store.claim(run_id, ("awaiting_review",)) is True  # request A got there first
    resp = client.post(f"/approve/{run_id}", json={"decision": "approve"})  # request B
    assert resp.status_code == 409


def test_approve_unknown_run_is_404(client):
    assert client.post("/approve/0123456789ab", json={"decision": "approve"}).status_code == 404


def test_approve_a_run_that_is_not_paused_is_409(client, graph):
    run_id = graph.store.create("q")
    graph.store.update(run_id, status="completed")
    assert client.post(f"/approve/{run_id}", json={"decision": "approve"}).status_code == 409


def test_approve_when_the_checkpoint_is_gone_is_409(client, graph):
    run_id = graph.store.create("q")
    graph.store.update(run_id, status="awaiting_review")  # row says paused, graph has no state
    resp = client.post(f"/approve/{run_id}", json={"decision": "approve"})
    assert resp.status_code == 409 and "no longer available" in resp.json()["detail"]


# ---------- retry, list, delete ----------

def test_retry_resumes_a_failed_run(client, graph):
    graph.fail = True
    run_id = start(client)
    graph.fail = False
    assert client.post(f"/retry/{run_id}").status_code == 202
    settle(client)
    assert client.get(f"/status/{run_id}").json()["status"] == "completed"
    assert graph.inputs[-1] is None  # 'carry on from the checkpoint'


def test_retry_of_a_run_that_did_not_fail_is_409(client):
    run_id = start(client)
    assert client.post(f"/retry/{run_id}").status_code == 409


def test_list_runs_newest_first(client):
    first, second = start(client, "first question"), start(client, "second question")
    body = client.get("/runs").json()
    assert [r["run_id"] for r in body] == [second, first]
    assert body[0]["status"] == "awaiting_review"
    assert client.get("/runs?limit=0").status_code == 422


def test_delete_removes_the_run(client):
    run_id = start(client)
    assert client.delete(f"/runs/{run_id}").status_code == 204
    assert client.get(f"/status/{run_id}").status_code == 404
    assert client.delete(f"/runs/{run_id}").status_code == 404


def test_a_running_run_cannot_be_deleted(client, graph):
    run_id = graph.store.create("q")
    runner.mark_active(run_id)
    try:
        assert client.delete(f"/runs/{run_id}").status_code == 409
    finally:
        runner.mark_inactive(run_id)


# ---------- config: CORS and API key ----------

def test_cors_allows_the_configured_origin_only(graph):
    with build_client() as c:
        ok = c.options("/run", headers={"Origin": "http://localhost:8501", "Access-Control-Request-Method": "POST"})
        assert ok.headers["access-control-allow-origin"] == "http://localhost:8501"
        other = c.options("/run", headers={"Origin": "http://evil.example", "Access-Control-Request-Method": "POST"})
        assert "access-control-allow-origin" not in other.headers


def test_wildcard_cors_is_never_enabled(monkeypatch):
    monkeypatch.setenv("API_CORS_ORIGINS", "*, http://localhost:8501")
    assert Settings.from_env().cors_origins == ["http://localhost:8501"]


def test_api_key_protects_everything_except_health(graph):
    with build_client(make_settings(api_key="s3cret")) as c:
        assert c.get("/health").status_code == 200
        assert c.get("/runs").status_code == 401
        assert c.get("/runs", headers={"X-API-Key": "wrong"}).status_code == 401
        assert c.get("/runs", headers={"X-API-Key": "s3cret"}).status_code == 200
        assert c.get("/runs").json()["code"] == "unauthorized"


def test_unexpected_errors_are_a_clean_500(graph, monkeypatch):
    def boom(_q):
        raise RuntimeError("secret internal detail")
    monkeypatch.setattr(runner, "create_run", boom)
    with build_client(raise_server_exceptions=False) as c:
        resp = c.post("/run", json={"question": "valid question"})
    assert resp.status_code == 500
    assert resp.json() == {"code": "internal_error", "detail": "Something went wrong on the server."}


def test_missing_env_stops_the_server_with_a_clear_message(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY")
    with pytest.raises(RuntimeError, match="GROQ_API_KEY"):
        with TestClient(create_app(make_settings(), warm_up=True)):
            pass