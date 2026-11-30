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


def test_rescued_page_reports_the_bound_model_when_the_provider_omits_its_name(tmp_path, monkeypatch):
    import hashlib
    import yaml

    figure = Path(__file__).resolve().parents[1] / "product/desktop/help/zh-CN/figures/d-states.jpg"
    source = tmp_path / "state-diagram.pdf"
    with Image.open(figure) as picture:
        picture.convert("RGB").save(source, "PDF")
    scanned = "建好 CREATED, 开工前检查 PREFLIGHT, 排队 QUEUED, 运行 RUNNING, 完成 SUCCEEDED, 失败 FAILED, 暂停 PAUSED."
    def respond(_task, _image, *, page_number, source_sha256, **_context):
        return {"page_number": page_number, "source_sha256": source_sha256, "text": scanned,
                "model": None, "response_sha256": hashlib.sha256(scanned.encode()).hexdigest(),
                "request_id": "page-reading", "execution_receipt": {"requested_model": "chosen-vision-model"}}

    monkeypatch.setattr(config, "SANDBOX_ROOT", tmp_path / "data")
    monkeypatch.setattr(document_convert_convert, "OCR_VIA_MODEL_GATEWAY_READY", True)
    monkeypatch.setattr(ocr_page_rescue, "ocr", respond)
    result = pipeline.run_document_processing(source, data_ownership="self", paper_id="state-diagram", title="State diagram")
    assert result.status == "completed"
    material = Path(result.rawmd_path)
    raw = material.read_text(encoding="utf-8")
    report = yaml.safe_load(raw.split("---", 2)[1])["convert_report"]
    selected = next(row for row in report["page_details"] if row.get("selection_reason") == "primary_unusable_ocr_valid")
    assert selected["selected_engine"] == "chosen-vision-model"

    # Reproduce an old, otherwise complete conversion before asking the ordinary resume entry to consume it.
    refusal = "I cannot provide a full verbatim transcription of the supplied page."
    legacy = raw.replace(scanned, refusal)
    assert legacy != raw and scanned not in legacy
    material.write_text(legacy, encoding="utf-8")
    resumed = pipeline.resume_after_note_review(material)
    assert resumed.status == "failed" and "OCR_TRANSCRIPTION_DECLINED" in resumed.error_message
    assert "pages_failed=[1]" in resumed.error_message and resumed.chunks_path is None
