"""Real SqliteSaver + the real graph structure, with the LLM/search nodes stubbed."""

import sqlite3

import pytest
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command

from research_agent.graph import builder
from research_agent.graph.builder import build_graph
from research_agent.services.database import compact_thread


def open_saver(path):
    conn = sqlite3.connect(path, check_same_thread=False)
    return SqliteSaver(conn), conn


@pytest.fixture
def stubbed_nodes(monkeypatch):
    calls = {"researcher_fails": False}

    def planner(state):
        return {**state, "search_queries": ["a"], "visited_nodes": ["planner"]}

    def researcher(state):
        if calls["researcher_fails"]:
            raise RuntimeError("tavily down")
        return {**state, "sources": [{"url": "u", "title": "t", "score": 0.5}],
                "visited_nodes": state.get("visited_nodes", []) + ["researcher"]}

    def critic(state):
        # Ask for a human until two decisions exist, to exercise redirect then approve
        needs_human = len(state.get("human_decisions", [])) < 2
        return {**state, "confidence": 0.4, "needs_human": needs_human,
                "visited_nodes": state.get("visited_nodes", []) + ["critic"]}

    def synthesizer(state):
        return {**state, "final_answer": "final answer",
                "visited_nodes": state.get("visited_nodes", []) + ["synthesizer"]}

    monkeypatch.setattr(builder, "planner", planner)
    monkeypatch.setattr(builder, "researcher", researcher)
    monkeypatch.setattr(builder, "critic", critic)
    monkeypatch.setattr(builder, "synthesizer", synthesizer)
    return calls


CFG = {"configurable": {"thread_id": "t1"}}


def run(graph, graph_input):
    return list(graph.stream(graph_input, CFG, stream_mode="updates"))


def test_interrupt_and_decisions_survive_a_restart(tmp_path, stubbed_nodes):
    db = tmp_path / "ckpt.db"

    saver, conn = open_saver(db)
    run(build_graph(saver), {"question": "q"})
    snap = build_graph(saver).get_state(CFG)
    assert snap.next == ("human_review",)
    assert snap.values["confidence"] == 0.4
    conn.close()  # simulate the server going away

    saver, conn = open_saver(db)  # a brand-new process
    graph = build_graph(saver)
    assert graph.get_state(CFG).next == ("human_review",)

    run(graph, Command(resume={"decision": "redirect", "feedback": "peer reviewed only"}))
    assert graph.get_state(CFG).next == ("human_review",)  # critic asked again
    run(graph, Command(resume={"decision": "approve"}))

    final = graph.get_state(CFG)
    assert not final.next
    assert final.values["final_answer"] == "final answer"
    decisions = final.values["human_decisions"]
    assert [d["decision"] for d in decisions] == ["redirect", "approve"]
    assert decisions[0]["feedback"] == "peer reviewed only"
    conn.close()


def test_a_checkpoint_is_saved_per_step(tmp_path, stubbed_nodes):
    saver, conn = open_saver(tmp_path / "ckpt.db")
    graph = build_graph(saver)
    run(graph, {"question": "q"})
    # input + planner + researcher + critic (+ the pause) at minimum
    assert len(list(saver.list(CFG))) >= 4
    conn.close()


def test_failed_run_resumes_from_the_failing_node(tmp_path, stubbed_nodes):
    saver, conn = open_saver(tmp_path / "ckpt.db")
    graph = build_graph(saver)

    stubbed_nodes["researcher_fails"] = True
    with pytest.raises(RuntimeError):
        run(graph, {"question": "q"})
    snap = graph.get_state(CFG)
    assert snap.next == ("researcher",)
    assert snap.values["visited_nodes"] == ["planner"]  # planner's work was kept

    stubbed_nodes["researcher_fails"] = False
    run(graph, None)  # resume from the checkpoint, planner is not re-run
    assert graph.get_state(CFG).next == ("human_review",)
    conn.close()


def finish_run(graph):
    run(graph, {"question": "q"})
    run(graph, Command(resume={"decision": "redirect", "feedback": "x"}))
    run(graph, Command(resume={"decision": "approve"}))


def test_compaction_keeps_the_final_state(tmp_path, stubbed_nodes):
    saver, conn = open_saver(tmp_path / "ckpt.db")
    graph = build_graph(saver)
    finish_run(graph)
    before = graph.get_state(CFG)
    assert len(list(saver.list(CFG))) > 1

    compact_thread(saver, "t1")

    after = graph.get_state(CFG)
    assert len(list(saver.list(CFG))) == 1
    assert after.values == before.values and not after.next
    conn.close()


def test_delete_thread_removes_everything(tmp_path, stubbed_nodes):
    saver, conn = open_saver(tmp_path / "ckpt.db")
    graph = build_graph(saver)
    finish_run(graph)
    saver.delete_thread("t1")
    assert list(saver.list(CFG)) == []
    assert graph.get_state(CFG).values == {}
    conn.close()