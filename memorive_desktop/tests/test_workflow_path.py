"""Exercise the document diagrams and receipt wording in the shipped page scripts."""
import shutil
import subprocess
from pathlib import Path

import pytest


@pytest.mark.parametrize("scenario", ["paths", "title", "receipt", "recovery"])
def test_workflow_path(scenario):
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js is required to run the page scripts")
    done = subprocess.run([node, Path(__file__).with_name("workflow_path.js"), scenario],
                          capture_output=True, text=True, encoding="utf-8", timeout=30)
    assert done.returncode == 0, done.stderr
