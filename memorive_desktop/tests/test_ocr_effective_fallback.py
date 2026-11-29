"""A per-job OCR change saved before the node starts controls which model can receive the page."""
import json
import pytest
from memorive.documents.workflow.model_bridge import CoreModelBridge
from memorive.documents.workflow.task_controls import TaskControlStore
from memorive.models.gateway.errors import OcrResultInvalid

INGEST = "01_DOCUMENT_INGEST"


def profile(name):
    return {"profile_ref": name, "model": name, "profile_kind": "API", "provider": "stand-in",
            "execution_profile": {"service": {"service_id": name}, "model": {"model_name": name}}}


@pytest.mark.parametrize("initial,chosen", [(None, "chosen"), ("older", "chosen"), ("older", None), ("older", "older")])
def test_saved_parser_fallback_controls_readiness_dispatch_and_replay(tmp_path, initial, chosen):
    controls = TaskControlStore(tmp_path / "controls")
    job = "synthetic-job"
    base = {"enabled": True, "profile_ref": "PARSER_PROFILE", "retry_count": 0,
            "fallback_profile_ref": initial, "fallback_profile": profile(initial) if initial else None}
    requests = []

    class StandIn:
        def execute_ocr_image(self, *, model, **kwargs):
            name = model["model_name"]
            requests.append(name)
            return {"status": "PASS", "returned_model": name, "requested_model": name,
                    "text": "The synthetic figure shows a consistent difference between both samples.",
                    "execution_receipt": {"response_sha256": "F" * 64, "execution_id": "local-observation"}}

    root = tmp_path / "calls"
    bridge = CoreModelBridge(workflow_config={"nodes": {INGEST: base}}, validation_runner=StandIn(),
                             evidence_root=root, node_override_provider=lambda node: controls.overrides(job).get(node, {}))
    controls.set_override(job, INGEST, {"fallback_profile_ref": chosen, "fallback_profile": profile(chosen) if chosen else None})
    controls.mark_started(job, INGEST)
    assert bridge.page_ocr_ready is bool(chosen)
    options = dict(mime_type="image/png", page_number=1, source_sha256="A" * 64, data_ownership="self")
    if chosen is None:
        with pytest.raises(OcrResultInvalid, match="FALLBACK_REQUIRED"):
            bridge.ocr("ocr", b"synthetic page", **options)
        assert not requests and not list(root.glob("call-*"))
    else:
        first = bridge.ocr("ocr", b"synthetic page", **options)
        assert first["model"] == chosen
        assert bridge.ocr("ocr", b"synthetic page", **options) == first
        assert requests == [chosen]
        pre = json.loads((root / "call-000001.pre.json").read_text(encoding="utf8"))
        assert pre["profile_ref"] == pre["requested_model"] == chosen


@pytest.mark.parametrize("chosen", ["new", None])
def test_configured_model_failure_uses_only_the_current_fallback(tmp_path, chosen):
    controls = TaskControlStore(tmp_path / "controls")
    job = "another-job"
    base = {**profile("primary"), "enabled": True, "fallback_profile_ref": "older",
            "fallback_profile": profile("older"), "retry_count": 1}
    calls = []

    class StandIn:
        def execute_ocr_image(self, *, model, **kwargs):
            name = model["model_name"]
            calls.append(name)
            if name == "primary":
                return {"status": "FAILED", "reason": "OCR_HTTP_422", "requested_model": name}
            return {"status": "PASS", "text": "The synthetic figure shows a clear and reproducible signal.",
                    "returned_model": name, "execution_receipt": {"response_sha256": "F" * 64, "execution_id": "fallback"}}

    bridge = CoreModelBridge(workflow_config={"nodes": {INGEST: base}}, validation_runner=StandIn(),
                             evidence_root=tmp_path / "calls", node_override_provider=lambda node: controls.overrides(job).get(node, {}))
    controls.set_override(job, INGEST, {"fallback_profile_ref": chosen, "fallback_profile": profile(chosen) if chosen else None})
    controls.mark_started(job, INGEST)
    bridge._wait_before_retry = lambda attempt: None
    assert bridge.page_ocr_ready
    options = dict(mime_type="image/png", page_number=1, source_sha256="A" * 64, data_ownership="self")
    if chosen:
        assert bridge.ocr("ocr", b"page", **options)["model"] == chosen
        assert calls == ["primary", chosen]
    else:
        with pytest.raises(OcrResultInvalid, match="OCR_HTTP_422"):
            bridge.ocr("ocr", b"page", **options)
        assert calls == ["primary"]


def test_malformed_route_fails_before_reading_or_sending_a_page(tmp_path):
    class StandIn:
        def execute_ocr_image(self, **kwargs):
            pytest.fail("malformed route dispatched OCR")
    base = {"enabled": True, "profile_ref": "PARSER_PROFILE", "fallback_profile_ref": "named",
            "fallback_profile": {"profile_ref": "different"}}
    bridge = CoreModelBridge(workflow_config={"nodes": {INGEST: base}}, validation_runner=StandIn(),
                             evidence_root=tmp_path / "calls")
    assert not bridge.page_ocr_ready
    with pytest.raises(OcrResultInvalid, match="FALLBACK_BINDING_INVALID"):
        bridge.ocr("ocr", b"page", mime_type="image/png", page_number=1, source_sha256="A"*64, data_ownership="self")
