"""Tests for the integrated December 6, 2026 snapshot data reports."""

import json
import re
from pathlib import Path
import xml.etree.ElementTree as ET

from dct.cli import main
from dct.pipeline import PipelineResult
from dct.site import SiteGenerator, _load_reports_manifest


def _jsonld_nodes(html: str) -> list[dict]:
    return [
        json.loads(text)
        for text in re.findall(
            r'<script type="application/ld\+json">\s*(.*?)\s*</script>',
            html,
            re.S,
        )
    ]


def test_data_reports_publish_build_structure_and_umami(monkeypatch, tmp_path):
    monkeypatch.delenv("DCT_LLM_API_KEY", raising=False)
    monkeypatch.setenv("DCT_UMAMI_WEBSITE_ID", "d4f8c012-7e3b-49a5-9c1d-5b8e2f6a9014")
    out = tmp_path / "dist"
    rc = main(["publish", "--out", str(out), "--site-url", "https://defunctcompanies.com"])
    assert rc == 0

    manifest = _load_reports_manifest()
    reports = manifest["reports"]
    assert len(reports) == 10

    reports_dir = out / "reports"
    index_html = (reports_dir / "index.html").read_text(encoding="utf-8")
    assert "Snapshot scope (December 6, 2026)" in index_html
    assert "131" in index_html and "125 eligible articles" in index_html
    assert 'data-website-id="d4f8c012-7e3b-49a5-9c1d-5b8e2f6a9014"' in index_html
    assert 'href="https://defunctcompanies.com/reports/"' in index_html
    assert (reports_dir / "numbers-check.csv").is_file()

    sitemap_text = (out / "sitemap.xml").read_text(encoding="utf-8")
    ns = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}
    locs = {n.text for n in ET.fromstring(sitemap_text).findall(".//s:loc", ns)}
    assert "https://defunctcompanies.com/reports/" in locs

    llms_text = (out / "llms.txt").read_text(encoding="utf-8")
    assert "## Data Reports (December 6, 2026 Snapshot)" in llms_text

    for rep in reports:
        slug = rep["slug"]
        page = reports_dir / f"{slug}.html"
        assert page.is_file()
        html = page.read_text(encoding="utf-8")
        assert 'data-website-id="d4f8c012-7e3b-49a5-9c1d-5b8e2f6a9014"' in html
        assert f'href="https://defunctcompanies.com/reports/{slug}.html"' in html
        assert '<meta name="robots" content="noindex' not in html
        assert f"https://defunctcompanies.com/reports/{slug}.html" in locs
        assert f"https://defunctcompanies.com/reports/{slug}.html" in llms_text
        assert (reports_dir / rep["chart_png"]).is_file()
        assert (reports_dir / rep["chart_svg"]).is_file()
        assert (reports_dir / rep["chart_csv"]).is_file()

        for forbidden in ("../data/", "../provenance/", "../corrections.html", "../editorial/", "../scripts/"):
            assert forbidden not in html

        nodes = _jsonld_nodes(html)
        types = {n.get("@type") for n in nodes}
        assert {"Organization", "Article", "BreadcrumbList"} <= types
        article = next(n for n in nodes if n.get("@type") == "Article")
        assert article["headline"] == rep["title"]
        assert article["datePublished"] == "2026-12-06"

    # Reports 01 and 04 must explain Cabinet Health's Dec 7 Wave-2 promotion.
    rep01 = (reports_dir / "who-makes-the-index-denominator-audit.html").read_text(encoding="utf-8")
    rep04 = (reports_dir / "why-an-unresolved-file-can-be-the-right-answer.html").read_text(encoding="utf-8")
    assert "Wave-2 review verified six additional records" in rep01
    assert "Wave-2 review verified six additional records" in rep04


def test_reports_resolve_missing_company_links_in_empty_build(tmp_path):
    SiteGenerator(site_url="https://example.com").build(PipelineResult(reports=[]), str(tmp_path))
    rep01 = (tmp_path / "reports/who-makes-the-index-denominator-audit.html").read_text(encoding="utf-8")
    assert "../companies/" not in rep01
    assert '<span class="archive-ref">' in rep01
