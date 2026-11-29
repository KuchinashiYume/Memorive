"""The bridge reuses a result made during the same job when image rendering changes."""
import json
import pytest

from memorive.documents.workflow.model_bridge import CoreModelBridge
from test_page_ocr_other_picture import Model


@pytest.mark.parametrize("within_job", [True, False])
def test_same_page_replays_an_earlier_rendering(tmp_path, within_job):
    model = Model("There are six labeled objects on the synthetic page.")
    config = {"nodes": {"01_DOCUMENT_INGEST": {
        "enabled": True, "profile_ref": "synthetic-profile", "profile_kind": "API",
        "execution_profile": {"service": {}, "model": {"model_name": "made-up"}}}}}
    def bridge():
        return CoreModelBridge(workflow_config=config, validation_runner=model, evidence_root=tmp_path / "evidence")
    reader = bridge()
    opts = dict(mime_type="image/png", page_number=1, source_sha256="C"*64, data_ownership="self")
    first = reader.ocr("ocr", b"render A", **opts)
    if not within_job:
        reader = bridge()
    second = reader.ocr("ocr", b"render B", **opts)
    assert second == first and model.calls == 1
    [path] = (tmp_path / "evidence" / "ocr_replays").glob("*.json")
    replay = json.loads(path.read_text(encoding="utf8"))
    assert replay["original_execution_id"] == first["request_id"] and replay["new_provider_call"] is False
    assert len(list((tmp_path / "evidence" / "ocr_pages").glob("*.json"))) == 1
    reader.ocr("ocr", b"render B", **dict(opts, page_number=2))
    assert model.calls == 2
