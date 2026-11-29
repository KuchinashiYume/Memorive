import json

import pytest

from memorive.desktop.settings.external_sources import ExternalDataSources, default_sources
from memorive.models.validation.transport import HttpResponse


class Metadata:
    def request(self, **kwargs):
        return HttpResponse(200, json.dumps({"schema_version": "ExternalModelReference-v1",
            "data": [{"model_id": "fixture", "metrics": {"eci": 45}}]}).encode())


@pytest.mark.parametrize("switch,has_match", [(False, True), (True, True), (True, False)])
def test_role_reference_rows_and_slot_labels_share_config(tmp_path, monkeypatch, switch, has_match):
    service = ExternalDataSources(tmp_path, transport=Metadata(), environment={})
    config = dict(default_sources()[0], display_name="first", format="REFERENCE_JSON_V1",
                  endpoint="https://fixture.example/refs")
    service.save(config, expected_revision=0)
    assert service.refresh(config["source_id"], expected_revision=1)["status"] == "PASS"
    first = service.path.read_bytes()
    service.save(dict(config, display_name="second"), expected_revision=1)
    second = service.path.read_bytes()
    service.path.write_bytes(first)
    original_load = service._load
    def load():
        value = original_load()
        if switch:
            service.path.write_bytes(second)
        return value
    monkeypatch.setattr(service, "_load", load)
    result = service.references("CARD_DISTILLER", {"model_name": "fixture" if has_match else "other"})
    names = [r["source_name"] for r in result["references"]]
    assert names == (["first"] if has_match else [])
    slot = next(row for row in result["source_slots"] if row["source_id"] == config["source_id"])
    assert slot["display_name"] == "first"
