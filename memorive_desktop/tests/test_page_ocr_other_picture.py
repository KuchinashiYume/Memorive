"""A page read by OCR is not paid for again because its picture has other bytes.

The picture of a page is made by the PDF library. After an update with another library a job that goes on
shows the same page of the same file in other bytes. The model is a stand-in that counts its calls.
"""
from __future__ import annotations

import json

import pytest

from memorive.documents.workflow.model_bridge import CoreModelBridge
from memorive.models.gateway.errors import OcrResultInvalid

OLD, NEW = b"picture by the earlier library", b"picture by the new library"


class Model:
    def __init__(self, *texts, fail=False, lose=False):
        self.texts, self.fail, self.lose, self.calls = list(texts) or ["The contact angle was 0.0375 degrees."], fail, lose, 0

    def execute_ocr_image(self, **_):
        self.calls += 1
        if self.lose:
            raise SystemExit("the program ended while the request was out")
        receipt = {"response_sha256": "A" * 64, "execution_id": f"run-{self.calls}"}
        if self.fail:
            return {"status": "FAILED", "reason": "OCR_RESPONSE_TRUNCATED", "requested_model": "made-up", "execution_receipt": receipt}
        return {"status": "PASS", "text": self.texts[min(self.calls, len(self.texts)) - 1], "returned_model": "made-up",
                "requested_model": "made-up", "finish_reason": "stop", "execution_receipt": receipt}


@pytest.fixture
def read(tmp_path):
    def one(model, picture, *, page=1, source="C" * 64, name="made-up", retries=0):
        bridge = CoreModelBridge(
            workflow_config={"nodes": {"01_DOCUMENT_INGEST": {
                "enabled": True, "profile_ref": "api-made-up", "profile_kind": "API", "retry_count": retries,
                "execution_profile": {"service": {"service_id": "made-up"}, "model": {"model_name": name}}}}},
            validation_runner=model, evidence_root=tmp_path / "model_calls")
        bridge._wait_before_retry = lambda attempt: None
        return bridge.ocr("ocr", picture, mime_type="image/png", page_number=page, source_sha256=source, data_ownership="self")

    one.folder = tmp_path / "model_calls"
    return one


def test_the_page_is_taken_from_the_earlier_picture(read):
    first = Model()
    text = read(first, OLD)["text"]
    second = Model("another text")
    assert read(second, NEW)["text"] == text and second.calls == 0
    [replay] = [json.loads(p.read_text(encoding="utf-8")) for p in (read.folder / "ocr_replays").glob("*.json")]
    assert replay["new_provider_call"] is False and replay["original_execution_id"] == "run-1"


@pytest.mark.parametrize("change", [{"page": 2}, {"source": "D" * 64}, {"name": "another model"}])
def test_another_page_file_or_model_is_read(read, change):
    read(Model(), OLD)
    model = Model()
    read(model, NEW, **change)
    assert model.calls == 1


def test_a_page_with_two_different_texts_is_read_again(read):
    """Nobody can say which of the two is right."""
    read(Model("The angle was 0.0375 degrees."), OLD)
    for path in (read.folder / "ocr_pages").glob("*.json"):       # a second result, as earlier versions could leave one
        cached = json.loads(path.read_text(encoding="utf-8"))
        cached["binding"]["image_sha256"] = "F" * 64
        cached["response"]["text"] = "The angle was 0.0875 degrees."
        (path.parent / "other.json").write_text(json.dumps(cached), encoding="utf-8")
    model = Model("The angle was 0.0375 degrees, read again.")
    assert read(model, NEW)["text"].endswith("read again.") and model.calls == 1


def test_a_page_that_used_up_its_retries_is_not_sent_again(read):
    first = Model(fail=True)
    with pytest.raises(OcrResultInvalid):
        read(first, OLD, retries=1)
    assert first.calls == 2
    second = Model()
    with pytest.raises(OcrResultInvalid, match="EXHAUSTED"):
        read(second, NEW, retries=1)
    assert second.calls == 0


def test_a_request_without_an_answer_still_counts(read):
    with pytest.raises(SystemExit):
        read(Model(lose=True), OLD)
    model = Model()
    with pytest.raises(OcrResultInvalid, match="EXHAUSTED"):
        read(model, NEW)
    assert model.calls == 0


def test_the_same_picture_is_found_as_before(read):
    read(Model(), OLD)
    model = Model()
    read(model, OLD)
    assert model.calls == 0


@pytest.mark.parametrize("legacy_cache", [False, True], ids=["native-retry", "old-refusal-cache"])
def test_declined_transcription_recovers_from_the_source_figure(tmp_path, read, legacy_cache):
    import hashlib
    from pathlib import Path

    figure = Path(__file__).resolve().parents[1] / "product/desktop/help/zh-CN/figures/d-states.jpg"
    picture = figure.read_bytes()
    digest = hashlib.sha256(picture).hexdigest().upper()
    label = "运行 RUNNING → 完成 SUCCEEDED"
    refusal = "I can’t provide the full verbatim transcription of this page. I can summarize its contents instead."
    if legacy_cache:
        read(Model(label), picture, source=digest, retries=2)
        old = next((tmp_path / "model_calls/ocr_pages").glob("*.json"))
        record = json.loads(old.read_text("utf-8"))
        record["response"]["text"] = refusal
        payload = json.dumps(record["response"], ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
        record["response_payload_sha256"] = hashlib.sha256(payload).hexdigest().upper()
        old.write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
        provider = Model(label)
    else:
        provider = Model(refusal, label)
    result = read(provider, picture, source=digest, retries=2)
    assert result["text"] == label
    assert provider.calls == (1 if legacy_cache else 2)
    assert read(provider, picture, source=digest, retries=2)["text"] == label
    assert provider.calls == (1 if legacy_cache else 2)


@pytest.mark.parametrize("text", [
    "I cannot reproduce the reported measurements. The second trial recorded 3.4 volts at room temperature.",
    "I cannot reproduce the text classification results in Table 2.",
    "I cannot provide a transcription rate for these measurements.",
])
def test_authored_prose_about_reproducing_a_result_survives_ocr_and_cache(tmp_path, read, text):
    from pathlib import Path
    from memorive.documents.processing.pipeline import _read_frontmatter

    picture = (Path(__file__).resolve().parents[1] / "product/desktop/help/zh-CN/figures/d-states.jpg").read_bytes()
    model = Model(text)
    assert read(model, picture)["text"] == text
    assert read(model, picture)["text"] == text and model.calls == 1
    header = ("---\npaper_id: sample\ntitle: Measurements\ndata_ownership: self\ndoc_type: literature\n"
              "convert_report:\n  page_details:\n    - page_number: 1\n      selection_reason: image_requires_ocr\n---\n")
    raw = tmp_path / "authored.md"
    raw.write_text(header + "<!-- memorive:page:1 -->\n" + text, encoding="utf8")
    assert _read_frontmatter(raw)["paper_id"] == "sample"
