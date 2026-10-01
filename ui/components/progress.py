"""Pipeline stepper. Pure functions, no Streamlit import, so they're easy to test."""

STEPS = [
    ("planner", "Planner"),
    ("researcher", "Researcher"),
    ("critic", "Critic"),
    ("human_review", "Human review"),
    ("synthesizer", "Synthesizer"),
]


def step_states(visited: set[str] | list[str], status: str) -> dict[str, str]:
    """Map each step to: done | active | waiting | skipped | failed | pending."""
    visited = set(visited)
    states = {key: ("done" if key in visited else "pending") for key, _ in STEPS}

    if status in ("awaiting_review", "expired"):
        states["human_review"] = "waiting"
        states["synthesizer"] = "pending"
    elif status == "completed":
        states = {key: "done" for key, _ in STEPS}
        if "human_review" not in visited:
            states["human_review"] = "skipped"
    elif status in ("running", "failed"):
        # human_review is conditional, so it never counts as "next up"
        nxt = next((k for k, _ in STEPS if k != "human_review" and k not in visited), None)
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
