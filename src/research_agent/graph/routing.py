from typing import Literal

from research_agent.graph.state import ResearchState


def route_after_critic(state: ResearchState) -> Literal["human_review", "synthesizer"]:
    """Confidence high -> Synthesizer. Confidence low -> INTERRUPT."""
    return "human_review" if state.get("needs_human") else "synthesizer"


def route_after_human(state: ResearchState) -> Literal["synthesizer", "researcher"]:
    """approve -> Synthesizer, redirect -> Researcher (new search pass)."""
    return "researcher" if state.get("human_decision") == "redirect" else "synthesizer"