from urllib.parse import urlparse


def domain(url: str) -> str:
    return urlparse(url).netloc.removeprefix("www.") or url


def source_md(index: int, source: dict) -> str:
    """One markdown/HTML line for a source, styled as a compact row."""
    title = (source.get("title") or domain(source.get("url", ""))).replace("[", "(").replace("]", ")")
    score = float(source.get("score") or 0)
    url = source.get("url", "")
    host = domain(url)
    return (
        f'<div class="source-row">'
        f'<span class="score">{score:.2f}</span> &nbsp; '
        f"<strong>[{index}]</strong> "
        f'<a href="{url}" target="_blank" rel="noopener noreferrer">{title}</a>'
        f" · {host}"
        f"</div>"
    )
