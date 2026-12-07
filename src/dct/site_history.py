"""Publication history derived from dated, reviewed evidence, not build time."""
from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timezone
from email.utils import format_datetime
from hashlib import sha256
from typing import Any, Iterable
from xml.etree import ElementTree as ET

from .models import Citation, Company, Status, StatusReport, is_http_url
from .records import normalize_identity, record_to_payload
from .verify import verify_report


def full_date(value: Any) -> str:
    """Only a real calendar date can order review snapshots."""
    if not isinstance(value, str) or len(value) != 10:
        return ""
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError:
        return ""


def source_views(report: StatusReport, detail: dict | None = None) -> list[dict]:
    """Attach actual dossier access dates and excerpts to verified citations."""
    by_url = {s.get("url"): s for s in (detail or {}).get("sources", [])}
    views = []
    for citation in report.citations:
        if not is_http_url(citation.url):
            continue
        source = by_url.get(citation.url, {})
        # December companion dossiers store verbatim excerpts in the schema's
        # notes slot. Earlier batches used the same slot for editorial notes.
        excerpt = (source.get('quote_snippet') or source.get('snippet') or
                   (source.get('notes') if detail and detail.get('_verbatim_notes') else '') or '')
        views.append({
            "id": source.get("id", ""), "title": citation.title,
            "url": citation.url, "accessed": source.get("accessed") or "",
            "snippet": excerpt,
            "notes": "" if excerpt and detail and detail.get("_verbatim_notes") else source.get("notes") or citation.snippet or "",
        })
    return views


def reviewed_history(records: Iterable[dict], published: Iterable[StatusReport]) -> tuple[list[dict], list[dict]]:
    """Compare successive reviewed snapshots for currently public companies.

    Unverified snapshots and conflicting statuses on the same date break the
    comparison chain. No transition can bridge an unresolved observation.
    Snapshot dates describe review observations, never the event's exact date.
    """
    records = list(records)
    public = {normalize_identity(r.company.name): r for r in published}
    current_details = {
        normalize_identity((record.get("company") or {}).get("name", "")): record
        for record in sorted(records, key=lambda r: str(r.get("as_of") or ""))
    }
    grouped: dict[str, dict[str, list[dict]]] = defaultdict(lambda: defaultdict(list))
    for record in records:
        name = (record.get("company") or {}).get("name", "")
        when = full_date(record.get("as_of"))
        key = normalize_identity(name)
        if key in public and when:
            current_date = full_date(public[key].as_of)
            if current_date and when > current_date:
                continue
            grouped[key][when].append(record)

    changes, initial = [], []
    for key, dated in grouped.items():
        previous = None
        observed = False
        for when, snapshots in sorted(dated.items()):
            candidates = []
            for snapshot in snapshots:
                payload = record_to_payload(snapshot)
                report = StatusReport(
                    company=Company(name=public[key].company.name),
                    status=Status.coerce(payload.get("status")),
                    summary=payload.get("summary", ""), as_of=when,
                    successor=payload.get("successor"), confidence=payload.get("confidence", 0),
                    citations=[Citation.from_dict(c) for c in payload.get("citations", [])],
                )
                verify_report(report)
                # A terminal closure needs corroboration from independent domains.
                if report.status in {Status.DEFUNCT, Status.BANKRUPT} and len({c.domain for c in report.citations}) < 2:
                    report.verified = False
                candidates.append((report, snapshot))
            statuses = {r.status for r, _ in candidates}
            if len(statuses) != 1 or any(not r.publishable for r, _ in candidates):
                previous = None
                continue
            # Identical-date duplicates must not depend on file input order.
            report, snapshot = sorted(candidates, key=lambda pair: repr(sorted((c.url for c in pair[0].citations))))[0]
            entry = {
                "name": report.company.name, "slug": public[key].company.slug,
                "date": when, "status": report.status.value,
                "sources": source_views(report, snapshot),
            }
            if not observed:
                initial.append(entry)
                observed = True
            if previous and previous["status"] != entry["status"]:
                change = dict(entry, previous_status=previous["status"], previous_date=previous["date"], previous_sources=previous["sources"])
                identity = "|".join((key, previous["date"], previous["status"], when, entry["status"]))
                change["id"] = sha256(identity.encode("utf-8")).hexdigest()
                changes.append(change)
            previous = entry
    # Legacy/undated reports remain useful sourced listings, never transitions.
    listed = {entry["slug"] for entry in initial}
    for report in public.values():
        if report.company.slug not in listed and report.citations:
            initial.append({"name": report.company.name, "slug": report.company.slug,
                            "date": report.as_of or "", "status": report.status.value,
                            "sources": source_views(report, current_details.get(normalize_identity(report.company.name)))})
    changes.sort(key=lambda entry: (entry["date"], entry["name"].casefold(), entry["id"]), reverse=True)
    initial.sort(key=lambda entry: (entry["date"], entry["name"].casefold()), reverse=True)
    return changes, initial


def rss_xml(changes: Iterable[dict], site_url: str, site_name: str) -> str:
    """RSS contains only evidenced transitions and stable non-permalink GUIDs."""
    if not is_http_url(site_url):
        raise ValueError("RSS requires an absolute configured HTTP(S) site URL")
    root = ET.Element("rss", {"version": "2.0"})
    channel = ET.SubElement(root, "channel")
    for tag, text in (("title", f"{site_name}: reviewed status changes"),
                      ("link", f"{site_url}/changes/"),
                      ("description", "Changes between successive sourced review snapshots. Review dates are not exact business event dates.")):
        ET.SubElement(channel, tag).text = text
    for change in changes:
        item = ET.SubElement(channel, "item")
        ET.SubElement(item, "title").text = f'{change["name"]}: {change["previous_status"]} to {change["status"]}'
        ET.SubElement(item, "link").text = f'{site_url}/changes/#{change["id"]}'
        ET.SubElement(item, "guid", {"isPermaLink": "false"}).text = f'urn:dct:status-transition:{change["id"]}'
        ET.SubElement(item, "pubDate").text = format_datetime(datetime.combine(date.fromisoformat(change["date"]), datetime.min.time(), timezone.utc), usegmt=True)
        evidence = []
        for label, sources in (("Previous review sources", change["previous_sources"]), ("Later review sources", change["sources"])):
            evidence.append(label + ": " + "; ".join(f'{source["title"]} ({source["url"]}, accessed {source["accessed"] or "not recorded"})' for source in sources))
        ET.SubElement(item, "description").text = (
            f'Reviewed as {change["previous_status"]} on {change["previous_date"]}; reviewed as {change["status"]} on {change["date"]}. '
            "The exact event date is not established by this comparison. " + " ".join(evidence)
        )
    ET.indent(root)
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode") + "\n"
