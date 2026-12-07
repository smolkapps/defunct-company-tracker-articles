"""Command-line interface for the defunct-company tracker.

    dct build  COMPANIES.json [--out site] [--cache .cache.json] [--no-cache]
               [--site-url URL] [--force] [--fixture FIXTURE.json]
               [--research-record RESEARCH.json]
    dct research COMPANIES.json [--out reports.json] [...]
    dct publish [--records GLOB ...] [--companies C.json --fixture F.json]
               [--records-only] [--out dist] [--site-url URL]
                                     # production build from reviewed records
    dct demo   [--out site]          # build the bundled sample, no API key
    dct status                       # show whether a live provider is available

`build` runs the full pipeline and emits a static site. `research` runs the
pipeline and dumps the verified reports as JSON (no HTML). `demo` uses the
bundled sample data + fixtures so the whole thing runs with zero credentials.

The provider is chosen automatically: live LLM when ``DCT_LLM_API_KEY`` is set,
otherwise the offline mock (seeded by ``--fixture`` if given, else empty so all
statuses come back unverified/UNKNOWN — which is the honest result with no data).
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import re
import sys
from typing import Any
from urllib.parse import urlsplit, urlunsplit

from . import __version__
from .cache import ReportCache
from .pipeline import load_companies, run_pipeline
from .providers import AnthropicProvider, MockProvider, default_provider
from .records import chronological_records, load_record_files, merge_records
from .site import SiteGenerator

_PKG_DIR = os.path.dirname(os.path.abspath(__file__))
# sample data is bundled inside the package so `dct demo` works when installed
SAMPLE_COMPANIES = os.path.join(_PKG_DIR, "data", "sample_companies.json")
SAMPLE_FIXTURE = os.path.join(_PKG_DIR, "data", "sample_fixture.json")
SAMPLE_RESEARCH = os.path.join(_PKG_DIR, "data", "research_batch*.json")
PRODUCTION_RESEARCH = SAMPLE_RESEARCH  # Compatibility alias, reviewed data only.
LEGACY_COMPANIES = os.path.join(_PKG_DIR, "data", "legacy-companies.json")
LEGACY_STATUSES = os.path.join(_PKG_DIR, "data", "legacy-statuses.json")
LEGACY_PITCH_RECORDS = os.path.join(_PKG_DIR, "data", "legacy-pitch-records.json")
SITE_CONFIG = os.path.join(_PKG_DIR, "data", "site-config.json")


def validate_site_origin(value: str) -> str:
    """An origin only: HTTP(S), valid host, no credentials/path/query/fragment."""
    if not isinstance(value, str) or not value or value != value.strip() or re.search(r"\s|[\\<>\"'\x00-\x1f]", value):
        raise ValueError("site URL must be a non-empty absolute HTTP(S) origin")
    try:
        parsed = urlsplit(value)
        port = parsed.port
        host = (parsed.hostname or "").encode("idna").decode("ascii").lower()
    except (ValueError, UnicodeError) as exc:
        raise ValueError("invalid site URL origin") from exc
    if parsed.scheme not in {"http", "https"} or not host or parsed.username is not None or parsed.password is not None:
        raise ValueError("site URL must be an absolute HTTP(S) origin without credentials")
    if parsed.netloc.endswith(":") or host.endswith(".."):
        raise ValueError("invalid site URL authority")
    if parsed.path not in {"", "/"} or parsed.query or parsed.fragment or "?" in value or "#" in value:
        raise ValueError("site URL must not contain a path, query or fragment")
    if ":" not in host:
        if any(not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label) for label in host.rstrip(".").split(".")):
            raise ValueError("invalid site URL hostname")
    netloc = f"[{host}]" if ":" in host else host.rstrip(".")
    if port is not None:
        if port == 0:
            raise ValueError("invalid site URL port")
        if not ((parsed.scheme == "https" and port == 443) or (parsed.scheme == "http" and port == 80)):
            netloc += f":{port}"
    return urlunsplit((parsed.scheme, netloc, "", "", ""))


def resolve_site_origin(args, *, production: bool = False) -> str:
    """CLI wins, then DCT_SITE_URL, GT_SITE, then versioned production config."""
    explicit = getattr(args, "site_url", None)
    if explicit is not None:
        return validate_site_origin(explicit)
    for variable in ("DCT_SITE_URL", "GT_SITE"):
        if variable in os.environ:
            return validate_site_origin(os.environ[variable])
    if not production:
        return ""
    path = getattr(args, "config", None) or os.environ.get("DCT_SITE_CONFIG") or SITE_CONFIG
    with open(path, encoding="utf-8") as fh:
        config = json.load(fh)
    if not isinstance(config, dict) or type(config.get("version")) is not int or config.get("version") != 1:
        raise ValueError("site configuration requires version 1")
    return validate_site_origin(config.get("site_url"))


def _load_fixture(path: str | None) -> dict[str, dict[str, Any]] | None:
    if not path:
        return None
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def _load_research_records(paths: list[str]) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for path in paths:
        with open(path, "r", encoding="utf-8") as fh:
            payload = json.load(fh)
        if not isinstance(payload, list):
            raise ValueError(f"research record file must contain a list: {path}")
        records.extend(payload)
    return records


def _make_provider(args) -> Any:
    """Honour an explicit --fixture by forcing the mock provider; else auto."""
    fixture = _load_fixture(getattr(args, "fixture", None))
    if getattr(args, "mock", False) or (
        fixture is not None and not AnthropicProvider.available()
    ):
        return MockProvider(fixture)
    return default_provider(fixture)


def cmd_build(args) -> int:
    companies = load_companies(args.companies)
    provider = _make_provider(args)
    cache = None if args.no_cache else ReportCache(args.cache, ttl_days=args.ttl)
    result = run_pipeline(companies, provider, cache=cache, force_refresh=args.force)
    gen = SiteGenerator(
        site_name=args.site_name,
        site_url=resolve_site_origin(args),
        umami_website_id=getattr(args, "umami_website_id", None),
        umami_script_url=getattr(args, "umami_script_url", None),
    )
    records = _load_research_records(getattr(args, "research_records", []))
    stats = gen.build(result, args.out, records)
    print(f"provider: {provider.name}")
    print(json.dumps({**result.summary(), **stats}, indent=2))
    print(f"site written to: {os.path.abspath(args.out)}")
    return 0


def cmd_research(args) -> int:
    companies = load_companies(args.companies)
    provider = _make_provider(args)
    cache = None if args.no_cache else ReportCache(args.cache, ttl_days=args.ttl)
    result = run_pipeline(companies, provider, cache=cache, force_refresh=args.force)
    payload = {
        "summary": result.summary(),
        "reports": [r.to_dict() for r in result.reports],
    }
    text = json.dumps(payload, indent=2, ensure_ascii=False)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(text)
        print(f"wrote {len(result.reports)} reports to {args.out}")
    else:
        print(text)
    return 0


def cmd_demo(args) -> int:
    args.companies = SAMPLE_COMPANIES
    args.fixture = SAMPLE_FIXTURE
    args.mock = True
    args.no_cache = True
    args.cache = ".dct-cache.json"
    args.ttl = 90.0
    args.force = True
    args.site_name = args.site_name or "Defunct Company Tracker (demo)"
    args.research_records = sorted(glob.glob(SAMPLE_RESEARCH))
    return cmd_build(args)


def cmd_publish(args) -> int:
    """Production build: statuses/citations come from reviewed research records.

    Records are converted to provider payloads (see :mod:`dct.records`) and run
    through the normal verification gate with the offline mock provider, so no
    network/LLM is ever touched and nothing bypasses ``verify_report``. Legacy
    companies without a research record (``--companies``/``--fixture``) are
    still included unless ``--records-only`` is given; when a company has a
    record, the record always wins over its legacy fixture entry.
    """
    site_url = resolve_site_origin(args, production=True)
    records = load_record_files(args.records or [PRODUCTION_RESEARCH])
    if not args.records:
        records.extend(load_record_files([LEGACY_PITCH_RECORDS]))
    legacy_companies = []
    legacy_fixture: dict[str, Any] = {}
    if not args.records_only:
        legacy_companies = load_companies(args.companies or LEGACY_COMPANIES)
        legacy_fixture = _load_fixture(args.fixture or LEGACY_STATUSES) or {}
    companies, fixture = merge_records(records, legacy_companies, legacy_fixture)
    provider = MockProvider(fixture)
    result = run_pipeline(companies, provider, cache=None, force_refresh=True)
    for report in result.reports:
        report.retrieved_at = ""  # Local builds are not a new editorial review.
    gen = SiteGenerator(
        site_name=args.site_name,
        site_url=site_url,
        umami_website_id=getattr(args, "umami_website_id", None),
        umami_script_url=getattr(args, "umami_script_url", None),
    )
    stats = gen.build(result, args.out, chronological_records(records))
    print(f"provider: records ({len(records)} reviewed records)")
    print(json.dumps({**result.summary(), **stats}, indent=2))
    print(f"site written to: {os.path.abspath(args.out)}")
    return 0


def cmd_status(args) -> int:
    available = AnthropicProvider.available()
    print(
        json.dumps(
            {
                "version": __version__,
                "live_provider_available": available,
                "api_key_env": AnthropicProvider.API_KEY_ENV,
                "active_provider": "anthropic" if available else "mock",
            },
            indent=2,
        )
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="dct", description=__doc__.splitlines()[0])
    p.add_argument("--version", action="version", version=f"dct {__version__}")
    sub = p.add_subparsers(dest="command", required=True)

    def add_umami(sp):
        sp.add_argument(
            "--umami-website-id",
            default=None,
            help="Umami analytics website ID (default: DCT_UMAMI_WEBSITE_ID / UMAMI_WEBSITE_ID env)",
        )
        sp.add_argument(
            "--umami-script-url",
            default=None,
            help="Umami analytics script URL (default: https://umami.smolkin.org/script.js)",
        )

    def add_common(sp):
        sp.add_argument("--cache", default=".dct-cache.json", help="cache file path")
        sp.add_argument("--no-cache", action="store_true", help="disable caching")
        sp.add_argument("--ttl", type=float, default=90.0, help="cache TTL in days")
        sp.add_argument(
            "--force", action="store_true", help="ignore cache, re-research"
        )
        sp.add_argument("--fixture", help="mock provider fixture JSON (forces mock)")
        sp.add_argument(
            "--mock", action="store_true", help="force the offline mock provider"
        )
        sp.add_argument(
            "--site-url", default=None, help="absolute site origin for sitemap/JSON-LD"
        )
        sp.add_argument("--site-name", default="Defunct Company Tracker")
        add_umami(sp)

    b = sub.add_parser("build", help="research companies and generate the static site")
    b.add_argument("companies", help="path to companies JSON")
    b.add_argument("--out", default="site", help="output directory")
    b.add_argument(
        "--research-record",
        dest="research_records",
        action="append",
        default=[],
        help="detailed research-record JSON list to render (repeatable)",
    )
    add_common(b)
    b.set_defaults(func=cmd_build)

    r = sub.add_parser(
        "research", help="research companies and dump verified reports JSON"
    )
    r.add_argument("companies", help="path to companies JSON")
    r.add_argument("--out", help="write reports JSON here (default: stdout)")
    add_common(r)
    r.set_defaults(func=cmd_research)

    d = sub.add_parser("demo", help="build the bundled sample site with no API key")
    d.add_argument("--out", default="site", help="output directory")
    d.add_argument("--site-url", default=None)
    d.add_argument("--site-name", default="")
    add_umami(d)
    d.set_defaults(func=cmd_demo)

    pb = sub.add_parser(
        "publish",
        help="production build from reviewed research records (no API key)",
    )
    pb.add_argument("--out", default="dist", help="output directory")
    pb.add_argument(
        "--records",
        action="append",
        default=[],
        help="research-record JSON file or glob (repeatable; default: bundled)",
    )
    pb.add_argument(
        "--companies", help="legacy companies JSON (default: dedicated production data)"
    )
    pb.add_argument("--fixture", help="legacy status JSON (default: dedicated production data)")
    pb.add_argument(
        "--records-only",
        action="store_true",
        help="publish only companies that have a reviewed research record",
    )
    pb.add_argument("--site-url", default=None, help="absolute HTTP(S) site origin")
    pb.add_argument("--config", help="versioned site configuration JSON")
    pb.add_argument("--site-name", default="Defunct Company Tracker")
    add_umami(pb)
    pb.set_defaults(func=cmd_publish)

    s = sub.add_parser("status", help="show whether a live LLM provider is configured")
    s.set_defaults(func=cmd_status)

    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except FileNotFoundError as e:
        print(f"error: file not found: {e.filename}", file=sys.stderr)
        return 2
    except (ValueError, json.JSONDecodeError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
