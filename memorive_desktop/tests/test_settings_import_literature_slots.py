"""Settings bundles restore selected sources through the same slots the discovery page reads."""
import pytest

from memorive.desktop.settings import literature_sources
from test_settings_save_checks import controller


@pytest.mark.parametrize("state", ["disabled", "empty_slot", "unchanged", "empty_selection"])
def test_bundle_selection_reloads_and_exports_again(controller, state):
    sources = controller.external_data_sources

    def update(request):
        current = literature_sources.load(sources.root)
        sources.save(request, expected_revision=current["revision"])

    if state == "empty_selection":
        for provider in ("arxiv", "crossref"):
            update({"source_id": provider, "selected": False})
    bundle = controller.export_redacted()
    selected = bundle["extensions"]["literature_selected"]
    if state == "disabled":
        original = literature_sources.load(sources.root)["slots"][0]
        update(dict(original, display_name="My archive", enabled=False))
    elif state == "empty_slot":
        update({"slot_id": "literature-1", "provider": None})
    elif state == "empty_selection":
        update({"source_id": "web-of-science", "selected": True})

    before = literature_sources.load(sources.root)
    receipt = controller.import_redacted(bundle, expected_revision=controller.store.load()["revision"])
    assert receipt["transaction_status"] == "COMMITTED"
    restored = literature_sources.load(sources.root)
    assert restored["selected"] == sorted(selected)
    assert restored["revision"] == before["revision"] + 1
    assert controller.export_redacted()["extensions"]["literature_selected"] == sorted(selected)
    assert all(row["enabled"] == (row["provider"] in selected) for row in restored["slots"])
    if state == "disabled":
        assert restored["slots"][0]["display_name"] == "My archive"
    if state == "empty_slot":
        assert restored["slots"][0] == literature_sources.configured_slot("literature-1", "arxiv", True)
