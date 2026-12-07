"""Offline publication regressions: dates, evidence, schema and history."""
import json
import re
from xml.etree import ElementTree as ET

import pytest

from dct.models import Citation, Company, Status, StatusReport
from dct.pipeline import PipelineResult
from dct.site import SiteGenerator
from dct.site_history import full_date, reviewed_history, rss_xml


def record(status="operating", when="2026-09-10", name="Widget", **extra):
    row = {
        "company": {"name": name, "successor_or_acquirer": "BigCo"},
        "status": status, "as_of": when, "confidence": "high",
        "claims": [{"id": "W-STATUS", "text": f"{name} status is {status}.",
                    "evidence_level": "verified_fact", "source_ids": ["S1", "S2"]}],
        "sources": [
            {"id": "S1", "title": "Official statement", "url": "https://widget.example/status",
             "accessed": when, "quote_snippet": "Current company statement."},
            {"id": "S2", "title": "Independent report", "url": "https://www.reuters.com/widget",
             "accessed": when, "notes": "A source note, not a verbatim quote."},
        ],
        "timeline": [{"date": "2025", "event": "An evidenced event", "source_ids": ["S1"]}],
        **extra,
    }
    if status == 'closed':
        row['sources'][0].update(source_type='company shutdown announcement', notes=f'{name} has ceased operations.')
        row['sources'][1].update(source_type='independent closure reporting', notes=f'Reporters confirmed the permanent closure of {name}.')
    return row


def report(status=Status.ACTIVE, name="Widget", when="2026-09-10", verified=True):
    return StatusReport(company=Company(name=name, tags=("shark-tank",)),
                        status=status, summary="A sourced corporate status.", as_of=when,
                        citations=[Citation(title="Official statement", url="https://widget.example/status"),
                                   Citation(title="Independent report", url="https://www.reuters.com/widget")],
                        confidence=.9, verified=verified)


def build(tmp_path, records=(), reports=None, history=(), site_url="https://example.com"):
    result = PipelineResult(reports=reports if reports is not None else [report()])
    stats = SiteGenerator(site_url=site_url).build(result, str(tmp_path), records, history)
    return stats


def jsonld_nodes(html):
    return [json.loads(text) for text in re.findall(r'<script type="application/ld\+json">\s*(.*?)\s*</script>', html, re.S)]


def test_empty_changes_separates_sourced_initial_listing(tmp_path):
    stats = build(tmp_path, [record()])
    html = (tmp_path / "changes/index.html").read_text()
    assert "No verified status transitions" in html
    assert "Initial sourced listings, not status changes" in html
    assert "Widget" in html and "Accessed 2026-09-10" in html
    assert "Current company statement." in html
    assert stats["changes"] == 0
    assert ET.parse(tmp_path / "rss.xml").findall("./channel/item") == []


def test_real_transitions_and_same_status_not_changes():
    records = [record("closed", "2026-09-12"), record("operating", "2026-09-10"),
               record("operating", "2026-09-11")]
    changes, initials = reviewed_history(records, [report(Status.DEFUNCT, when="2026-09-12")])
    assert len(changes) == len(initials) == 1
    assert changes[0]["previous_date"] == "2026-09-11"
    assert changes[0]["date"] == "2026-09-12"
    assert changes[0]["previous_status"] == "active"
    assert changes[0]["status"] == "defunct"
    assert initials[0]["date"] == "2026-09-10"


def test_history_input_can_supply_retained_snapshots(tmp_path):
    build(tmp_path, [record("closed", "2026-09-12")],
          [report(Status.DEFUNCT, when="2026-09-12")], [record("operating", "2026-09-10")])
    html = (tmp_path / "changes/index.html").read_text()
    assert "active to defunct" in html
    assert "Earlier status evidence" in html and "Later status evidence" in html


