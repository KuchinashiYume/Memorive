import hashlib
import json

import pytest

from memorive.research.analysis import research_handoff_research_analysis_cross_topic_api_runner as runner


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest().upper()


def inputs():
    text = f"req-001 {runner.TEMPLATE_ID} {runner.TEMPLATE_REVISION}"
    request = runner.FrozenTopicRequest("req-001", runner.TEMPLATE_ID, runner.TEMPLATE_REVISION, text, digest(text), "self")
    artifact = runner.FrozenTextArtifact("art-001", "paper-001", "CARD", "CARD_ONLY", "data", digest("data"))
    return dict(request=request, artifacts=[artifact])


def response(output):
    return dict(provider=runner.DEFAULT_PROVIDER, model=runner.DEFAULT_MODEL, text=json.dumps(output),
                transport=dict(complete=True, stream=True), stop_reason="end_turn", usage={})


@pytest.mark.parametrize("field", ["schema", "execution"])
@pytest.mark.parametrize("use_original", [True, False])
@pytest.mark.parametrize("mutate", [True, False])
def test_validates_response_under_dispatched_contract(field, use_original, mutate):
    schema = {"properties": {"part": {"const": "first"}}}
    binding = {"tags": ["first"]}
    label = "first" if use_original else "second"
    output = {"part": label if field == "schema" else "first",
              "execution": {"tags": [label if field == "execution" else "first"]}}
    seen = []

    def call(payload):
        seen.append(payload["messages"][0]["content"])
        if mutate and field == "schema":
            schema["properties"]["part"]["const"] = "second"
        if mutate and field == "execution":
            binding["tags"][0] = "second"
        return response(output)

    try:
        result = runner.run_cross_topic_analysis(**inputs(), output_schema=schema, expected_execution=binding, model_call=call)
        outcome = result.output
    except runner.CrossTopicRunnerError as exc:
        outcome = str(exc)
    expected = output if use_original else ("MODEL_OUTPUT_SCHEMA_INVALID" if field == "schema" else "EXECUTION_BINDING_MISMATCH")
    assert outcome == expected, "dispatched contract"
    assert len(seen) == 1 and '"first"' in seen[0] and '"second"' not in seen[0]
