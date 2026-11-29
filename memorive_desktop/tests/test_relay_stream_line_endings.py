"""Line endings separate SSE records, while Unicode paragraph characters belong to model text."""
import json
import pytest
from memorive.models.gateway.model_api_relay import RelayContractError, RelayProtocolRegistry


@pytest.mark.parametrize("answer,ending", [("old","\n"),("old","\r\n"),("old","\r"),
                                           ("first\u2028second","\n"),("first\u0085second","\r\n")])
def test_data_line_and_event_boundaries(answer, ending):
    record = json.dumps({"choices":[{"delta":{"content":answer},"finish_reason":"stop"}]},ensure_ascii=False)
    raw = ("data: "+record+ending*2+"data: [DONE]"+ending).encode()
    result = RelayProtocolRegistry().parse_response("OPENAI_CHAT_COMPLETIONS",{"protocol_family":"OPENAI_CHAT_COMPLETIONS"},
                                                     200,"text/event-stream",raw)
    assert result["text"] == answer and result["finish_reason"] == "stop"
    assert result["usage_status"] == "UNKNOWN"
