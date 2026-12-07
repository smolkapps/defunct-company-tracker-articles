"""Static site generator.

Renders the verified status reports into a self-contained static website:

    out/
      index.html            (table of verified companies + collapsed unverified)
      methodology.html       (how statuses are determined / verified)
      privacy.html           (privacy and affiliate disclosures, noindex)
      404.html               (custom 404 page, noindex)
      changes/index.html     (evidenced status changes + initial listings)
      editorial-standards/index.html
      corrections/index.html
      rss.xml                (evidenced status transitions, when site_url set)
      companies/<slug>.html  (one article per VERIFIED company, plus noindex research pages)
      status/<status>.html   (hub: verified companies with that status)
      collections/<name>.html (hub: Shark Tank companies vs famous failures / other histories)
      assets/style.css, assets/site.js, ...
      llms.txt, robots.txt, sitemap.xml

Only :pyattr:`StatusReport.publishable` reports get an indexable article page and
appear in the main index — unverified ones are listed (name + withheld label)
in a collapsed section so the withholding is transparent but never presented as fact.
"""

from __future__ import annotations

import json
import os
import re
import shutil
from datetime import datetime, timezone
from typing import Any, Iterable
from urllib.parse import urlsplit

from jinja2 import Environment, FileSystemLoader, select_autoescape

from .models import Status, StatusReport
from .pipeline import PipelineResult
from .records import normalize_identity
from .site_history import full_date, reviewed_history, rss_xml, source_views

SHARK_TANK_TAG = "shark-tank"

#: human labels for status hub pages (only statuses with >=1 published company
#: get a page)
STATUS_HUB_LABELS: dict[str, tuple[str, str]] = {
    "active": ("Still in business", "Companies verified as still operating."),
    "acquired": ("Acquired companies", "Companies verified as acquired by another business."),
    "merged": ("Merged companies", "Companies verified as merged into another entity."),
    "defunct": ("Defunct companies", "Companies verified as closed, dissolved or no longer operating."),
    "bankrupt": ("Bankrupt companies", "Companies verified as having gone through bankruptcy."),
    "renamed": ("Renamed companies", "Companies verified as now trading under a different name."),
    "canceled": ("Canceled companies", "Companies verified as canceled."),
    "dissolved_recreated": ("Dissolved and recreated", "Companies dissolved and later recreated."),
}

COLLECTIONS: dict[str, tuple[str, str]] = {
    "shark-tank": (
        "Shark Tank companies: where are they now?",
        "Businesses that pitched on ABC's Shark Tank, with their verified current status and sources.",
    ),
    "other-companies": (
        "Famous failures & other corporate histories",
        "A separate collection of notable companies outside Shark Tank. Inclusion is not evidence of failure. These inherited classifications were not researched again with the December Shark Tank queue; their original research dates are unknown.",
    ),
}

_PKG_DIR = os.path.dirname(os.path.abspath(__file__))
# templates/static are shipped INSIDE the package so the generator works both
# from a source checkout and from an installed wheel.
DEFAULT_TEMPLATE_DIR = os.path.join(_PKG_DIR, "templates")
DEFAULT_STATIC_DIR = os.path.join(_PKG_DIR, "static")
DEFAULT_REPORTS_MANIFEST = os.path.join(_PKG_DIR, "data", "reports_2026_12_06.json")
DEFAULT_UMAMI_SCRIPT_URL = "https://umami.smolkin.org/script.js"

_COMPANY_LINK_RE = re.compile(r'<a href="\.\./companies/([^"/]+)\.html">(.*?)</a>', re.S)


def _load_reports_manifest(path: str = DEFAULT_REPORTS_MANIFEST) -> dict[str, Any]:
    if not os.path.isfile(path):
        return {"snapshot_date": "", "reports": []}
    with open(path, "r", encoding="utf-8") as fh:
        payload = json.load(fh)
    if not isinstance(payload, dict) or not isinstance(payload.get("reports"), list):
        return {"snapshot_date": "", "reports": []}
    return payload


def _resolve_report_company_links(body_html: str, emitted_slugs: set[str]) -> str:
    """Keep links only to company pages emitted in the active build."""
    def _replace(match: re.Match[str]) -> str:
        slug, label = match.group(1), match.group(2)
        if slug in emitted_slugs:
            return match.group(0)
        return f'<span class="archive-ref">{label}</span>'

    return _COMPANY_LINK_RE.sub(_replace, body_html)


def _data_report_jsonld(
    report: dict[str, Any], site_url: str, site_name: str, snapshot_date: str
) -> str:
    node: dict[str, Any] = {
        "@context": "https://schema.org",
        "@type": "Article",
        "headline": report["title"],
        "description": report["description"],
        "inLanguage": "en",
        "isAccessibleForFree": True,
        "articleSection": "Data reports",
        "publisher": {"@type": "Organization", "name": site_name},
        "citation": {
            "@type": "Dataset",
            "name": f"{site_name} December 2026 review snapshot",
            "description": "Selected research records; article eligibility is a dated editorial decision.",
            "identifier": report.get("dataset_id", "DCT-private-2026-12-06"),
        },
    }
    if full_date(snapshot_date):
        node["datePublished"] = snapshot_date
        node["dateModified"] = snapshot_date
    if site_url:
        page_url = f"{site_url}/reports/{report['slug']}.html"
        node["url"] = page_url
        node["mainEntityOfPage"] = page_url
        node["publisher"]["@id"] = f"{site_url}/#publisher"
        node["citation"]["isBasedOn"] = f"{site_url}/"
    return _json_for_script(node)


