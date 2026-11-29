import json
import os
import time

import pytest

from test_browser_companion_setup import _api, _receipt


@pytest.mark.parametrize("case,expected", [("legacy", True), ("older", False), ("updated", False)])
def test_polling_preserves_the_preparation_boundary(tmp_path, case, expected):
    api, downloads = _api(tmp_path)
    api._browser_executables = lambda: []
    path = api._browser_companion_state_path()
    setup = json.loads(path.read_text(encoding="utf-8"))
    setup.pop("prepared_at_unix")
    now = int(time.time())
    if case == "updated":
        setup["package_updated_at_unix"] = now - 10
    path.write_text(json.dumps(setup), encoding="utf-8")
    os.utime(path, (now - 60, now - 60))
    download = _receipt(downloads)
    managed = api._browser_session_managed_root()
    copy = api._retain_browser_session_artifact(download, download.read_bytes())
    api._browser_session_download_roots = lambda: [managed, downloads]
    recorded = now - (90 if case == "older" else 30)
    for file in (copy, download):
        os.utime(file, (recorded, recorded))

    statuses = [api.browser_companion_status() for _ in range(3)]
    assert [s["configured"] for s in statuses] == [expected] * 3
    assert [s["bridge_identity_verified"] for s in statuses] == [expected] * 3
    assert all(s["browser_reload_required"] is not expected for s in statuses)
    assert len({s["identity_receipt_sha256"] for s in statuses}) == 1
    assert "prepared_at_unix" not in json.loads(path.read_text(encoding="utf-8"))
