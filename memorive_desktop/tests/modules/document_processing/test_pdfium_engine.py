"""The desktop's PDF engine (engines/pdfium_engine.py): what it gives the pipeline and when PyMuPDF takes over."""
from __future__ import annotations

import re
from types import SimpleNamespace

import pytest

import memorive.models.gateway.gateway as gateway_module
from memorive.documents.processing import config, document_convert_convert
from memorive.documents.processing.document_conversion import DocumentConversionFacade
from memorive.documents.processing.engines import get_engine, pdfium_engine, pymupdf_engine, registered
from memorive.documents.processing.engines.legacy_font_tables import C_FONT_SHA256, YMATH_FONT_SHA256
from memorive.documents.processing.engines.pdfium.glyphs import Glyphs
from memorive.documents.processing.types import ConvertReport, IngestMeta, RawObject
from tests.modules.document_processing.made_pdf import BOLD, MadePdf

WORDS = 'The contact angle of every sample was measured three times at room temperature, and the mean is given here.'


def raw(path):
    return RawObject(path=path, meta=IngestMeta(source=str(path), imported_at='2026-01-01T00:00:00+00:00', data_ownership='self',
                                                doc_type='literature', original_format='pdf'))


@pytest.fixture
def paper(tmp_path):
    pdf = MadePdf()
    for number in (1, 2):
        page = pdf.page()
        page.text(72, 760, f'{number} Section', 13, BOLD)
        page.lines(72, 740, [WORDS[k:k + 70] for k in range(0, len(WORDS), 70)] + [f'Page {number} holds the value {number}.125 only.'])
    return pdf.save(tmp_path / 'paper.pdf')


@pytest.fixture
def pymupdf_instead(monkeypatch):
    """PyMuPDF's engine, replaced by a note that it was called."""
    calls = []

    def convert(self, source):
        calls.append(source)
        return '<!-- memorive:page:1 -->\n\nfrom PyMuPDF\n', ConvertReport(engine='pymupdf4llm', pages_total=1, warnings=['its own'])

    monkeypatch.setattr(pymupdf_engine.PymupdfLightEngine, 'convert_in_process', convert)
    return calls


def test_the_desktop_reads_pdfs_with_pdfium():
    assert config.engine_for('pdf', 'sandbox') == 'pypdfium2'
    assert {'pypdfium2', 'pymupdf4llm'} <= set(registered())


def test_every_page_has_its_marker_and_the_report_names_the_engine(paper):
    markdown, report = get_engine('pypdfium2').convert(raw(paper))
    assert re.findall(r'<!-- memorive:page:(\d+) -->', markdown) == ['1', '2']
    assert '## 1 Section' in markdown and '2.125' in markdown
    assert (report.engine, report.pages_total, report.pages_failed, report.page_details) == ('pypdfium2', 2, [], [])
    assert report.engine_version and report.complete


def test_the_process_of_its_own_gives_the_same(paper, monkeypatch):
    """On the desktop a conversion runs in a process of its own, so that it can be stopped."""
    monkeypatch.setattr(gateway_module, 'current_gateway', lambda: SimpleNamespace(isolate_native_pdf=True))
    here = get_engine('pypdfium2').convert_in_process(raw(paper))
    there = get_engine('pypdfium2').convert(raw(paper))
    assert there == here


def test_an_error_in_that_process_reaches_the_caller(tmp_path, monkeypatch):
    monkeypatch.setattr(gateway_module, 'current_gateway', lambda: SimpleNamespace(isolate_native_pdf=True))
    broken = tmp_path / 'broken.pdf'
    broken.write_bytes(b'%PDF-1.7 and nothing more')
    with pytest.raises(RuntimeError, match='PDF_NATIVE_WORKER_FAILED'):
        get_engine('pypdfium2').convert(raw(broken))


# ---- when PyMuPDF takes over

@pytest.mark.parametrize('digests, family', [(C_FONT_SHA256.values(), 'C-number fonts'), ([*YMATH_FONT_SHA256.values()][:1], 'YMath fonts'),
                                             ([*C_FONT_SHA256.values()][:5], None), ([], None)])
def test_old_fonts_that_need_the_pdfs_own_encoding_are_recognised(digests, family):
    glyphs = Glyphs()
    glyphs._fonts = {('any', digest): None for digest in digests}
    assert glyphs.old_font_family() == family


def test_a_paper_in_such_fonts_goes_to_pymupdf(paper, monkeypatch, pymupdf_instead):
    monkeypatch.setattr(Glyphs, 'old_font_family', lambda self: 'YMath fonts')
    markdown, report = get_engine('pypdfium2').convert_in_process(raw(paper))
    assert 'from PyMuPDF' in markdown and report.engine == 'pymupdf4llm' and len(pymupdf_instead) == 1
    assert 'YMath fonts' in report.warnings[0] and report.warnings[1] == 'its own'


