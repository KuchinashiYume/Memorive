import pytest

from memorive.research.discovery.connector_framework import combine_source_results


@pytest.mark.parametrize("left, right, conflict", [
    ("材料分析", "教育分析", True), ("水面の測定", "温度の測定", True),
    ("Énergie", "E\u0301nergie", False), ("Paper_A", "paper-a", False),
    ("同一題名", "同一題名", False), ("First", "Second", True),
])
def test_shared_doi_uses_the_written_titles_in_both_sources(left, right, conflict):
    def page(provider, title):
        return {"connector_id": provider, "observations": [{
            "identifiers": {"doi": "10.1234/edition"}, "bibliographic": {"title": title},
            "source_connector": provider, "object_id": provider, "identity_status": "VERIFIED", "errors": [],
        }]}
    pages = [page("ARXIV", left), page("CROSSREF", right)]
    result = combine_source_results(pages, [])
    assert bool(result["identity_conflicts"]) is conflict
    assert all(row["identity_status"] == ("CONFLICT" if conflict else "VERIFIED") for row in result["observations"])
    assert all(not p["observations"][0]["errors"] for p in pages)
