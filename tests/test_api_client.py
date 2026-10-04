import httpx
import pytest

from ui.api_client import ApiClient, ApiError, ApiUnavailable

STATUS = {
    "run_id": "0123456789ab", "thread_id": "0123456789ab", "question": "q", "status": "awaiting_review",
    "requires_human_input": True, "current_node": "human_review", "visited_nodes": ["planner"],
    "confidence": 0.5, "reasoning": "few sources", "sources": [{"title": "t", "url": "u", "score": 0.9}],
    "created_at": "2026-10-01T00:00:00+00:00", "trace_url": "https://smith.test/x",
    "tokens": 15, "tokens_in": 10, "tokens_out": 5, "checkpoint_store": "SQLite · ara_database.db",
}


def client_with(handler, **kw) -> ApiClient:
    return ApiClient("http://api.test", transport=httpx.MockTransport(handler), **kw)


def test_status_is_mapped_to_the_names_the_ui_uses():
    view = client_with(lambda r: httpx.Response(200, json=STATUS)).get_run("0123456789ab")
    assert view.thread_id == "0123456789ab" and view.visited == ["planner"]
    assert view.langsmith_url == "https://smith.test/x" and view.checkpoint_store.startswith("SQLite")
    assert (view.tokens, view.tokens_in, view.tokens_out) == (15, 10, 5)


def test_unknown_run_is_none_not_an_error():
    client = client_with(lambda r: httpx.Response(404, json={"code": "run_not_found", "detail": "No run"}))
    assert client.get_run("0123456789ab") is None


def test_error_bodies_become_api_errors():
    client = client_with(lambda r: httpx.Response(409, json={"code": "run_conflict", "detail": "Already resumed."}))
    with pytest.raises(ApiError) as exc:
        client.approve("0123456789ab", "approve")
    assert exc.value.status_code == 409 and exc.value.detail == "Already resumed." and exc.value.code == "run_conflict"


def test_a_dead_server_is_api_unavailable():
    def refuse(request):
        raise httpx.ConnectError("refused")
    with pytest.raises(ApiUnavailable):
        client_with(refuse).health()


def test_requests_carry_the_payload_and_api_key():
    seen = {}

    def handler(request):
        seen.update(method=request.method, path=request.url.path, key=request.headers.get("x-api-key"),
                    body=request.content.decode())
        return httpx.Response(202, json={"run_id": "0123456789ab"})

    client = client_with(handler, api_key="s3cret")
    assert client.start_run("What is RAG?") == "0123456789ab"
    assert seen["path"] == "/run" and seen["key"] == "s3cret" and '"What is RAG?"' in seen["body"]

    client.approve("0123456789ab", "redirect", "peer reviewed only")
    assert seen["path"] == "/approve/0123456789ab" and "peer reviewed only" in seen["body"]


def test_list_runs_uses_the_ui_key_names():
    rows = [{"run_id": "a" * 12, "question": "q", "status": "completed", "created_at": "t"}]
    runs = client_with(lambda r: httpx.Response(200, json=rows)).list_runs()
    assert runs == [{"thread_id": "a" * 12, "question": "q", "status": "completed", "created_at": "t"}]