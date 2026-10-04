"""Pipeline stepper. Pure functions, no Streamlit import, so they're easy to test."""

STEPS = [
    ("planner", "Planner"),
    ("researcher", "Researcher"),
    ("critic", "Critic"),
    ("human_review", "Human review"),
    ("synthesizer", "Synthesizer"),
]
_KEYS = [key for key, _ in STEPS]


def step_states(
    visited: set[str] | list[str],
    status: str,
    current: str | None = None,
) -> dict[str, str]:
    """Map each step to: done | active | waiting | skipped | failed | pending.

    `current` is the node the run is at (the API reports it). A redirect sends the
    run back to the planner, so for a running or failed run everything before
    `current` counts as done and everything after it as pending, whatever earlier
    passes visited.
    """
    visited = set(visited)
    states = {key: ("done" if key in visited else "pending") for key in _KEYS}

    if status in ("awaiting_review", "expired"):
        states["human_review"] = "waiting"
        states["synthesizer"] = "pending"
    elif status == "completed":
        states = {key: "done" for key in _KEYS}
        if "human_review" not in visited:
            states["human_review"] = "skipped"
    elif status in ("running", "failed"):
        if current in _KEYS:
            at = _KEYS.index(current)
            for i, key in enumerate(_KEYS):
                if i < at:
                    states[key] = "done"
                    if key == "human_review" and "human_review" not in visited:
                        states[key] = "skipped"
                elif i == at:
                    states[key] = "active" if status == "running" else "failed"
                else:
                    states[key] = "pending"
        else:
            # No position known (e.g. the run has not produced a checkpoint yet)
            nxt = next((k for k in _KEYS if k != "human_review" and k not in visited), None)
            if nxt:
                states[nxt] = "active" if status == "running" else "failed"
            if "human_review" in visited:
                states["human_review"] = "done"
    return states


def stepper_html(states: dict[str, str]) -> str:
    parts = []
    for key, label in STEPS:
        state = states[key]
        suffix = " · skipped" if state == "skipped" else ""
        parts.append(f'<span class="step {state}"><span class="dot"></span>{label}{suffix}</span>')
    return '<div class="stepper">' + "".join(parts) + "</div>"