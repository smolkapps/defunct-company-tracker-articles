"""Offline release check for the December companion batch, independent of rendering.

Run from the repository root with the test extra installed: python tools/check_queue.py
"""
from __future__ import annotations

import csv
import json
import re
from pathlib import Path
from urllib.parse import urlsplit

from jsonschema import Draft202012Validator, FormatChecker

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'src/dct/data'
QUEUE = ROOT / 'docs/episode-companion-queue.csv'
BATCH = DATA / 'research_batch_2026-12-06_companions.json'
SCHEMA = DATA / 'research-record.schema.json'


def check_record(record, validator):
    errors = [f'{e.json_path}: {e.message}' for e in validator.iter_errors(record)]
    if errors:
        return errors
    sources = {s['id']: s for s in record['sources']}
    claims = record['claims']
    if len(sources) != len(record['sources']):
        errors.append('duplicate source IDs')
    if len({c['id'] for c in claims}) != len(claims):
        errors.append('duplicate claim IDs')
    if len({s['url'] for s in sources.values()}) != len(sources):
        errors.append('duplicate source URLs')
    if 'confidence' not in record or not record.get('episode_appearances') or not record.get('timeline'):
        errors.append('confidence, episode data and sourced timeline required')
    if not record.get('uncertainties'):
        errors.append('material limits must be disclosed')
    if len(sources) < 2:
        errors.append('at least two retrieved sources per dossier required')
    for s in sources.values():
        u = urlsplit(s['url'])
        if u.scheme not in {'http', 'https'} or not u.hostname or u.username or u.password:
            errors.append(f"{s['id']}: source URL is not a public HTTP(S) citation")
        if not s['title'].strip() or not (1 <= len((s.get('notes') or '').split()) < 25):
            errors.append(f"{s['id']}: descriptive title and a 1 to 24 word excerpt required")
        if re.fullmatch(r'\d{4}-\d{2}-\d{2}', s.get('published') or '') and s['published'] > s['accessed']:
            errors.append(f"{s['id']}: publication postdates access")
        if s['accessed'] > record['as_of']:
            errors.append(f"{s['id']}: access postdates review")
    for row in [*claims, *record.get('timeline', [])]:
        if not row['source_ids'] or set(row['source_ids']) - sources.keys():
            errors.append(f"{row.get('id', row.get('date'))}: empty or dangling source IDs")
    for reg in record.get('registry_records', []):
        if reg['source_id'] not in sources:
            errors.append('registry citation missing')
    for a in record['episode_appearances']:
        if a['video_url'] not in {s['url'] for s in sources.values()}:
            errors.append('appearance source absent from citation list')
    verdicts = [c for c in claims if c['id'].upper().endswith('-STATUS')]
    if len(verdicts) != 1 or not verdicts[0]['text'].strip():
        errors.append('exactly one explicit status summary is required')
    else:
        c = verdicts[0]
        if (c['evidence_level'] == 'unresolved') != (record['status'] == 'unresolved'):
            errors.append('verdict and evidence label disagree')
        if record['status'] in {'closed', 'dissolved', 'bankrupt'} and len(set(c['source_ids'])) < 2:
            errors.append('terminal verdict requires two independent status sources')
    if record['status'] in {'acquired', 'renamed', 'merged', 'dissolved_recreated'} and not record['company'].get('successor_or_acquirer'):
        errors.append('name the successor or withhold the transition')
    if '\u2014' in json.dumps(record, ensure_ascii=False):
        errors.append('em dash in this batch')
    return errors


def main():
    with QUEUE.open(encoding='utf-8', newline='') as f:
        queue = list(csv.DictReader(f))
    records = json.loads(BATCH.read_text())
    validator = Draft202012Validator(json.loads(SCHEMA.read_text()), format_checker=FormatChecker())
    errors = []
    names = [r['company']['name'] for r in records]
    if names != [row['company'] for row in queue] or len(set(names)) != 60:
        errors.append('batch must cover the 60 unique queued names in their original order')
    for r in records:
        errors.extend(f"{r['company']['name']}: {e}" for e in check_record(r, validator))
    if errors:
        print('\n'.join(errors))
        return 1
    print(f'{len(records)} queued dossiers pass exact-schema, citation, excerpt and reference checks.')
    print('Offline checks do not prove that sources are independent or establish the quoted conclusion.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
