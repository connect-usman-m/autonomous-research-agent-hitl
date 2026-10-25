import os
from pathlib import Path

import streamlit as st
from dotenv import load_dotenv

# Load .env from the project root, regardless of where Streamlit was launched
load_dotenv(Path(__file__).resolve().parents[1] / ".env", override=True)

from api_client import ApiClient, ApiError, ApiUnavailable, RunView  # noqa: E402
from components import answer_view, progress, review_card, sidebar  # noqa: E402
from components.styles import hero_html, inject_css  # noqa: E402

st.set_page_config(
    page_title="Research agent",
    page_icon=":material/biotech:",
    layout="wide",
    initial_sidebar_state="expanded",
)

API_BASE_URL = os.environ.get("API_BASE_URL", "http://127.0.0.1:8000")
POLL_SECONDS = 1.0
EXAMPLES = [
    "What are the major challenges of using AI in healthcare in 2026?",
    "How do solid-state batteries compare with lithium-ion?",
    "What does the EU AI Act require from general-purpose models?",
]

_STATUS_BADGE = {
    "running": ("Running", "blue", ":material/progress_activity:"),
    "awaiting_review": ("Needs review", "orange", ":material/rate_review:"),
    "completed": ("Completed", "green", ":material/check_circle:"),
    "failed": ("Failed", "red", ":material/error:"),
    "expired": ("Expired", "gray", ":material/schedule:"),
}


@st.cache_resource
def get_client() -> ApiClient:
    return ApiClient(API_BASE_URL, api_key=os.environ.get("API_KEY"))


def _flash(kind: str, message: str) -> None:
    st.session_state["flash"] = (kind, message)


def _set_question(text: str) -> None:
    st.session_state["question_input"] = text


def _delete_run(run_id: str) -> None:
    try:
        get_client().delete(run_id)
    except ApiError as exc:
        if exc.status_code != 404:  # 404 = already deleted (e.g. a double-click), which is fine
            _flash("error", exc.detail)
            return
    if st.query_params.get("thread") == run_id:  # deleting another run keeps the current page
        st.query_params.clear()


def _start_new(question: str) -> None:
    try:
        run_id = get_client().start_run(question)
    except ApiError as exc:
        st.error(exc.detail)
        return
    st.query_params["thread"] = run_id
    st.rerun()


def _act(call, *args) -> None:
    """Run an API action (approve, retry), then refresh. A conflict means someone else got there first."""
    try:
        call(*args)
    except ApiError as exc:
        _flash("warning" if exc.status_code == 409 else "error", exc.detail)
    st.rerun()


def _status_badge(status: str) -> None:
    label, color, icon = _STATUS_BADGE.get(status, (status.title(), "gray", ":material/circle:"))
    st.badge(label, icon=icon, color=color)


def render_new_form() -> None:
    st.markdown(
        hero_html(
            "What do you want to research?",
            "The agent plans searches, gathers sources, scores its own confidence, "
            "and pauses for you when the evidence is thin.",
        ),
        unsafe_allow_html=True,
    )

    st.markdown("**Try an example**")
    for col, example in zip(st.columns(len(EXAMPLES)), EXAMPLES):
        col.button(
            example,
            on_click=_set_question,
            args=(example,),
            width="stretch",
            key=f"ex-{example[:12]}",
        )

    with st.form("new_run", border=True):
        question = st.text_area(
            "Research question",
            key="question_input",
            height=120,
            placeholder="Summarize the current evidence on intermittent fasting",
            label_visibility="collapsed",
        )
        submitted = st.form_submit_button(
            "Run research",
            type="primary",
            icon=":material/play_arrow:",
            width="stretch",
        )

    if submitted:
        if not question.strip():
            st.error("Enter a research question.")
        else:
            _start_new(question)


@st.fragment(run_every=POLL_SECONDS)
def live_run(thread_id: str) -> None:
    """Poll the API while a run executes in the background. Reruns the whole page when it stops."""
    try:
        view = get_client().get_run(thread_id)
    except ApiError:
        st.warning("Lost contact with the API. Retrying…")
        return
    if view is None or view.status != "running":
        st.rerun()
    states = progress.step_states(view.visited, "running", view.current_node)
    st.markdown(progress.stepper_html(states), unsafe_allow_html=True)
    node = view.current_node or "starting"
    st.caption(f":material/hourglass_top: Working on **{node}**. This usually takes under a minute.")


def render_run(view: RunView) -> None:
    head, badge = st.columns([5, 1], vertical_alignment="center")
    head.subheader(view.question)
    with badge:
        _status_badge(view.status)

    if view.status == "running":
        live_run(view.thread_id)
        return

    states = progress.step_states(view.visited, view.status, view.current_node)
    st.markdown(progress.stepper_html(states), unsafe_allow_html=True)

    if view.langsmith_url and view.status != "completed":
        st.link_button("View trace", view.langsmith_url, icon=":material/monitoring:")

    if view.status == "awaiting_review":
        decision = review_card.render(view)
        if decision:
            _act(get_client().approve, view.thread_id, decision["decision"], decision.get("feedback"))

    elif view.status == "completed":
        answer_view.render(view)

    elif view.status in ("failed", "expired"):
        if view.status == "expired":
            st.warning("This run's saved state is no longer available, so it can't be resumed.")
        else:
            st.error(view.error or "The run failed.")
            if view.resumable and st.button(
                f"Resume from last checkpoint ({view.current_node})",
                icon=":material/play_arrow:",
            ):
                _act(get_client().retry, view.thread_id)
        if st.button("Run this question again", icon=":material/refresh:"):
            _start_new(view.question)


def main() -> None:
    client = get_client()
    try:
        health = client.health()
    except ApiError as exc:
        st.error(
            f"{exc.detail} Start it in another terminal with `uv run python -m research_agent.api`, "
            "or set `API_BASE_URL` in `.env`."
        )
        st.stop()

    thread_id = st.query_params.get("thread")

    try:
        runs = client.list_runs()
        view = client.get_run(thread_id) if thread_id else None
    except ApiUnavailable as exc:
        st.error(exc.detail)
        st.stop()
    except ApiError as exc:
        st.error(exc.detail)
        st.stop()

    mode = sidebar.render(
        runs, thread_id, on_delete=_delete_run, tracing_enabled=health.get("tracing", False)
    )
    inject_css(mode)

    if "flash" in st.session_state:
        kind, message = st.session_state.pop("flash")
        getattr(st, kind)(message)

    if view is None:
        if thread_id:
            st.warning("That run doesn't exist. Start a new one below.")
        render_new_form()
        return

    render_run(view)


main()
