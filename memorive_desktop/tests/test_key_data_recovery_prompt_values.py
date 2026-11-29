"""The card, the invalid reply, and the source are distinct inputs to one recovery request."""
import importlib
import json

distill = importlib.import_module("memorive.documents.card_distillation.distill")


def test_retry_keeps_literal_slots_in_the_previous_reply_and_the_card(monkeypatch):
    prior = {"key_data": "Received {input} and {reason} in the source layout."}
    core = 'The card cites "{previous_key_data}" and "{input}".'
    source = '[c1] Original text with "quoted words" and {key_results}.'
    seen = []
    def fake_call(prompt, _budget):
        seen.append(prompt)
        value = prior if len(seen) == 1 else {"key_data": []}
        return {"text": json.dumps(value), "finish_reason": "stop"}
    monkeypatch.setattr(distill, "_call_distill", fake_call)
    answer = distill._extract_key_data(source, {"c1": source}, "sample", "en", "self", core_fields={"key_results": core})
    assert answer == [] and len(seen) == 2
    retry = seen[1]
    def section(label):
        return retry.split("<<<"+label+">>>\n", 1)[1].split("\n<<<END_"+label+">>>", 1)[0]
    assert section("KEY_RESULTS") == core
    assert json.loads(section("PREVIOUS_KEY_DATA")) == prior
    assert retry.count(source) == 1
