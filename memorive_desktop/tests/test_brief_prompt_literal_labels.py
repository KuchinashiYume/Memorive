import json
from types import SimpleNamespace

import pytest

from memorive.research.reports import api_briefing
from tests.modules.research_reports.test_07_api_briefing import _digest


@pytest.mark.parametrize("label", ["__BRIEF_OUTPUT_SCHEMA_JSON__", "__BRIEF_INPUT_JSON__", "__BRIEF_VERSION__", "plain field"])
def test_digest_field_names_remain_literal_data(label, monkeypatch):
    digest = _digest("weekly")
    digest["sections"][0]["items"][0]["text"] = "Published column " + label
    monkeypatch.setattr(api_briefing, "_PROMPTS", SimpleNamespace(get=lambda module: SimpleNamespace(
        body="contract\n__BRIEF_INPUT_JSON__\nschema\n__BRIEF_OUTPUT_SCHEMA_JSON__")))
    prompt, schema = api_briefing.prepare_mapped_briefing(digest)
    contract_text, schema_text = prompt.removeprefix("contract\n").split("\nschema\n")
    assert json.loads(contract_text)["digest"]["sections"][0]["items"][0]["text"] == "Published column " + label
    assert json.loads(schema_text) == schema


@pytest.mark.parametrize("template,reason", [
    ("__BRIEF_INPUT_JSON__", "REPORT_PROMPT_MARKER_INVALID"),
    ("__BRIEF_INPUT_JSON__ __BRIEF_OUTPUT_SCHEMA_JSON__ __BRIEF_INPUT_JSON__", "REPORT_PROMPT_MARKER_INVALID"),
    ("__BRIEF_INPUT_JSON__ __BRIEF_OUTPUT_SCHEMA_JSON__ __BRIEF_VERSION__", "REPORT_PROMPT_UNRESOLVED_MARKER"),
])
def test_malformed_template_is_still_rejected(template, reason, monkeypatch):
    monkeypatch.setattr(api_briefing, "_PROMPTS", SimpleNamespace(get=lambda module: SimpleNamespace(body=template)))
    with pytest.raises(api_briefing.BriefingApiError, match=reason):
        api_briefing.prepare_mapped_briefing(_digest("weekly"))
