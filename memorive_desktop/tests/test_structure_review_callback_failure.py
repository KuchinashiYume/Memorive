"""Preserve the callback error and the publication state on either side of promotion."""
import json
import pytest
from memorive.documents.processing.document_structure import bundle
from tests.modules.document_processing.made_pdf import text_pdf


@pytest.mark.parametrize("stage", ["validate", "review"])
def test_progress_error_at_publication_boundary(tmp_path, stage):
    source, raw, output = tmp_path / "paper.pdf", tmp_path / "paper.md", tmp_path / "layout"
    text_pdf(source, ["A synthetic page for local verification."])
    raw.write_text("A synthetic page for local verification.", encoding="utf-8")
    signal = RuntimeError("synthetic observer failure")
    events = []
    def observer(name, details):
        events.append(name)
        if name == stage:
            raise signal
    with pytest.raises(RuntimeError) as caught:
        bundle.build_bundle(source, raw, output, {"mode": "native"}, progress=observer)
    assert caught.value is signal and events[-1] == stage
    failures = list(tmp_path.glob("*.failed"))
    if stage == "validate":
        assert not output.exists() and len(failures) == 1
        failed = json.loads((failures[0] / "FAILED.json").read_text("utf-8"))
        assert failed["error"] == str(signal) and failed["error_type"] == "RuntimeError"
    else:
        assert not failures
        receipt = bundle.verify(output)
        assert bundle.build_bundle(source, raw, output, {"mode": "native"}, progress=observer) == receipt
        assert events.count("review") == 1