def _reports_breadcrumb_jsonld(
    site_url: str, report: dict[str, Any] | None = None
) -> str:
    base = site_url.rstrip("/") if site_url else ""
    items: list[dict[str, Any]] = [
        {
            "@type": "ListItem",
            "position": 1,
            "name": "All companies",
            "item": f"{base}/" if base else "index.html",
        },
        {
            "@type": "ListItem",
            "position": 2,
            "name": "Data reports",
            "item": f"{base}/reports/" if base else "reports/",
        },
    ]
    if report is not None:
        items.append(
            {
                "@type": "ListItem",
                "position": 3,
                "name": report["title"],
                "item": (
                    f"{base}/reports/{report['slug']}.html"
                    if base
                    else f"reports/{report['slug']}.html"
                ),
            }
        )
    return _json_for_script(
        {
            "@context": "https://schema.org",
            "@type": "BreadcrumbList",
            "itemListElement": items,
        }
    )


def _reports_index_jsonld(
    reports: list[dict[str, Any]], site_url: str, site_name: str
) -> str:
    base = site_url.rstrip("/") if site_url else ""
    items: list[dict[str, Any]] = []
    for pos, rep in enumerate(reports, start=1):
        item: dict[str, Any] = {
            "@type": "ListItem",
            "position": pos,
            "name": rep["title"],
        }
        if base:
            item["url"] = f"{base}/reports/{rep['slug']}.html"
        items.append(item)
    node: dict[str, Any] = {
        "@context": "https://schema.org",
        "@type": "CollectionPage",
        "name": f"Data reports | {site_name}",
        "description": "Ten SQL-audited data reports on the December 6, 2026 Defunct Company Tracker snapshot.",
        "isPartOf": {"@type": "WebSite", "name": site_name},
        "mainEntity": {
            "@type": "ItemList",
            "numberOfItems": len(items),
            "itemListElement": items,
        },
    }
    if base:
        node["url"] = f"{base}/reports/"
        node["isPartOf"]["url"] = f"{base}/"
    return _json_for_script(node)


def _jsonld_for(report: StatusReport, site_url: str) -> str:
    """An Organization schema.org node describing the company + status."""
    site_base = site_url.rstrip("/") if site_url else ""
    article_url = (
        f"{site_base}/companies/{report.company.slug}.html" if site_base else None
    )
    node = {
        "@context": "https://schema.org",
        "@type": "Organization",
        "name": report.company.name,
        "description": report.summary,
        "dissolutionDate": report.as_of
        if report.status in {Status.DEFUNCT, Status.BANKRUPT} and report.as_of
        else None,
        "parentOrganization": {"@type": "Organization", "name": report.successor}
        if report.status == Status.ACQUIRED and report.successor
        else None,
        "url": _absolute_url(report.company.domain),
        "mainEntityOfPage": article_url,
        "alternateName": list(report.company.aliases) or None,
        "subjectOf": [
            {"@type": "WebPage", "url": c.url, "name": c.title}
            for c in report.citations
        ]
        or None,
    }
    node = {k: v for k, v in node.items() if v is not None}
    return _json_for_script(node)


def _article_jsonld(report: StatusReport, site_url: str, site_name: str) -> str:
    """A public dossier is an Article, not a self-authored ClaimReview.

    as_of is a review date, not an inferred dissolution or publication date.
    No existing record carries a verified external claim review and rating.
    """
    node: dict[str, Any] = {
        "@context": "https://schema.org",
        "@type": "Article",
        "headline": f"{report.company.name}: status and history",
        "description": report.summary,
        "about": {"@type": "Organization", "name": report.company.name},
        "publisher": {"@type": "Organization", "name": site_name},
        "citation": [c.url for c in report.citations],
    }
    if site_url:
        node["url"] = f"{site_url}/companies/{report.company.slug}.html"
        node["mainEntityOfPage"] = node["url"]
        node["publisher"]["@id"] = f"{site_url}/#publisher"
    if full_date(report.as_of):
        node["dateModified"] = report.as_of
    return _json_for_script(node)


def _breadcrumb_jsonld(
    report: StatusReport,
    site_url: str,
    collection_hub: dict[str, Any] | None = None,
    status_hub: dict[str, Any] | None = None,
    research_only: bool = False,
) -> str:
    """A BreadcrumbList schema.org node for an article page."""
    base = site_url.rstrip("/") if site_url else ""
    items: list[dict[str, Any]] = [
        {
            "@type": "ListItem",
            "position": 1,
            "name": "All companies",
            "item": f"{base}/" if base else "index.html",
        }
    ]
    pos = 2
    if collection_hub:
        items.append(
            {
                "@type": "ListItem",
                "position": pos,
                "name": collection_hub["label"],
                "item": (
                    f"{base}/{collection_hub['path']}"
                    if base
                    else collection_hub["path"]
                ),
            }
        )
        pos += 1
    if not research_only and status_hub:
        items.append(
            {
                "@type": "ListItem",
                "position": pos,
                "name": status_hub["title"],
                "item": (
                    f"{base}/{status_hub['path']}" if base else status_hub["path"]
                ),
            }
        )
        pos += 1
    items.append(
        {
            "@type": "ListItem",
            "position": pos,
            "name": report.company.name,
            "item": (
                f"{base}/companies/{report.company.slug}.html"
                if base
                else f"companies/{report.company.slug}.html"
            ),
        }
    )
    return _json_for_script(
        {
            "@context": "https://schema.org",
            "@type": "BreadcrumbList",
            "itemListElement": items,
        }
    )


