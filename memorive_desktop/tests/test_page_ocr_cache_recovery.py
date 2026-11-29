"""Retry a page on the same bridge after an interrupted inventory of earlier renderings."""
import json

import pytest

from memorive.documents.workflow.model_bridge import CoreModelBridge
from test_page_ocr_other_picture import Model, NEW, OLD


@pytest.mark.parametrize("retry", ["fixed", "still_invalid", "exact_image", "no_error"])
def test_inventory_is_published_only_after_all_checkpoints_are_read(tmp_path, retry):
    root = tmp_path / "model_calls"
    model = Model("This is the text in the first saved rendering.", "This is a second provider call.")
    profile = {"service": {}, "model": {"model_name": "made-up"}}
    config = {"nodes": {"01_DOCUMENT_INGEST": {
        "enabled": True, "profile_ref": "synthetic", "profile_kind": "API", "execution_profile": profile,
    }}}

    def reader():
        return CoreModelBridge(workflow_config=config, validation_runner=model, evidence_root=root)

    args = dict(mime_type="image/png", page_number=1, source_sha256="C" * 64, data_ownership="self")
    first = reader().ocr("ocr", OLD, **args)
    bridge = reader()
    bad = root / "ocr_pages" / "!-interrupted.json"
    if retry != "no_error":
        bad.write_text("{", encoding="utf-8")
        with pytest.raises(json.JSONDecodeError):
            bridge.ocr("ocr", NEW, **args)
        assert model.calls == 1
        if retry == "fixed":
            bad.unlink()
    try:
        result = bridge.ocr("ocr", OLD if retry == "exact_image" else NEW, **args)
    except json.JSONDecodeError:
        result = "invalid"
    assert result == ("invalid" if retry == "still_invalid" else first) and model.calls == 1, (
        "failed inventory became visible", result, model.calls
    )
    replays = [json.loads(p.read_text(encoding="utf-8")) for p in (root / "ocr_replays").glob("*.json")]
    assert [r["original_execution_id"] for r in replays] == ([] if retry == "still_invalid" else [first["request_id"]])
