from typing import Callable

import streamlit as st

_DOT = {
    "completed": ":green[●]",
    "awaiting_review": ":orange[●]",
    "running": ":blue[●]",
    "failed": ":red[●]",
}


def _select(thread_id: str) -> None:
    st.query_params["thread"] = thread_id


def _new() -> None:
    st.query_params.clear()


def _short(text: str, n: int = 30) -> str:
    text = " ".join(text.split())
    return text if len(text) <= n else text[: n - 1] + "…"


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
        if not runs:
            st.caption("No runs yet.")
        for run in runs:
            marker = "› " if run["thread_id"] == current else ""
            st.button(
                f"{_DOT.get(run['status'], ':gray[●]')} {marker}{_short(run['question'])}",
                key=f"run-{run['thread_id']}",
                use_container_width=True,
                on_click=_select,
                args=(run["thread_id"],),
            )

        if current:
            with st.popover("Delete this run", icon=":material/delete:", use_container_width=True):
                st.caption("This removes the run and its saved checkpoints.")
                st.button("Confirm delete", key=f"del-{current}", on_click=on_delete, args=(current,))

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