"""Deterministic verification, with hard gates before confidence scoring.

A URL is not proof of truth. Reviewed claim-to-source links remain an editorial
responsibility. Death and bankruptcy require two independent status supports;
subdomains, archive copies and syndicated announcements do not corroborate.
"""
from __future__ import annotations

from dataclasses import dataclass
import re
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from .models import Citation, Status, StatusReport, url_domain

HIGH_SIGNAL_DOMAINS = (
    "sec.gov", "crunchbase.com", "bloomberg.com", "reuters.com", "wsj.com",
    "ft.com", "techcrunch.com", "wikipedia.org", "companieshouse.gov.uk",
    "opencorporates.com", "nytimes.com", "forbes.com", "businesswire.com", "prnewswire.com",
)

@dataclass(frozen=True)
class VerifyConfig:
    min_citations: int = 1
    min_citations_terminal: int = 1
    verify_threshold: float = 0.5
    low_confidence_floor: float = 0.25
    require_successor_for_transition: bool = True


def canonical_source_url(url: str) -> str:
    """Ignore fragments, tracking parameters and archive wrappers."""
    url = url.strip()
    if url_domain(url) == "web.archive.org":
        match = re.search(r"/web/[^/]+/(https?://.*)$", url)
        if match:
            url = match.group(1)
    try:
        parts = urlsplit(url)
        host = (parts.hostname or "").lower().rstrip(".")
        if host.startswith("www."):
            host = host[4:]
        query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True)
                 if not k.lower().startswith("utm_") and k.lower() not in {"fbclid", "gclid", "ref"}]
        return urlunsplit(("https", host, parts.path.rstrip("/"), urlencode(sorted(query)), ""))
    except ValueError:
        return url.lower()


def canonical_publisher(url: str) -> str:
    host = url_domain(canonical_source_url(url))
    if host.endswith(".substack.com") or host.endswith(".wordpress.com"):
        return host
    labels = host.split(".")
    suffixes = {"co.uk", "gov.uk", "org.uk", "com.au", "net.au", "co.nz", "co.jp", "com.br", "co.in"}
    count = 3 if ".".join(labels[-2:]) in suffixes else 2
    publisher = ".".join(labels[-count:])
    # Different wire hosts can reproduce the same issuer's announcement.
    if publisher in {"businesswire.com", "prnewswire.com", "globenewswire.com"}:
        return "press-release-distribution"
    return publisher


def _wellformed_citations(citations: list[Citation]) -> list[Citation]:
    seen = set()
    out = []
    for c in citations:
        if not c.is_well_formed:
            continue
        key = canonical_source_url(c.url)
        if key not in seen:
            seen.add(key)
            out.append(c)
    return out


def independent_supports(citations: list[Citation]) -> int:
    """Connected provenance groups, not a raw URL or hostname count.

    Explicit publisher and origin metadata can merge supports, never split the
    same canonical publisher. Matching substantive titles or verbatim excerpts
    across hosts are conservatively treated as copied evidence.
    """
    groups: list[set[str]] = []
    for c in citations:
        keys = {"host:" + canonical_publisher(c.url)}
        if c.publisher:
            keys.add("publisher:" + c.publisher.strip().casefold())
        if c.evidence_origin:
            keys.add("origin:" + c.evidence_origin.strip().casefold())
        title = " ".join(re.findall(r"\w+", c.title.casefold()))
        snippet = " ".join(re.findall(r"\w+", (c.snippet or "").casefold()))
        if len(title.split()) >= 2:
            keys.add("title:" + title)
        if len(snippet.split()) >= 8:
            keys.add("excerpt:" + snippet)
        overlap = [g for g in groups if g & keys]
        for g in overlap:
            keys.update(g)
            groups.remove(g)
        groups.append(keys)
    return len(groups)


def _distinct_domains(citations: list[Citation]) -> set[str]:
    return {canonical_publisher(c.url) for c in citations}


def verify_report(report: StatusReport, config: VerifyConfig | None = None) -> StatusReport:
    cfg = config or VerifyConfig()
    flags = []
    good = _wellformed_citations(report.citations)
    if len(good) != len(report.citations):
        flags.append(f"dropped {len(report.citations) - len(good)} malformed/duplicate citation(s)")
    report.citations = good
    if report.status is Status.UNKNOWN:
        report.verified = False
        report.verification_score = 0.0
        report.flags = _merge_flags(report.flags, [*flags, "status unknown: not publishable"])
        return report
    needed = cfg.min_citations_terminal if report.status.is_terminal else cfg.min_citations
    if report.status in {Status.DEFUNCT, Status.BANKRUPT}:
        needed = max(2, needed)
    n_supports = independent_supports(good)
    # Status evidence cannot be substituted with episode, roster or unrelated
    # recall citations even when a provider labels the report terminal.
    if report.status.is_terminal:
        relevant = [c for c in good if not re.search(
            r"episode roster|episode database|official pitch|appearance index|product.safety recall|unrelated",
            " ".join([c.title, c.source_type or "", c.snippet or ""]).casefold())]
        n_supports = independent_supports(relevant)
    if len(good) < needed or (report.status.is_terminal and n_supports < needed):
        report.verified = False
        report.verification_score = 0.0
        flags.append(f"insufficient sources: {len(good)} well-formed, {n_supports} independent supports, need >= {needed} for '{report.status.value}'")
        report.flags = _merge_flags(report.flags, flags)
        return report
    domains = _distinct_domains(good)
    score = 0.45
    if n_supports >= 2:
        score += 0.2
    if any(_domain_is_high_signal(url_domain(c.url)) for c in good):
        score += 0.15
    if report.as_of:
        score += 0.1
    if _any_snippet_mentions(report):
        score += 0.05
    score += max(0.0, min(report.confidence, 1.0)) * 0.05
    missing_successor = cfg.require_successor_for_transition and report.status in {
        Status.ACQUIRED, Status.MERGED, Status.RENAMED, Status.DISSOLVED_RECREATED
    } and not (report.successor and report.successor.strip())
    if missing_successor:
        score -= 0.2
        flags.append(f"'{report.status.value}' claim has no successor entity named")
    if report.confidence < cfg.low_confidence_floor:
        flags.append(f"low provider confidence ({report.confidence:.2f} < {cfg.low_confidence_floor})")
    score = max(0.0, min(score, 1.0))
    report.verification_score = round(score, 3)
    report.verified = score >= cfg.verify_threshold and not missing_successor
    if not report.verified and score < cfg.verify_threshold:
        flags.append(f"verification score {score:.2f} below threshold {cfg.verify_threshold}")
    report.flags = _merge_flags(report.flags, flags)
    return report


def _domain_is_high_signal(domain: str) -> bool:
    return any(domain == hs or domain.endswith('.' + hs) for hs in HIGH_SIGNAL_DOMAINS)


def _any_snippet_mentions(report: StatusReport) -> bool:
    names = [report.company.name.lower(), *[a.lower() for a in report.company.aliases]]
    return any(any(n and n in ' '.join(filter(None, [c.title, c.snippet])).lower() for n in names)
               for c in report.citations)


def _merge_flags(existing: list[str], new: list[str]) -> list[str]:
    return list(dict.fromkeys([*existing, *new]))


def verify_all(reports: list[StatusReport], config: VerifyConfig | None = None) -> list[StatusReport]:
    return [verify_report(r, config) for r in reports]
