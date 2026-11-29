"""Persist the image OCR model reported by the gateway, including a configured fallback."""
import hashlib
from types import SimpleNamespace
import pytest
from memorive.models import gateway
from memorive.documents.processing.engines.model_gateway_ocr_engine import ModelGatewayOcrEngine


@pytest.mark.parametrize("actual", ["synthetic/alternative-primary","synthetic/fallback","deepseek-ai/DeepSeek-OCR",None])
def test_image_page_names_the_model_that_produced_the_text(tmp_path, monkeypatch, actual):
    image = tmp_path / "figure.png"
    image.write_bytes(b"synthetic figure")
    calls=[]
    def local_ocr(task, body, **kw):
        calls.append([task,body,kw])
        return {"text":"caption","response_sha256":"a"*64,"request_id":"one",**({"model":actual} if actual else {})}
    monkeypatch.setattr(gateway,"ocr",local_ocr)
    text,report = ModelGatewayOcrEngine().convert(SimpleNamespace(path=image,meta=SimpleNamespace(data_ownership="self")))
    page = report.page_details[0]
    assert text=="caption" and page["selected_engine"] == (actual or "deepseek-ai/DeepSeek-OCR")
    assert page["ocr_request_id"]=="one" and page["ocr_response_sha256"]=="a"*64
    assert page["source_sha256"]==hashlib.sha256(b"synthetic figure").hexdigest()
    assert report.engine == ("model_gateway_ocr" if actual and actual.startswith("synthetic/") else "model_gateway_ocr+deepseek_ocr")
    assert len(calls)==1 and calls[0][0:2]==["ocr",b"synthetic figure"]
