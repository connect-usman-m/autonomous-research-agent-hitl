from langchain_core.messages import HumanMessage, SystemMessage
from langsmith import traceable

from research_agent.graph.state import ResearchState
from research_agent.llm.client import llm
from research_agent.nodes.prompts import PLANNER_PROMPT, REPLAN_TEMPLATE
from research_agent.services.parsing import parse_json_response
from research_agent.services.usage import usage_entry


@traceable(name="replan", run_type="chain", tags=["replan"])
def record_replan(question: str, feedback: str, previous_queries: list[str], new_queries: list[str]) -> dict:
    """Trace marker: the human redirected, and these are the queries it produced."""
    return {"feedback": feedback, "previous_queries": previous_queries, "new_queries": new_queries}


def planner(state: ResearchState) -> ResearchState:
    visited = state.get("visited_nodes", []) + ["planner"]
    question = state.get("question", "")

    if not question:
        return {
            **state,
            "error": "No question provided.",
            "current_node": "planner",
            "visited_nodes": visited,
        }

    feedback = state.get("human_feedback")
    previous = state.get("search_queries", [])
    replanning = bool(feedback and previous)

    if replanning:
        prompt = REPLAN_TEMPLATE.format(
            question=question,
            previous="\n".join(f"- {q}" for q in previous),
            feedback=feedback,
        )
    else:
        prompt = f"Question: {question}"

    response = llm.invoke([SystemMessage(content=PLANNER_PROMPT), HumanMessage(content=prompt)])
    search_queries = parse_json_response(response.content).get("search_queries", [])

    if replanning:
        record_replan(question, feedback, previous, search_queries)

    return {
        **state,
        "search_queries": search_queries,
        "token_usage": state.get("token_usage", []) + [usage_entry("planner", response)],
        "current_node": "planner",
        "visited_nodes": visited,
        "error": None,
    }