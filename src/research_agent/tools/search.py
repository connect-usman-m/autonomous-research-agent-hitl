import os
from functools import lru_cache
from typing import Any

from langsmith import traceable
from tavily import TavilyClient

TRACE_EXCERPT_CHARS = 300


@lru_cache(maxsize=1)
def get_tavily_client() -> TavilyClient:
    return TavilyClient(api_key=os.environ["TAVILY_API_KEY"])


def _trace_outputs(outputs: Any) -> dict:
    """Keep traces small: log each source with a short excerpt, not the full text."""
    sources = outputs.get("output", []) if isinstance(outputs, dict) else outputs
    return {
        "count": len(sources),
        "results": [
            {
                "title": s.get("title"),
                "url": s.get("url"),
                "score": s.get("score"),
                "excerpt": (s.get("content") or "")[:TRACE_EXCERPT_CHARS],
            }
            for s in sources
        ],
    }


@traceable(run_type="tool", name="tavily_search", process_outputs=_trace_outputs)
def search_web(query: str, max_results: int = 5) -> list[dict[str, Any]]:
    """Run one Tavily search and return normalised source dicts."""
    resp = get_tavily_client().search(
        query=query,
        search_depth="advanced",
        max_results=max_results,
        include_answer=False,
    )
    return [
        {
            "title": r.get("title", ""),
            "url": r.get("url", ""),
            "content": r.get("content", ""),
            "score": r.get("score", 0.0),
        }
        for r in resp.get("results", [])
    ]