def test_without_pymupdf_the_paper_is_read_with_gaps(paper, monkeypatch, pymupdf_instead):
    monkeypatch.setattr(Glyphs, 'old_font_family', lambda self: 'YMath fonts')
    monkeypatch.setattr(pdfium_engine, '_pymupdf_installed', lambda: False)
    markdown, report = get_engine('pypdfium2').convert_in_process(raw(paper))
    assert report.engine == 'pypdfium2' and '1.125' in markdown and not pymupdf_instead


def test_a_file_pdfium_cannot_open_goes_to_pymupdf_or_is_refused(tmp_path, monkeypatch, pymupdf_instead):
    broken = tmp_path / 'broken.pdf'
    broken.write_bytes(b'%PDF-1.7 and nothing more')
    _, report = get_engine('pypdfium2').convert_in_process(raw(broken))
    assert report.engine == 'pymupdf4llm' and 'PDFium' in report.warnings[0]
    monkeypatch.setattr(pdfium_engine, '_pymupdf_installed', lambda: False)
    with pytest.raises(RuntimeError):
        get_engine('pypdfium2').convert_in_process(raw(broken))


# ---- what a page says about itself

def risks(report):
    return {(row['page_number'], row['method'], row['requires_page_ocr']) for row in report.page_details}


def test_a_scan_with_an_invisible_layer_needs_the_page_ocr(tmp_path):
    pdf = MadePdf()
    page = pdf.page()
    page.image(0, 0, 595, 842)
    page.text(72, 700, 'Words that an OCR program left under the picture', 11, invisible=True)
    page = pdf.page()
    page.text(72, 700, 'An ordinary page with words one can see', 11)
    _, report = get_engine('pypdfium2').convert_in_process(raw(pdf.save(tmp_path / 'scan.pdf')))
    assert risks(report) == {(1, 'PDF_HIDDEN_OCR_LAYER', True)}


@pytest.mark.parametrize('count, needs_ocr', [(60, True), (2, False)])
def test_unknown_characters_need_the_page_ocr_when_there_are_many(tmp_path, count, needs_ocr):
    pdf = MadePdf()
    page = pdf.page()
    page.text(72, 700, WORDS[:70], 11)
    font = pdf.font('MadeUp', names={code: f'C{code}' for code in range(40, 120)})
    page.text(72, 680, bytes(range(40, 40 + count)), 11, font)
    _, report = get_engine('pypdfium2').convert_in_process(raw(pdf.save(tmp_path / 'made.pdf')))
    assert risks(report) == {(1, 'PDF_UNMAPPED_GLYPHS', needs_ocr)}
    assert report.page_details[0]['unmapped_characters'] == count
    assert any('MadeUp' in warning for warning in report.warnings)


def test_letters_mapped_to_blanks_need_the_page_ocr(tmp_path):
    pdf = MadePdf()
    font = pdf.font('MadeBlank', text_map={n: ' ' if chr(n) in 'iWaMl' else chr(n) for n in range(32, 127)})
    pdf.page().text(72, 700, b'xixWxaxMxlx', 11, font)
    _, report = get_engine('pypdfium2').convert_in_process(raw(pdf.save(tmp_path / 'made.pdf')))
    assert (1, 'PDF_BLANK_UNICODE_COLLISION', True) in risks(report)


def test_han_of_an_unknown_founder_eu_font_needs_the_page_ocr(tmp_path):
    pdf = MadePdf()
    pdf.page().text(72, 700, b'ab', 11, pdf.font('EU-BZ', names={97: 'x1', 98: 'x2'}, text_map={97: '云', 98: '围'}))
    _, report = get_engine('pypdfium2').convert_in_process(raw(pdf.save(tmp_path / 'made.pdf')))
    assert (1, 'PDF_FONT_UNICODE_CONFLICT', True) in risks(report)


def test_without_an_ocr_model_such_a_page_stops_the_conversion(tmp_path, monkeypatch):
    from memorive.documents.processing.errors import TextIntegrityError
    pdf = MadePdf()
    page = pdf.page()
    page.image(0, 0, 595, 842)
    page.text(72, 700, 'Words that an OCR program left under the picture', 11, invisible=True)
    monkeypatch.setattr(document_convert_convert, 'PaperIdRegistry',
                        lambda target: SimpleNamespace(ensure=lambda *a: None, commit=lambda *a: None))
    with pytest.raises(TextIntegrityError):
        document_convert_convert.convert(raw(pdf.save(tmp_path / 'scan.pdf')), paper_id='P1', title='Scan')


# ---- the conversion component

def test_the_conversion_component_uses_the_same_engine(paper, tmp_path):
    result = DocumentConversionFacade(allowed_root=tmp_path).convert_document(
        paper, paper_id='Made2026', title='Made up', target_root=tmp_path / 'out', data_ownership='self')
    text = result.rawmd_path.read_text(encoding='utf-8')
    assert 'convert_engine: "pypdfium2_native_v1"' in text or 'convert_engine: pypdfium2_native_v1' in text
    assert '1.125' in text and result.pdf_path.is_file()
