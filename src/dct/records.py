"""Reviewed records are production truth, with explicit status-only evidence.

Historical exceptions are content-pinned in historical-status-audit.json. They
never grant permission to a future revision or to an unrelated episode claim.
All validated versions remain available to the renderer for observed history.
"""
from __future__ import annotations

import glob
import hashlib
import json
from datetime import date
from pathlib import Path
import re
import unicodedata
from typing import Any, Iterable

from .models import Company, slugify

RECORD_STATUS_MAP = {
    "operating": "active", "renamed": "renamed", "acquired": "acquired",
    "merged": "merged", "closed": "defunct", "dissolved": "defunct",
    "canceled": "canceled", "bankrupt": "bankrupt",
    "dissolved_recreated": "dissolved_recreated", "unresolved": "unknown",
}
BACKING_LEVELS = ("verified_fact", "strong_corroboration", "credible_report")
CONFIDENCE_MAP = {"high": 0.9, "medium": 0.7, "low": 0.4}
SHARK_TANK_TAG = "shark-tank"
_AUDIT_PATH = Path(__file__).with_name("data") / "historical-status-audit.json"
_STATUS_ID = re.compile(r"(?:^|[-_])STATUS(?:[-_]\d+)?$", re.I)


def normalize_identity(name: str) -> str:
    """Normalize spelling, case and whitespace, not legal or brand identity."""
    return " ".join(unicodedata.normalize("NFKC", name).casefold().split())


