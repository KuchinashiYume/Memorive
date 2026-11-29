"""Use one saved request version while checking a repeated user's research action."""
from copy import deepcopy
import pytest
from memorive.research import runtime as runtime_module
from memorive.research.common import sealed, sha, write
from memorive.research.runtime import ResearchRuntime


@pytest.mark.parametrize("kind,implicit,old", [("report",True,False), ("report",False,True), ("discovery",False,False)])
def test_replay_uses_the_request_that_matches_its_state(tmp_path, monkeypatch, kind, implicit, old):
    path = tmp_path / "run"
    request = {"kind":kind}
    if not old:
        request["language_context"] = {"effective_output_locale":"ja"}
    if kind == "report":
        request.update(report_model={"profile_ref":"first"}, report_language="ja", report_window={"end":"2026-02-01"})
    else:
        request["discovery_options"] = dict(objective="latest",direction_id=None,limits={},method="metadata",
                                            publication_window={"days":7,"end":"2026-02-01"})
    state = {"status":"SUCCEEDED", "request_sha256":sha(request)}
    write(path/"request.json", sealed(request))
    write(path/"state.json", state)
    replacement = deepcopy(request)
    if kind == "report":
        replacement["report_model"] = {"profile_ref":"later"}
    else:
        replacement["discovery_options"]["publication_window"]["end"] = "2026-11-01"
    params = deepcopy(request)
    params["language_context"] = {"effective_output_locale":"en"}
    original = runtime_module.read
    reads = []
    def read_and_replace(file):
        value = original(file)
        if file == path/"request.json":
            reads.append(file)
            if len(reads) == 1:
                write(file, sealed(replacement))
        return value
    monkeypatch.setattr(runtime_module, "read", read_and_replace)
    runtime = ResearchRuntime.__new__(ResearchRuntime)
    assert runtime._replayed_run(path, params, kind, implicit) == state
    assert len(reads) == 1 and original(path/"request.json") == sealed(replacement)
