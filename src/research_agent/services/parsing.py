import json
import re
from typing import Any


def parse_json_response(text: str) -> dict[str, Any]:
    """Extract a JSON object from an LLM response.

    Handles bare JSON, ```json fenced blocks, and stray text around the object.
    Raises json.JSONDecodeError if nothing parseable is found.
    """
    text = text.strip()

    fenced = re.search(r"```(?:json)?\s*(.*?)```", text, re.DOTALL)
    if fenced:
        text = fenced.group(1).strip()

    start, end = text.find("{"), text.rfind("}")
    if start != -1 and end > start:
        text = text[start : end + 1]

    return json.loads(text)
