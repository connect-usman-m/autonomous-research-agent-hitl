from research_agent.graph.state import ResearchState
from research_agent.tools.search import search_web


def researcher(state: ResearchState) -> ResearchState:
    visited = state.get("visited_nodes", []) + ["researcher"]
    queries = list(state.get("search_queries", []))

    if not queries:
        return {
            **state,
            "error": "No search queries found.",
            "current_node": "researcher",
            "visited_nodes": visited,
        }

    # On a human "redirect", turn the reviewer's guidance into an extra query
    feedback = state.get("human_feedback")
    if feedback:
        queries.append(f"{state.get('question', '')} {feedback}".strip())

    raw: list[dict] = []
    for query in queries:
        try:
            raw.extend(search_web(query))
        except Exception as e:
            print(f"[researcher] Tavily error for '{query}': {e}")

    # Deduplicate by URL, keep highest score
    seen: dict[str, dict] = {}
    for s in raw:
        url = s["url"]
        if url not in seen or s["score"] > seen[url]["score"]:
            seen[url] = s

    sources = sorted(seen.values(), key=lambda x: x["score"], reverse=True)

    return {
        **state,
        "sources": sources,
        "current_node": "researcher",
        "visited_nodes": visited,
        "error": None,
    }
