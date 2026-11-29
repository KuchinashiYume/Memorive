"""Rejecting a stale selection should leave the research project's index as it was."""
import pytest
from test_library_for_research import Index, library, paper, research_workspace
from test_knowledge_files import data_root, workspace
from memorive.research.workspace import library_bridge


@pytest.mark.parametrize("reason", ["digest", "unlisted", "changed_file", "missing_field"])
def test_stale_late_selection_never_implies_unreported_partial_indexing(workspace, library, paper, reason):
    library_bridge.bind(workspace, library)
    first = {"id": paper.ids["CORE_CARD"], "content_hash": paper.hash_of("CORE_CARD")}
    last = {"id": paper.ids["CORE_ANALYSIS"], "content_hash": paper.hash_of("CORE_ANALYSIS")}
    if reason == "digest":
        last["content_hash"] = "0" * 64
    elif reason == "unlisted":
        last["id"] = "absent"
    elif reason == "changed_file":
        (paper.root / "analysis.json").write_text("changed on disk", encoding="utf8")
    else:
        del last["id"]
    before = workspace.store.list("artifact", "default")
    with pytest.raises((ValueError, KeyError)) as exc:
        workspace.library_add("default", [first, last])
    if reason in ("digest", "unlisted"):
        assert str(exc.value) == "LIBRARY_SELECTION_STALE"
    elif reason == "changed_file":
        assert "HASH_MISMATCH" in str(exc.value)
    assert workspace.store.list("artifact", "default") == before
    assert workspace.library_add("default", [first])["indexed"] == 1


def test_a_failure_while_indexing_still_returns_a_partial_receipt(library, paper):
    index = Index(fail_for=[paper.ids["CORE_CARD"]])
    ws = research_workspace(library, index)
    choices = [{"id": paper.ids[k], "content_hash": paper.hash_of(k)} for k in ("CORE_CARD", "CORE_ANALYSIS")]
    result = ws.library_add("sample", choices)
    assert (result["status"], result["indexed"], result["failures"]) == (
        "PARTIAL", 1, [{"id": choices[0]["id"], "code":"INDEX_FAILED"}])
    assert [r["external_id"] for r in index.added] == [choices[1]["id"]]
