import streamlit as st

from components.format import source_md


def render(view) -> dict | None:
    """Show the review card. Returns the decision payload when the user acts, else None."""
    confidence = min(max(view.confidence or 0.0, 0.0), 1.0)
    level = "high" if confidence >= 0.7 else "medium" if confidence >= 0.4 else "low"
    color = {"high": "green", "medium": "orange", "low": "red"}[level]

    with st.container(border=True):
        title_col, badge_col = st.columns([4, 1], vertical_alignment="center")
        title_col.markdown("#### :material/rate_review: Review needed")
        badge_col.badge("Paused", icon=":material/pause_circle:", color="orange")

        st.caption(
            "The run is saved at this checkpoint. Approve to write the answer, "
            "or redirect with guidance so it re-plans."
        )

        st.progress(confidence, text=f"Confidence {confidence:.2f} · {level}")
        st.badge(f"{level} confidence", icon=":material/psychology:", color=color)

        if view.reasoning:
            with st.container(border=True):
                st.markdown("**Critic reasoning**")
                st.markdown(view.reasoning)

        if view.sources:
            st.markdown(f"**Top sources** · {len(view.sources)} found")
            for i, source in enumerate(view.sources[:5], 1):
                st.markdown(source_md(i, source), unsafe_allow_html=True)
        else:
            st.warning("No sources were found for this question.")

        feedback = st.text_input(
            "Guidance for a redirect",
            key=f"feedback-{view.thread_id}",
            placeholder="Peer-reviewed studies only, prefer 2024–2026 sources",
            help="Required when you redirect. The planner uses this on the next pass.",
        )

        approve_col, redirect_col, _ = st.columns([1, 1, 3])
        if approve_col.button(
            "Approve",
            type="primary",
            key=f"approve-{view.thread_id}",
            icon=":material/check:",
            width="stretch",
        ):
            return {"decision": "approve"}
        if redirect_col.button(
            "Redirect",
            key=f"redirect-{view.thread_id}",
            icon=":material/redo:",
            width="stretch",
        ):
            if not feedback.strip():
                st.error("Enter guidance so the researcher knows what to change.")
                return None
            return {"decision": "redirect", "feedback": feedback.strip()}
    return None