def _website_jsonld(
    site_name: str, site_description: str, site_url: str, n_verified: int
) -> str:
    """WebSite schema.org node for the home page."""
    base = site_url.rstrip("/") if site_url else ""
    node: dict[str, Any] = {
        "@context": "https://schema.org",
        "@type": "WebSite",
        "name": site_name,
        "description": site_description,
    }
    if base:
        node["url"] = f"{base}/"
    node["about"] = {
        "@type": "Dataset",
        "name": f"{site_name} Verified Corporate Status Dataset",
        "description": (
            f"Source-cited operational statuses for {n_verified} verified companies."
        ),
    }
    return _json_for_script(node)


def _webpage_jsonld(
    title: str, description: str, url: str, site_name: str, site_url: str
) -> str:
    """WebPage schema.org node for static informational pages."""
    node: dict[str, Any] = {
        "@context": "https://schema.org",
        "@type": "WebPage",
        "name": title,
        "description": description,
        "isPartOf": {"@type": "WebSite", "name": site_name},
    }
    if url:
        node["url"] = url
    if site_url:
        node["isPartOf"]["url"] = f"{site_url.rstrip('/')}/"
    return _json_for_script(node)


def _absolute_url(domain: str | None) -> str | None:
    """schema.org ``url`` must be absolute; bare domains get ``https://``."""
    if not domain:
        return None
    d = domain.strip()
    return d if re.match(r"^https?://", d, re.I) else f"https://{d}"


def _official_website(report: StatusReport, detail: dict | None) -> dict | None:
    """Only an explicitly reviewed source can become a visitor action."""
    if not detail or report.status not in {Status.ACTIVE, Status.ACQUIRED, Status.RENAMED}:
        return None
    source_id = detail.get("company", {}).get("website_source_id")
    if not source_id:
        return None
    source = next((s for s in detail.get("sources", []) if s.get("id") == source_id), None)
    if not source:
        return None
    url = source.get("url", "")
    if not isinstance(url, str):
        return None
    parsed = urlsplit(url)
    if (parsed.scheme != "https" or not parsed.hostname
            or parsed.username or parsed.password
            or any(c.isspace() or ord(c) < 32 for c in url)):
        return None
    return {"url": url, "host": parsed.hostname, "checked": source.get("accessed", "")}


def _json_for_script(obj) -> str:
    """Serialize ``obj`` as JSON safe to embed inside an HTML ``<script>`` tag."""
    raw = json.dumps(obj, ensure_ascii=False, indent=2)
    return raw.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")


def _episode_keys(detail: dict[str, Any] | None) -> set[tuple[int, int]]:
    """Extract (season, episode) pairs from a research record."""
    if not detail:
        return set()
    keys: set[tuple[int, int]] = set()
    for app in detail.get("episode_appearances") or []:
        season = app.get("season")
        episode = app.get("episode")
        if isinstance(season, int) and isinstance(episode, int):
            keys.add((season, episode))
    return keys


