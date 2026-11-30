"""Persist the page's observed or request-bound OCR identity, including a configured fallback."""
import hashlib
from pathlib import Path
from types import SimpleNamespace

import pytest

from memorive.models import gateway
from memorive.documents.processing.engines.model_gateway_ocr_engine import ModelGatewayOcrEngine


FIGURE = Path(__file__).resolve().parents[1] / "product/desktop/help/zh-CN/figures/d-states.jpg"


@pytest.mark.parametrize(("reported", "requested", "page_model", "engine"), [
    ("vision-primary", "vision-primary", "vision-primary", "model_gateway_ocr"),
    ("vision-fallback", "vision-primary", "vision-fallback", "model_gateway_ocr"),
    ("deepseek-ai/DeepSeek-OCR", None, "deepseek-ai/DeepSeek-OCR", "model_gateway_ocr+deepseek_ocr"),
    (None, "gpt-6.2-sol", "gpt-6.2-sol", "model_gateway_ocr"),
    (None, None, "model_gateway_ocr", "model_gateway_ocr"),
])
def test_image_page_names_the_model_that_produced_the_text(monkeypatch, reported, requested, page_model, engine):
    body = FIGURE.read_bytes()
    source_hash = hashlib.sha256(body).hexdigest()
    label = "完成 SUCCEEDED"
    response_hash = hashlib.sha256(label.encode("utf-8")).hexdigest()
    calls = []

    def read_figure(task, picture, **options):
        calls.append((task, picture, options))
        response = {"text": label, "response_sha256": response_hash, "request_id": "figure-transcription"}
        if reported is not None:
            response["model"] = reported
        if requested is not None:
            response["execution_receipt"] = {"requested_model": requested}
        return response

    monkeypatch.setattr(gateway, "ocr", read_figure)
    raw = SimpleNamespace(path=FIGURE, meta=SimpleNamespace(data_ownership="self"))
    text, report = ModelGatewayOcrEngine().convert(raw)
    page, = report.page_details
    assert text == label and page["selected_engine"] == page_model
    assert page["ocr_request_id"] == "figure-transcription" and page["ocr_response_sha256"] == response_hash
    assert page["source_sha256"] == source_hash and report.engine == engine
    assert len(calls) == 1 and calls[0][:2] == ("ocr", body) and calls[0][2]["page_number"] == 1
