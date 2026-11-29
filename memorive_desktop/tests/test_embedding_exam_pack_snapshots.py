import hashlib
import json
from types import SimpleNamespace

import pytest
from memorive.exams.embedding import new_executor as embedding


def save(root, relative, value):
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf8")
    return path


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest().upper()


def synthetic_exam(tmp_path, indices=(1, 2, 3), declared=True):
    root = tmp_path / "v2" / "reference_pack"
    legacy = tmp_path / "v1" / "reference_pack"
    revision = "embedding_text_production_adversarial_successor_r0.2"
    sums = save(legacy, "SHA256SUMS.txt", "synthetic legacy binding")
    legacy_hash = digest(sums)
    for form in ("A", "B"):
        corpora = [{"corpus_id": f"{form}-{c}", "documents": list(range(42))} for c in range(4)]
        tasks = [{"corpus_id": corpus["corpus_id"], "task_id": f"{corpus['corpus_id']}-{t}"} for corpus in corpora for t in range(7)]
        save(legacy, f"corpora/form_{form}_corpora.json", {"corpora": corpora})
        save(legacy, f"forms/form_{form}.json", {"tasks": tasks})
        save(legacy, f"gold/form_{form}_gold.json", {"gold": tasks})
    corpora, tasks, gold = [], [], []
    for c, count in enumerate((80, 80, 80, 128)):
        name = f"corpus-{c}"
        rows = [{"unit_id": f"d{c}-{i}", "text": "sample document " * 22} for i in range(count)]
        corpora.append({"corpus_id": name, "scope_kind": "PAPER_SCOPED", "documents": rows})
        for t in range(6):
            key = f"query-{c}-{t}"
            tasks.append({"corpus_id": name, "task_id": key, "query": ("文" if t == 0 else "q") * 165})
            ids = [rows[t]["unit_id"]]
            gold.append({"task_id": key, "corpus_id": name, "critical_ids": ids, "relevant_ids": ids, "facet_groups": [ids]})
    save(root, "public/production_corpora.json", {"schema_version": "EmbeddingProductionTrackForms-v1", "pack_revision": revision,
        "provider_received_gold": False, "corpora": corpora, "tasks": tasks})
    save(root, "gold/production_gold.json", {"schema_version": "EmbeddingProductionTrackGold-v1", "pack_revision": revision,
        "provider_received_gold": False, "gold": gold})
    save(root, "sampling/adversarial_sample.json", {"schema_version": "EmbeddingAdversarialSampleManifest-v1",
        "source_pack_revision": "embedding_text_reference_exam_r0.5", "source_pack_sha256": legacy_hash, "corpus_count": 6,
        "task_count": 42, "corpus_indices_by_form": {"A": list(indices), "B": [1, 2, 3]}})
    protocol = save(root, "scoring/scoring_protocol.json", {"schema_version": "EmbeddingSuccessorScoringProtocol-v1",
        "single_aggregate_may_establish_fail": False, "qualification_threshold_defined": False})
    files = {p.relative_to(root).as_posix(): digest(p) for p in root.rglob("*.json") if declared or p != protocol}
    manifest = {"schema_version": "EmbeddingSuccessorReferenceManifest-v1", "status": "FROZEN_EXECUTABLE_REFERENCE_PACK_CANDIDATE",
        "pack_id": "synthetic", "pack_revision": revision, "content_class": "SYNTHETIC_REDISTRIBUTABLE", "gold_runtime_local_only": True,
        "gold_sent_to_provider": False, "real_pdf_or_chunk_text_included": False, "production_corpus_count": 4,
        "production_task_count": 24, "production_document_count": 368, "adversarial_source_pack_sha256": legacy_hash, "files": files}
    manifest["manifest_content_sha256"] = embedding._sha256(manifest)
    mp = save(root, "manifest.reference.json", manifest)
    checksums = {**files, "manifest.reference.json": digest(mp)}
    (root / "SHA256SUMS.txt").write_text("".join(f"{v}  {k}\n" for k, v in checksums.items()), encoding="ascii")
    executor = embedding.QualityNewEmbeddingExamExecutor(scratch_root=tmp_path / "scratch", quality_package="synthetic", reference_pack_root=root)
    scorer = SimpleNamespace(verify_reference_pack=lambda root: {"verification_result": "PASS"})
    executor._modules = {"exam": SimpleNamespace(load_bundled_scorer=lambda root: scorer, inspect_reference_pack=lambda root: {"status": "PASS"})}
    executor._successor_scorer = object()
    return executor, protocol


def plan(executor):
    return executor.plan({"node_id": "chunk_embedding"},
        {"kind": "API", "provider": "siliconflow", "model_name": "BAAI/bge-m3", "connection_status": "AVAILABLE",
         "config_id": "synthetic"}, {})


def replace_protocol(path):
    replacement = path.with_suffix(".new")
    replacement.write_bytes(path.read_bytes() + b"\n")
    replacement.replace(path)

@pytest.mark.parametrize("mode", ["unchanged", "replaced", "removed", "legacy_unlisted"])
def test_cached_plan_uses_the_protocol_loaded_with_its_assets(tmp_path, mode):
    executor, path = synthetic_exam(tmp_path, declared=mode != "legacy_unlisted")
    original = plan(executor)
    assert original["status"] == "READY" and original["scoring_protocol_sha256"] == digest(path)
    if mode in ("replaced", "legacy_unlisted"):
        replace_protocol(path)
    if mode == "removed":
        path.unlink()
    try:
        repeated = plan(executor)
    except OSError as exc:
        pytest.fail(f"protocol snapshot no longer matches: {exc!r}")
    assert repeated == original, "protocol snapshot no longer matches"


def test_protocol_replaced_after_declared_files_were_checked(tmp_path, monkeypatch):
    executor, path = synthetic_exam(tmp_path)
    check = executor._verify_successor_checksums
    def swap():
        result = check()
        replace_protocol(path)
        return result
    monkeypatch.setattr(executor, "_verify_successor_checksums", swap)
    assert plan(executor)["status"] == "NOT_AVAILABLE", "protocol snapshot no longer matches"
