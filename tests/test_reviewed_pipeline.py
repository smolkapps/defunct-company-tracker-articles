"""Offline production contracts, independent of renderer implementation."""
import copy
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from dct import cli
from dct.models import Citation, Company, Status, StatusReport
from dct.providers import MockProvider, parse_model_payload
from dct.records import (chronological_records, latest_records, load_record_files,
                         merge_records, normalize_identity, record_to_payload)
from dct.verify import VerifyConfig, canonical_publisher, verify_report


def record(name='Widget', status='operating', as_of='2026-09-10', text=None, cid='W-STATUS'):
    text = text or {'operating': 'Widget is operating.', 'closed': 'Widget closed permanently.',
                    'acquired': 'Widget was acquired by BigCo.', 'bankrupt': 'Widget filed bankruptcy.'}.get(status, 'Status unresolved.')
    return {'company': {'name': name, 'aliases': [], 'successor_or_acquirer': None},
            'status': status, 'as_of': as_of, 'confidence': 'high',
            'episode_appearances': [], 'uncertainties': [],
            'claims': [{'id': cid, 'text': text, 'evidence_level': 'verified_fact', 'source_ids': ['S1']}],
            'sources': [{'id': 'S1', 'title': 'Widget company status', 'url': 'https://widget.example/',
                         'source_type': 'official company site', 'accessed': '2026-09-10'}]}


def test_strong_episode_claim_is_never_borrowed_for_status():
    rec = record(cid='W-EPISODE', text='Widget appeared on Shark Tank.')
    assert record_to_payload(rec)['status'] == 'unknown'
    rec['claims'].append({'id': 'W-STATUS', 'text': 'Operating remains unverified.',
                          'evidence_level': 'unresolved', 'source_ids': ['S1']})
    assert record_to_payload(rec)['status'] == 'unknown'


def test_only_explicit_status_claim_citations_are_published():
    rec = record()
    rec['sources'].append({'id': 'TV', 'title': 'Episode', 'url': 'https://abc.com/episode'})
    rec['claims'].append({'id': 'W-EPISODE', 'text': 'Aired.', 'evidence_level': 'verified_fact', 'source_ids': ['TV']})
    assert [c['url'] for c in record_to_payload(rec)['citations']] == ['https://widget.example/']


@pytest.mark.parametrize('status,text', [
    ('closed', 'Widget appeared in episode 6.'),
    ('bankrupt', 'Widget offers a new product.'),
    ('acquired', 'Widget is still operating.'),
    ('acquired', 'Widget agreed to buy another company.'),
    ('acquired', 'Widget plans to acquire another company.'),
    ('closed', 'The Widget investment closed in 2024.'),
    ('closed', 'Widget appears to have closed.'),
    ('closed', 'Widget closure is a rumour.'),
    ('closed', 'The recall does not establish Widget closure.'),
])
def test_status_id_alone_cannot_promote_unrelated_or_uncompleted_state(status, text):
    assert record_to_payload(record(status=status, text=text))['status'] == 'unknown'


def test_roster_cannot_support_a_terminal_verdict():
    rec = record(status='closed')
    rec['sources'][0]['source_type'] = 'official episode roster'
    assert record_to_payload(rec)['status'] == 'unknown'


def test_historical_status_approval_is_content_pinned():
    records = load_record_files([cli.PRODUCTION_RESEARCH])
    action = next(r for r in records if r['company']['name'] == 'ActionGlow')
    assert record_to_payload(action)['status'] == 'active'
    changed = copy.deepcopy(action)
    changed['as_of'] = '2026-12-06'
    assert record_to_payload(changed)['status'] == 'unknown'


def test_audited_historical_gaps_are_withheld_with_reasons():
    records = load_record_files([cli.PRODUCTION_RESEARCH])
    for name in ['BootayBag', 'Cabinet Health']:
        rec = next(
            r for r in records
            if r['company']['name'] == name and r['as_of'] < '2026-12-07'
        )
        payload = record_to_payload(rec)
        assert payload['status'] == 'unknown'
        assert payload['flags']


def test_latest_as_of_wins_independent_of_input_order_and_legacy():
    old = record(as_of='2025-01-01')
    new = record(name='  WIDGET  ', status='unresolved', as_of='2026-01-01')
    legacy = [Company('Widget', domain='widget.example')]
    fixture = {'widget': {'status': 'active', 'summary': 'stale'}}
    for records in ([new, old], [old, new]):
        companies, payloads = merge_records(records, legacy, fixture)
        assert len(companies) == 1
        assert companies[0].domain == 'widget.example'
        assert list(payloads.values())[0]['status'] == 'unknown'
        assert list(payloads.values())[0]['as_of'] == '2026-01-01'


