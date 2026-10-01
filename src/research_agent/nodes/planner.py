from langchain_core.messages import HumanMessage, SystemMessage

from research_agent.graph.state import ResearchState
from research_agent.llm.client import llm
from research_agent.nodes.prompts import PLANNER_PROMPT
from research_agent.services.parsing import parse_json_response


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

    response = llm.invoke(
        [
            SystemMessage(content=PLANNER_PROMPT),
            HumanMessage(content=f"Question: {question}"),
        ]
    )
    search_queries = parse_json_response(response.content).get("search_queries", [])

    return {
        **state,
        "search_queries": search_queries,
        "current_node": "planner",
        "visited_nodes": visited,
        "error": None,
    }
