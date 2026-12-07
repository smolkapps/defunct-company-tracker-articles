#!/usr/bin/env python3
"""Audit a static build without network access or third-party dependencies.

Usage: python tools/audit_build.py --build-dir /tmp/site \
    --expected-origin https://example.com

Directory routes resolve to index.html. Extensionless routes are not silently
rewritten to .html. External article citations are deliberately not fetched.
JSON-LD is checked for strict JSON syntax and object/array structure, not against
remote schema.org contexts. Its @id fragments need not be HTML anchor IDs.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, field
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import sys
from urllib.parse import unquote, urljoin, urlsplit
import xml.etree.ElementTree as ET


@dataclass
class Page:
    anchors: set[str] = field(default_factory=set)
    links: list[tuple[str, str]] = field(default_factory=list)
    canonicals: list[str] = field(default_factory=list)
    jsonld: list[str] = field(default_factory=list)
    noindex: bool = False
    base: str | None = None


class PageParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.page = Page()
        self._jsonld: list[str] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr = {key: value or "" for key, value in attrs}
        if attr.get("id"):
            self.page.anchors.add(attr["id"])
        if tag == "a" and attr.get("name"):
            self.page.anchors.add(attr["name"])
        if tag == "base" and "href" in attr:
            if self.page.base is None:
                self.page.base = attr["href"]
            return
        if tag == "link" and "canonical" in attr.get("rel", "").lower().split():
            self.page.canonicals.append(attr.get("href", ""))
        if tag == "meta":
            name = attr.get("name", "").lower()
            content = attr.get("content", "")
            if name in {"robots", "googlebot", "bingbot"}:
                if set(re.split(r"[\s,;]+", content.lower())) & {"noindex", "none"}:
                    self.page.noindex = True
            if attr.get("property", "").lower() in {"og:url", "og:image"} or name == "twitter:image":
                self.page.links.append((content, "meta " + (attr.get("property") or name)))
        for key in ("href", "src", "action", "poster"):
            if key in attr:
                self.page.links.append((attr[key], f"{tag}[{key}]"))
        if tag == "object" and "data" in attr:
            self.page.links.append((attr["data"], "object[data]"))
        # Data URLs may contain commas. They are inline resources, not routes.
        if "srcset" in attr and not attr["srcset"].lstrip().lower().startswith("data:"):
            for candidate in attr["srcset"].split(","):
                if candidate.strip():
                    self.page.links.append((candidate.split()[0], f"{tag}[srcset]"))
        if tag == "script" and attr.get("type", "").split(";", 1)[0].strip().lower() == "application/ld+json":
            self._jsonld = []

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)
        self.handle_endtag(tag)

    def handle_data(self, data: str) -> None:
        if self._jsonld is not None:
            self._jsonld.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "script" and self._jsonld is not None:
            self.page.jsonld.append("".join(self._jsonld))
            self._jsonld = None

    def finish(self) -> Page:
        if self._jsonld is not None:
            # An unclosed script is still checked rather than silently omitted.
            self.page.jsonld.append("".join(self._jsonld))
        return self.page


def _origin(url: str) -> str:
    parts = urlsplit(url)
    if parts.scheme.lower() not in {"http", "https"} or not parts.hostname:
        raise ValueError("expected an absolute HTTP(S) URL")
    if parts.username is not None or parts.password is not None:
        raise ValueError("URL credentials are not allowed")
    port = parts.port  # Raises ValueError for malformed ports.
    host = parts.hostname.lower()
    if re.search(r"\s", host):
        raise ValueError("URL hostname contains whitespace")
    if ":" in host:
        host = f"[{host}]"
    if port is not None and port != {"http": 80, "https": 443}[parts.scheme.lower()]:
        host += f":{port}"
    return f"{parts.scheme.lower()}://{host}"


def _url_key(url: str, *, fragment: bool = False) -> str:
    parts = urlsplit(url)
    return _origin(url) + (parts.path or "/") + ("?" + parts.query if parts.query else "") + ("#" + parts.fragment if fragment and parts.fragment else "")


def _reject_constant(value: str) -> None:
    raise ValueError(f"non-JSON numeric constant {value}")


class BuildAudit:
    def __init__(self, build_dir: str | Path, expected_origin: str) -> None:
        parts = urlsplit(expected_origin)
        self.origin = _origin(expected_origin)
        if parts.path not in {"", "/"} or parts.query or parts.fragment:
            raise ValueError("expected origin must not contain a path, query or fragment")
        self.root = Path(build_dir).resolve()
        self.errors: list[str] = []
        self.pages: dict[Path, Page] = {}
        self._checked_xml: set[Path] = set()

    def error(self, source: str | Path, message: str) -> None:
        if isinstance(source, Path):
            source = source.relative_to(self.root).as_posix()
        self.errors.append(f"{source}: {message}")

    def page_url(self, path: Path) -> str:
        route = path.relative_to(self.root).as_posix()
        if route == "index.html":
            route = ""
        elif route.endswith("/index.html"):
            route = route[:-len("index.html")]
        return self.origin + "/" + route

    def resolve(self, url: str, source: str | Path, *, absolute: bool = False,
                base: str | None = None, anchor: bool = True) -> tuple[Path, str] | None:
        """Return a local file and resolved URL, recording failures on the way."""
        try:
            parts = urlsplit(url)
            if absolute and (parts.scheme.lower() not in {"http", "https"} or not parts.netloc):
                raise ValueError("must be an absolute HTTP(S) URL")
            if not absolute and parts.scheme and parts.scheme.lower() not in {"http", "https"}:
                return None
            resolved = urljoin(base or self.origin + "/", url)
            if _origin(resolved) != self.origin:
                if absolute:
                    raise ValueError(f"wrong origin, expected {self.origin}")
                return None
            target_parts = urlsplit(resolved)
            route = unquote(target_parts.path)
            if "\x00" in route or "\\" in route:
                raise ValueError("invalid local URL path")
            target = (self.root / route.lstrip("/")).resolve()
            if not target.is_relative_to(self.root):
                raise ValueError("URL escapes the build directory")
            if target.is_dir():
                target = (target / "index.html").resolve()
                if not target.is_relative_to(self.root):
                    raise ValueError("URL escapes the build directory")
            if not target.is_file():
                raise ValueError("missing local target")
            fragment = unquote(target_parts.fragment).split(":~:text=", 1)[0]
            if anchor and fragment and target in self.pages and fragment not in self.pages[target].anchors:
                raise ValueError(f"missing anchor #{fragment} in {target.relative_to(self.root)}")
            return target, resolved
        except (ValueError, OSError) as exc:
            self.error(source, f"{url!r}: {exc}")
            return None

    def advertised(self, url: str, source: str | Path, *, sitemap: bool = False) -> None:
        found = self.resolve(url, source, absolute=True)
        if not found:
            return
        path, resolved = found
        parts = urlsplit(resolved)
        if sitemap and (parts.query or parts.fragment):
            self.error(source, f"sitemap URL must not contain query or fragment: {url!r}")
        page = self.pages.get(path)
        if page is None:
            if sitemap and path == (self.root / "llms.txt"):
                return
            self.error(source, f"advertised URL is not an HTML page: {url!r}")
            return
        if page.noindex:
            self.error(source, f"advertises noindex page: {url!r}")
        if len(page.canonicals) != 1:
            self.error(source, f"advertised page needs exactly one canonical: {url!r}")
            return
        try:
            if _url_key(resolved) != _url_key(page.canonicals[0]):
                self.error(source, f"advertises noncanonical duplicate {url!r}; canonical is {page.canonicals[0]!r}")
        except ValueError:
            # The canonical check on the HTML page supplies the precise error.
            pass

    def check_sitemap(self, path: Path) -> None:
        if path in self._checked_xml:
            return
        self._checked_xml.add(path)
        tree = self.parse_xml(path)
        if tree is None:
            return
        tag = tree.tag.rsplit("}", 1)[-1]
        ns = "{http://www.sitemaps.org/schemas/sitemap/0.9}"
        if tree.tag not in {ns + "urlset", ns + "sitemapindex"}:
            self.error(path, "expected sitemap urlset or sitemapindex with the sitemap namespace")
            return
        entries = tree.findall(ns + ("url" if tag == "urlset" else "sitemap"))
        seen: set[str] = set()
        for entry in entries:
            locs = entry.findall(ns + "loc")
            if len(locs) != 1 or not (locs[0].text or "").strip():
                self.error(path, "each sitemap entry needs exactly one nonempty loc")
                continue
            url = (locs[0].text or "").strip()
            if url in seen:
                self.error(path, f"duplicate sitemap URL: {url!r}")
            seen.add(url)
            if tag == "urlset":
                self.advertised(url, path, sitemap=True)
            else:
                found = self.resolve(url, path, absolute=True, anchor=False)
                if found:
                    self.check_sitemap(found[0])

    def parse_xml(self, path: Path) -> ET.Element | None:
        try:
            if not path.resolve().is_relative_to(self.root):
                raise ValueError("XML symlink escapes the build directory")
            text = path.read_text(encoding="utf-8")
            if "<!DOCTYPE" in text.upper() or "<!ENTITY" in text.upper():
                raise ValueError("DTD/entity declarations are not permitted")
            return ET.fromstring(text)
        except (OSError, UnicodeError, ValueError, ET.ParseError) as exc:
            self.error(path, f"invalid XML: {exc}")
            return None

    def check_rss(self, path: Path) -> None:
        tree = self.parse_xml(path)
        if tree is None:
            return
        if tree.tag != "rss" or tree.get("version") != "2.0" or len(tree.findall("channel")) != 1:
            self.error(path, "expected RSS 2.0 with exactly one channel")
            return
        channel = tree.find("channel")
        assert channel is not None
        if len(channel.findall("link")) != 1:
            self.error(path, "RSS channel needs exactly one link")
        for link in channel.findall("link"):
            self.advertised((link.text or "").strip(), path)
        seen_guids: set[str] = set()
        for item in channel.findall("item"):
            if len(item.findall("link")) != 1:
                self.error(path, "RSS item needs exactly one link")
            for link in item.findall("link"):
                self.advertised((link.text or "").strip(), path)
            for guid in item.findall("guid"):
                value = (guid.text or "").strip()
                if not value or value in seen_guids:
                    self.error(path, f"empty or duplicate RSS GUID: {value!r}")
                seen_guids.add(value)
                if guid.get("isPermaLink", "true").lower() != "false":
                    self.advertised(value, path)
        # RSS atom:self links must also resolve to this origin locally.
        for link in tree.iter("{http://www.w3.org/2005/Atom}link"):
            if link.get("href"):
                self.resolve(link.get("href", ""), path, absolute=True, anchor=False)
        for url in tree.iter("url"):
            self.resolve((url.text or "").strip(), path, absolute=True, anchor=False)

    def check_robots(self) -> None:
        path = self.root / "robots.txt"
        try:
            if not path.resolve().is_relative_to(self.root):
                raise ValueError("robots.txt symlink escapes the build directory")
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeError, ValueError) as exc:
            self.error(path, f"cannot read robots.txt: {exc}")
            return
        sitemaps: list[str] = []
        has_agent = False
        for line in text.splitlines():
            line = line.split("#", 1)[0].strip()
            if not line or ":" not in line:
                continue
            key, value = (part.strip() for part in line.split(":", 1))
            if key.lower() == "user-agent" and value:
                has_agent = True
            elif key.lower() == "sitemap":
                sitemaps.append(value)
                found = self.resolve(value, path, absolute=True, anchor=False)
                if found:
                    self.check_sitemap(found[0])
            elif key.lower() == "host":
                if value.lower() != urlsplit(self.origin).netloc.lower():
                    self.error(path, f"wrong robots Host: {value!r}")
        if not has_agent:
            self.error(path, "missing User-agent directive")
        if not sitemaps:
            self.error(path, "missing absolute Sitemap directive")

    def run(self) -> list[str]:
        if not self.root.is_dir():
            return [f"{self.root}: build directory does not exist"]
        for path in sorted(self.root.rglob("*")):
            if path.suffix.lower() not in {".html", ".htm"} or not path.is_file():
                continue
            if not path.resolve().is_relative_to(self.root):
                self.error(path, "HTML symlink escapes the build directory")
                continue
            try:
                parser = PageParser()
                parser.feed(path.read_text(encoding="utf-8"))
                parser.close()
                self.pages[path.resolve()] = parser.finish()
            except (OSError, UnicodeError, ValueError) as exc:
                self.error(path, f"cannot parse HTML: {exc}")
        if not self.pages:
            self.error("build", "no HTML pages found")
        for path, page in self.pages.items():
            base = self.page_url(path)
            if page.base is not None:
                try:
                    base = urljoin(base, page.base)
                    if _origin(base) != self.origin:
                        self.error(path, f"base href points outside expected origin: {page.base!r}")
                except ValueError as exc:
                    self.error(path, f"invalid base href: {exc}")
                    base = self.page_url(path)
            for url, label in page.links:
                self.resolve(url, f"{path.relative_to(self.root)} {label}", base=base)
            if not page.noindex and len(page.canonicals) != 1:
                self.error(path, "indexable page needs exactly one canonical link")
            elif len(page.canonicals) > 1:
                self.error(path, "multiple canonical links")
            for canonical in page.canonicals:
                found = self.resolve(canonical, path, absolute=True, anchor=False)
                if found and found[0] not in self.pages:
                    self.error(path, f"canonical is not an HTML page: {canonical!r}")
                try:
                    if urlsplit(canonical).fragment:
                        self.error(path, f"canonical must not contain a fragment: {canonical!r}")
                except ValueError:
                    pass  # resolve() already recorded the malformed URL.
            for number, text in enumerate(page.jsonld, 1):
                try:
                    data = json.loads(text, parse_constant=_reject_constant)
                    if not isinstance(data, (dict, list)) or (isinstance(data, list) and any(not isinstance(node, dict) for node in data)):
                        raise ValueError("JSON-LD must be an object or array of objects")
                except (ValueError, RecursionError) as exc:
                    self.error(path, f"JSON-LD block {number} is invalid: {exc}")
        self.check_robots()
        sitemap = self.root / "sitemap.xml"
        self.check_sitemap(sitemap)
        rss = self.root / "rss.xml"
        self.check_rss(rss)
        # Audit extra discoverability documents as well as the required roots.
        for path in sorted(self.root.rglob("*.xml")):
            if path == rss or path in self._checked_xml:
                continue
            if path.name.startswith("sitemap"):
                self.check_sitemap(path)
            elif path.name.startswith("rss"):
                self.check_rss(path)
        return self.errors


def audit_build(build_dir: str | Path, expected_origin: str) -> list[str]:
    """Return actionable errors. Invalid CLI configuration raises ValueError."""
    return BuildAudit(build_dir, expected_origin).run()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", nargs="?", help="local build directory")
    parser.add_argument("--build-dir", type=Path, help="local build directory (alternative to positional)")
    parser.add_argument("--expected-origin", "--origin", required=True, help="configured HTTP(S) origin, without a path")
    args = parser.parse_args(argv)
    if bool(args.directory) == bool(args.build_dir):
        parser.error("provide exactly one local directory, positional or --build-dir")
    try:
        errors = audit_build(args.build_dir or args.directory, args.expected_origin)
    except ValueError as exc:
        parser.error(str(exc))
    if errors:
        for error in errors:
            print(f"ERROR: {error}", file=sys.stderr)
        print(f"Build audit failed: {len(errors)} error(s).", file=sys.stderr)
        return 1
    print(f"Build audit passed: {args.build_dir or args.directory} ({args.expected_origin.rstrip('/')}). No network requests made.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
