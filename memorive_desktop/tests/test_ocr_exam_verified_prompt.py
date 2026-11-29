"""Send the bytes approved by the exam protocol to the injected transport."""
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from memorive.exams.evaluation import ocr_page_exam_protocol as protocol
from memorive.exams.ocr.executor import QualityOcrPageExamExecutor
from memorive.exams.ocr.v1_executor import _QualityOcrPageExamExecutorV1


def digest(data):
    return hashlib.sha256(data).hexdigest().upper()


@pytest.mark.parametrize("executor_type", [QualityOcrPageExamExecutor, _QualityOcrPageExamExecutorV1])
@pytest.mark.parametrize("mode", ["unchanged", "replace", "crlf", "invalid"])
def test_claim_and_transport_use_checked_prompt(tmp_path, monkeypatch, executor_type, mode):
    pack = tmp_path / "synthetic"
    (pack / "forms").mkdir(parents=True)
    prompt = b"read\r\npage" if mode == "crlf" else b"read\npage"
    path = pack / "prompt.txt"
    path.write_bytes(b"different" if mode in {"replace", "invalid"} else prompt)
    image = b"synthetic image"
    (pack / "page.png").write_bytes(image)
    case = {"case_id": "example", "prompt_sha256": digest(prompt),
            "image_ref": "page.png", "image_sha256": digest(image)}
    form = {"prompt_ref": "prompt.txt", "cases": [case]}
    (pack / "forms" / "form_A.json").write_text(json.dumps(form), encoding="utf-8")
    monkeypatch.setattr(protocol, "PROMPT_SHA256", digest(prompt))

    def build(**kwargs):
        if mode == "replace":
            path.write_bytes(prompt)
        return protocol.build_provider_visible_payload(**kwargs)

    executor = executor_type(scratch_root=tmp_path / "scratch", reference_pack_root=pack,
                             quality_package="quality_specialized_test")
    monkeypatch.setattr(executor, "_quality", lambda: {"protocol": SimpleNamespace(build_provider_visible_payload=build)})
    plan = {"status": "READY", "profile_kind": "LOCAL", "profile_ref": "fixture",
            "form_id": "A", "sample_manifest_sha256": "A" * 64, "budget_cap_cny": 0,
            "plan_sha256": "B" * 64, "request_max_output_tokens": 32, "transport_retry_budget": 0}
    monkeypatch.setattr(executor, "plan", lambda *args: plan)
    if isinstance(executor, QualityOcrPageExamExecutor):
        sample = {"sample_manifest_sha256": plan["sample_manifest_sha256"], "main_cases": [
            {"case_id": "example", "logical_index": 1, "generation": "gen1"}], "repeat_cases": []}
        monkeypatch.setattr(executor, "_sample_manifest", lambda: (sample, {"A": form}))

    calls = []

    def capture(**kwargs):
        calls.append((kwargs["prompt"].encode("utf-8"), kwargs["image_bytes"]))
        raise RuntimeError("synthetic transport stopped")

    authorization = {"schema_version": "WorkflowModelExamAuthorization-v1", "authorized": True,
                     "plan_sha256": plan["plan_sha256"], "cost_cap_cny": 0,
                     "acknowledged_subscription_no_per_call_price": False}
    result = executor.execute({}, {"kind": "LOCAL", "model_name": "fixture"}, {},
                              authorization=authorization, structured_chat=None, ocr_call=capture)
    claims = sorted((Path(result["exam_run_root"]) / "claims").glob("*.json"))
    if mode == "invalid":
        assert result["reason"] == "PROMPT_HASH_MISMATCH:example"
        assert calls == [] and claims == []
        return
    assert result["reason"] == "synthetic transport stopped"
    assert calls == [(prompt, image)]
    assert len(claims) == 1
    assert json.loads(claims[0].read_text(encoding="utf-8"))["prompt_sha256"] == digest(prompt)
