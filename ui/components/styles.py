import streamlit as st


def _css(mode: str) -> str:
    dark = mode == "Dark"
    # Palette for custom HTML (hero / stepper / sources) that Streamlit theming doesn't cover.
    if dark:
        hero_bg = "radial-gradient(1200px 220px at 0% 0%, rgba(110, 168, 254, .16), transparent 55%), linear-gradient(180deg, #1a222d 0%, #141b24 100%)"
        hero_border = "rgba(110, 168, 254, .22)"
        hero_title = "#e8eef7"
        hero_sub = "#9aabc2"
        chip_bg = "rgba(110, 168, 254, .14)"
        chip_border = "rgba(110, 168, 254, .28)"
        chip_text = "#c5d7f2"
        arrow = "#6b7c94"
        panel_bg = "#1a222d"
        panel_border = "rgba(232, 238, 247, .10)"
        step_bg = "#151c26"
        step_text = "#b7c5d8"
        step_border = "rgba(232, 238, 247, .14)"
        source_bg = "#1a222d"
        source_border = "rgba(232, 238, 247, .10)"
        score = "#6ea8fe"
        active_text = "#8bbbff"
        active_border = "#6ea8fe"
        active_bg = "rgba(110, 168, 254, .16)"
        done_text, done_bg, done_border, done_dot = "#3dd68c", "rgba(26, 127, 55, .16)", "rgba(61, 214, 140, .35)", "#3dd68c"
        wait_text, fail_text = "#e3b341", "#ff7b72"
        takeaway_bg = "linear-gradient(135deg, rgba(110,168,254,.14), rgba(110,168,254,.05))"
        takeaway_border = "rgba(110, 168, 254, .35)"
        takeaway_label = "#8bbbff"
        cite_bg = "rgba(110, 168, 254, .18)"
        cite_color = "#8bbbff"
        bar_track = "rgba(232, 238, 247, .12)"
        muted = "#9aabc2"
    else:
        hero_bg = "radial-gradient(1200px 220px at 0% 0%, rgba(29, 110, 240, .10), transparent 55%), linear-gradient(180deg, #ffffff 0%, #f8fafc 100%)"
        hero_border = "rgba(29, 110, 240, .14)"
        hero_title = "#152033"
        hero_sub = "#4b5a73"
        chip_bg = "rgba(29, 110, 240, .08)"
        chip_border = "rgba(29, 110, 240, .14)"
        chip_text = "#35507a"
        arrow = "#8a98b0"
        panel_bg = "#ffffff"
        panel_border = "rgba(21, 32, 51, .08)"
        step_bg = "#f8fafc"
        step_text = "#3d4d66"
        step_border = "rgba(128,128,128,.22)"
        source_bg = "#ffffff"
        source_border = "rgba(21, 32, 51, .08)"
        score = "#1d6ef0"
        active_text = "#0b4db8"
        active_border = "#1d6ef0"
        active_bg = "rgba(29, 110, 240, .10)"
        done_text, done_bg, done_border, done_dot = "#146c43", "rgba(26, 127, 55, .08)", "rgba(26, 127, 55, .28)", "#1a7f37"
        wait_text, fail_text = "#8a5b00", "#a1282e"
        takeaway_bg = "linear-gradient(135deg, rgba(29,110,240,.10), rgba(29,110,240,.03))"
        takeaway_border = "rgba(29, 110, 240, .28)"
        takeaway_label = "#1d6ef0"
        cite_bg = "rgba(29, 110, 240, .12)"
        cite_color = "#0b4db8"
        bar_track = "rgba(21, 32, 51, .08)"
        muted = "#5b6b84"

    return f"""
<style>
.block-container {{ max-width: 980px; padding-top: 1.6rem; padding-bottom: 3rem; }}
#MainMenu, footer {{ visibility: hidden; }}
header[data-testid="stHeader"] {{ background: transparent; }}

.hero {{
    margin: 0 0 1.35rem;
    padding: 1.35rem 1.4rem 1.25rem;
    border-radius: 16px;
    border: 1px solid {hero_border};
    background: {hero_bg};
}}
.hero h1 {{
    margin: 0 0 .35rem;
    font-size: 1.85rem;
    letter-spacing: -0.02em;
    color: {hero_title};
}}
.hero p {{
    margin: 0;
    color: {hero_sub};
    font-size: 1.02rem;
    line-height: 1.55;
    max-width: 46rem;
}}
.pipeline {{
    display: flex; flex-wrap: wrap; gap: 8px;
    margin: 1rem 0 0;
}}
.pipeline span {{
    display: inline-flex; align-items: center; gap: 6px;
    padding: 5px 11px; border-radius: 999px;
    font-size: 0.78rem; font-weight: 600; color: {chip_text};
    background: {chip_bg};
    border: 1px solid {chip_border};
}}
.pipeline .arrow {{ color: {arrow}; font-weight: 500; border: none; background: transparent; padding: 0 2px; }}

.stepper {{
    display: flex; flex-wrap: wrap; align-items: center; gap: 8px;
    margin: 4px 0 1.1rem; padding: .85rem 1rem;
    border-radius: 14px;
    border: 1px solid {panel_border};
    background: {panel_bg};
}}
.step {{
    display: inline-flex; align-items: center; gap: 8px;
    padding: 6px 13px; border-radius: 999px; font-size: 0.84rem; font-weight: 500;
    border: 1px solid {step_border}; color: {step_text};
    background: {step_bg};
}}
.step .dot {{ width: 8px; height: 8px; border-radius: 50%; background: rgba(128,128,128,.45); flex: 0 0 auto; }}
.step.pending {{ opacity: .55; }}
.step.skipped {{ opacity: .55; border-style: dashed; }}
.step.done {{ color: {done_text}; background: {done_bg}; border-color: {done_border}; }}
.step.done .dot {{ background: {done_dot}; }}
.step.active {{
    color: {active_text}; border-color: {active_border};
    background: {active_bg}; font-weight: 600;
}}
.step.active .dot {{ background: {active_border}; animation: pulse 1.1s ease-in-out infinite; }}
.step.waiting {{
    color: {wait_text}; border-color: #d99a1c;
    background: rgba(217,154,28,.16); font-weight: 600;
}}
.step.waiting .dot {{ background: #d99a1c; }}
.step.failed {{
    color: {fail_text}; border-color: #d6454a;
    background: rgba(214,69,74,.16); font-weight: 600;
}}
.step.failed .dot {{ background: #d6454a; }}
@keyframes pulse {{ 0%,100% {{ opacity: 1; }} 50% {{ opacity: .35; }} }}

.source-row {{
    display: block;
    padding: .55rem .75rem;
    margin: 0 0 .45rem;
    border-radius: 10px;
    border: 1px solid {source_border};
    background: {source_bg};
    line-height: 1.45;
}}
.source-row .score {{
    font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
    font-size: 0.82rem; color: {score}; font-weight: 600;
}}

.report-header {{ margin-bottom: .35rem; }}

.takeaway {{
    margin: .15rem 0 1.15rem;
    padding: 1rem 1.1rem;
    border-radius: 14px;
    border: 1px solid {takeaway_border};
    background: {takeaway_bg};
}}
.takeaway-label {{
    font-size: 0.72rem;
    font-weight: 700;
    letter-spacing: .06em;
    text-transform: uppercase;
    color: {takeaway_label};
    margin-bottom: .4rem;
}}
.takeaway-body {{
    font-family: Georgia, "Times New Roman", serif;
    font-size: 1.12rem;
    line-height: 1.65;
}}

.st-key-answer {{
    padding: .35rem .2rem 1rem;
}}
.st-key-answer p, .st-key-answer li, .takeaway-body {{
    font-family: Georgia, "Times New Roman", serif;
    font-size: 1.05rem; line-height: 1.75;
}}
.st-key-answer .report-h2 {{
    font-family: inherit;
    font-size: 1.05rem;
    font-weight: 700;
    letter-spacing: -0.01em;
    margin: 1.35rem 0 .55rem;
    padding-bottom: .35rem;
    border-bottom: 1px solid {panel_border};
}}
.st-key-answer .cite, .takeaway-body .cite {{
    display: inline-block;
    padding: 0 .38rem;
    margin: 0 .1rem;
    border-radius: 999px;
    font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
    font-size: 0.78rem;
    font-weight: 700;
    line-height: 1.45;
    vertical-align: .05em;
    background: {cite_bg};
    color: {cite_color};
}}

.source-card {{
    margin: 0 0 .7rem;
    padding: .85rem 1rem;
    border-radius: 12px;
    border: 1px solid {source_border};
    background: {source_bg};
}}
.source-card .src-top {{ display: flex; gap: .75rem; align-items: flex-start; }}
.source-card .src-badge {{
    flex: 0 0 auto;
    min-width: 2rem;
    text-align: center;
    font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
    font-weight: 700;
    font-size: 0.85rem;
    color: {score};
    padding-top: .1rem;
}}
.source-card .src-main {{ flex: 1; min-width: 0; }}
.source-card .src-title {{
    font-weight: 600;
    text-decoration: none;
    line-height: 1.35;
}}
.source-card .src-meta {{
    margin-top: .25rem;
    font-size: 0.8rem;
    color: {muted};
}}
.source-card .src-bar {{
    margin-top: .45rem;
    height: 4px;
    border-radius: 999px;
    background: {bar_track};
    overflow: hidden;
}}
.source-card .src-bar > span {{
    display: block;
    height: 100%;
    border-radius: 999px;
    background: {score};
}}
.source-card .src-excerpt {{
    margin: .65rem 0 0;
    font-size: 0.88rem;
    line-height: 1.5;
    color: {muted};
}}
</style>
"""


def inject_css(mode: str = "Light") -> None:
    st.markdown(_css(mode), unsafe_allow_html=True)


def hero_html(title: str, subtitle: str) -> str:
    steps = ["Plan", "Search", "Critique", "Review", "Answer"]
    chips = []
    for i, label in enumerate(steps):
        chips.append(f"<span>{label}</span>")
        if i < len(steps) - 1:
            chips.append('<span class="arrow">→</span>')
    return (
        f'<div class="hero"><h1>{title}</h1>'
        f"<p>{subtitle}</p>"
        f'<div class="pipeline">{"".join(chips)}</div></div>'
    )
