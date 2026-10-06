from typing import Callable

import streamlit as st

_DOT = {
    "completed": ":green[●]",
    "awaiting_review": ":orange[●]",
    "running": ":blue[●]",
    "failed": ":red[●]",
}
ACCENT = "#2f6fed"
PENDING_KEY = "pending_delete"  # the run whose delete is waiting for confirmation

_LIST_CSS = """
<style>
[class*="st-key-run-"] button { justify-content: flex-start; text-align: left; }
[class*="st-key-run-"] button p { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
[class*="st-key-askdel-"] button { padding-left: .35rem; padding-right: .35rem; opacity: .55; }
[class*="st-key-askdel-"] button:hover { opacity: 1; }
</style>
"""


def _highlight_css(run_id: str) -> str:
    """Make the open run stand out in the list: tinted background, border and a left bar."""
    return f"""
<style>
.st-key-run-{run_id} button {{
    background: rgba(47, 111, 237, .16) !important;
    border-color: {ACCENT} !important;
    box-shadow: inset 3px 0 0 {ACCENT};
    font-weight: 600;
}}
</style>
"""


def _select(thread_id: str) -> None:
    st.query_params["thread"] = thread_id


def _new() -> None:
    st.query_params.clear()


def _ask_delete(run_id: str) -> None:
    st.session_state[PENDING_KEY] = run_id


def _cancel_delete() -> None:
    st.session_state.pop(PENDING_KEY, None)


def _confirm_delete(run_id: str, on_delete: Callable[[str], None]) -> None:
    st.session_state.pop(PENDING_KEY, None)
    on_delete(run_id)


def _short(text: str, n: int = 28) -> str:
    text = " ".join(text.split())
    return text if len(text) <= n else text[: n - 1] + "…"


def _run_row(run: dict) -> None:
    run_id = run["thread_id"]
    pick, trash = st.columns([8, 2], gap="small", vertical_alignment="center")
    pick.button(
        f"{_DOT.get(run['status'], ':gray[●]')} {_short(run['question'])}",
        key=f"run-{run_id}",
        use_container_width=True,
        on_click=_select,
        args=(run_id,),
    )
    trash.button(
        ":material/delete:",
        key=f"askdel-{run_id}",
        help="Delete this run",
        use_container_width=True,
        on_click=_ask_delete,
        args=(run_id,),
    )


def _confirm_row(run: dict, on_delete: Callable[[str], None]) -> None:
    run_id = run["thread_id"]
    st.caption(f"Delete “{_short(run['question'], 24)}”?")
    yes, no = st.columns(2, gap="small")
    yes.button(
        "Delete",
        icon=":material/delete:",
        type="primary",
        key=f"del-{run_id}",
        use_container_width=True,
        on_click=_confirm_delete,
        args=(run_id, on_delete),
    )
    no.button("Cancel", key=f"cancel-{run_id}", use_container_width=True, on_click=_cancel_delete)


def render(
    runs: list[dict],
    current: str | None,
    *,
    on_delete: Callable[[str], None],
    tracing_enabled: bool,
) -> None:
    with st.sidebar:
        st.markdown("### Research agent")
        st.button("New research", icon=":material/add:", use_container_width=True, on_click=_new)

        st.caption("History")
        st.markdown(_LIST_CSS + (_highlight_css(current) if current else ""), unsafe_allow_html=True)
        if not runs:
            st.caption("No runs yet.")

        pending = st.session_state.get(PENDING_KEY)
        if pending and pending not in {r["thread_id"] for r in runs}:
            st.session_state.pop(PENDING_KEY, None)  # that run is already gone
            pending = None

        for run in runs:
            if run["thread_id"] == pending:
                _confirm_row(run, on_delete)
            else:
                _run_row(run)

        st.divider()
        if tracing_enabled:
            st.link_button(
                "LangSmith traces",
                "https://smith.langchain.com",
                icon=":material/monitoring:",
                use_container_width=True,
            )
        else:
            st.caption("LangSmith tracing is off on the API server.")