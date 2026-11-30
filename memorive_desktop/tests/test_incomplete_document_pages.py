"""A partly readable scan must identify its failed pages so the user can retry them."""
from pathlib import Path

from PIL import Image
import pytest

from memorive.documents.processing import config, document_convert_convert, ocr_page_rescue, pipeline


@pytest.mark.parametrize("process", [pipeline.run_document_processing, pipeline.run_pipeline])
def test_missing_transcription_reports_its_physical_page(tmp_path, monkeypatch, process):
    # Use the published state diagram as the scanned page. The failure is confined to its OCR transport.
    figure = Path(__file__).resolve().parents[1] / "product/desktop/help/zh-CN/figures/d-states.jpg"
    source = tmp_path / "state-diagram.pdf"
    with Image.open(figure) as picture:
        picture.convert("RGB").save(source, "PDF")

    attempted_pages = []
    def fail_page(_task, _image, *, page_number, **_context):
        attempted_pages.append(page_number)
        raise RuntimeError("No final transcription")

    monkeypatch.setattr(config, "SANDBOX_ROOT", tmp_path / "data")
    monkeypatch.setattr(document_convert_convert, "OCR_VIA_MODEL_GATEWAY_READY", True)
    monkeypatch.setattr(ocr_page_rescue, "ocr", fail_page)
    result = process(source, data_ownership="self", paper_id="state-diagram", title="State diagram")

    assert attempted_pages == [1]
    assert result.status == "partial_recovery_pending"
    assert (result.error_type, result.error_message) == ("DOCUMENT_CONVERSION_INCOMPLETE", "PAGES_1")
    assert result.chunks_path is None and Path(result.rawmd_path).is_file()
