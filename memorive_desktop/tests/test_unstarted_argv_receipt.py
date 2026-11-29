"""Rejected process specifications still have a redacted, schema-valid receipt."""
import json
from pathlib import Path
import sys

import pytest

from memorive.models.gateway.execution_core import IsolatedJobRunner, JobWorkspace, ProcessSpec
from memorive.models.gateway.execution_core import runner


@pytest.mark.parametrize(
    "argv, expected, reason",
    [
        ((), [], "ARGV_ARRAY_REQUIRED"),
        ((17, "anonymous input"), ["<arg:0>", "<arg:1>"], "ARGV_ARRAY_REQUIRED"),
        (("fixture.exe", None), ["fixture.exe", "<arg:1>"], "ARGV_ARRAY_REQUIRED"),
        (("fixture.exe", "anonymous input"), ["fixture.exe", "<arg:1>"], "PROCESS_NOT_ALLOWLISTED"),
    ],
)
def test_invalid_argv_returns_the_original_diagnostic(tmp_path, monkeypatch, argv, expected, reason):
    schema_file = Path(runner.__file__).with_name("schemas") / "execution_execution_core.schema.json"
    schema = json.loads(schema_file.read_bytes())
    workspace = JobWorkspace.create(tmp_path, "fixture", schema, process_allowlist=(sys.executable,), environment_allowlist=())
    def forbidden(*args, **kwargs):
        pytest.fail("Rejected specification started a child")
    monkeypatch.setattr(runner.subprocess, "Popen", forbidden)
    spec = ProcessSpec("fake", "attempt", argv, str(workspace.root), {}, (), 1, 1024)
    run = IsolatedJobRunner(schema).run(workspace, spec)
    receipt = run.receipt
    assert json.loads(receipt["argv_redacted"]) == expected
    assert receipt["extensions"]["runner_reason_code"] == reason
    assert receipt["error_code"] == "WORKSPACE_POLICY_VIOLATION"
    assert receipt["process_started"] is False and receipt["output_files"] == []
    assert receipt["exit_code"] is None and run.stdout == run.stderr == b""