def test_history_sorted_newest_first_and_guid_stable():
    records = [record("operating", "2026-09-10"), record("closed", "2026-09-11"),
               record("operating", "2026-09-12")]
    published = [report(when="2026-09-12")]
    changes, _ = reviewed_history(records, published)
    reverse, _ = reviewed_history(reversed(records), published)
    assert [c["date"] for c in changes] == ["2026-09-12", "2026-09-11"]
    assert [c["id"] for c in changes] == [c["id"] for c in reverse]
    assert changes[0]["id"] != changes[1]["id"]


@pytest.mark.parametrize("middle", [record("unresolved", "2026-09-11"),
                                    record("closed", "2026-09-11", claims=[])])
def test_unresolved_or_unbacked_snapshot_breaks_chain(middle):
    changes, _ = reviewed_history([record("operating", "2026-09-10"), middle,
                                   record("closed", "2026-09-12")],
                                  [report(Status.DEFUNCT, when="2026-09-12")])
    assert not changes


def test_conflicting_same_date_breaks_chain():
    changes, _ = reviewed_history([record("operating", "2026-09-10"),
                                   record("closed", "2026-09-10"),
                                   record("closed", "2026-09-12")],
                                  [report(Status.DEFUNCT, when="2026-09-12")])
    assert not changes


def test_duplicate_snapshots_do_not_create_changes():
    changes, initials = reviewed_history([record(), record()], [report()])
    assert not changes and len(initials) == 1


def test_withheld_names_and_status_assertions_never_leak_into_feed(tmp_path):
    records = [record("operating", "2026-09-10", "Secret Company"),
               record("closed", "2026-09-12", "Secret Company")]
    build(tmp_path, records, [report(name="Secret Company", verified=False)])
    rss = (tmp_path / "rss.xml").read_text()
    assert "Secret Company" not in rss and "defunct" not in rss
    assert "Secret Company" not in (tmp_path / "changes/index.html").read_text()


def test_rss_urls_dates_and_evidence_are_configured_and_escaped(tmp_path):
    records = [record("operating", "2026-09-10", "Widget & Co"),
               record("closed", "2026-09-12", "Widget & Co")]
    build(tmp_path, records, [report(Status.DEFUNCT, "Widget & Co", "2026-09-12")],
          site_url="https://configured.example/base")
    root = ET.parse(tmp_path / "rss.xml").getroot()
    assert root.attrib["version"] == "2.0"
    item = root.find("./channel/item")
    assert item.findtext("link").startswith("https://configured.example/base/changes/#")
    assert item.find("guid").attrib["isPermaLink"] == "false"
    assert item.findtext("pubDate") == "Sat, 12 Sep 2026 00:00:00 GMT"
    assert "accessed 2026-09-12" in item.findtext("description")
    assert "exact event date is not established" in item.findtext("description")
    assert item.findtext("title").startswith("Widget & Co")


def test_no_configured_host_disables_feed_without_inventing_url(tmp_path):
    build(tmp_path, site_url="")
    assert not (tmp_path / "rss.xml").exists()
    assert 'type="application/rss+xml"' not in (tmp_path / "index.html").read_text()
    assert "no absolute site URL" in (tmp_path / "changes/index.html").read_text()
    with pytest.raises(ValueError):
        rss_xml([], "", "Tracker")


def test_navigation_autodiscovery_and_sitemap_routes(tmp_path):
    build(tmp_path, [record()])
    html = (tmp_path / "index.html").read_text()
    assert 'type="application/rss+xml"' in html and 'href="https://example.com/rss.xml"' in html
    sitemap = (tmp_path / "sitemap.xml").read_text()
    for route in ("changes", "editorial-standards", "corrections"):
        assert (tmp_path / route / "index.html").exists()
        assert f"https://example.com/{route}/" in sitemap
        assert f'href="{route}/"' in html


