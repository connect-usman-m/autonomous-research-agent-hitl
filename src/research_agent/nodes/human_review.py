from datetime import datetime, timezone

from langgraph.errors import GraphInterrupt
from langgraph.types import interrupt
from langsmith import traceable

from research_agent.graph.state import ResearchState


@traceable(name="human_interrupt", run_type="chain")
def record_interrupt(
    question: str,
    reason: str,
    confidence: float | None,
    sources_found: int,
    visited_nodes: list[str],
) -> dict:
    """Trace marker: the graph paused and is waiting for a human decision."""
    return {
        "question": question,
        "why_approval_is_required": reason,
        "confidence": confidence,
        "sources_found": sources_found,
        "path_so_far": visited_nodes,
    }


@traceable(name="human_decision", run_type="chain")
def record_decision(decision: str, feedback: str | None, confidence: float | None) -> dict:
    """Trace marker: what the human decided after the pause."""
    return {"decision": decision, "feedback": feedback, "confidence_at_review": confidence}


def human_review(state: ResearchState) -> ResearchState:
    """Pause the graph and surface a triage report to the operator.

    Resume with one of:
        {"decision": "approve"}
        {"decision": "redirect", "feedback": "focus on peer-reviewed sources only"}
    """
    evaluations = state.get("source_evaluations", [])
    last_eval = evaluations[-1] if evaluations else {}
    confidence = state.get("confidence")
    reason = last_eval.get("reasoning") or "The critic flagged this result for human review."

    triage = {
        "question": state.get("question"),
        "confidence": confidence,
        "sources_found": len(state.get("sources", [])),
        "critic_reasoning": last_eval.get("reasoning", ""),
        "instructions": (
            "Reply with one of:\n"
            "  • {'decision': 'approve'}  — send to Synthesizer\n"
            "  • {'decision': 'redirect', 'feedback': '<your guidance>'}"
            "    — re-plan the searches using your feedback"
        ),
    }

    # Graph pauses here; the full state is checkpointed until the operator resumes
    try:
        payload = interrupt(triage)
    except GraphInterrupt:
        # Runs only on the pause, never again on resume
        record_interrupt(
            state.get("question", ""),
            reason,
            confidence,
            len(state.get("sources", [])),
            state.get("visited_nodes", []),
        )
        raise

    decision = payload.get("decision", "approve")
    feedback = payload.get("feedback")
    record_decision(decision, feedback, confidence)

    # Append-only audit trail, so a second review doesn't overwrite the first
    decisions = list(state.get("human_decisions", [])) + [
        {
            "decision": decision,
            "feedback": feedback,
            "confidence": confidence,
            "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
    ]

    return {
        **state,
        "human_decision": decision,
        "human_feedback": feedback,
        "human_decisions": decisions,
        "current_node": "human_review",
        "visited_nodes": state.get("visited_nodes", []) + ["human_review"],
    }