def test_same_date_conflicting_states_are_rejected():
    with pytest.raises(ValueError, match='conflicting same-date'):
        latest_records([record(), record(status='closed')])


def test_same_date_conflicting_successors_are_rejected():
    a = record(status='acquired')
    b = copy.deepcopy(a)
    a['company']['successor_or_acquirer'] = 'BigCo'
    b['company']['successor_or_acquirer'] = 'OtherCo'
    with pytest.raises(ValueError, match='conflicting same-date'):
        latest_records([a, b])


def test_same_state_revisions_have_stable_tie_break_and_retain_versions():
    a = record()
    b = copy.deepcopy(a)
    b['claims'][0]['text'] = 'Widget is operating with a current catalog.'
    assert latest_records([a, b]) == latest_records([b, a])
    assert len(chronological_records([a, b])) == 2


def test_alias_revision_is_one_identity_and_history_stays_chronological():
    old = record(name='Old Widget', as_of='2025-01-01')
    new = record(name='New Widget', as_of='2026-01-01')
    new['company']['aliases'] = ['Old Widget']
    assert len(latest_records([new, old])) == 1
    history = chronological_records([new, old])
    assert [r['as_of'] for r in history] == ['2025-01-01', '2026-01-01']
    assert all(r['company']['name'] == 'New Widget' for r in history)
    assert old['company']['name'] == 'Old Widget'


def test_slug_collisions_are_not_silently_overwritten():
    with pytest.raises(ValueError, match='slug collision'):
        merge_records([record(name='A.B'), record(name='A B')])


def test_ambiguous_shared_alias_is_rejected():
    a, b = record(name='A'), record(name='B')
    a['company']['aliases'] = b['company']['aliases'] = ['Shared']
    with pytest.raises(ValueError, match='ambiguous shared'):
        latest_records([a, b])


@pytest.mark.parametrize('as_of', ['2026', '2026-02-30', '2026-1-01', None, ''])
def test_invalid_or_invented_review_dates_rejected(as_of):
    with pytest.raises(ValueError):
        latest_records([record(as_of=as_of)])


def test_duplicate_and_dangling_ids_rejected():
    rec = record()
    rec['sources'].append(copy.deepcopy(rec['sources'][0]))
    with pytest.raises(ValueError, match='duplicate'):
        latest_records([rec])
    rec = record()
    rec['claims'][0]['source_ids'] = ['MISSING']
    with pytest.raises(ValueError, match='dangling'):
        latest_records([rec])


@pytest.mark.parametrize('status', [Status.DEFUNCT, Status.BANKRUPT])
def test_two_independent_supports_are_a_hard_floor(status):
    report = StatusReport(Company('Widget'), status, 'Widget closed.',
                          [Citation('Status report', 'https://reuters.com/a')], confidence=1, as_of='2026')
    verify_report(report, VerifyConfig(min_citations_terminal=1, verify_threshold=0))
    assert not report.publishable
    assert any('independent' in flag for flag in report.flags)


@pytest.mark.parametrize('urls', [
    ['https://www.reuters.com/a', 'https://news.reuters.com/b'],
    ['https://reuters.com/a#one', 'https://reuters.com/a?utm_source=copy'],
    ['https://reuters.com/a', 'https://web.archive.org/web/20260101000000/https://reuters.com/a'],
    ['https://businesswire.com/a', 'https://prnewswire.com/b'],
])
def test_copies_subdomains_and_wires_do_not_corroborate(urls):
    report = StatusReport(Company('Widget'), Status.DEFUNCT, 'Widget closed.',
                          [Citation(f'Evidence {i}', url) for i, url in enumerate(urls)], confidence=1, as_of='2026')
    verify_report(report)
    assert not report.publishable


def test_matching_announcement_origin_merges_different_publishers():
    citations = [Citation('Issuer release', 'https://widget.example/release', evidence_origin='release-1'),
                 Citation('Wire copy', 'https://news.example/copy', evidence_origin='release-1')]
    report = StatusReport(Company('Widget'), Status.BANKRUPT, 'Filed.', citations, as_of='2026', confidence=1)
    verify_report(report)
    assert not report.publishable
    assert StatusReport.from_dict(report.to_dict()).citations[0].evidence_origin == 'release-1'


