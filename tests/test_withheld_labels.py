from dct.models import Company, Status, StatusReport
from dct.pipeline import PipelineResult
from dct.site import SiteGenerator


def test_withheld_raw_terminal_label_is_never_advertised_on_page_or_index(tmp_path):
    raw = {'company': {'name': 'Example Co'}, 'status': 'closed', 'as_of': '2026-12-06',
           'confidence': 'medium',
           'claims': [{'id': 'EX-STATUS', 'text': 'Example Co closed permanently.',
                       'evidence_level': 'credible_report', 'source_ids': ['S1']}],
           'sources': [{'id': 'S1', 'title': 'Secondary report', 'url': 'https://news.example/example',
                        'source_type': 'news', 'accessed': '2026-12-06'}],
           'uncertainties': ['A second independent closure source is missing.']}
    report = StatusReport(company=Company('Example Co'), status=Status.DEFUNCT,
                          summary=raw['claims'][0]['text'], as_of=raw['as_of'], verified=False)
    SiteGenerator(site_url='https://review.example').build(PipelineResult(reports=[report]), str(tmp_path), [raw])
    page = (tmp_path/'companies/example-co.html').read_text()
    assert 'content="noindex, follow"' in page
    assert 'badge-unresolved' in page
    assert 'Research confidence</dt><dd>Medium' in page
    assert 'Verdict gate</dt><dd>Withheld' in page
    assert 'Example Co closed permanently.' not in page
    index = (tmp_path/'index.html').read_text()
    assert 'verdict withheld' in index and '<em>defunct</em>' not in index
    assert 'example-co' not in (tmp_path/'sitemap.xml').read_text()


def test_new_quotes_are_not_treated_as_inherited_editorial_notes(tmp_path):
    from dct.models import Citation
    source = {'id': 'EX', 'url': 'https://example.test/store', 'title': 'Store', 'source_type': 'shop',
              'accessed': '2026-12-06', 'notes': 'Select your size'}
    detail = {'company': {'name': 'Example'}, 'status': 'operating', 'as_of': '2026-12-06',
              'claims': [], 'sources': [source], '_verbatim_notes': True}
    report = StatusReport(company=Company('Example'), status=Status.ACTIVE, summary='Example is operating.',
                          as_of=detail['as_of'], citations=[Citation(title='Store', url=source['url'])], verified=True)
    SiteGenerator().build(PipelineResult(reports=[report]), str(tmp_path), [detail])
    assert '<blockquote>Select your size</blockquote>' in (tmp_path/'companies/example.html').read_text()


def test_continued_service_offer_is_not_lost_to_verdict_wording():
    from dct.records import _supports_state
    assert _supports_state('Widget operates a mail-in service.', 'operating')
    assert _supports_state('Widget continues to offer memberships.', 'operating')
    assert not _supports_state('Widget does not continue to offer memberships.', 'operating')
