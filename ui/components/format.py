from urllib.parse import urlparse


def domain(url: str) -> str:
    return urlparse(url).netloc.removeprefix("www.") or url


def source_md(index: int, source: dict) -> str:
    """One markdown line for a source: `0.91` [1] Title · domain."""
    title = (source.get("title") or domain(source.get("url", ""))).replace("[", "(").replace("]", ")")
    score = float(source.get("score") or 0)
    return f"`{score:.2f}` &nbsp; [{index}] [{title}]({source.get('url', '')}) · {domain(source.get('url', ''))}"
