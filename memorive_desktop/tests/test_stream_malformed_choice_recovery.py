"""After dispatch, a malformed SSE choice must retain the visible prefix and the incomplete receipt."""
import io
import json
import pytest
from memorive.models.validation.transport import _read_chat_stream, _ResponseInterrupted


class Stream(io.BytesIO):
    status = 200


@pytest.mark.parametrize("bad", [
    {"choices":[7]}, {"choices":{"x":"bad"}}, {"choices":[{"delta":"bad"}]},
    {"delta":["bad"]}, None
])
def test_shape_failure_returns_partial_visible_answer(bad):
    events = [
        {"model":"synthetic","choices":[{"delta":{"reasoning_content":"not in partial"}}]},
        {"model":"synthetic","choices":[{"delta":{"content":"visible prefix"}}]}]
    if bad is not None:
        events.append(bad)
    else:
        events.append({"model":"synthetic","choices":[{"delta":{},"finish_reason":"stop"}]})
    raw = b"".join(b"data: "+json.dumps(e).encode()+b"\n\n" for e in events) + b"data: [DONE]\n\n"
    def read():
        return _read_chat_stream(Stream(raw), b'{"response_format":{}}', "https://example.test/v1/chat/completions")
    if bad is None:
        result = read()
        assert result.transport_diagnostic["complete"] is True
        assert json.loads(result.body)["choices"][0]["message"]["content"] == "visible prefix"
    else:
        with pytest.raises(_ResponseInterrupted) as caught:
            read()
        assert caught.value.partial == b"visible prefix"
        assert caught.value.diagnostic["complete"] is False
        assert caught.value.diagnostic["remote_cancellation_confirmed"] is False
        assert caught.value.diagnostic["progress_event_count"] == 2
