"""Offline build audit fixtures and packaged-resource regression tests."""
from pathlib import Path
import re
import shutil
import subprocess
import sys
import zipfile

import pytest

# tools is a repository-local CLI, intentionally not an installed dct dependency.
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.audit_build import audit_build, main  # noqa: E402

ORIGIN = "https://example.test"
NS = "http://www.sitemaps.org/schemas/sitemap/0.9"


def write(root, route, text):
    path = root / route
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def html(route, body="", *, noindex=False, canonical=None):
    canonical = ORIGIN + route if canonical is None else canonical
    return (
        '<!doctype html><html><head>'
        f'<link rel="canonical" href="{canonical}">'
        + ('<meta name="robots" content="noindex, follow">' if noindex else '')
        + '<script type="application/ld+json">{"@context":"https://schema.org","@type":"WebPage"}</script>'
        + '</head><body>' + body + '</body></html>'
    )


def sitemap(root, urls):
    return write(root, "sitemap.xml", f'<urlset xmlns="{NS}">' + ''.join(f'<url><loc>{url}</loc></url>' for url in urls) + '</urlset>')


def rss(root, item_url=None, *, guid="urn:test:one", permalink="false"):
    item = '' if item_url is None else f'<item><title>Change</title><link>{item_url}</link><guid isPermaLink="{permalink}">{guid}</guid></item>'
    return write(root, "rss.xml", f'<rss version="2.0"><channel><title>Changes</title><link>{ORIGIN}/changes/</link><description>Changes</description>{item}</channel></rss>')


@pytest.fixture
def build(tmp_path):
    write(tmp_path, "index.html", html("/", '<a href="changes/#event">Changes</a><a href="https://outside.test/never-fetched">Source</a>'))
    write(tmp_path, "changes/index.html", html("/changes/", '<h2 id="event">Event</h2><a href="../index.html">Home</a><a href="#event">Event</a><img src="../assets/icon.png">'))
    write(tmp_path, "assets/icon.png", "synthetic image")
    write(tmp_path, "robots.txt", f'User-agent: *\nAllow: /\nSitemap: {ORIGIN}/sitemap.xml\n')
    sitemap(tmp_path, [ORIGIN + "/", ORIGIN + "/changes/"])
    rss(tmp_path, ORIGIN + "/changes/#event")
    return tmp_path


def assert_error(build, text):
    errors = audit_build(build, ORIGIN)
    assert any(text in error for error in errors), errors


def test_valid_build_never_opens_network(build, monkeypatch):
    import socket
    import urllib.request

    def forbidden(*args, **kwargs):
        raise AssertionError("the audit must not open a network connection")

    monkeypatch.setattr(socket, "create_connection", forbidden)
    monkeypatch.setattr(urllib.request, "urlopen", forbidden)
    assert audit_build(build, ORIGIN) == []


@pytest.mark.parametrize("url", ["../missing.html", "/missing/", "missing.css", "//example.test/missing.html"])
def test_missing_internal_route(build, url):
    write(build, "changes/index.html", html("/changes/", f'<a href="{url}">Broken</a>'))
    assert_error(build, "missing local target")


def test_relative_paths_queries_encoded_anchors_and_named_anchors(build):
    write(build, "changes/index.html", html("/changes/", '<a name="old-anchor"></a><h2 id="with space">Event</h2><h2 id="event">Event</h2><a href="../index.html?view=all">Home</a><a href="#with%20space">Space</a><a href="#old-anchor">Old</a><a href="#event:~:text=Event">Text</a><a href="mailto:editor@example.test">Mail</a>'))
    assert audit_build(build, ORIGIN) == []


def test_base_href_applies_to_relative_links(build):
    write(build, "index.html", html("/", '<base href="/changes/"><a href="#event">Event</a>'))
    assert audit_build(build, ORIGIN) == []


def test_external_base_is_reported(build):
    write(build, "index.html", html("/", '<base href="https://outside.test/"><a href="missing">Link</a>'))
    assert_error(build, "base href points outside expected origin")


def test_missing_anchor(build):
    write(build, "index.html", html("/", '<a href="changes/#absent">Broken</a>'))
    assert_error(build, "missing anchor #absent")


def test_srcset_assets(build):
    write(build, "index.html", html("/", '<img srcset="assets/icon.png 1x, assets/missing.png 2x">'))
    assert_error(build, "assets/missing.png")


def test_local_path_escape(build):
    write(build, "index.html", html("/", '<a href="/%2e%2e/secret.html">Outside</a>'))
    assert_error(build, "URL escapes the build directory")


