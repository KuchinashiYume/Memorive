"""A partial embedding belongs to the exact chunks the model was given."""
import hashlib
import json

import pytest

from memorive.documents.processing import document_embed_embed as step
from tests.modules.document_processing.test_vectors_of_changed_text import Model, paper


def test_replace_during_routing_does_not_use_the_other_files_resume_directory(paper, monkeypatch, record_property):
    paper.set_texts("original first", "original second")
    original = paper.chunks.read_bytes()
    original_sha = hashlib.sha256(original).hexdigest().upper()
    route = step._route
    def replace_source(records, paper_id, source):
        result = route(records, paper_id, source)
        paper.set_texts("replacement first", "replacement second")
        return result

    paper.model = Model(fail_at=1)
    with monkeypatch.context() as before:
        before.setattr(step, "_route", replace_source)
        with pytest.raises(RuntimeError, match="model service is away"):
            paper.embed()
    assert paper.model.texts == ["original first"] and not paper.stored()
    manifests = list((paper.root / "embedding-spool").glob("*/manifest.json"))
    assert len(manifests) == 1
    recorded = json.loads(manifests[0].read_text("utf8"))["source_sha256"]
    paper.chunks.write_bytes(original)
    paper.model = Model()
    summary = paper.embed()
    record_property("repeated_inputs", str(paper.model.texts))
    assert (recorded, paper.model.texts) == (original_sha, ["original second"])
    assert summary["reused_checkpoint_count"] == 1 and summary["new_embedding_count"] == 1
    assert sorted(paper.stored().values()) == ["original first", "original second"]
    assert paper.complete() and paper.status() == "READY"
