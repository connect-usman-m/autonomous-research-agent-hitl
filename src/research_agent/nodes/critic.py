from langchain_core.messages import HumanMessage, SystemMessage

from research_agent.graph.state import ResearchState
from research_agent.llm.client import llm
from research_agent.nodes.prompts import CRITIC_PROMPT
from research_agent.services.parsing import parse_json_response
from research_agent.services.usage import usage_entry


def critic(state: ResearchState) -> ResearchState:
    visited = state.get("visited_nodes", []) + ["critic"]
    question = state.get("question", "")
    sources = state.get("sources", [])

    if not sources:
        return {
            **state,
            "confidence": 0.0,
            "needs_human": True,
            "current_node": "critic",
            "visited_nodes": visited,
        }

    formatted = "\n\n".join(
        f"[{i}] Title: {s.get('title', 'N/A')}\n"
        f"    URL:   {s.get('url', 'N/A')}\n"
        f"    Score: {s.get('score', 0):.2f}\n"
        f"    Content: {(s.get('content') or '')[:800]}"
        for i, s in enumerate(sources, 1)
    )

    response = llm.invoke(
        [
            SystemMessage(content=CRITIC_PROMPT),
            HumanMessage(
                content=f"Question:\n{question}\n\nSources ({len(sources)}):\n\n{formatted}"
            ),
        ]
    )

    parsed = parse_json_response(response.content)
    confidence = float(parsed.get("confidence", 0.0))
    needs_human = bool(parsed.get("needs_human", True))
    reasoning = parsed.get("reasoning", "")

    # Hard override
    if len(sources) < 2:
        needs_human = True
        confidence = min(confidence, 0.5)

    return {
        **state,
        "confidence": confidence,
        "needs_human": needs_human,
        "source_evaluations": state.get("source_evaluations", [])
        + [
            {
                "confidence": confidence,
                "needs_human": needs_human,
                "reasoning": reasoning,
                "sources_evaluated": len(sources),
            }
        ],
        "token_usage": state.get("token_usage", []) + [usage_entry("critic", response)],
        "current_node": "critic",
        "visited_nodes": visited,
        "error": None,
    }