def test_symlink_asset_escape(build, tmp_path):
    outside = tmp_path.parent / (tmp_path.name + "-outside.txt")
    outside.write_text("outside", encoding="utf-8")
    (build / "assets" / "escape.txt").symlink_to(outside)
    write(build, "index.html", html("/", '<a href="assets/escape.txt">Outside</a>'))
    assert_error(build, "URL escapes the build directory")


@pytest.mark.parametrize("payload", ['{"broken":}', '{"value":NaN}', '42', '["not a node"]', ''])
def test_invalid_jsonld(build, payload):
    write(build, "index.html", html("/", f'<script type="application/ld+json">{payload}</script>'))
    assert_error(build, "JSON-LD block 2 is invalid")


def test_jsonld_graph_ids_are_not_html_anchors(build):
    write(build, "index.html", html("/", '<script type="application/ld+json">[{"@id":"https://example.test/#publisher"}]</script>'))
    assert audit_build(build, ORIGIN) == []


@pytest.mark.parametrize("route", ["sitemap.xml", "rss.xml"])
def test_malformed_xml(build, route):
    write(build, route, '<broken>')
    assert_error(build, "invalid XML")


def test_xml_entities_are_rejected(build):
    write(build, "rss.xml", '<!DOCTYPE rss [<!ENTITY x "bad">]><rss/>')
    assert_error(build, "DTD/entity declarations")


@pytest.mark.parametrize("where", ["sitemap", "rss", "robots", "canonical"])
def test_wrong_configured_origin(build, where):
    wrong = "https://wrong.test/changes/"
    if where == "sitemap":
        sitemap(build, [wrong])
    elif where == "rss":
        rss(build, wrong)
    elif where == "robots":
        write(build, "robots.txt", 'User-agent: *\nSitemap: https://wrong.test/sitemap.xml\n')
    else:
        write(build, "index.html", html("/", canonical="https://wrong.test/"))
    assert_error(build, "wrong origin")


@pytest.mark.parametrize("where", ["sitemap", "rss", "robots", "canonical"])
def test_relative_discovery_urls_are_rejected(build, where):
    if where == "sitemap":
        sitemap(build, ["changes/"])
    elif where == "rss":
        rss(build, "changes/#event")
    elif where == "robots":
        write(build, "robots.txt", 'User-agent: *\nSitemap: /sitemap.xml\n')
    else:
        write(build, "index.html", html("/", canonical="/"))
    assert_error(build, "must be an absolute HTTP(S) URL")


@pytest.mark.parametrize("where", ["sitemap", "rss"])
def test_noindex_pages_are_not_advertised(build, where):
    write(build, "private.html", html("/private.html", noindex=True))
    if where == "sitemap":
        sitemap(build, [ORIGIN + "/private.html"])
    else:
        rss(build, ORIGIN + "/private.html")
    assert_error(build, "advertises noindex page")


def test_noindex_unadvertised_page_is_allowed(build):
    write(build, "private.html", '<meta name="robots" content="noindex,follow">')
    assert audit_build(build, ORIGIN) == []


@pytest.mark.parametrize("where", ["sitemap", "rss"])
def test_noncanonical_duplicates_are_not_advertised(build, where):
    write(build, "alias.html", html("/alias.html", canonical=ORIGIN + "/changes/"))
    if where == "sitemap":
        sitemap(build, [ORIGIN + "/alias.html"])
    else:
        rss(build, ORIGIN + "/alias.html")
    assert_error(build, "advertises noncanonical duplicate")


def test_index_html_alias_not_advertised(build):
    sitemap(build, [ORIGIN + "/index.html"])
    assert_error(build, "advertises noncanonical duplicate")


def test_directory_without_trailing_slash_not_advertised(build):
    sitemap(build, [ORIGIN + "/changes"])
    assert_error(build, "advertises noncanonical duplicate")


def test_feed_fragment_must_exist(build):
    rss(build, ORIGIN + "/changes/#absent")
    assert_error(build, "missing anchor #absent")


def test_feed_permalink_guid_is_checked(build):
    rss(build, ORIGIN + "/changes/#event", guid="https://wrong.test/item", permalink="true")
    assert_error(build, "wrong origin")


def test_rss_duplicate_guids(build):
    path = rss(build, ORIGIN + "/changes/#event")
    text = path.read_text()
    item = text[text.index('<item>'):text.index('</item>') + len('</item>')]
    path.write_text(text.replace('</channel>', item + '</channel>'), encoding="utf-8")
    assert_error(build, "duplicate RSS GUID")


def test_sitemap_duplicate_query_and_fragment(build):
    sitemap(build, [ORIGIN + "/", ORIGIN + "/", ORIGIN + "/changes/#event", ORIGIN + "/?view=one"])
    assert_error(build, "duplicate sitemap URL")
    assert_error(build, "query or fragment")


