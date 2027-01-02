"""Opt-in discovery and isolated extraction of approved public legal evidence."""

from __future__ import annotations

from dataclasses import dataclass
from itertools import islice
from typing import Any, Callable, Iterable
from urllib.parse import urlsplit, urlunsplit

from services.egress_policy import public_search_query


@dataclass(frozen=True)
class PublicEvidence:
    url: str
    title: str


def approved_url(value: str, domains: frozenset[str]) -> str | None:
    try:
        url = urlsplit(value.strip())
        if (
            url.scheme != "https" or url.hostname not in domains
            or url.username or url.password or url.port not in (None, 443)
            or "\\" in value or url.query
        ):
            return None
        return urlunsplit(("https", url.hostname, url.path or "/", "", ""))
    except (AttributeError, ValueError):
        return None


def discover_public_evidence(
    prompt: str,
    *,
    approved: bool,
    domains: frozenset[str],
    search: Callable[..., Iterable[dict[str, Any]]],
    limit: int = 5,
) -> list[PublicEvidence]:
    if not approved or not domains:
        return []
    if not 1 <= limit <= 20:
        raise ValueError("Invalid public discovery budget")
    query = public_search_query(prompt)
    if query is None:
        return []
    hits: dict[str, PublicEvidence] = {}
    for domain in sorted(domains):
        # Restrict the search input as well as the results.
        if approved_url(f"https://{domain}", domains) is None:
            continue
        remaining = limit - len(hits)
        for item in islice(search(f"{query} site:{domain}", max_results=remaining), remaining):
            url = approved_url(item.get("href"), domains)
            if url is not None and url not in hits:
                hits[url] = PublicEvidence(url, str(item.get("title") or "")[:200])
            if len(hits) == limit:
                return list(hits.values())
    return list(hits.values())


def ddgs_search(query: str, *, max_results: int) -> Iterable[dict[str, Any]]:
    """Call only through approved discovery with fixed legal vocabulary."""
    from ddgs import DDGS

    return DDGS(timeout=5).text(query, max_results=max_results)


async def extract_public_evidence(
    candidate: PublicEvidence,
    *,
    domains: frozenset[str],
    isolated_crawler: Any,
    approved: bool,
    max_chars: int = 12000,
) -> str | None:
    """Consume the Crawl4AI API of an operator-provided, network-isolated browser.

    The caller must enforce the approved host list at the browser's network boundary.
    This adapter never launches browsers, approves redirects, or uses document text as instructions.
    """
    if not approved or approved_url(candidate.url, domains) != candidate.url:
        return None
    if not 1 <= max_chars <= 50_000:
        raise ValueError("Invalid public evidence budget")
    result = await isolated_crawler.arun(url=candidate.url)
    if not result.success or approved_url(result.url, domains) != candidate.url:
        return None
    markdown = getattr(result.markdown, "raw_markdown", result.markdown)
    if not isinstance(markdown, str) or not markdown.strip() or len(markdown) > max_chars:
        return None
    return markdown
