"""Adding files on the research page with no conversation open, and moving to another conversation meanwhile:
the files must never be dropped. Runs attachment_selection.js with Node.js."""
import shutil
import subprocess
from pathlib import Path

import pytest


@pytest.mark.parametrize("scenario", [
    "first-files", "first-settings", "switch-during-create", "switch-during-attach", "return-before-completion",
])
def test_attachment_selection(scenario):
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js is required to run the page scripts")
    done = subprocess.run([node, Path(__file__).with_name("attachment_selection.js"), scenario],
                          capture_output=True, text=True, encoding="utf-8")
    assert done.returncode == 0, done.stderr
