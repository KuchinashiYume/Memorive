import json

import pytest

from memorive.exams.embedding import new_executor as embedding
from tests.test_embedding_exam_pack_snapshots import digest, plan, synthetic_exam


@pytest.mark.parametrize("member", ["public/production_corpora.json", "gold/production_gold.json",
                                     "sampling/adversarial_sample.json"])
@pytest.mark.parametrize("replace", [False, True])
def test_loaded_exam_data_belong_to_the_exam_plan(tmp_path, monkeypatch, member, replace):
    executor, protocol = synthetic_exam(tmp_path)
    path = protocol.parents[1] / member
    original = executor._verify_successor_checksums

    def verify_then_replace():
        result = original()
        if replace:
            updated = json.loads(path.read_text(encoding="utf8"))
            if member.startswith("public/"):
                updated["corpora"][0]["documents"][0]["text"] = "alternative sample " * 20
            elif member.startswith("gold/"):
                answers = ["d0-2"]
                updated["gold"][0].update(relevant_ids=answers, critical_ids=answers, facet_groups=[answers])
            else:
                updated["corpus_indices_by_form"]["A"] = [4, 2, 3]
            new_file = path.with_suffix(".new")
            new_file.write_text(json.dumps(updated, ensure_ascii=False), encoding="utf8")
            new_file.replace(path)
        return result

    monkeypatch.setattr(executor, "_verify_successor_checksums", verify_then_replace)
    result = plan(executor)
    assert result["status"] == ("NOT_AVAILABLE" if replace else "READY"), "plan accepted another data revision"
    if replace:
        assert executor._successor_assets is None


def test_legacy_pack_can_load_an_unlisted_data_member(tmp_path):
    executor, protocol = synthetic_exam(tmp_path)
    root = protocol.parents[1]
    manifest_file = root / "manifest.reference.json"
    manifest = json.loads(manifest_file.read_text(encoding="utf8"))
    del manifest["files"]["public/production_corpora.json"]
    del manifest["manifest_content_sha256"]
    manifest["manifest_content_sha256"] = embedding._sha256(manifest)
    manifest_file.write_text(json.dumps(manifest), encoding="utf8")
    checksums = {**manifest["files"], "manifest.reference.json": digest(manifest_file)}
    (root / "SHA256SUMS.txt").write_text("".join(f"{value}  {name}\n" for name, value in checksums.items()), encoding="ascii")
    assert plan(executor)["status"] == "READY"