class SiteGenerator:
    def __init__(
        self,
        site_name: str = "Defunct Company Tracker",
        site_description: str = (
            "Is it still in business? Machine-researched, source-cited corporate "
            "statuses: active, acquired, or defunct."
        ),
        site_url: str = "",
        template_dir: str = DEFAULT_TEMPLATE_DIR,
        static_dir: str = DEFAULT_STATIC_DIR,
        umami_website_id: str | None = None,
        umami_script_url: str | None = None,
        affiliate_links: dict[str, str] | None = None,
    ) -> None:
        self.site_name = site_name
        self.site_description = site_description
        self.site_url = site_url.rstrip("/")
        self.template_dir = template_dir
        self.static_dir = static_dir
        if affiliate_links is None:
            affiliate_links = json.loads(os.environ.get("DCT_AFFILIATE_LINKS", "{}"))
        if not isinstance(affiliate_links, dict):
            raise ValueError("DCT_AFFILIATE_LINKS must be an object mapping company slugs to approved HTTPS links")
        self.affiliate_links = {}
        for slug, url in affiliate_links.items():
            if not isinstance(url, str):
                raise ValueError(f"Affiliate link for {slug} must be an HTTPS URL")
            parsed = urlsplit(url)
            if (parsed.scheme != "https" or not parsed.hostname
                    or parsed.username or parsed.password
                    or any(c.isspace() or ord(c) < 32 for c in url)):
                raise ValueError(f"Affiliate link for {slug} must be an HTTPS URL without credentials or whitespace")
            self.affiliate_links[slug] = url
        if umami_website_id is None:
            umami_website_id = (
                os.environ.get("DCT_UMAMI_WEBSITE_ID")
                or os.environ.get("UMAMI_WEBSITE_ID")
                or ""
            )
        if umami_script_url is None:
            umami_script_url = (
                os.environ.get("DCT_UMAMI_SCRIPT_URL")
                or os.environ.get("UMAMI_SCRIPT_URL")
                or DEFAULT_UMAMI_SCRIPT_URL
            )
        self.umami_website_id = umami_website_id.strip()
        self.umami_script_url = (
            umami_script_url.strip() or DEFAULT_UMAMI_SCRIPT_URL
        )
        self.env = Environment(
            loader=FileSystemLoader(template_dir),
            autoescape=select_autoescape(["html", "xml"]),
            trim_blocks=True,
            lstrip_blocks=True,
        )

    def _ctx(self, **extra) -> dict:
        base = {
            "site_name": self.site_name,
            "site_description": self.site_description,
            "site_url": self.site_url,
            "og_image_url": f"{self.site_url}/assets/og.png" if self.site_url else "",
            "has_shark_hub": getattr(self, "_has_shark_hub", False),
            "has_other_hub": getattr(self, "_has_other_hub", False),
            "rss_enabled": bool(re.match(r"^https?://[^/\s]+", self.site_url)),
            "publisher_jsonld": _json_for_script({
                "@context": "https://schema.org",
                "@type": "Organization",
                "name": self.site_name,
                **({"@id": f"{self.site_url}/#publisher", "url": f"{self.site_url}/"} if self.site_url else {}),
            }),
            "umami_website_id": self.umami_website_id,
            "umami_script_url": (
                self.umami_script_url if self.umami_website_id else ""
            ),
            "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        }
        base.update(extra)
        return base

    def build(
        self,
        result: PipelineResult,
        out_dir: str,
        research_records: Iterable[dict[str, Any]] = (),
        history_records: Iterable[dict[str, Any]] = (),
    ) -> dict[str, int]:
        os.makedirs(out_dir, exist_ok=True)
        companies_dir = os.path.join(out_dir, "companies")
        os.makedirs(companies_dir, exist_ok=True)
        # Rebuilding must not leave old verified claims on generated routes.
        for directory in (companies_dir, os.path.join(out_dir, "status"), os.path.join(out_dir, "collections"), os.path.join(out_dir, "reports")):
            if os.path.isdir(directory):
                for filename in os.listdir(directory):
                    if filename.endswith(".html"):
                        os.remove(os.path.join(directory, filename))
        assets_dir = os.path.join(out_dir, "assets")
        os.makedirs(assets_dir, exist_ok=True)

        # copy static assets
        if os.path.isdir(self.static_dir):
            for fn in os.listdir(self.static_dir):
                if fn.startswith("._") or fn == ".DS_Store":
                    continue  # macOS metadata, never publish
                src_path = os.path.join(self.static_dir, fn)
                if os.path.isfile(src_path):
                    shutil.copy2(src_path, os.path.join(assets_dir, fn))

        published = result.publishable
        unpublished = result.unpublishable
        research_records = list(research_records)
        history_records = list(history_records)
        research_by_name: dict[str, dict[str, Any]] = {}
        for record in sorted(research_records, key=lambda r: str(r.get("as_of") or "")):
            research_by_name[normalize_identity(record["company"]["name"])] = record

        def is_shark_tank(r: StatusReport) -> bool:
            return (
                SHARK_TANK_TAG in r.company.tags
                or normalize_identity(r.company.name) in research_by_name
            )

        self._has_shark_hub = any(is_shark_tank(r) for r in published)
        self._has_other_hub = any(not is_shark_tank(r) for r in published)

        n_companies = len(result.reports)
        root_url = f"{self.site_url}/" if self.site_url else ""
        published_by_slug = {r.company.slug: r for r in published}
        episode_primary = published_by_slug.get("fish-fixe")
        episode_second_tier = [
            published_by_slug[slug]
            for slug in ("hello-prenup", "deux", "hidrent")
            if slug in published_by_slug
        ]

        # Precompute hub metadata and episode groupings so article pages can
        # link to their collection hub, status hub, episode companions, and
        # related companies.
        status_hubs: list[dict[str, Any]] = []
        status_hub_by_val: dict[str, dict[str, Any]] = {}
        members_by_status: dict[str, list[StatusReport]] = {}
        for value, (title, intro) in STATUS_HUB_LABELS.items():
            members = [r for r in published if r.status.value == value]
            if not members:
                continue
            hub_info = {
                "path": f"status/{value}.html",
                "title": title,
                "count": len(members),
            }
            status_hubs.append(hub_info)
            status_hub_by_val[value] = hub_info
            members_by_status[value] = members

        collection_hubs: list[dict[str, Any]] = []
        collection_hub_by_key: dict[str, dict[str, Any]] = {}
        collection_members = {
            "shark-tank": [r for r in published if is_shark_tank(r)],
            "other-companies": [r for r in published if not is_shark_tank(r)],
        }
        collection_short_labels = {
            "shark-tank": "Shark Tank companies",
            "other-companies": "Famous failures & other corporate histories",
        }
        for key, (title, intro) in COLLECTIONS.items():
            if collection_members[key]:
                path = "collections/famous-failures.html" if key == "other-companies" else f"collections/{key}.html"
                hub_info = {
                    "path": path,
                    "title": title,
                    "label": collection_short_labels.get(key, title),
                    "count": len(collection_members[key]),
                }
                collection_hubs.append(hub_info)
                collection_hub_by_key[key] = hub_info
        all_hubs = collection_hubs + status_hubs

        by_episode: dict[tuple[int, int], list[StatusReport]] = {}
        for r in published:
            detail = research_by_name.get(normalize_identity(r.company.name))
            for ep_key in _episode_keys(detail):
                by_episode.setdefault(ep_key, []).append(r)

        def _related_for(r: StatusReport, limit: int = 6) -> list[StatusReport]:
            same_status = [
                cand
                for cand in members_by_status.get(r.status.value, [])
                if cand.company.slug != r.company.slug
            ]
            r_shark = is_shark_tank(r)
            preferred = [c for c in same_status if is_shark_tank(c) == r_shark]
            others = [c for c in same_status if is_shark_tank(c) != r_shark]
            ordered = preferred + others
            if len(ordered) <= limit:
                return ordered
            idx = next(
                (
                    i
                    for i, cand in enumerate(members_by_status.get(r.status.value, []))
                    if cand.company.slug == r.company.slug
                ),
                0,
            )
            rotated = ordered[idx % len(ordered) :] + ordered[: idx % len(ordered)]
            return rotated[:limit]

        # --- article pages (verified only) -------------------------------- #
        article_tpl = self.env.get_template("article.html")
        written_pages: list[tuple[str, str]] = []
        for r in published:
            detail = research_by_name.get(normalize_identity(r.company.name))
            article_url = (
                f"{self.site_url}/companies/{r.company.slug}.html"
                if self.site_url
                else ""
            )
            c_key = "shark-tank" if is_shark_tank(r) else "other-companies"
            c_hub = collection_hub_by_key.get(c_key)
            s_hub = status_hub_by_val.get(r.status.value)
            ep_companions: list[StatusReport] = []
            seen_ep_slugs = {r.company.slug}
            for ep_key in sorted(_episode_keys(detail)):
                for comp in by_episode.get(ep_key, []):
                    if comp.company.slug not in seen_ep_slugs:
                        ep_companions.append(comp)
                        seen_ep_slugs.add(comp.company.slug)
            related = [
                comp
                for comp in _related_for(r)
                if comp.company.slug not in seen_ep_slugs
            ]
            html = article_tpl.render(
                **self._ctx(
                    report=r,
                    display_summary=r.summary,
                    detail=detail,
                    detail_sources={
                        source["id"]: source
                        for source in (detail or {}).get("sources", [])
                    },
                    research_only=False,
                    official_website=_official_website(r, detail),
                    affiliate_url=(
                        self.affiliate_links.get(r.company.slug)
                        if r.status is Status.ACTIVE
                        else None
                    ),
                    noindex=False,
                    rel_root="../",
                    canonical_url=article_url,
                    n_companies=n_companies,
                    jsonld=_article_jsonld(r, self.site_url, self.site_name),
                    breadcrumb_jsonld=_breadcrumb_jsonld(
                        r, self.site_url, c_hub, s_hub, research_only=False
                    ),
                    status_sources=source_views(r, detail),
                    is_shark_tank=is_shark_tank(r),
                    research_date=full_date(r.as_of),
                    collection_hub=c_hub,
                    status_hub=s_hub,
                    episode_companions=ep_companions,
                    related_companies=related,
                )
            )
            path = os.path.join(companies_dir, f"{r.company.slug}.html")
            _write(path, html)
            written_pages.append((f"companies/{r.company.slug}.html", r.as_of))

        # Unresolved / withheld companies with a substantive research record get a
        # public, noindex evidence page without advertising a failed terminal status.
        research_only_pages: list[str] = []
        for r in unpublished:
            detail = research_by_name.get(normalize_identity(r.company.name))
            if not detail:
                continue
            article_url = (
                f"{self.site_url}/companies/{r.company.slug}.html"
                if self.site_url
                else ""
            )
            c_key = "shark-tank" if is_shark_tank(r) else "other-companies"
            c_hub = collection_hub_by_key.get(c_key)
            ep_companions = []
            seen_ep_slugs = {r.company.slug}
            for ep_key in sorted(_episode_keys(detail)):
                for comp in by_episode.get(ep_key, []):
                    if comp.company.slug not in seen_ep_slugs:
                        ep_companions.append(comp)
                        seen_ep_slugs.add(comp.company.slug)
            html = article_tpl.render(
                **self._ctx(
                    report=r,
                    display_summary=(
                        r.summary
                        if r.status.value == "unknown"
                        else "The proposed verdict did not meet the publication threshold."
                    ),
                    detail=detail,
                    detail_sources={
                        source["id"]: source
                        for source in detail.get("sources", [])
                    },
                    research_only=True,
                    official_website=None,
                    affiliate_url=None,
                    noindex=True,
                    rel_root="../",
                    canonical_url=article_url,
                    n_companies=n_companies,
                    jsonld="",
                    breadcrumb_jsonld="",
                    status_sources=[],
                    is_shark_tank=is_shark_tank(r),
                    research_date=full_date(r.as_of),
                    collection_hub=c_hub,
                    status_hub=None,
                    episode_companions=ep_companions,
                    related_companies=[],
                )
            )
            path = os.path.join(companies_dir, f"{r.company.slug}.html")
            _write(path, html)
            research_only_pages.append(f"companies/{r.company.slug}.html")

        # --- hub pages ------------------------------------------------------ #
        hub_tpl = self.env.get_template("hub.html")
        hub_pages: list[tuple[str, str]] = []

        def _render_hub(path: str, title: str, intro: str, members, pending=(), canonical_path=None):
            url = f"{self.site_url}/{canonical_path or path}" if self.site_url else ""
            html = hub_tpl.render(
                **self._ctx(
                    hub_title=title,
                    hub_intro=intro,
                    members=members,
                    pending=list(pending),
                    hubs=all_hubs,
                    current_path=path,
                    rel_root="../",
                    canonical_url=url,
                    n_companies=n_companies,
                    jsonld=_itemlist_jsonld(title, url, members, self.site_url),
                )
            )
            _write(os.path.join(out_dir, path), html)
            hub_pages.append((path, _latest_as_of(members)))

        for value, (title, intro) in STATUS_HUB_LABELS.items():
            members = members_by_status.get(value, [])
            if members:
                _render_hub(f"status/{value}.html", title, intro, members)
        for key, (title, intro) in COLLECTIONS.items():
            members = collection_members[key]
            if not members:
                continue
            pending = (
                [
                    r
                    for r in unpublished
                    if is_shark_tank(r)
                    and normalize_identity(r.company.name) in research_by_name
                ]
                if key == "shark-tank"
                else []
            )
            if key == "other-companies":
                canonical = "collections/famous-failures.html"
                _render_hub("collections/other-companies.html", title, intro, members, pending, canonical)
                hub_pages.pop()  # A compatibility route, not a second search result.
                _render_hub(canonical, title, intro, members, pending)
            else:
                _render_hub(f"collections/{key}.html", title, intro, members, pending)

        auxiliary_pages: list[tuple[str, str]] = []

        # --- index --------------------------------------------------------- #
        index_html = self.env.get_template("index.html").render(
            **self._ctx(
                published=published,
                unpublished=unpublished,
                stats=result.summary(),
                rel_root="",
                canonical_url=root_url,
                episode_primary=episode_primary,
                episode_second_tier=episode_second_tier,
                research_slugs={
                    r.company.slug
                    for r in unpublished
                    if normalize_identity(r.company.name) in research_by_name
                },
                n_companies=n_companies,
                status_hubs=status_hubs,
                collection_hubs=collection_hubs,
                shark_count=sum(is_shark_tank(r) for r in result.reports),
                other_count=sum(not is_shark_tank(r) for r in result.reports),
                jsonld=_website_jsonld(
                    self.site_name,
                    self.site_description,
                    self.site_url,
                    len(published),
                ),
            )
        )
        _write(os.path.join(out_dir, "index.html"), index_html)

        # --- methodology --------------------------------------------------- #
        methodology_url = (
            f"{self.site_url}/methodology.html" if self.site_url else ""
        )
        method_html = self.env.get_template("methodology.html").render(
            **self._ctx(
                rel_root="",
                canonical_url=methodology_url,
                n_companies=n_companies,
                jsonld=_webpage_jsonld(
                    f"Methodology — How Company Statuses Are Verified | {self.site_name}",
                    (
                        "How Defunct Company Tracker verifies whether Shark Tank and "
                        "notable companies are active, acquired, or defunct."
                    ),
                    methodology_url,
                    self.site_name,
                    self.site_url,
                ),
            )
        )
        _write(os.path.join(out_dir, "methodology.html"), method_html)

        # --- privacy & 404 ------------------------------------------------- #
        privacy_html = self.env.get_template("privacy.html").render(
            **self._ctx(
                rel_root="",
                canonical_url=f"{self.site_url}/privacy.html" if self.site_url else "",
                n_companies=n_companies,
                noindex=True,
                affiliate_links_configured=bool(self.affiliate_links),
            )
        )
        _write(os.path.join(out_dir, "privacy.html"), privacy_html)

        if os.path.exists(os.path.join(self.template_dir, "404.html")):
            not_found_html = self.env.get_template("404.html").render(
                **self._ctx(
                    rel_root="/",
                    canonical_url="",
                    noindex=True,
                    n_companies=n_companies,
                )
            )
            _write(os.path.join(out_dir, "404.html"), not_found_html)

        # --- changes, RSS, editorial standards, corrections ---------------- #
        changes, observations = reviewed_history([*history_records, *research_records], published)
        changes_html = self.env.get_template("changes.html").render(**self._ctx(
            rel_root="../",
            canonical_url=f"{self.site_url}/changes/" if self.site_url else "",
            n_companies=n_companies,
            changes=changes,
            observations=observations,
        ))
        _write(os.path.join(out_dir, "changes", "index.html"), changes_html)
        auxiliary_pages.append(("changes/", changes[0]["date"] if changes else ""))
        if self._ctx()["rss_enabled"]:
            _write(os.path.join(out_dir, "rss.xml"), rss_xml(changes, self.site_url, self.site_name))
        elif os.path.exists(os.path.join(out_dir, "rss.xml")):
            os.remove(os.path.join(out_dir, "rss.xml"))
        for route, template in (("editorial-standards", "editorial.html"), ("corrections", "corrections.html")):
            page = self.env.get_template(template).render(**self._ctx(
                rel_root="../",
                canonical_url=f"{self.site_url}/{route}/" if self.site_url else "",
                n_companies=n_companies,
            ))
            _write(os.path.join(out_dir, route, "index.html"), page)
            auxiliary_pages.append((f"{route}/", ""))

        # --- data reports (snapshot edition) ------------------------------- #
        reports_manifest = _load_reports_manifest()
        data_reports = list(reports_manifest.get("reports", []))
        snapshot_date = str(reports_manifest.get("snapshot_date") or "")
        static_reports_dir = os.path.join(self.static_dir, "reports")
        has_report_templates = (
            os.path.exists(os.path.join(self.template_dir, "reports_index.html"))
            and os.path.exists(os.path.join(self.template_dir, "report.html"))
        )
        emitted_reports: list[dict[str, Any]] = []
        if data_reports and has_report_templates and os.path.isdir(static_reports_dir):
            reports_out = os.path.join(out_dir, "reports")
            charts_out = os.path.join(reports_out, "charts")
            os.makedirs(charts_out, exist_ok=True)
            static_reg = os.path.join(static_reports_dir, "numbers-check.csv")
            if os.path.isfile(static_reg):
                shutil.copy2(static_reg, os.path.join(reports_out, "numbers-check.csv"))
            static_charts = os.path.join(static_reports_dir, "charts")
            if os.path.isdir(static_charts):
                for fn in os.listdir(static_charts):
                    if fn.startswith("._") or fn == ".DS_Store":
                        continue
                    src_ch = os.path.join(static_charts, fn)
                    if os.path.isfile(src_ch):
                        shutil.copy2(src_ch, os.path.join(charts_out, fn))

            emitted_slugs = {r.company.slug for r in published} | {
                r.company.slug
                for r in unpublished
                if normalize_identity(r.company.name) in research_by_name
            }
            reports_index_html = self.env.get_template("reports_index.html").render(
                **self._ctx(
                    rel_root="../",
                    canonical_url=f"{self.site_url}/reports/" if self.site_url else "",
                    n_companies=n_companies,
                    reports=data_reports,
                    has_cabinet_health="cabinet-health" in emitted_slugs,
                    jsonld=_reports_index_jsonld(data_reports, self.site_url, self.site_name),
                    breadcrumb_jsonld=_reports_breadcrumb_jsonld(self.site_url),
                )
            )
            _write(os.path.join(reports_out, "index.html"), reports_index_html)
            auxiliary_pages.append(("reports/", snapshot_date))

            report_tpl = self.env.get_template("report.html")
            for idx, rep in enumerate(data_reports):
                prev_rep = data_reports[idx - 1] if idx > 0 else None
                next_rep = data_reports[idx + 1] if idx + 1 < len(data_reports) else None
                body_html = _resolve_report_company_links(rep["body_html"], emitted_slugs)
                rep_html = report_tpl.render(
                    **self._ctx(
                        rel_root="../",
                        canonical_url=f"{self.site_url}/reports/{rep['slug']}.html" if self.site_url else "",
                        n_companies=n_companies,
                        report=rep,
                        body_html=body_html,
                        prev_report=prev_rep,
                        next_report=next_rep,
                        jsonld=_data_report_jsonld(rep, self.site_url, self.site_name, snapshot_date),
                        breadcrumb_jsonld=_reports_breadcrumb_jsonld(self.site_url, rep),
                    )
                )
                _write(os.path.join(reports_out, f"{rep['slug']}.html"), rep_html)
                auxiliary_pages.append((f"reports/{rep['slug']}.html", snapshot_date))
                emitted_reports.append(rep)

        # --- sitemap, robots, llms ----------------------------------------- #
        latest = _latest_as_of(published)
        self._write_sitemap(
            out_dir,
            [
                ("", latest),
                ("llms.txt", latest),
                ("methodology.html", latest),
                *hub_pages,
                *written_pages,
                *auxiliary_pages,
            ],
        )
        self._write_robots(out_dir)
        self._write_llms(out_dir, published, emitted_reports)

        return {
            "pages": len(written_pages) + len(research_only_pages) + len(hub_pages) + len(auxiliary_pages) + 4 + int(bool(collection_members["other-companies"])),
            "articles": len(written_pages),
            "research_only": len(research_only_pages),
            "withheld": len(unpublished),
            "hubs": len(hub_pages),
            "auxiliary_pages": len(auxiliary_pages),
            "reports": len(emitted_reports),
            "changes": len(changes),
            "rss": int(self._ctx()["rss_enabled"]),
        }

    def _write_sitemap(
        self, out_dir: str, entries: Iterable[str | tuple[str, str]]
    ) -> None:
        from xml.sax.saxutils import escape

        base = self.site_url or ""
        lines = ['<?xml version="1.0" encoding="UTF-8"?>']
        lines.append('<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">')
        for entry in entries:
            p, lastmod = (entry, "") if isinstance(entry, str) else entry
            loc = f"{base}/{p}" if base else (p or "index.html")
            lm = _w3c_date(lastmod)
            lm_xml = f"<lastmod>{lm}</lastmod>" if lm else ""
            lines.append(f"  <url><loc>{escape(loc)}</loc>{lm_xml}</url>")
        lines.append("</urlset>")
        _write(os.path.join(out_dir, "sitemap.xml"), "\n".join(lines) + "\n")

    def _write_robots(self, out_dir: str) -> None:
        lines = [
            "User-agent: *",
            "Allow: /",
            "",
            "User-agent: OAI-SearchBot",
            "Allow: /",
            "",
            "User-agent: ChatGPT-User",
            "Allow: /",
            "",
            "User-agent: GPTBot",
            "Allow: /",
            "",
            "User-agent: Claude-SearchBot",
            "Allow: /",
            "",
            "User-agent: Claude-User",
            "Allow: /",
            "",
            "User-agent: ClaudeBot",
            "Allow: /",
            "",
            "User-agent: PerplexityBot",
            "Allow: /",
            "",
            "User-agent: Perplexity-User",
            "Allow: /",
            "",
            "User-agent: Google-Extended",
            "Allow: /",
            "",
            "User-agent: Applebot-Extended",
            "Allow: /",
        ]
        if self.site_url:
            lines.extend(["", f"Sitemap: {self.site_url}/sitemap.xml", f"# LLMs: {self.site_url}/llms.txt"])
        _write(os.path.join(out_dir, "robots.txt"), "\n".join(lines) + "\n")

    def _write_llms(
        self,
        out_dir: str,
        published: Iterable[StatusReport],
        data_reports: Iterable[dict[str, Any]] = (),
    ) -> None:
        base = (self.site_url or "https://defunctcompanies.com").rstrip("/")
        reports = list(published)
        data_reports = list(data_reports)
        lines = [
            f"# {self.site_name} ({base}/)",
            "",
            "> Source-verified operational status reports, corporate histories, acquisitions, rebrands, and closure post-mortems for Shark Tank and consumer companies.",
            "",
            f"{self.site_name} tracks whether pitched and venture-backed companies are active, acquired, renamed, bankrupt, or defunct, citing primary filings, court records, press releases, and episode appearance records.",
            "",
            "## Core Reference Pages",
            f"- [Home & Company Status Directory]({base}/): Search and filter all {len(reports)} verified company status reports.",
            f"- [Research & Verification Methodology]({base}/methodology.html): Evidence standards, confidence thresholds, status definitions, and primary-source verification rules.",
            f"- [Data Reports (December 6, 2026 Snapshot)]({base}/reports/) · [Editorial Standards]({base}/editorial-standards/) · [Corrections]({base}/corrections/) · [Status Changes]({base}/changes/)",
            f"- [Privacy Policy]({base}/privacy.html) · [XML Sitemap]({base}/sitemap.xml)",
            "",
            "## Browse by Operational Status",
            f"- [Defunct Companies]({base}/status/defunct.html)",
            f"- [Active Companies]({base}/status/active.html)",
            f"- [Acquired Companies]({base}/status/acquired.html)",
            f"- [Renamed / Rebranded Companies]({base}/status/renamed.html)",
            f"- [Bankrupt Companies]({base}/status/bankrupt.html)",
            "",
            f"## Verified Company Reports ({len(reports)})",
        ]
        for r in reports:
            slug = r.company.slug
            status_val = r.status.value if hasattr(r.status, "value") else str(r.status)
            as_of = f" (as of {r.as_of})" if r.as_of else ""
            summary = " ".join((r.summary or "").split())
            lines.append(f"- [{r.company.name}]({base}/companies/{slug}.html) — **{status_val.upper()}**{as_of}: {summary}")
        if data_reports:
            lines.extend(["", "## Data Reports (December 6, 2026 Snapshot)"])
            for dr in data_reports:
                lines.append(f"- [{dr['title']}]({base}/reports/{dr['slug']}.html): {dr['description']}")
        _write(os.path.join(out_dir, "llms.txt"), "\n".join(lines) + "\n")


_W3C_DATE_RE = re.compile(r"^\d{4}(-\d{2}(-\d{2})?)?$")


def _w3c_date(value: str | None) -> str:
    """Return ``value`` if it is a W3C date (YYYY, YYYY-MM or YYYY-MM-DD)."""
    value = (value or "").strip()
    if not _W3C_DATE_RE.fullmatch(value):
        return ""
    if len(value) == 10:
        return full_date(value)
    try:
        datetime.strptime(value, "%Y" if len(value) == 4 else "%Y-%m")
    except ValueError:
        return ""
    return value


def _latest_as_of(reports: Iterable[StatusReport]) -> str:
    """Latest full ``YYYY-MM-DD`` as_of date among ``reports`` (or "")."""
    dates = [r.as_of for r in reports if full_date(r.as_of)]
    return max(dates) if dates else ""


def _itemlist_jsonld(
    title: str, url: str, members: Iterable[StatusReport], site_url: str
) -> str:
    items = []
    for i, r in enumerate(members, start=1):
        item: dict[str, Any] = {
            "@type": "ListItem",
            "position": i,
            "name": r.company.name,
        }
        if site_url:
            item["url"] = f"{site_url}/companies/{r.company.slug}.html"
        items.append(item)
    node: dict[str, Any] = {
        "@context": "https://schema.org",
        "@type": "ItemList",
        "name": title,
        "numberOfItems": len(items),
        "itemListElement": items,
    }
    if url:
        node["url"] = url
    return _json_for_script(node)


def _write(path: str, content: str) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(content)
