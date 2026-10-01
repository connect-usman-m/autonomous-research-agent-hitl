import streamlit as st

_CSS = """
<style>
.block-container { max-width: 1000px; padding-top: 2.2rem; }
#MainMenu, footer { visibility: hidden; }

.stepper { display: flex; flex-wrap: wrap; gap: 8px; margin: 6px 0 22px; }
.step {
    display: inline-flex; align-items: center; gap: 8px;
    padding: 6px 13px; border-radius: 999px; font-size: 0.85rem;
    border: 1px solid rgba(128,128,128,.28);
}
.step .dot { width: 8px; height: 8px; border-radius: 50%; background: rgba(128,128,128,.5); }
.step.pending { opacity: .55; }
.step.skipped { opacity: .55; border-style: dashed; }
.step.done .dot { background: #2e9e6b; }
.step.active { border-color: #3b82f6; }
.step.active .dot { background: #3b82f6; animation: pulse 1.1s ease-in-out infinite; }
.step.waiting { border-color: #d99a1c; background: rgba(217,154,28,.12); }
.step.waiting .dot { background: #d99a1c; }
.step.failed { border-color: #d6454a; background: rgba(214,69,74,.10); }
.step.failed .dot { background: #d6454a; }
@keyframes pulse { 0%,100% { opacity: 1; } 50% { opacity: .3; } }

.st-key-answer p, .st-key-answer li {
    font-family: Georgia, "Times New Roman", serif;
    font-size: 1.04rem; line-height: 1.75;
}
</style>
"""


def inject_css() -> None:
    st.markdown(_CSS, unsafe_allow_html=True)
