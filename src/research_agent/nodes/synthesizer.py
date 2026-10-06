from langchain_core.messages import HumanMessage, SystemMessage

from research_agent.graph.state import ResearchState
from research_agent.llm.client import llm
from research_agent.nodes.prompts import SYNTHESIZER_PROMPT
from research_agent.services.usage import usage_entry


def synthesizer(state: ResearchState) -> ResearchState:
    question = state.get("question", "")
    sources = state.get("sources", [])
    feedback = state.get("human_feedback")

    sources_block = "\n\n".join(
        f"[{i}] {s.get('title', '')}\n{s.get('url', '')}\n{(s.get('content') or '')[:1200]}"
        for i, s in enumerate(sources, 1)
    )
    extra = f"\n\nNote from human reviewer: {feedback}" if feedback else ""

    response = llm.invoke(
        [
            SystemMessage(content=SYNTHESIZER_PROMPT),
            HumanMessage(content=f"Question:\n{question}{extra}\n\nSources:\n\n{sources_block}"),
        ]
    )

    return {
        **state,
        "final_answer": response.content.strip(),
        "token_usage": state.get("token_usage", []) + [usage_entry("synthesizer", response)],
        "current_node": "synthesizer",
        "visited_nodes": state.get("visited_nodes", []) + ["synthesizer"],
        "error": None,
    }