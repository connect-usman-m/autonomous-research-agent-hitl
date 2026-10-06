"""Token accounting, read straight from each LLM response.

Each LLM node appends one entry to the graph state, so the numbers are saved in the
checkpoint with everything else and do not depend on callbacks or thread contexts.
"""

from typing import Any, Iterable


def usage_entry(node: str, response: Any) -> dict[str, Any]:
    """One entry for one LLM call: {"node", "input", "output", "model"}."""
    meta = getattr(response, "response_metadata", None) or {}
    usage = getattr(response, "usage_metadata", None) or {}

    tokens_in, tokens_out = usage.get("input_tokens"), usage.get("output_tokens")
    if tokens_in is None and tokens_out is None:
        # Older shape: the provider's raw usage block
        raw = meta.get("token_usage") or {}
        tokens_in, tokens_out = raw.get("prompt_tokens"), raw.get("completion_tokens")

    return {
        "node": node,
        "input": int(tokens_in or 0),
        "output": int(tokens_out or 0),
        "model": meta.get("model_name"),
    }


def totals(entries: Iterable[dict[str, Any]]) -> tuple[int, int]:
    """(input_tokens, output_tokens) summed over all entries."""
    entries = list(entries)
    return (
        sum(int(e.get("input") or 0) for e in entries),
        sum(int(e.get("output") or 0) for e in entries),
    )