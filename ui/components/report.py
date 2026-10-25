"""Pure helpers for formatting the research brief. No Streamlit import — easy to test."""

from __future__ import annotations

import html
import re
from urllib.parse import urlparse

_TAKEAWAY_RE = re.compile(
    r"^##\s+Key takeaway\s*\n+(.*?)(?=\n##\s+|\Z)",
    re.IGNORECASE | re.DOTALL | re.MULTILINE,
)
_CITE_RE = re.compile(r"\[(\d+)\]")
_HEADING_RE = re.compile(r"^##\s+(.+)$", re.MULTILINE)


def domain(url: str) -> str:
    return urlparse(url).netloc.removeprefix("www.") or url


def confidence_band(confidence: float | None) -> tuple[str, str]:
    """Return (label, streamlit badge color) for a 0–1 confidence score."""
    if confidence is None:
        return "Unknown", "gray"
    if confidence >= 0.7:
        return "High", "green"
    if confidence >= 0.4:
        return "Medium", "orange"
    return "Low", "red"


def split_takeaway(markdown: str) -> tuple[str | None, str]:
    """Pull out the Key takeaway section; return (takeaway, remaining markdown)."""
    text = (markdown or "").strip()
    if not text:
        return None, ""
    match = _TAKEAWAY_RE.search(text)
    if not match:
        return None, text
    takeaway = match.group(1).strip()
    rest = (text[: match.start()] + text[match.end() :]).strip()
    return takeaway or None, rest


def style_citations(markdown: str) -> str:
    """Wrap [n] citation markers in a span so CSS can style them as pills."""
    return _CITE_RE.sub(r'<span class="cite">[\1]</span>', markdown)


def html_with_citations(text: str) -> str:
    """Escape plain text and style [n] citations — safe for HTML callouts."""
    parts: list[str] = []
    last = 0
    for match in _CITE_RE.finditer(text or ""):
        parts.append(html.escape(text[last : match.start()]))
        parts.append(f'<span class="cite">[{match.group(1)}]</span>')
        last = match.end()
    parts.append(html.escape((text or "")[last:]))
    return "".join(parts).replace("\n", "<br>")


def style_headings(markdown: str) -> str:
    """Turn ## headings into styled HTML headings for the brief layout."""

    def repl(match: re.Match[str]) -> str:
        return f'<h3 class="report-h2">{html.escape(match.group(1).strip())}</h3>'

    return _HEADING_RE.sub(repl, markdown)


def prepare_body(markdown: str) -> str:
    """Citation pills + section heading hooks for the answer body."""
    return style_citations(style_headings(markdown))


def source_card_html(index: int, source: dict, *, excerpt_chars: int = 180) -> str:
    """Rich source card: index badge, score bar, title link, domain, short excerpt."""
    title = (source.get("title") or domain(source.get("url", ""))).replace("[", "(").replace("]", ")")
    title = html.escape(title)
    url = html.escape(source.get("url", "") or "#")
    host = html.escape(domain(source.get("url", "")))
    score = min(max(float(source.get("score") or 0), 0.0), 1.0)
    pct = int(round(score * 100))
    raw = (source.get("content") or "").strip().replace("\n", " ")
    excerpt = html.escape(raw[:excerpt_chars] + ("…" if len(raw) > excerpt_chars else "")) if raw else ""

    excerpt_block = f'<p class="src-excerpt">{excerpt}</p>' if excerpt else ""
    return (
        f'<div class="source-card">'
        f'<div class="src-top">'
        f'<span class="src-badge">[{index}]</span>'
        f'<div class="src-main">'
        f'<a class="src-title" href="{url}" target="_blank" rel="noopener noreferrer">{title}</a>'
        f'<div class="src-meta">{host} · relevance {score:.2f}</div>'
        f'<div class="src-bar"><span style="width:{pct}%"></span></div>'
        f"</div></div>"
        f"{excerpt_block}"
        f"</div>"
    )


def export_markdown(view) -> str:
    """Polished markdown export for download."""
    conf = f"{view.confidence:.2f}" if view.confidence is not None else "—"
    band, _ = confidence_band(view.confidence)
    lines = [
        f"# {view.question}",
        "",
        f"*Research brief · confidence {conf} ({band}) · {len(view.sources)} sources · {view.duration_s:.0f}s*",
        "",
        view.final_answer or "",
        "",
        "## Sources",
        "",
    ]
    for i, source in enumerate(view.sources, 1):
        title = source.get("title") or source.get("url") or "Untitled"
        url = source.get("url") or ""
        score = float(source.get("score") or 0)
        lines.append(f"{i}. [{title}]({url}) · score {score:.2f}")
    lines.append("")
    lines.append(f"*Run id: `{view.thread_id}`*")
    return "\n".join(lines)
