import json

import pytest

from memorive.research.discovery import connector_framework as framework


@pytest.mark.parametrize("accepted", [0, 1, 2])
def test_replay_cursor_advances_by_source_rows_even_when_items_are_skipped(tmp_path, monkeypatch, accepted):
    monkeypatch.setattr(framework, "offline_fixture_root", lambda: tmp_path)
    connector = framework.CrossrefOfflineConnector({"implementation_status": "OFFLINE"})
    context = {"network": "DISABLED_BY_CONTRACT", "run_id": framework.RUN_ID}
    query = {"term": "sorting"}
    def page(name, offset, flags):
        items = [{"DOI": "10.1234/item" + str(offset + i), "title": ["Title"],
                  "author": [{"family": "Lee"}] if ok else []} for i, ok in enumerate(flags)]
        path = tmp_path / name
        path.write_text(json.dumps({"status": "ok", "message": {"items": items,
                        "query": {"start-index": offset}, "items-per-page": 2, "total-results": 3}}))
        return path
    first_path = page("first.json", 0, [i < accepted for i in range(2)])
    next_path = page("last.json", 2, [True])
    first = connector.search(query, None, context, first_path)
    assert len(first.page["observations"]) == accepted
    assert len(first.normalized_payload["skipped_records"]) == 2 - accepted
    cursor = first.page["next_cursor"]
    assert framework.decode_cursor(cursor, "CROSSREF", first.page["query_hash"])["start_index"] == 2
    last = connector.search(query, cursor, context, next_path)
    assert last.page["next_cursor"] is None and len(last.page["observations"]) == 1
    assert connector.search(query, cursor, context, next_path).page["cache_status"] == "HIT"
