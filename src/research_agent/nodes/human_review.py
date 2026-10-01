from langgraph.types import interrupt

from research_agent.graph.state import ResearchState


def human_review(state: ResearchState) -> ResearchState:
    """Pause the graph and surface a triage report to the operator.

    Resume with one of:
        {"decision": "approve"}
        {"decision": "redirect", "feedback": "focus on peer-reviewed sources only"}
    """
    evaluations = state.get("source_evaluations", [])
    last_eval = evaluations[-1] if evaluations else {}

    triage = {
        "question": state.get("question"),
        "confidence": state.get("confidence"),
        "sources_found": len(state.get("sources", [])),
        "critic_reasoning": last_eval.get("reasoning", ""),
        "instructions": (
            "Reply with one of:\n"
            "  • {'decision': 'approve'}  — send to Synthesizer\n"
            "  • {'decision': 'redirect', 'feedback': '<your guidance>'}"
            "    — re-run Researcher with your feedback"
        ),
    }

    # Graph pauses here; the operator resumes via Command(resume=...)
    decision_payload = interrupt(triage)

    return {
        **state,
        "human_decision": decision_payload.get("decision", "approve"),
        "human_feedback": decision_payload.get("feedback"),
        "current_node": "human_review",
        "visited_nodes": state.get("visited_nodes", []) + ["human_review"],
    }