def test_identical_substantive_announcement_titles_are_not_two_supports():
    report = StatusReport(Company('Widget'), Status.BANKRUPT, 'Filed.',
                          [Citation('Widget announces Chapter 11 restructuring', 'https://widget.example/a'),
                           Citation('Widget announces Chapter 11 restructuring', 'https://press.example/b')], confidence=1)
    assert not verify_report(report).publishable


def test_independent_terminal_supports_can_verify():
    report = StatusReport(Company('Widget'), Status.DEFUNCT, 'Closed.',
                          [Citation('Court record of liquidation', 'https://court.gov/a'),
                           Citation('Independent reporter investigation', 'https://reuters.com/b')], as_of='2026', confidence=1)
    assert verify_report(report).publishable


@pytest.mark.parametrize('status', [Status.ACQUIRED, Status.MERGED, Status.RENAMED, Status.DISSOLVED_RECREATED])
def test_transition_successor_is_required_not_merely_a_score_bonus(status):
    report = StatusReport(Company('Widget'), status, 'Changed.',
                          [Citation('Reuters', 'https://reuters.com/a'), Citation('Court', 'https://court.gov/b')], as_of='2026', confidence=1)
    assert not verify_report(report).publishable
    assert any('successor' in f for f in report.flags)


@pytest.mark.parametrize('value', ['', 'not-a-url', '//example.com', 'ftp://example.com',
    'https://example.com/path', 'https://example.com?q=1', 'https://example.com#x',
    'https://user:pass@example.com', 'https://example.com:99999', 'https://bad_host.com',
    ' https://example.com', 'https://example.com\\evil', 'https://example.com:0'])
def test_invalid_production_origin_rejected(value):
    with pytest.raises(ValueError):
        cli.validate_site_origin(value)


def test_valid_origin_is_canonicalized():
    assert cli.validate_site_origin('https://EXAMPLE.com:443/') == 'https://example.com'
    assert cli.validate_site_origin('http://localhost:8080/') == 'http://localhost:8080'


def test_cli_env_and_versioned_config_precedence(monkeypatch, tmp_path):
    config = tmp_path / 'config.json'
    config.write_text(json.dumps({'version': 1, 'site_url': 'https://config.example'}))
    monkeypatch.delenv('DCT_SITE_URL', raising=False)
    monkeypatch.delenv('GT_SITE', raising=False)
    args = SimpleNamespace(site_url=None, config=str(config))
    assert cli.resolve_site_origin(args, production=True) == 'https://config.example'
    monkeypatch.setenv('GT_SITE', 'https://old-env.example/')
    assert cli.resolve_site_origin(args, production=True) == 'https://old-env.example'
    monkeypatch.setenv('DCT_SITE_URL', 'https://env.example')
    assert cli.resolve_site_origin(args, production=True) == 'https://env.example'
    args.site_url = 'https://cli.example/'
    assert cli.resolve_site_origin(args, production=True) == 'https://cli.example'
    args.site_url = None
    monkeypatch.setenv('DCT_SITE_URL', '')
    with pytest.raises(ValueError):
        cli.resolve_site_origin(args, production=True)


