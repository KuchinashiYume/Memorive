import pytest

from tests.test_external_reference_integration import controller


def test_saved_and_previewed_builtin_workflow_references(tmp_path):
    settings = controller(tmp_path)
    saved = settings.external_model_reference(node_id="ingest")
    same = settings.external_model_reference(node_id="ingest", preview_profile_ref="PARSER_PROFILE")
    assert same == saved
    preview = settings.external_model_reference(node_id="ingest", preview_profile_ref="OCR_RESCUE_PROFILE")
    assert preview["profile_ref"] == "OCR_RESCUE_PROFILE" and preview["references"] == []
    assert preview["external_model_calls"] == 0 and preview["persistent_mutation"] is False
    assert settings.external_model_reference(node_id="ingest")["profile_ref"] == "PARSER_PROFILE"


@pytest.mark.parametrize("node, ref", [("ingest", "unknown-profile"), ("analysis", "PARSER_PROFILE")])
def test_preview_rejects_an_unknown_or_misplaced_builtin(tmp_path, node, ref):
    with pytest.raises(ValueError, match="EXTERNAL_REFERENCE_PROFILE_NOT_CONFIGURED"):
        controller(tmp_path).external_model_reference(node_id=node, preview_profile_ref=ref)
