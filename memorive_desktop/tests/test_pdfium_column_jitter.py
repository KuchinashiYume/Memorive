"""Column inference still renders a page when no left edge is frequent enough."""
import pytest

from tests.modules.document_processing.made_pdf import MadePdf
from tests.modules.document_processing.test_pdfium_layout import convert


@pytest.mark.parametrize("columns", [[72 + i % 18 for i in range(36)], [72] * 36, list(range(72, 86))])
def test_page_with_spread_left_edges(columns, tmp_path):
    pdf = MadePdf()
    page = pdf.page()
    sentences = [f"The synthetic reading row {i:02d} has its own sentence." for i in range(len(columns))]
    for i, (x, sentence) in enumerate(zip(columns, sentences)):
        page.text(x, 745 - 14 * i, sentence, 11)
    output = convert(pdf, tmp_path).markdown[0]
    positions = [output.index(sentence) for sentence in sentences]
    assert positions == sorted(positions) and all(output.count(s) == 1 for s in sentences)
