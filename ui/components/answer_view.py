import streamlit as st

from components.format import source_md


def _export_markdown(view) -> str:
    lines = [f"# {view.question}", "", view.final_answer, "", "## Sources", ""]
    lines += [f"{i}. [{s.get('title') or s.get('url')}]({s.get('url')})" for i, s in enumerate(view.sources, 1)]
    return "\n".join(lines)


def _token_line(view) -> str:
    if not view.tokens:
        return "—"
    return f"{view.tokens_in:,} in · {view.tokens_out:,} out · {view.tokens:,} total"


def render(view) -> None:
    st.badge("Completed", icon=":material/check_circle:", color="green")

    cols = st.columns(4)
    cols[0].metric("Confidence", f"{view.confidence:.2f}" if view.confidence is not None else "—")
    cols[1].metric("Sources", len(view.sources))
    cols[2].metric("Duration", f"{view.duration_s:.0f}s")
    token_help = f"{view.tokens_in:,} input · {view.tokens_out:,} output" if view.tokens else None
    cols[3].metric("Tokens", f"{view.tokens:,}" if view.tokens else "—", help=token_help)

    tab_answer, tab_sources, tab_details = st.tabs(
        [":material/article: Answer", f":material/link: Sources ({len(view.sources)})", ":material/info: Run details"]
    )

    with tab_answer:
        with st.container(key="answer", border=True):
            st.markdown(view.final_answer)
        left, right, _ = st.columns([1, 1, 3])
        left.download_button(
            "Export .md",
            data=_export_markdown(view),
            file_name=f"research-{view.thread_id}.md",
            mime="text/markdown",
            icon=":material/download:",
            width="stretch",
        )
        if view.langsmith_url:
            right.link_button(
                "View trace",
                view.langsmith_url,
                icon=":material/monitoring:",
                width="stretch",
            )

    with tab_sources:
        if not view.sources:
            st.caption("No sources were stored for this run.")
        for i, source in enumerate(view.sources, 1):
            st.markdown(source_md(i, source), unsafe_allow_html=True)
            if source.get("content"):
                with st.expander("Excerpt"):
                    st.write(source["content"][:700])

    with tab_details:
        st.markdown(
            f"- **Run id:** `{view.thread_id}`\n"
            f"- **Started:** {view.created_at}\n"
            f"- **Current step:** {view.current_node or '—'}\n"
            f"- **Nodes visited:** {' → '.join(view.visited) or '—'}\n"
            f"- **Checkpoint store:** {view.checkpoint_store or '—'}\n"
            f"- **Checkpoints saved:** {view.checkpoint_count if view.checkpoint_count is not None else '—'}\n"
            f"- **Tokens:** {_token_line(view)}"
        )

        if view.token_usage:
            st.caption("Tokens by LLM call")
            for call in view.token_usage:
                st.markdown(f"- **{call['node']}** · {call['input']:,} in · {call['output']:,} out")

        st.caption("LangSmith traces (one per execution segment)")
        if view.traces:
            for trace in view.traces:
                label = f"{trace['kind']} · {trace.get('status') or '—'}"
                if trace.get("url"):
                    st.markdown(f"- [{label}]({trace['url']})")
                else:
                    st.markdown(f"- {label} · `{trace['trace_id']}`")
        else:
            st.markdown("- Tracing was off for this run.")
        if view.decisions:
            st.caption("Human decisions")
            for d in view.decisions:
                feedback = f" — {d['feedback']}" if d.get("feedback") else ""
                st.markdown(f"- `{d['at']}` **{d['decision']}**{feedback}")
