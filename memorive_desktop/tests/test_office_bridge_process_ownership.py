import os
from pathlib import Path
import subprocess

import pytest


@pytest.mark.skipif(os.name != "nt", reason="Windows PowerShell bridge")
def test_failed_bridge_does_not_target_an_unrelated_virtual_office_process(tmp_path):
    source = tmp_path / "empty.doc"
    source.write_bytes(b"synthetic file, never opened by Office")
    bridge = (Path(__file__).resolve().parents[1] / "source/memorive/documents/processing"
              / "document_conversion/office_legacy_bridge.ps1")
    driver = tmp_path / "exercise.ps1"
    observed = tmp_path / "virtual_stop.txt"
    driver.write_text(r"""
param($Bridge,$Fixture,$OutputFile,$Observed)
$ErrorActionPreference = 'Stop'
$global:queries = 0
# Definitions take precedence over the Windows cmdlets in the child script scope.
function Get-Process {
    param($Name,$Id,$ErrorAction)
    if ($null -ne $Id) { return }
    $global:queries++
    if ($global:queries -gt 1) { [pscustomobject]@{Id=-704321} }
}
function New-Object { param($ComObject) throw 'FAKE_COM_CREATION_FAILURE' }
function Start-Sleep { param($Milliseconds) }
function Stop-Process {
    param($Id,[switch]$Force,$ErrorAction)
    if (@($Id).Count -ne 1 -or $Id[0] -ne -704321) { throw 'UNEXPECTED_VIRTUAL_ID' }
    [System.IO.File]::WriteAllText($Observed, [string]$Id[0])
}
try { & $Bridge -SourcePath $Fixture -OutputPath $OutputFile -FormatKey doc }
catch { if ($_.Exception.Message -ne 'FAKE_COM_CREATION_FAILURE') { throw } }
if ($global:queries -lt 2) { throw 'SCHEDULE_NOT_EXERCISED' }
""", encoding="ascii")
    result = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
         "-File", str(driver), str(bridge), str(source), str(tmp_path / "result.docx"), str(observed)],
        capture_output=True, timeout=20,
    )
    assert result.returncode == 0, result.stderr
    targeted = observed.read_text() if observed.exists() else ""
    assert targeted == "", f"cleanup targeted virtual unrelated PID {targeted}"

