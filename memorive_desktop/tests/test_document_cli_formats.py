"""A valid document response must fit the format actually sent to the CLI."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import uuid

import jsonschema
import pytest

from memorive.documents.workflow.model_bridge import CoreModelBridge
from memorive.models.gateway.prompt_cache import source_first
from memorive.models.validation.runner import LiveModelValidationRunner
from memorive.models.validation.transport import ProcessResult


@pytest.mark.parametrize("role,node_id,contract", [
    ("verify", "04_CARD_CROSS_CHECK", None),
    ("distill", "03_CARD_DISTILL", None),
    ("distill", "03_CARD_DISTILL", "distill_aux_v1"),
    ("verify_judgment", "08_JUDGMENT_CROSS_CHECK", "judgment_source_language_v1"),
])
def test_cli_accepts_the_document_requested_by_the_role(tmp_path, role, node_id, contract):
    desktop = Path(__file__).resolve().parents[1]
    guide = (desktop / "product/desktop/help/en-US/manual.md").read_text("utf-8")
    passage = guide.split("## Summary", 1)[1].strip().split("\n\n", 1)[0]
    source_id = hashlib.sha256(passage.encode()).hexdigest()[:24]
    source = json.dumps({"chunk_id": source_id, "text": passage})
    anchor = {"chunk_id": source_id, "quote": passage.split(". ", 1)[0] + "."}
    if role == "verify":
        from tests.modules.evidence_review.test_repair_flow import _batch_response
        task = "EVIDENCE_REVIEW_BATCH_INITIAL\n{input}"
        location = "by_field.research_object"
        violations = [
            dict(location=location, item_index=0, rule="R3", card_quote="study",
                 evidence_relation="explicit_omission", source_quote="a study"),
            dict(location=location, item_index=1, rule="R8", card_quote="result",
                 evidence_relation="missing_from_given_chunks", source_quote=None),
        ]
        answer = json.loads(_batch_response({location: [0, 1]}, violations))
    elif role == "verify_judgment":
        task = "Does the quoted sentence agree with the source?\n" + anchor["quote"] + "\n{input}"
        answer = {"agrees": True, "disputes": []}
    elif contract:
        task = "Extract the terminology and references of the supplied text.\n{input}"
        answer = {"comparison_context": [], "author_limitations_outlook": {"limitations": [], "outlook": []},
                  "terms": [], "citations": []}
    else:
        from memorive.models.gateway.prompts import PromptRegistry
        templates = desktop / "source/memorive/models/gateway/prompts"
        task = PromptRegistry(templates).get("distill").body
        field = {"value": anchor["quote"], "anchors": [anchor]}
        listing = {"value": [anchor["quote"]], "anchors": [anchor]}
        answer = {"research_question": field, "research_object": listing, "method": listing,
                  "key_results": field, "author_conclusion": field, "boundary_conditions": listing}

    def dispatch(*, argv, stdin_bytes, **kwargs):
        # Model the provider's documented strict-format constraint at the process boundary.
        assert passage.encode() in stdin_bytes
        reply = answer
        if "--output-schema" in argv:
            schema = json.loads(Path(argv[argv.index("--output-schema") + 1]).read_text("utf-8"))
            if "payload" in schema.get("properties", {}):
                reply = {"payload": answer}
            jsonschema.validate(reply, schema)
            if role == "verify":
                wrong = dict(answer, checked_locations=["by_field_research_object"])
                with pytest.raises(jsonschema.ValidationError):
                    jsonschema.validate({"payload": wrong}, schema)
        events = [
            {"type": "thread.started", "thread_id": str(uuid.uuid4())},
            {"type": "turn.started"},
            {"type": "item.completed", "item": {"id": "item_0", "type": "agent_message", "text": json.dumps(reply)}},
            {"type": "turn.completed", "usage": {"input_tokens": 10, "cached_input_tokens": 0, "output_tokens": 5}},
        ]
        return ProcessResult(True, 0, "\n".join(json.dumps(event) for event in events).encode(), b"")

    name = "gpt-example"
    service = {"adapter_id": "codex_cli", "provider": "openai", "executable": sys.executable,
               "cli_binary_sha256": hashlib.sha256(Path(sys.executable).read_bytes()).hexdigest().upper(),
               "cli_version": "test CLI", "cli_identity_authority_ref": "fixture:document"}
    node = {"enabled": True, "profile_kind": "CLI", "profile_ref": "fixture:document",
            "execution_profile": {"service": service, "model": {"model_name": name}}}
    runner = LiveModelValidationRunner(scratch_root=tmp_path / "cli",
                                       credential_resolver=lambda _: b"",
                                       preferences_loader=lambda: {"proxy_mode": "SYSTEM"},
                                       process_transport=SimpleNamespace(run=dispatch))
    bridge = CoreModelBridge(workflow_config={"nodes": {node_id: node}}, validation_runner=runner,
                             evidence_root=tmp_path / "receipts")
    message = {"role": "user", "content": source_first(task, "{input}", source)}
    payload = {"messages": [message]}
    if role == "verify":
        payload["review_locations"] = [location]
    if contract:
        payload["response_contract"] = contract
    result = bridge.call(role, payload)
    assert json.loads(result["text"]) == answer


def test_structured_review_schema_is_scoped_to_the_requested_locations():
    from memorive.documents.workflow.model_bridge import _response_schema

    initial = _response_schema("verify", "EVIDENCE_REVIEW_BATCH_INITIAL", ["by_field.method", "key_data[1]"])
    final = _response_schema("verify", "EVIDENCE_REVIEW_BATCH_FINAL_REVIEW", ["key_data[1]"])
    for schema, expected in [(initial, ["by_field.method", "key_data[1]"]), (final, ["key_data[1]"])]:
        properties = schema["properties"]
        assert properties["checked_locations"]["items"]["enum"] == expected
        violation = properties["violations"]["items"]["properties"]
        assert set(violation["evidence_relation"]["enum"]) == {
            "direct_conflict", "explicit_omission", "missing_from_given_chunks",
        }
        jsonschema.validate(None, violation["source_quote"])
        jsonschema.validate("literal quote", violation["source_quote"])
    direct = _response_schema("verify", "individual review")
    assert direct["properties"]["violations"]["items"]["properties"]["source_quote"] == {"type": "string"}
