"""A file added to a research conversation taken into the library from the page's material list, and what the list
says became of it (each state, where it leads, a card still being made, a refusal). Runs attachment_intake.js with
Node.js."""
import shutil
import subprocess
from pathlib import Path

import pytest


@pytest.mark.parametrize("scenario", ["take-in", "states", "processing", "refused", "unread"])
def test_attachment_intake(scenario):
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js is required to run the page scripts")
    done = subprocess.run([node, Path(__file__).with_name("attachment_intake.js"), scenario],
                          capture_output=True, text=True, encoding="utf-8")
    assert done.returncode == 0, done.stderr
