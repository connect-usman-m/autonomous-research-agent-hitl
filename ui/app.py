import os
from pathlib import Path

import streamlit as st
from dotenv import load_dotenv

# Load .env from the project root, regardless of where Streamlit was launched
load_dotenv(Path(__file__).resolve().parents[1] / ".env", override=True)

from components import answer_view, progress, review_card, sidebar  # noqa: E402
from components.styles import inject_css  # noqa: E402
from research_agent.services import maintenance, runner  # noqa: E402

st.set_page_config(page_title="Research agent", page_icon=":material/biotech:", layout="wide")

REQUIRED_ENV = ("GROQ_API_KEY", "GROQ_MODEL", "TAVILY_API_KEY")
EXAMPLES = [
    "What are the major challenges of using AI in healthcare in 2026?",
    "How do solid-state batteries compare with lithium-ion?",
    "What does the EU AI Act require from general-purpose models?",
]


def _set_question(text: str) -> None:
    st.session_state["question_input"] = text


def _queue(thread_id: str, kind: str, decision: dict | None = None, visited: list | None = None) -> None:
    st.session_state["action"] = {
        "thread": thread_id, "kind": kind, "decision": decision, "visited": visited or [],
    }


def _start_new(question: str) -> None:
    thread_id = runner.create_run(question)
    _queue(thread_id, "start")
    st.query_params["thread"] = thread_id
    st.rerun()


def _stepper(placeholder, visited, status: str) -> None:
    placeholder.markdown(progress.stepper_html(progress.step_states(visited, status)), unsafe_allow_html=True)


def render_new_form() -> None:
    st.markdown("## What do you want to research?")
    st.caption("The agent plans searches, gathers sources, scores its own confidence, and asks you when it's unsure.")

    st.caption("Try an example")
    for col, example in zip(st.columns(len(EXAMPLES)), EXAMPLES):
        col.button(example, on_click=_set_question, args=(example,), use_container_width=True, key=f"ex-{example[:12]}")

    with st.form("new_run"):
        question = st.text_area(
            "Research question",
            key="question_input",
            height=110,
            placeholder="Summarize the current evidence on intermittent fasting",
            label_visibility="collapsed",
        )
        submitted = st.form_submit_button("Run research", type="primary")

    if submitted:
        if not question.strip():
            st.error("Enter a research question.")
        else:
            _start_new(question)


def execute(thread_id: str, action: dict) -> None:
    """Run the graph with a live stepper, then rerun to show the stored result."""
    if action["kind"] == "start":
        events, visited = runner.stream_run(thread_id), set()
    elif action["kind"] == "retry":
        events, visited = runner.stream_retry(thread_id), set(action["visited"])
    else:
        events = runner.stream_resume(thread_id, action["decision"])
        # A redirect re-plans from the start; an approve continues from the critic
        visited = set() if action["kind"] == "redirect" else {"planner", "researcher", "critic"}

    slot = st.empty()
    st.caption("Working. This usually takes under a minute.")
    _stepper(slot, visited, "running")
    for node in events:
        visited.add(node)
        _stepper(slot, visited, "running")
    st.rerun()


def render_run(view: runner.RunView) -> None:
    st.subheader(view.question)
    st.markdown(
        progress.stepper_html(progress.step_states(view.visited, view.status)),
        unsafe_allow_html=True,
    )

    if view.langsmith_url and view.status != "completed":
        st.link_button("View trace", view.langsmith_url, icon=":material/monitoring:")
    if view.status == "awaiting_review":
        decision = review_card.render(view)
        if decision:
            _queue(view.thread_id, decision["decision"], decision)
            st.rerun()

    elif view.status == "completed":
        answer_view.render(view)

    elif view.status in ("failed", "expired"):
        if view.status == "expired":
            st.warning("This run's saved state is no longer available, so it can't be resumed.")
        else:
            st.error(view.error or "The run failed.")
            if view.resumable and st.button(
                f"Resume from last checkpoint ({view.current_node})", icon=":material/play_arrow:"
            ):
                _queue(view.thread_id, "retry", visited=view.visited)
                st.rerun()
        if st.button("Run this question again", icon=":material/refresh:"):
            _start_new(view.question)


def main() -> None:
    missing = [key for key in REQUIRED_ENV if not os.environ.get(key)]
    if missing:
        st.error(f"Missing environment variables: {', '.join(missing)}. Add them to your `.env` file.")
        st.stop()

    inject_css()
    maintenance.run_once()  # retention cleanup, once per server process
    thread_id = st.query_params.get("thread")
    sidebar.render(runner.list_runs(), thread_id)

    view = runner.get_run_view(thread_id) if thread_id else None
    if view is None:
        if thread_id:
            st.warning("That run doesn't exist. Start a new one below.")
        render_new_form()
        return

    action = st.session_state.pop("action", None)
    if action and action["thread"] == thread_id:
        st.subheader(view.question)
        execute(thread_id, action)
        return

    if view.status == "running":
        # Nothing is executing it in this session, so the run was cut off
        runner.mark_interrupted(thread_id)
        st.rerun()

    render_run(view)


main()
