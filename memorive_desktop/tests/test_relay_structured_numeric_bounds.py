"""Declared bounds apply to numeric leaves of relay JSON output."""
import json

import pytest

from memorive.models.gateway.model_api_relay import RelayContractError, RelayProtocolRegistry


def parse(value, leaf):
    protocol = "OPENAI_CHAT_COMPLETIONS"
    schema = {"type": "object", "properties": {"scores": {"type": "array", "items": leaf}}}
    answer = json.dumps({"scores": [value]})
    raw = json.dumps({"choices": [{"message": {"content": answer}}]}).encode()
    return RelayProtocolRegistry().parse_response(
        protocol, {"protocol_family": protocol}, 200, "application/json", raw, output_schema=schema)


@pytest.mark.parametrize("keyword, bound, value, code", [
    ("minimum", 0, -1, "STRUCTURED_OUTPUT_RANGE_INVALID"),
    ("maximum", 1.5, 1.51, "STRUCTURED_OUTPUT_RANGE_INVALID"),
    ("minimum", True, 1, "STRUCTURED_SCHEMA_INVALID"),
    ("maximum", "1", 1, "STRUCTURED_SCHEMA_INVALID"),
])
def test_outside_or_invalid_bound(keyword, bound, value, code):
    with pytest.raises(RelayContractError) as caught:
        parse(value, {"type": "number", keyword: bound})
    assert caught.value.code == code
    assert caught.value.details == (("output.scores[0]" if "OUTPUT" in code else
                                      "output_schema.scores.items." + keyword),)


@pytest.mark.parametrize("value", [-2, 1.5, 2])
def test_inclusive_bounds(value):
    result = parse(value, {"type": "number", "minimum": -2, "maximum": 2})
    assert json.loads(result["text"]) == {"scores": [value]}
    assert result["usage_status"] == "UNKNOWN"
