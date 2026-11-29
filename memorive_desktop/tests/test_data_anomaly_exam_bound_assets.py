"""The exam may use only the reference data and scoring key bound to its authorized plan."""
import json
from pathlib import Path

import pytest

from memorive.exams import data_anomaly as exam
from tests.test_data_anomaly_exam_cost import NODE, TARGET, another_model


def install(root, version):
    root.mkdir(parents=True, exist_ok=True)
    files = {
        "reference_pack_v1.json": {"schema_version": "fixture", "cases": [
            {"case_id": "one", "family": "f", "difficulty": "d", "text": version}]},
        "answer_key_v3.json": {"schema_version": "key", "answers": [{"case_id": "one", "version": version}]},
        "scoring_protocol_v3.json": {"schema_version": "protocol", "category_revision": "one"},
    }
    members = {}
    for name, value in files.items():
        data = json.dumps(value).encode()
        (root / name).write_bytes(data)
        members[name] = exam.digest(data)
    manifest = {"members": members, "required_controls": ["one"]}
    (root / "manifest_v3.json").write_text(json.dumps(manifest), encoding="utf-8")
    return files


@pytest.mark.parametrize("name, index", [("reference_pack_v1.json", 1), ("answer_key_v3.json", 2),
                                         ("scoring_protocol_v3.json", 3)])
def test_parsed_member_is_the_one_just_verified(tmp_path, monkeypatch, name, index):
    monkeypatch.setattr(exam, "__file__", str(tmp_path / "exam.py"))
    root = tmp_path / "assets" / "data_anomaly"
    expected = install(root, "initial")
    read = Path.read_bytes
    observed = []

    def replace_after_read(path):
        data = read(path)
        if path == root / name and not observed:
            observed.append(True)
            substitute = root / "replacement"
            substitute.write_text('{"version":"different"}', encoding="utf-8")
            substitute.replace(path)
        return data

    monkeypatch.setattr(Path, "read_bytes", replace_after_read)
    loaded = exam.assets()
    assert observed and loaded[index] == expected[name]


def test_changed_complete_pack_stops_before_the_first_dispatch(tmp_path, monkeypatch):
    monkeypatch.setattr(exam, "__file__", str(tmp_path / "exam.py"))
    root = tmp_path / "assets" / "data_anomaly"
    install(root, "approved sample")
    executor = exam.DataAnomalyExamExecutor(tmp_path / "runs")
    original_plan = executor.plan
    approved = original_plan(NODE, TARGET, {})
    authorization = {"schema_version": "WorkflowModelExamAuthorization-v1", "authorized": True,
                     "plan_sha256": approved["plan_sha256"], "cost_cap_cny": approved["budget_cap_cny"],
                     "acknowledged_subscription_no_per_call_price": False}

    def swap_after_plan(*args, **kwargs):
        frozen = original_plan(*args, **kwargs)
        install(root, "replacement sample")
        return frozen

    monkeypatch.setattr(executor, "plan", swap_after_plan)
    calls = []

    def fake(**request):
        calls.append(request["prompt"])
        return another_model(**request)

    result = executor.execute(NODE, TARGET, {}, authorization=authorization, structured_chat=fake)
    assert (result["status"], result["external_model_calls"], calls) == ("NOT_RUN", 0, [])
    (root / "scoring_protocol_v3.json").write_text("{}", encoding="utf-8")
    with pytest.raises(ValueError, match="ASSET_HASH_MISMATCH$") as mismatch:
        exam.assets()
    assert result["reason"] == str(mismatch.value)


def test_missing_manifest_entry_does_not_supply_an_unbound_answer_key(tmp_path, monkeypatch):
    monkeypatch.setattr(exam, "__file__", str(tmp_path / "exam.py"))
    root = tmp_path / "assets" / "data_anomaly"
    install(root, "one")
    manifest = root / "manifest_v3.json"
    value = json.loads(manifest.read_bytes())
    del value["members"]["answer_key_v3.json"]
    manifest.write_text(json.dumps(value), encoding="utf-8")
    with pytest.raises(ValueError, match="ASSET_HASH_MISMATCH$"):
        exam.assets()
