"""The PDF engine of the desktop pipeline: PDFium reads the pages, our own code lays out the text (pdfium/).

It writes one page after another, a marker <!-- memorive:page:N --> (N the physical page, from 1) before each,
and says which pages may be wrong: an invisible OCR layer under a scan, characters no table knows, characters
drawn where the PDF says "space". Those pages go to the page OCR (ocr_page_rescue.py).

Two kinds of papers go to PyMuPDF instead, when it is installed: papers in the old fonts whose characters need
the PDF's own encoding (legacy_font_tables.py), and files PDFium cannot open. Without PyMuPDF the first kind
has U+FFFD in place of those characters, and the second is refused.
"""
from __future__ import annotations

from dataclasses import replace
import importlib.metadata
import importlib.util

from memorive.documents.processing.engines import register
from memorive.documents.processing.engines.base import ConvertEngine
from memorive.documents.processing.types import ConvertReport, RawObject

# Above this share of unknown characters a page is read by the page OCR; below it the gaps stay in the text.
_UNKNOWN_SHARE = .20


@register
class PdfiumEngine(ConvertEngine):
    name = "pypdfium2"

    def convert(self, raw: RawObject) -> tuple[str, ConvertReport]:
        from memorive.models.gateway.gateway import current_gateway
        if getattr(current_gateway(), 'isolate_native_pdf', False):
            from memorive.documents.processing.engines.isolated_pdf import convert_isolated
            return convert_isolated(raw, self.name)
        return self.convert_in_process(raw)

    def convert_in_process(self, raw: RawObject) -> tuple[str, ConvertReport]:
        import pypdfium2                     # loaded when used
        from memorive.documents.processing.engines.pdfium import read_markdown
        try:
            document = read_markdown(raw.path)
        except pypdfium2.PdfiumError as error:
            if not _pymupdf_installed():
                raise
            return _through_pymupdf(raw, f"PDFium 打不开这个文件（{error}），改用 PyMuPDF 转换")
        family = document.glyphs.old_font_family()
        if family and _pymupdf_installed():
            return _through_pymupdf(raw, f"这篇用了旧字体（{family}），改用 PyMuPDF 按字形表恢复")
        parts = []
        for number, text in enumerate(document.markdown, start=1):
            parts += [f"<!-- memorive:page:{number} -->", text]
        report = ConvertReport(
            engine=self.name, engine_version=importlib.metadata.version("pypdfium2"), pages_total=len(document.markdown),
            warnings=_warnings(document), page_details=_page_risks(document))
        return "\n\n".join(parts).strip() + "\n", report


def _pymupdf_installed() -> bool:
    return importlib.util.find_spec("pymupdf4llm") is not None


def _through_pymupdf(raw, reason):
    from memorive.documents.processing.engines.pymupdf_engine import PymupdfLightEngine
    markdown, report = PymupdfLightEngine().convert_in_process(raw)
    return markdown, replace(report, warnings=[reason, *report.warnings])


def _warnings(document):
    glyphs = document.glyphs
    found = ["页标记 <!-- memorive:page:N --> 逐页写出（N 为物理页序）"]
    if glyphs.exact:
        found.append("按内嵌字体程序的哈希和字形表恢复字符：" + "、".join(sorted(glyphs.exact)))
    if glyphs.assumed:
        found.append("没有文字映射的字体按 Adobe StandardEncoding 读出，属推断：" + "、".join(sorted(glyphs.assumed)))
    if glyphs.unknown:
        found.append("没有文字映射也不在字形表里的字体，字符写成 U+FFFD：" + "、".join(sorted(glyphs.unknown)))
    if document.line_numbers:
        found.append("已去掉稿件的行号")
    return found


def _page_risks(document):
    """What may be wrong with a page's text; requires_page_ocr sends the page to the page OCR."""
    rows = []
    for page in document.pages:
        number, visible = page.number, page.chars - page.hidden
        if page.hidden > visible and page.image_share >= .8:
            rows.append({'page_number': number, 'method': 'PDF_HIDDEN_OCR_LAYER', 'risk_reason': 'unverified_hidden_ocr',
                         'requires_page_ocr': True, 'invisible_characters': page.hidden, 'visible_characters': visible,
                         'largest_image_fraction': page.image_share})
        if page.unknown_glyphs:
            share = page.unknown_glyphs / max(page.chars, 1)
            needs_ocr = share >= _UNKNOWN_SHARE
            rows.append({'page_number': number, 'method': 'PDF_UNMAPPED_GLYPHS',
                         'risk_reason': 'unmapped_source_glyph' if needs_ocr else 'sparse_unmapped_source_glyph_retained',
                         'requires_page_ocr': needs_ocr, 'unmapped_characters': page.unknown_glyphs,
                         'traced_characters': page.chars, 'unmapped_ratio': share})
        # One shape drawn for "space" can be a visible-space sign; several are letters mapped to blanks.
        blanks = {font: len(shapes) for font, shapes in page.inked_blanks.items() if len(shapes) >= 3}
        if blanks:
            rows.append({'page_number': number, 'method': 'PDF_BLANK_UNICODE_COLLISION', 'risk_reason': 'blank_glyph_collision',
                         'requires_page_ocr': True, 'fonts': blanks})
        conflicts = document.glyphs.conflicts.get(number)
        if conflicts:
            rows.append({'page_number': number, 'method': 'PDF_FONT_UNICODE_CONFLICT', 'risk_reason': 'font_unicode_conflict',
                         'requires_page_ocr': True, 'fonts': dict(conflicts)})
    return rows