def test_sitemap_index_is_followed_locally(build):
    write(build, "sitemap-part.xml", f'<urlset xmlns="{NS}"><url><loc>{ORIGIN}/missing.html</loc></url></urlset>')
    write(build, "sitemap.xml", f'<sitemapindex xmlns="{NS}"><sitemap><loc>{ORIGIN}/sitemap-part.xml</loc></sitemap></sitemapindex>')
    assert_error(build, "missing local target")


def test_sitemap_index_cycle_is_finite(build):
    write(build, "sitemap.xml", f'<sitemapindex xmlns="{NS}"><sitemap><loc>{ORIGIN}/sitemap.xml</loc></sitemap></sitemapindex>')
    assert audit_build(build, ORIGIN) == []


@pytest.mark.parametrize("route", ["robots.txt", "sitemap.xml", "rss.xml"])
def test_required_discovery_files(build, route):
    (build / route).unlink()
    assert_error(build, route)


def test_missing_canonical(build):
    write(build, "orphan.html", '<p>Missing canonical</p>')
    assert_error(build, "indexable page needs exactly one canonical")


def test_malformed_canonical_reports_error_without_crashing(build):
    write(build, "index.html", html("/", canonical="https://[broken/"))
    assert_error(build, "Invalid IPv6 URL")


def test_duplicate_canonical(build):
    write(build, "index.html", html("/", f'<link rel="canonical" href="{ORIGIN}/">'))
    assert_error(build, "exactly one canonical")


def test_robots_requires_sitemap_and_agent(build):
    write(build, "robots.txt", 'Allow: /\n')
    assert_error(build, "missing User-agent directive")
    assert_error(build, "missing absolute Sitemap directive")


def test_cli_pass_and_fail(build, capsys):
    assert main(["--build-dir", str(build), "--expected-origin", ORIGIN]) == 0
    assert "Build audit passed" in capsys.readouterr().out
    (build / "rss.xml").unlink()
    assert main([str(build), "--origin", ORIGIN]) == 1
    assert "ERROR: rss.xml" in capsys.readouterr().err


@pytest.mark.parametrize("origin", ["example.test", "https://example.test/subpath", "https://example.test/?x=1", "https://example.test/#x", "https://user@example.test", "https://example.test:bad"])
def test_invalid_configuration(build, origin):
    with pytest.raises(ValueError):
        audit_build(build, origin)


def test_nonexistent_build_directory(tmp_path):
    assert "does not exist" in audit_build(tmp_path / "missing", ORIGIN)[0]


def test_empty_build_directory(tmp_path):
    assert_error(tmp_path, "no HTML pages found")


def test_current_generator_build_passes(tmp_path):
    from dct.pipeline import PipelineResult
    from dct.site import SiteGenerator

    SiteGenerator(site_url=ORIGIN).build(PipelineResult(reports=[]), str(tmp_path))
    assert audit_build(tmp_path, ORIGIN) == []


def test_wheel_contains_static_assets_and_json_data(tmp_path):
    """Build a disposable source copy, never leave build/egg-info in the repo."""
    source = tmp_path / "source"
    source.mkdir()
    for filename in ("pyproject.toml", "README.md", "LICENSE"):
        shutil.copy2(ROOT / filename, source / filename)
    shutil.copytree(ROOT / "src", source / "src", ignore=shutil.ignore_patterns("__pycache__", "*.egg-info"))
    # Catch future nested research data and binary icon directory additions.
    write(source / "src/dct", "data/nested/fixture.json", '{}')
    write(source / "src/dct", "static/nested/fixture.png", 'binary fixture')
    dist = tmp_path / "dist"
    result = subprocess.run(
        [sys.executable, "-c", "from setuptools.build_meta import build_wheel; import sys; build_wheel(sys.argv[1])", str(dist)],
        cwd=source, capture_output=True, text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    wheel = next(dist.glob("*.whl"))
    with zipfile.ZipFile(wheel) as archive:
        members = set(archive.namelist())
        for directory in ("static", "data"):
            for path in (source / "src/dct" / directory).rglob("*"):
                if path.is_file():
                    assert "dct/" + path.relative_to(source / "src/dct").as_posix() in members
        metadata_name = next(name for name in members if name.endswith(".dist-info/METADATA"))
        metadata = archive.read(metadata_name).decode()
        normalized = re.sub(r"\s+", "", metadata).replace("'", '"')
        assert 'Requires-Dist:jsonschema[format]>=4.23;extra=="test"' in normalized
