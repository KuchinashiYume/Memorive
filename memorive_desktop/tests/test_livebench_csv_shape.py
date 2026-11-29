"""Keep a published local snapshot when the next LiveBench CSV has ambiguous columns."""
import base64
import csv
import io
import json

import pytest

from leaderboard_test_support import LIVEBENCH_SOURCE, use_livebench_slot
from memorive.desktop.settings.external_sources import ExternalDataSources
from memorive.desktop.settings.metadata_transport import LIVEBENCH_GITHUB_API
from memorive.models.validation.transport import HttpResponse
from tests.test_livebench import bundle
from tests.test_livebench_github_content import COMMIT, _blob, _commit


class Contents:
    def __init__(self):
        self.data = bundle([("synthetic-model", 72)])
        self.calls = []

    def request(self, *, url, **kwargs):
        self.calls.append(url)
        if url.endswith("/commits/main"):
            return HttpResponse(200, _commit())
        path = url.split("/contents/", 1)[1].split("?", 1)[0]
        if path.endswith("App.js"):
            body = b"setSelectedDate('2026-06-25');"
        elif path.endswith(".json"):
            body = json.dumps(self.data["categories"]).encode()
        else:
            assert path.endswith(".csv")
            body = self.data["table_csv"].encode()
        sha = _blob(body)
        return HttpResponse(200, json.dumps({
            "type": "file", "path": path, "name": path.rsplit("/", 1)[-1], "size": len(body),
            "encoding": "base64", "content": base64.b64encode(body).decode(), "sha": sha,
            "git_url": LIVEBENCH_GITHUB_API + "/git/blobs/" + sha,
            "html_url": "https://github.com/LiveBench/livebench.github.io/blob/" + COMMIT + "/" + path,
        }).encode())


@pytest.mark.parametrize("shape", ["duplicate task", "duplicate model", "extra cell", "missing cell"])
def test_ambiguous_csv_keeps_the_last_catalog(tmp_path, shape, record_property):
    transport = Contents()
    external = ExternalDataSources(tmp_path, transport=transport, environment={})
    use_livebench_slot(external)
    source = LIVEBENCH_SOURCE["source_id"]
    assert external.refresh(source, expected_revision=0)["status"] == "PASS"
    old_catalog = external.public_catalog()
    assert old_catalog["rows"][0]["metrics"]["livebench_global"] == 72
    directory = tmp_path / "snapshots" / source
    saved = {p.name: p.read_bytes() for p in directory.glob("*.json")}
    headings, row = list(csv.reader(io.StringIO(transport.data["table_csv"])))
    if shape == "duplicate task":
        headings.append(headings[1])
        row.append("9")
    elif shape == "duplicate model":
        headings.append("model")
        row.append("other-model")
    elif shape == "extra cell":
        row.append("23")
    else:
        row.pop()
    out = io.StringIO()
    csv.writer(out).writerows([headings, row])
    transport.data["table_csv"] = out.getvalue()
    result = external.refresh(source, expected_revision=0)
    record_property("refresh", str((result["status"], result.get("reason"))))
    record_property("catalog_models", ",".join(r["model_id"] for r in external.public_catalog()["rows"]))
    assert result["status"] == "ERROR" and result["reason"] == "LIVEBENCH_TABLE_SCHEMA_CHANGED"
    assert result["previous_snapshot_preserved"]
    assert result["external_model_calls"] == 0 and len(transport.calls) == 8
    assert {p.name: p.read_bytes() for p in directory.glob("*.json")} == saved
    assert external.public_catalog() == old_catalog
