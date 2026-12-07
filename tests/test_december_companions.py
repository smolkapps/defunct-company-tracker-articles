"""Release contracts for the sixty dossiers. All checks use packaged data only."""
import csv
import importlib.util
import json
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker

from dct.models import Company
from dct.providers import parse_model_payload
from dct.records import RECORD_STATUS_MAP, record_to_payload
from dct.verify import verify_report

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('check_queue', ROOT / 'tools/check_queue.py')
checks = importlib.util.module_from_spec(spec)
spec.loader.exec_module(checks)


def batch():
    return json.loads(checks.BATCH.read_text())


def test_every_companion_satisfies_original_schema_and_release_contract():
    assert checks.main() == 0


def test_queue_preserves_roster_provenance_and_dispositions():
    with checks.QUEUE.open(newline='', encoding='utf-8') as stream:
        rows = list(csv.DictReader(stream))
    records = batch()
    assert len({r['company_id'] for r in rows}) == len(records) == 60
    for row, rec in zip(rows, records):
        assert row['company'] == rec['company']['name']
        assert row['original_research_stage'].endswith('pending')
        assert row['research_stage'] == ('reviewed_unresolved' if rec['status'] == 'unresolved' else 'researched_for_editorial_review')
        assert row['review_as_of'] == rec['as_of']
        assert row['review_status'] == rec['status']
        assert row['review_confidence'] == rec['confidence']
        assert row['roster_source_url'].startswith('https://')


def test_gate_and_research_status_agree_for_each_new_company():
    for rec in batch():
        name = rec['company']['name']
        payload = record_to_payload(rec)
        report = verify_report(parse_model_payload(payload, Company(name)))
        assert report.status.value == RECORD_STATUS_MAP[rec['status']], name
        assert report.publishable == (rec['status'] != 'unresolved'), (name, report.flags)
        verdict = next(c for c in rec['claims'] if c['id'].upper().endswith('-STATUS'))
        if report.publishable:
            assert report.summary == verdict['text']
            relevant = {s['url'] for s in rec['sources'] if s['id'] in verdict['source_ids']}
            assert {c.url for c in report.citations} <= relevant


def test_release_checker_rejects_fabricated_fields_and_dangling_references():
    record = batch()[0]
    schema = Draft202012Validator(json.loads(checks.SCHEMA.read_text()), format_checker=FormatChecker())
    record['summary'] = 'Not a field in this schema.'
    assert checks.check_record(record, schema)
    del record['summary']
    record['claims'][0]['source_ids'] = ['NO_SUCH_ID']
    assert any('dangling' in x for x in checks.check_record(record, schema))
    record['sources'][0]['notes'] = 'word ' * 25
    assert any('24 word' in x for x in checks.check_record(record, schema))


def test_new_batch_cannot_claim_a_source_published_after_access():
    record = batch()[0]
    record['sources'][0]['published'] = '2030-01-01'
    schema = Draft202012Validator(json.loads(checks.SCHEMA.read_text()), format_checker=FormatChecker())
    assert any('publication postdates access' in msg for msg in checks.check_record(record, schema))