def test_article_and_publisher_schema_no_false_claimreview_or_dissolution(tmp_path):
    build(tmp_path, [record("closed")], [report(Status.DEFUNCT)])
    nodes = jsonld_nodes((tmp_path / "companies/widget.html").read_text())
    assert {"Organization", "Article"} <= {n["@type"] for n in nodes}
    article = next(n for n in nodes if n["@type"] == "Article")
    assert article["publisher"]["name"] == "Defunct Company Tracker"
    assert article["dateModified"] == "2026-09-10"
    assert article["citation"]
    assert "dissolutionDate" not in json.dumps(nodes)
    assert "ClaimReview" not in json.dumps(nodes)
    assert "reviewRating" not in json.dumps(nodes)


def test_unresolved_dossier_has_no_article_or_claimreview_schema(tmp_path):
    build(tmp_path, [record("unresolved")], [report(Status.UNKNOWN, verified=False)])
    html = (tmp_path / "companies/widget.html").read_text()
    assert 'content="noindex, follow"' in html
    assert [n["@type"] for n in jsonld_nodes(html)] == ["Organization"]
    assert "companies/widget.html" not in (tmp_path / "sitemap.xml").read_text()


def test_jsonld_is_script_safe(tmp_path):
    name = 'Bad </script><script>alert(1)</script> & Co'
    build(tmp_path, reports=[report(name=name)])
    html = (tmp_path / "companies" / (Company(name=name).slug + ".html")).read_text()
    nodes = jsonld_nodes(html)
    assert len(nodes) == 3
    assert name in next(n for n in nodes if n["@type"] == "Article")["headline"]
    assert '<script>alert(1)</script>' not in html


def test_missing_research_date_never_uses_build_time(tmp_path):
    build(tmp_path, reports=[report(when="")])
    html = (tmp_path / "companies/widget.html").read_text()
    assert "Research date</dt><dd>Not recorded" in html
    assert "dateModified" not in json.dumps(jsonld_nodes(html))
    sitemap = ET.parse(tmp_path / "sitemap.xml")
    ns = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}
    article = next(n for n in sitemap.findall("s:url", ns) if "companies/widget.html" in n.findtext("s:loc", namespaces=ns))
    assert article.find("s:lastmod", ns) is None


def test_source_chips_snippets_accessed_and_claim_timeline_references(tmp_path):
    build(tmp_path, [record()])
    html = (tmp_path / "companies/widget.html").read_text()
    assert 'href="#source-S1"' in html and 'id="source-S1"' in html
    assert "Current company statement." in html
    assert "accessed 2026-09-10" in html and "Accessed 2026-09-10" in html
    assert "Source notes: A source note, not a verbatim quote." in html


def test_other_collection_compatibility_canonical_and_honest_counts(tmp_path):
    other = report(name="Pets.com", when="2000")
    other.company = Company(name="Pets.com")
    build(tmp_path, reports=[report(), other])
    old = (tmp_path / "collections/other-companies.html").read_text()
    named = (tmp_path / "collections/famous-failures.html").read_text()
    assert 'href="https://example.com/collections/famous-failures.html"' in old
    assert "Famous failures &amp; other corporate histories" in named
    assert "Inclusion is not evidence of failure" in named
    assert "Pets.com" in named and "Widget" not in named
    index = (tmp_path / "index.html").read_text()
    assert "Combined totals are not a count of pitches" in index
    assert "1 Shark Tank company records and 1 other corporate histories" in index


def test_rebuild_removes_stale_articles_and_feed(tmp_path):
    build(tmp_path)
    assert (tmp_path / "companies/widget.html").exists()
    build(tmp_path, reports=[], site_url="")
    assert not (tmp_path / "companies/widget.html").exists()
    assert not (tmp_path / "rss.xml").exists()


@pytest.mark.parametrize("invalid", ["2026-02-30", "2026-13-01", "2026", "", None])
def test_invalid_or_partial_dates_cannot_create_history(invalid):
    assert full_date(invalid) == ""
    changes, _ = reviewed_history([record("operating", invalid), record("closed")], [report(Status.DEFUNCT)])
    assert not changes
