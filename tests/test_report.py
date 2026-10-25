from types import SimpleNamespace

from ui.components.report import (
    confidence_band,
    export_markdown,
    html_with_citations,
    prepare_body,
    source_card_html,
    split_takeaway,
)


SAMPLE = """## Key takeaway
GPAI providers face transparency duties [1].

## Key findings
Providers must disclose training data summaries [2].

## Nuance and caveats
Guidance is still evolving [1].

## Conclusion
Compliance work should start now [2].
"""


def test_split_takeaway_extracts_and_leaves_the_rest():
    takeaway, rest = split_takeaway(SAMPLE)
    assert takeaway == "GPAI providers face transparency duties [1]."
    assert takeaway not in rest
    assert "## Key findings" in rest
    assert "## Conclusion" in rest


def test_split_takeaway_is_a_no_op_for_legacy_answers():
    takeaway, rest = split_takeaway("Just a plain paragraph [1].")
    assert takeaway is None and rest.startswith("Just a plain")


def test_confidence_bands():
    assert confidence_band(0.82) == ("High", "green")
    assert confidence_band(0.55) == ("Medium", "orange")
    assert confidence_band(0.2) == ("Low", "red")
    assert confidence_band(None)[0] == "Unknown"


def test_citations_and_headings_are_styled():
    body = prepare_body("## Key findings\nClaim [3] holds.")
    assert '<h3 class="report-h2">Key findings</h3>' in body
    assert '<span class="cite">[3]</span>' in body


def test_html_with_citations_escapes_markup():
    out = html_with_citations('Risk <script> [1]')
    assert "&lt;script&gt;" in out
    assert '<span class="cite">[1]</span>' in out


def test_source_card_includes_score_bar_and_badge():
    html = source_card_html(2, {"title": "EU Act", "url": "https://example.com/a", "score": 0.91, "content": "hello"})
    assert "[2]" in html and "width:91%" in html and "example.com" in html


def test_export_markdown_has_header_and_sources():
    view = SimpleNamespace(
        question="Q?",
        confidence=0.8,
        sources=[{"title": "T", "url": "https://x.test", "score": 0.9}],
        duration_s=12.0,
        final_answer="## Key takeaway\nDone [1].",
        thread_id="abc123",
    )
    md = export_markdown(view)
    assert md.startswith("# Q?")
    assert "confidence 0.80 (High)" in md
    assert "[T](https://x.test)" in md
    assert "abc123" in md