def record_fingerprint(record: dict[str, Any]) -> str:
    content = {k: v for k, v in record.items() if not str(k).startswith('_')}
    if record.get('_original_company_name') is not None:
        content = {**content, 'company': {**content['company'], 'name': record['_original_company_name']}}
    text = json.dumps(content, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _audit_entry(record: dict[str, Any]) -> dict[str, Any]:
    if not _AUDIT_PATH.exists():
        return {}
    audit = json.loads(_AUDIT_PATH.read_text(encoding="utf-8"))
    original_name = record.get('_original_company_name')
    if original_name is not None:
        record = {k: v for k, v in record.items() if k != '_original_company_name'}
        record = {**record, 'company': {**record['company'], 'name': original_name}}
    return audit.get("records", {}).get(record_fingerprint(record), {})


def load_record_files(patterns: Iterable[str]) -> list[dict[str, Any]]:
    paths: set[str] = set()
    for pattern in patterns:
        matched = glob.glob(pattern)
        if not matched:
            raise FileNotFoundError(2, "no research records match", pattern)
        paths.update(str(Path(p).resolve()) for p in matched)
    records: list[dict[str, Any]] = []
    for path in sorted(paths):
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
        if not isinstance(payload, list) or any(not isinstance(r, dict) for r in payload):
            raise ValueError(f"research record file must contain a list of objects: {path}")
        if any(any(str(k).startswith('_') for k in r) for r in payload):
            raise ValueError(f"research records may not contain internal adapter fields: {path}")
        if Path(path).name in {
            'research_batch_2026-12-06_companions.json',
            'research_batch_2026-12-07_withheld-review.json',
        }:
            # Render-only metadata, never evidence permission. JSON inputs
            # cannot set it, and content fingerprints exclude internal fields.
            payload = [{**r, '_verbatim_notes': True} for r in payload]
        records.extend(payload)
    return records


def _status_claims(record: dict[str, Any], source_ids: set[str]) -> list[dict]:
    """Only explicit verdict claims, or individually pinned historical claims."""
    audit = _audit_entry(record)
    if audit.get("withhold_reason"):
        return []
    approved = audit.get("claims", {})
    out = []
    for claim in record.get("claims", []):
        cid = str(claim.get("id", ""))
        if not (_STATUS_ID.search(cid) or cid in approved):
            continue
        if claim.get("evidence_level") not in BACKING_LEVELS:
            continue
        selected = approved.get(cid, claim.get("source_ids", []))
        if selected and all(sid in source_ids for sid in selected):
            out.append({**claim, "source_ids": list(selected)})
    return out


def _supports_state(text: str, raw: str, company_names: list[str] | None = None) -> bool:
    """A status label is not enough if its text describes a different event.

    This is a conservative syntax guard, not automated fact checking. Reviewers
    must still ensure every referenced source actually supports the verdict.
    """
    text = text.casefold()
    patterns = {
        "operating": r"\b(operating|operational|operates|active|commercial presence|current .*storefront|current .*catalog|still (sells|trades|offers)|continues (?:to (offer|sell|trade|operate)|offering|selling|trading|operating))\b",
        "acquired": r"\b(acquired|acquisition|bought by|purchased by|now (part of|owned by))\b",
        "merged": r"\b(merged|merger)\b",
        "renamed": r"\b(renamed|rebranded|rebrand|is now|new name)\b",
        "closed": r"\b(closed|ceased operations|shut down|shutdown|out of business)\b",
        "dissolved": r"\b(dissolved|dissolution)\b",
        "bankrupt": r"\b(bankrupt|bankruptcy|chapter (7|11))\b",
        "canceled": r"\b(cancelled|canceled|cancellation)\b",
        "dissolved_recreated": r"\b(dissolved|dissolution)\b.*\b(recreated|reconstituted|new entity)\b",
    }
    if not re.search(patterns.get(raw, r"(?!)"), text):
        return False
    state_words = {
        'operating': r'operating|operational|operate(?:s)?|active|continues? (?:to (?:offer|sell|trade|operate)|offering|selling|trading|operating)',
        'closed': r'closed|ceased|shut down|shutdown',
        'bankrupt': r'bankrupt|bankruptcy|chapter',
        'acquired': r'acquired|acquisition|bought|purchased',
        'dissolved': r'dissolved|dissolution',
        'renamed': r'renamed|rebrand', 'merged': r'merged|merger',
        'canceled': r'canceled|cancelled|cancellation',
        'dissolved_recreated': r'dissolved|recreated',
    }
    if re.search(r'\b(?:not|never|no)\b[^.;]{0,30}\b(?:' + state_words.get(raw, r'(?!)') + r')\b', text):
        return False
    if raw == 'acquired':
        passive = re.search(r'\b(acquired by|(?:was|were) acquired|is acquired|has been acquired|bought by|purchased by|now (?:part of|owned by))\b', text)
        target = any(re.search(r'\b(?:acquired|acquisition of)\b[^.;]*' + re.escape(name.casefold()), text)
                     for name in (company_names or []) if name)
        if not passive and not target:
            return False
    if raw in {'closed', 'bankrupt', 'dissolved'} and company_names:
        mentioned = any(name.casefold() in text for name in company_names if name)
        implied_subject = re.match(r'^(?:was |is |has |the company |the business |closed|dissolved|filed|bankrupt)', text)
        if not mentioned and not implied_subject:
            return False
        if re.search(r'\b(?:parent|affiliate|supplier|investor)\b[^.;]*(?:filed|bankrupt|chapter|closed|dissolved)', text):
            return False
    if raw != "operating":
        # A planned transaction, negation or a discussion of somebody else's
        # financing is not a completed corporate transition.
        if re.search(r"\b(not (?:been )?(?:acquired|closed|bankrupt|dissolved)|does not establish|not evidence|rumou?r|may have|appears to|plans? to|will (?:be |close)|agreed to (?:buy|acquire)|offer to (?:buy|acquire))\b", text):
            return False
        if raw in {"closed", "bankrupt", "dissolved"} and re.search(r"\b(deal|investment|financing) (?:did not close|closed|closing)\b", text):
            return False
    return True


def _source_is_status_evidence(source: dict[str, Any], raw: str) -> bool:
    descriptor = " ".join(str(source.get(k) or "") for k in ("title", "source_type", "notes")).casefold()
    if re.search(r"episode roster|episode database|appearance index|official (?:pitch|episode)|pitch data|video provenance|archive attempt|no retrievable snapshot|unrelated", descriptor):
        return False
    if raw in {"closed", "dissolved", "bankrupt"} and re.search(r"affiliate|reseller|patent|trademark|product.safety recall|funding|investment terms", descriptor):
        return False
    if raw in {'closed', 'dissolved', 'bankrupt'}:
        terminal_terms = {
            'closed': r'\b(closed|closure|ceased operations|shut down|shutdown|liquidat\w*|defunct|out of business)\b',
            'dissolved': r'\b(dissolved|dissolution)\b',
            'bankrupt': r'\b(bankrupt\w*|chapter (?:7|11))\b',
        }
        # A verdict may reference a dossier's founder exit or registry identity
        # source for context. That source is not a second terminal support.
        if not re.search(terminal_terms[raw], descriptor):
            return False
        if re.search(r'\b(?:parent|affiliate|investor)\b[^.;]*(?:bankrupt|chapter|closed|dissolved)', descriptor):
            return False
    return True


def record_to_payload(record: dict[str, Any]) -> dict[str, Any]:
    raw = str(record.get("status", "")).strip().lower()
    status = RECORD_STATUS_MAP.get(raw, "unknown")
    sources = {s["id"]: s for s in record.get("sources", []) if s.get("id")}
    audit = _audit_entry(record)
    claims = _status_claims(record, set(sources)) if status != "unknown" else []
    company_names = [record.get('company', {}).get('name', ''), *record.get('company', {}).get('aliases', [])]
    claims = [c for c in claims if _supports_state(str(c.get("text", "")), raw, company_names)
              or c.get("id") in audit.get("claims", {})]
    reason = audit.get("withhold_reason")
    if status != "unknown" and not claims:
        reason = reason or "No explicit, sufficiently supported status claim matches the reviewed verdict."
        status = "unknown"
    cited = list(dict.fromkeys(sid for c in claims for sid in c.get("source_ids", [])
                              if sid in sources and _source_is_status_evidence(sources[sid], raw)))
    if status != "unknown" and not cited:
        status = "unknown"
        reason = "The verdict has no usable status-specific source; episode or unrelated evidence cannot support it."
    if status == "unknown":
        unresolved = next((c.get("text") for c in record.get("claims", [])
                           if c.get("evidence_level") == "unresolved"), None)
        return {"status": "unknown", "summary": reason or unresolved or
                "Current status is unresolved in the reviewed research record.",
                "as_of": str(record.get("as_of") or ""), "successor": None,
                "confidence": 0.0, "citations": [], "flags": [reason] if reason else []}
    citations = []
    for sid in cited:
        src = sources[sid]
        if not src.get("url"):
            continue
        kind = str(src.get('source_type') or '').casefold()
        # A company's original statement and its wire/SEC release copies are
        # the same issuer support, even when titles differ. This requires no
        # extra fields in the existing research-record schema.
        issuer_source = bool(re.search(r'press release|company announcement|official company|official.*brand|company.*(?:site|release)|first.party', kind)) or kind == 'official site'
        publisher = src.get('publisher') or ('company:' + normalize_identity(record['company']['name']) if issuer_source else None)
        citations.append({"title": src.get("title") or src["url"], "url": src["url"],
                          "snippet": src.get("notes") or src.get("source_type"),
                          "published": src.get("published"), "source_type": src.get("source_type"),
                          "publisher": publisher, "evidence_origin": src.get("evidence_origin")})
    return {"status": status, "summary": claims[0]["text"],
            "as_of": str(record.get("as_of") or ""),
            "successor": (record.get("company") or {}).get("successor_or_acquirer") or None,
            "confidence": CONFIDENCE_MAP.get(str(record.get("confidence", "")).lower(), 0.5),
            "citations": citations}


def _validate_record(record: dict[str, Any]) -> None:
    company = record.get("company")
    if not isinstance(company, dict) or not isinstance(company.get("name"), str) or not company["name"].strip():
        raise ValueError("research record company requires a non-empty name")
    aliases = company.get('aliases', [])
    if not isinstance(aliases, list) or any(not isinstance(a, str) or not a.strip() for a in aliases):
        raise ValueError(f"invalid company aliases for {company['name']}")
    if record.get("status") not in RECORD_STATUS_MAP:
        raise ValueError(f"invalid reviewed status for {company['name']}")
    as_of = record.get("as_of")
    # Dedicated legacy pitch entries explicitly preserve an unknown review date.
    if as_of != "":
        if not isinstance(as_of, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", as_of):
            raise ValueError(f"invalid as_of review date for {company['name']}: {as_of}")
        date.fromisoformat(as_of)
    elif not record.get("legacy_review_date_unknown"):
        raise ValueError(f"missing as_of review date for {company['name']}")
    for key in ("claims", "sources"):
        if not isinstance(record.get(key), list) or any(not isinstance(x, dict) for x in record[key]):
            raise ValueError(f"{key} must be a list of objects for {company['name']}")
        ids = [item.get("id") for item in record[key]]
        if any(not isinstance(i, str) or not i for i in ids) or len(ids) != len(set(ids)):
            raise ValueError(f"duplicate or missing {key} IDs for {company['name']}")
    source_ids = {s['id'] for s in record['sources']}
    for claim in record['claims']:
        if not isinstance(claim.get('source_ids'), list) or any(not isinstance(s, str) for s in claim['source_ids']):
            raise ValueError(f"invalid claim source_ids for {company['name']}")
        if not set(claim['source_ids']) <= source_ids:
            raise ValueError(f"dangling claim source ID for {company['name']}")


def chronological_records(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Resolve aliases and retain all versions in chronological, stable order.

    A declared alias may connect an earlier primary name to a later primary
    name. A shared alias between otherwise distinct primaries is ambiguous.
    Returned copies use the latest primary name for renderer lookup only;
    original records, claims and review dates are never mutated.
    """
    for record in records:
        _validate_record(record)
    parents = list(range(len(records)))
    def root(i):
        while parents[i] != i:
            parents[i] = parents[parents[i]]
            i = parents[i]
        return i
    primary = [normalize_identity(r['company']['name']) for r in records]
    names = [{primary[i], *(normalize_identity(a) for a in r['company'].get('aliases', []))}
             for i, r in enumerate(records)]
    for i in range(len(records)):
        for j in range(i):
            overlap = names[i] & names[j]
            if overlap and (primary[i] in names[j] or primary[j] in names[i]):
                parents[root(i)] = root(j)
            elif overlap:
                raise ValueError(f"ambiguous shared company alias: {sorted(overlap)}")
    groups: dict[int, list[dict[str, Any]]] = {}
    for i, r in enumerate(records):
        groups.setdefault(root(i), []).append(r)
    out = []
    slugs: dict[str, str] = {}
    for group in groups.values():
        by_date: dict[str, tuple[str, str]] = {}
        for r in group:
            state = (r['status'], normalize_identity(str(r['company'].get('successor_or_acquirer') or '')))
            if r['as_of'] in by_date and by_date[r['as_of']] != state:
                raise ValueError(f"conflicting same-date states for {r['company']['name']} on {r['as_of']}")
            by_date[r['as_of']] = state
        ordered = sorted(group, key=lambda r: (r['as_of'], record_fingerprint(r)))
        latest = ordered[-1]
        name = latest['company']['name'].strip()
        for r in group:
            slug = slugify(r['company']['name'])
            if slug in slugs and slugs[slug] != name:
                raise ValueError(f"ambiguous company slug collision: {slug}")
            slugs[slug] = name
        for r in ordered:
            copy = {**r, 'company': {**r['company'], 'name': name}}
            if r['company']['name'] != name:
                copy['_original_company_name'] = r.get('_original_company_name', r['company']['name'])
            out.append(copy)
    return sorted(out, key=lambda r: (r['as_of'], normalize_identity(r['company']['name']), record_fingerprint(r)))


def latest_records(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    versions = chronological_records(records)
    by_name = {normalize_identity(r['company']['name']): r for r in versions}
    return [by_name[name] for name in sorted(by_name)]


def record_company(record: dict[str, Any]) -> Company:
    c = record['company']
    return Company(name=c['name'].strip(), aliases=tuple(c.get('aliases') or ()), tags=(SHARK_TANK_TAG,))


def merge_records(records: list[dict[str, Any]], legacy_companies: list[Company] | None = None,
                  legacy_fixture: dict[str, dict[str, Any]] | None = None
                  ) -> tuple[list[Company], dict[str, dict[str, Any]]]:
    reviewed = latest_records(records)
    legacy = list(legacy_companies or [])
    fixture = {normalize_identity(k): v for k, v in (legacy_fixture or {}).items()}
    companies = []
    used: set[int] = set()
    for r in reviewed:
        rc = record_company(r)
        identity_names = {normalize_identity(rc.name), *(normalize_identity(a) for a in rc.aliases)}
        matches = [i for i, c in enumerate(legacy) if identity_names &
                   {normalize_identity(c.name), *(normalize_identity(a) for a in c.aliases)}]
        if len(matches) > 1:
            raise ValueError(f"ambiguous legacy identity for {rc.name}")
        if matches:
            i = matches[0]
            if i in used:
                raise ValueError(f"ambiguous reviewed identity for {legacy[i].name}")
            used.add(i)
            c = legacy[i]
            rc = Company(name=rc.name, aliases=tuple(dict.fromkeys((*rc.aliases, *c.aliases))),
                         domain=c.domain, founded=c.founded, notes=c.notes,
                         tags=tuple(dict.fromkeys((*c.tags, SHARK_TANK_TAG))))
        companies.append(rc)
        fixture[normalize_identity(rc.name)] = record_to_payload(r)
    companies.extend(c for i, c in enumerate(legacy) if i not in used)
    seen: set[str] = set()
    for c in companies:
        if c.slug in seen:
            raise ValueError(f"ambiguous company slug collision: {c.slug}")
        seen.add(c.slug)
    # Provider keys retain their public strip/lower contract.
    fixture = {c.name.strip().lower(): fixture.get(normalize_identity(c.name), {}) for c in companies}
    return companies, fixture
