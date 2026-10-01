import streamlit as st

from components.format import source_md


def render(view) -> dict | None:
    """Show the review card. Returns the decision payload when the user acts, else None."""
    confidence = min(max(view.confidence or 0.0, 0.0), 1.0)

    with st.container(border=True):
        st.markdown("#### Review needed")
        st.caption("The run is paused and saved. Approve to write the answer, or redirect with guidance.")

        st.progress(confidence, text=f"Confidence {confidence:.2f}")
        if view.reasoning:
            st.markdown(f"**Critic:** {view.reasoning}")

        if view.sources:
            st.caption(f"Top sources ({len(view.sources)} found)")
            for i, source in enumerate(view.sources[:5], 1):
                st.markdown(source_md(i, source), unsafe_allow_html=True)
        else:
            st.warning("No sources were found for this question.")

        feedback = st.text_input(
            "Guidance for a redirect",
            key=f"feedback-{view.thread_id}",
            placeholder="Peer-reviewed studies only",
        )

        approve_col, redirect_col, _ = st.columns([1, 1, 3])
        if approve_col.button("Approve", type="primary", key=f"approve-{view.thread_id}", use_container_width=True):
            return {"decision": "approve"}
        if redirect_col.button("Redirect", key=f"redirect-{view.thread_id}", use_container_width=True):
            if not feedback.strip():
                st.error("Enter guidance so the researcher knows what to change.")
                return None
            return {"decision": "redirect", "feedback": feedback.strip()}
    return None
