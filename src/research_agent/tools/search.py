import os
from functools import lru_cache
from typing import Any

from tavily import TavilyClient


@lru_cache(maxsize=1)
def get_tavily_client() -> TavilyClient:
    return TavilyClient(api_key=os.environ["TAVILY_API_KEY"])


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
