"""A child can print valid JSON and exit zero even though the runner cancelled it or failed to deliver stdin."""
from io import BytesIO
import json
from pathlib import Path
import sys
import threading
from types import SimpleNamespace

import pytest
from memorive.models.gateway.execution_core import IsolatedJobRunner, JobWorkspace, OutputNormalizer, ProcessSpec
from memorive.models.gateway.execution_core import runner


@pytest.mark.parametrize("case,reason", [("cancel","PROCESS_CANCELLED"), ("broken","STDIN_WRITE_FAILED"), ("ok",None)])
def test_valid_json_does_not_clear_a_failed_process_receipt(tmp_path, monkeypatch, case, reason):
    schema = json.loads((Path(runner.__file__).with_name("schemas")/"execution_execution_core.schema.json").read_bytes())
    exe = str(Path(sys.executable).resolve())
    workspace = JobWorkspace.create(tmp_path, "synthetic", schema, process_allowlist=(exe,), environment_allowlist=())
    stop = threading.Event()
    class ClosedReader(BytesIO):
        def write(self, body):
            raise BrokenPipeError("fixture closed its input")
    class Child:
        pid = 42
        returncode = None if case == "cancel" else 0
        stdin = ClosedReader() if case == "broken" else None
        stdout = BytesIO(b'{"result":"complete"}')
        stderr = BytesIO()
        def poll(self):
            return self.returncode
        def wait(self, timeout=None):
            assert self.returncode == 0
            return self.returncode
    child = Child()
    def acknowledge(p):
        p.returncode = 0
        return True
    def attach(p):
        if case == "cancel":
            stop.set()
    controller = SimpleNamespace(mode="SYNTHETIC", creationflags=0, start_new_session=False,
                                 attach=attach, close=lambda p: None, request_graceful=acknowledge)
    monkeypatch.setattr(runner, "_TreeController", lambda: controller)
    monkeypatch.setattr(runner.subprocess, "Popen", lambda *args, **kwargs: child)
    spec = ProcessSpec("fake","attempt",(exe,),str(workspace.root),{},(),1,1024,
                       stdin_bytes=b"input" if case=="broken" else None, cancel_event=stop)
    run = IsolatedJobRunner(schema).run(workspace, spec)
    assert run.receipt["process_started"] and run.receipt["exit_code"] == 0
    assert run.receipt["extensions"]["runner_reason_code"] == reason
    assert run.stdout == b'{"result":"complete"}'
    result = OutputNormalizer(schema).normalize(run,logical_role="test_role",payload_schema_ref="schema:synthetic@v1",
                                                payload_schema={"type":"object","required":["result"]})
    assert result["payload_valid"] is (case == "ok")
    assert result["error_code"] == run.receipt["error_code"]
    assert result["payload"] == ({"result":"complete"} if case == "ok" else {})
