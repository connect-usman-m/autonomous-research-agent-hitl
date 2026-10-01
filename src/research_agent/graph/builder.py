from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, StateGraph

from research_agent.graph.routing import route_after_critic, route_after_human
from research_agent.graph.state import ResearchState
from research_agent.nodes import critic, human_review, planner, researcher, synthesizer


def build_graph(checkpointer=None):
    """Assemble and compile the research graph.

    A checkpointer is required for interrupt/resume. Defaults to in-memory;
    pass a SqliteSaver for persistence across restarts.
    """
    builder = StateGraph(ResearchState)

    builder.add_node("planner", planner)
    builder.add_node("researcher", researcher)
    builder.add_node("critic", critic)
    builder.add_node("human_review", human_review)
    builder.add_node("synthesizer", synthesizer)

    builder.set_entry_point("planner")
    builder.add_edge("planner", "researcher")
    builder.add_edge("researcher", "critic")

    builder.add_conditional_edges(
        "critic",
        route_after_critic,
        {"human_review": "human_review", "synthesizer": "synthesizer"},
    )
    builder.add_conditional_edges(
        "human_review",
        route_after_human,
        {"synthesizer": "synthesizer", "researcher": "researcher"},
    )
    builder.add_edge("synthesizer", END)

    return builder.compile(checkpointer=checkpointer or MemorySaver())