def test_production_has_no_sample_fixture_dependency_and_passes_all_versions(monkeypatch, tmp_path):
    monkeypatch.setattr(cli, 'SAMPLE_COMPANIES', '/missing-sample-companies')
    monkeypatch.setattr(cli, 'SAMPLE_FIXTURE', '/missing-sample-fixture')
    monkeypatch.delenv('DCT_SITE_URL', raising=False)
    monkeypatch.delenv('GT_SITE', raising=False)
    captured = {}
    class Generator:
        def __init__(self, **kwargs): captured.update(kwargs)
        def build(self, result, out, records):
            captured.update(result=result, records=records)
            return {}
    monkeypatch.setattr(cli, 'SiteGenerator', Generator)
    assert cli.main(['publish', '--out', str(tmp_path / 'site')]) == 0
    assert captured['site_url'] == 'https://defunctcompanies.com'
    current = latest_records(load_record_files([cli.PRODUCTION_RESEARCH, cli.LEGACY_PITCH_RECORDS]))
    legacy = json.loads(Path(cli.LEGACY_COMPANIES).read_text())['companies']
    expected_names = {r['company']['name'] for r in current} | {c['name'] for c in legacy}
    assert {r.company.name for r in captured['result'].reports} == expected_names
    assert len(captured['result'].reports) == len(expected_names)
    withheld = {r.company.name for r in captured['result'].unpublishable}
    assert {'BootayBag', 'Fish Fixe'} <= withheld
    assert 'Cabinet Health' not in withheld
    # Historical pre-wave-2 records must still withhold all three historical holds.
    pre_wave2 = [
        r for r in load_record_files([cli.PRODUCTION_RESEARCH, cli.LEGACY_PITCH_RECORDS])
        if not r['as_of'] or r['as_of'] < '2026-12-07'
    ]
    hist_companies, hist_fixture = merge_records(
        pre_wave2,
        cli.load_companies(cli.LEGACY_COMPANIES),
        cli._load_fixture(cli.LEGACY_STATUSES) or {},
    )
    hist_result = cli.run_pipeline(hist_companies, MockProvider(hist_fixture), cache=None, force_refresh=True)
    assert {'BootayBag', 'Cabinet Health', 'Fish Fixe'} <= {r.company.name for r in hist_result.unpublishable}
    assert len(json.loads(Path(cli.LEGACY_COMPANIES).read_text())['companies']) == 13
    assert len(json.loads(Path(cli.LEGACY_PITCH_RECORDS).read_text())) == 4
    assert all(not r.as_of and not r.retrieved_at for r in captured['result'].reports if 'legacy-notable' in r.company.tags)
    versions = tmp_path / 'versions.json'
    versions.write_text(json.dumps([record(status='unresolved'), record(as_of='2025-01-01')]))
    assert cli.main(['publish', '--records', str(versions), '--records-only', '--out', str(tmp_path/'second')]) == 0
    assert [r['as_of'] for r in captured['records']] == ['2025-01-01', '2026-09-10']
    assert len(captured['result'].reports) == 1
    assert captured['result'].reports[0].status is Status.UNKNOWN


def test_invalid_origin_fails_before_generation(monkeypatch, tmp_path):
    def forbidden(**kwargs): raise AssertionError('must not instantiate renderer')
    monkeypatch.setattr(cli, 'SiteGenerator', forbidden)
    assert cli.main(['publish', '--site-url', 'https://example.com/path', '--out', str(tmp_path/'site')]) == 2
    assert not (tmp_path/'site').exists()


def test_older_aliased_snapshot_keeps_content_pinned_audit():
    old = next(r for r in load_record_files([cli.PRODUCTION_RESEARCH]) if r['company']['name'] == 'ActionGlow')
    new = record(name='ActionGlow Lighting', as_of='2026-12-06', text='ActionGlow Lighting is operating.')
    new['company']['aliases'] = ['ActionGlow']
    normalized = chronological_records([new, old])
    assert normalized[0]['company']['name'] == 'ActionGlow Lighting'
    assert record_to_payload(normalized[0])['status'] == 'active'
    assert old['company']['name'] == 'ActionGlow'


def test_internal_original_name_cannot_be_supplied_in_loaded_research(tmp_path):
    rec = record()
    rec['_original_company_name'] = 'ActionGlow'
    path = tmp_path/'untrusted.json'
    path.write_text(json.dumps([rec]))
    with pytest.raises(ValueError, match='internal adapter'):
        load_record_files([str(path)])


@pytest.mark.parametrize('status,text', [
    ('acquired', 'Widget acquired OtherCo.'),
    ('bankrupt', 'ParentCo filed bankruptcy.'),
    ('bankrupt', "Widget's parent filed Chapter 11 bankruptcy."),
])
def test_buyer_and_parent_events_are_not_company_terminal_verdicts(status, text):
    assert record_to_payload(record(status=status, text=text))['status'] == 'unknown'


def test_official_issuer_and_differently_titled_wire_copy_are_one_support():
    rec = record(status='bankrupt')
    rec['claims'][0]['source_ids'] = ['S1', 'S2']
    rec['sources'][0]['notes'] = 'Widget filed Chapter 11.'
    rec['sources'].append({'id': 'S2', 'title': 'Wire distributes corporate filing announcement',
                           'url': 'https://businesswire.com/copy', 'source_type': 'company press release',
                           'notes': "Reproduces Widget's bankruptcy announcement.",
                           'accessed': '2026-09-10'})
    report = parse_model_payload(record_to_payload(rec), Company('Widget'))
    assert len(report.citations) == 2
    assert not verify_report(report).publishable


def test_direct_transition_report_cannot_verify_on_roster_only():
    report = StatusReport(Company('Widget'), Status.ACQUIRED, 'Acquired by BigCo.',
                          [Citation('ABC official episode roster', 'https://abc.com/roster')],
                          successor='BigCo', confidence=1, as_of='2026')
    assert not verify_report(report).publishable


