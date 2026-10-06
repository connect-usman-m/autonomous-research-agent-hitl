from typing import Any, TypedDict


class ResearchState(TypedDict, total=False):
    run_id: str
    question: str
    search_queries: list[str]
    sources: list[dict[str, Any]]
    source_evaluations: list[dict[str, Any]]
    confidence: float
    needs_human: bool
    human_decision: str | None
    human_feedback: str | None
    human_decisions: list[dict[str, Any]]
    final_answer: str
    current_node: str
    visited_nodes: list[str]
    error: str | None
    token_usage: list[dict[str, Any]]