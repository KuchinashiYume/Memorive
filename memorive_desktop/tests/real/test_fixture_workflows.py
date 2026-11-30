"""Follow recorded documents across agents, connected apps and storage."""
import os
from pathlib import Path

import pytest

from test_fixture_library import cold_open


@pytest.mark.parametrize("exercise", ["agent", "connections", "storage", "knowledge", "attachment", "activity"])
@pytest.mark.timeout(900)
def test_frozen_document_workflows(exercise, tmp_path):
    if os.environ.get("MEMORIVE_TEST_PREPARE") == "1":
        pytest.skip("these actions run on separate copies of a sealed fixture")
    data = os.environ.get("MEMORIVE_TEST_DATA_DIR")
    if not data:
        pytest.skip("MEMORIVE_TEST_DATA_DIR is not set")
    cold_open(Path(data).resolve(strict=True), Path(__file__).resolve().parents[2], tmp_path,
              Path(os.environ["MEMORIVE_TEST_RUN_DIR"]) / (exercise + "_readback.json"), exercise=exercise)