def test_terminal_source_link_cannot_count_a_founder_exit_as_closure():
    rec = record(status='closed')
    rec['sources'][0]['notes'] = 'Widget ceased operations in 2025.'
    rec['sources'].append({'id': 'S2', 'title': 'Founder account of leaving Widget',
                           'url': 'https://founder.example/account', 'source_type': 'founder account',
                           'notes': 'The founder exited Widget in 2025.'})
    rec['claims'][0]['source_ids'] = ['S1', 'S2']
    payload = record_to_payload(rec)
    assert len(payload['citations']) == 1
    assert not verify_report(parse_model_payload(payload, Company('Widget'))).publishable


def test_new_terminal_dossier_can_verify_two_actual_independent_supports():
    rec = record(status='bankrupt')
    rec['sources'][0].update(url='https://court.gov/widget', source_type='court filing', notes='Widget filed Chapter 11 bankruptcy.')
    rec['sources'].append({'id': 'S2', 'title': 'Independent bankruptcy reporting',
                           'url': 'https://reuters.com/widget', 'source_type': 'independent news reporting',
                           'notes': 'Reuters reports the Widget bankruptcy petition.'})
    rec['claims'][0]['source_ids'] = ['S1', 'S2']
    assert verify_report(parse_model_payload(record_to_payload(rec), Company('Widget'))).publishable


@pytest.mark.parametrize('status,text', [('operating', 'Widget is not operating.'),
    ('closed', 'Widget has not ceased operations.'), ('bankrupt', 'Widget never filed bankruptcy.')])
def test_negated_status_is_not_a_positive_verdict(status, text):
    assert record_to_payload(record(status=status, text=text))['status'] == 'unknown'


def test_quote_marker_is_assigned_by_loader_and_not_evidence(tmp_path):
    normal = tmp_path/'another_batch.json'
    companion = tmp_path/'research_batch_2026-12-06_companions.json'
    rec = record(cid='W-EPISODE', text='Widget appeared on television.')
    for path in [normal, companion]: path.write_text(json.dumps([rec]))
    assert '_verbatim_notes' not in load_record_files([str(normal)])[0]
    marked = load_record_files([str(companion)])[0]
    assert marked['_verbatim_notes'] is True
    assert record_to_payload(marked)['status'] == 'unknown'
    rec['_verbatim_notes'] = True
    companion.write_text(json.dumps([rec]))
    with pytest.raises(ValueError, match='internal adapter'):
        load_record_files([str(companion)])


def test_imported_as_of_is_not_fabricated_source_access_date():
    pitches = json.loads(Path(cli.LEGACY_PITCH_RECORDS).read_text())
    assert all('accessed' not in source for r in pitches for source in r['sources'])
    for r in pitches:
        assert any('source access dates' in gap for gap in r['uncertainties'])
    assert {r['as_of'] for r in pitches} == {'2026-09-07', ''}


def test_plural_acquired_assets_can_be_described_without_claiming_entity_takeover():
    rec = record(status='acquired', text='Widget’s assets were acquired in a foreclosure sale.')
    assert record_to_payload(rec)['status'] == 'acquired'


def test_wave2_withheld_review_batch_marks_verbatim_notes_and_gates_outcomes():
    records = load_record_files([cli.PRODUCTION_RESEARCH, cli.LEGACY_PITCH_RECORDS])
    latest = {r['company']['name']: r for r in latest_records(records)}
    expected_qualified = {
        'Cabinet Health': 'active',
        'Bravo': 'renamed',
        'Bumbling Bee': 'renamed',
        'Business Ghost': 'acquired',
        'BZBox': 'active',
        'Wild Earth': 'acquired',
    }
    for name, expected_status in expected_qualified.items():
        rec = latest[name]
        assert rec['as_of'] == '2026-12-07'
        assert rec.get('_verbatim_notes') is True
        payload = record_to_payload(rec)
        assert payload['status'] == expected_status
        report = verify_report(parse_model_payload(payload, Company(name)))
        assert report.publishable, (name, report.flags)
    for name in (
        'BootayBag', 'Fish Fixe', 'Cave Shake', "Cheek'd", 'Foot Fairy', 'Tie-Not',
        'Joyebells', 'EZ VIP', 'Simply Good Jars', 'Father Figure', 'Slice of Sauce',
        'PullyPalz', 'Forus Athletics', 'Revolights', 'Squeeky Knees', 'XTorch',
    ):
        rec = latest[name]
        assert rec['as_of'] == '2026-12-07'
        assert rec.get('_verbatim_notes') is True
        assert record_to_payload(rec)['status'] == 'unknown'
