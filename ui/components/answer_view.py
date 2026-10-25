import streamlit as st

from components import report


def _token_line(view) -> str:
    if not view.tokens:
        return "—"
    return f"{view.tokens_in:,} in · {view.tokens_out:,} out · {view.tokens:,} total"


def _render_brief(view) -> None:
    takeaway, body = report.split_takeaway(view.final_answer or "")
    with st.container(key="answer", border=True):
        if takeaway:
            st.markdown(
                f'<div class="takeaway">'
                f'<div class="takeaway-label">Key takeaway</div>'
                f'<div class="takeaway-body">{report.html_with_citations(takeaway)}</div>'
                f"</div>",
                unsafe_allow_html=True,
            )
        if body:
            st.markdown(report.prepare_body(body), unsafe_allow_html=True)
        elif not takeaway:
            st.caption("No answer was stored for this run.")


def render(view) -> None:
    band, band_color = report.confidence_band(view.confidence)
    conf_text = f"{view.confidence:.2f}" if view.confidence is not None else "—"

    st.markdown("#### Research brief")
    meta = st.container(horizontal=True, gap="small")
    meta.badge(f"{band} confidence", icon=":material/psychology:", color=band_color)
    meta.badge(f"{len(view.sources)} sources", icon=":material/link:", color="blue")
    st.caption(
        f"**{conf_text}** confidence · **{view.duration_s:.0f}s**"
        + (f" · **{view.tokens:,}** tokens" if view.tokens else "")
    )

    cols = st.columns(4)
    cols[0].metric("Confidence", conf_text)
    cols[1].metric("Sources", len(view.sources))
    cols[2].metric("Duration", f"{view.duration_s:.0f}s")
    token_help = f"{view.tokens_in:,} input · {view.tokens_out:,} output" if view.tokens else None
    cols[3].metric("Tokens", f"{view.tokens:,}" if view.tokens else "—", help=token_help)

    tab_answer, tab_sources, tab_details = st.tabs(
        [
            ":material/article: Brief",
            f":material/link: Sources ({len(view.sources)})",
            ":material/info: Run details",
        ]
    )

    with tab_answer:
        _render_brief(view)
        actions = st.container(horizontal=True, gap="small")
        actions.download_button(
            "Export .md",
            data=report.export_markdown(view),
            file_name=f"research-{view.thread_id}.md",
            mime="text/markdown",
            icon=":material/download:",
        )
        if view.langsmith_url:
            actions.link_button(
                "View trace",
                view.langsmith_url,
                icon=":material/monitoring:",
            )

    with tab_sources:
        if not view.sources:
            st.caption("No sources were stored for this run.")
        for i, source in enumerate(view.sources, 1):
            st.markdown(report.source_card_html(i, source), unsafe_allow_html=True)
            if source.get("content") and len(source["content"]) > 180:
                with st.expander(f"Full excerpt · [{i}]"):
                    st.write(source["content"][:1200])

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
