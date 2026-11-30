"""Follow recorded documents across agents, connected apps and storage."""
import os
from pathlib import Path

import pytest

from fixture_processing import read_json
from test_fixture_library import cold_open


@pytest.mark.parametrize("exercise", ["agent", "connections", "storage", "knowledge", "attachment", "activity", "restore"])
@pytest.mark.timeout(900)
def test_frozen_document_workflows(exercise, tmp_path):
    if os.environ.get("MEMORIVE_TEST_PREPARE") == "1":
        pytest.skip("these actions run on separate copies of a sealed fixture")
    data = os.environ.get("MEMORIVE_TEST_DATA_DIR")
    if not data:
        pytest.skip("MEMORIVE_TEST_DATA_DIR is not set")
    source = Path(data).resolve(strict=True)
    if exercise in {"knowledge", "restore"} and not read_json(source / "catalog.json")["research"].get("knowledge"):
        pytest.skip("this fixture has no human-reviewed knowledge record")
    if exercise == "attachment" and not (source / "anchors.json").is_file():
        pytest.skip("this fixture supplies no independently selected document page")
    cold_open(source, Path(__file__).resolve().parents[2], tmp_path,
              Path(os.environ["MEMORIVE_TEST_RUN_DIR"]) / (exercise + "_readback.json"), exercise=exercise)
