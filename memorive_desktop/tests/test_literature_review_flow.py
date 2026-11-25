"""Replay the real review worker against synthetic RawMD and recorded model replies."""
from __future__ import annotations

import json
from hashlib import sha256
from types import SimpleNamespace

import pytest

from memorive.documents.data_review.service import ReviewService
from memorive.platform.folders import MaterialPlaces
from memorive.documents.workflow.contracts import LOGIC_NODE


MODEL = "fixture-review-model"
METHOD = "Methods. One cartridge was tested at 37 C."
RESULT = "Results. The paper claims the cartridge is temperature independent."
REPORT_CONDITIONS = {
    "profile_ref": "api:test:review",
    "profile_kind": "API",
    "enabled": True,
    "retry_count": 0,
    "capacity": {"effective_capacity": {"input_tokens": 14336}},
    "execution_profile": {
        "service": {"connection_status": "AVAILABLE", "endpoint_kind": "openai_compatible"},
        "model": {"model_name": MODEL},
    },
}


# A local model as the settings have it: what it has loaded is not known.
LOCAL_MODEL = {**REPORT_CONDITIONS, "profile_ref": "local:0123456789abcdef01234567", "profile_kind": "LOCAL",
               "capacity": {"effective_capacity": {"input_tokens": None, "shared_context_tokens": None}},
               "execution_profile": {"service": {"connection_status": "AVAILABLE", "endpoint_kind": "ollama"},
                                     "model": {"model_name": MODEL, "model_digest": "A" * 64}}}


def _reply(response, kind="API", read=1):
    return {"status": "PASS", "returned_model": MODEL, "response": response,
            "execution_receipt": {"status": "PASS", "profile_kind": kind, "returned_model": MODEL,
                                  "purpose": "core_document_processing", "behavior_sha256": "fixture",
                                  "token_usage": {"prompt_tokens": read, "completion_tokens": 1, "total_tokens": read + 1}},
            "external_network_calls": 0, "external_model_calls": 0 if kind == "API" else 1}


def _findings(last_line, report_level="PRIORITY"):
    return [{
        "claim": "The range of the conclusion exceeds the design.",
        "reasoning": "One temperature does not demonstrate invariance across temperatures.",
        "conditions": ["The stated test used only one temperature."],
        "citations": [{"line": 1, "quote": METHOD}, {"line": last_line, "quote": RESULT}],
        "alternative_explanation": "A separate temperature series could support the claim. None is described.",
        "alternative_checked": True, "missing_material": [],
        "impact": "CORE", "level": report_level, "impact_reason": "It is the paper's main claim.",
    }]


class ReplayRunner:
    limit, kind = 6144, "API"

    def __init__(self, method_line, result_line):
        self.method_line = method_line
        self.result_line = result_line
        self.prompts = []

    def read(self, prompt, model):
        """How many tokens of the prompt the model says it read."""
        return 1

    def execute_structured_chat(self, *, prompt, model, **_kwargs):
        assert len(prompt.encode("utf-8")) <= self.limit
        payload = json.loads(prompt.split("\nLITERATURE_INPUT_JSON\n")[1])
        part = payload["segment"]
        self.prompts.append(payload)
        response = {"completed": True, "scope_summary": "Supplied source.", "limitations": [], "findings": []}
        if part["mode"] == "LOCAL_SEGMENT":
            items = []
            for line, quote, role in [(self.method_line, METHOD, "METHOD"), (self.result_line, RESULT, "CONCLUSION")]:
                if part["start_line"] <= line <= part["end_line"]:
                    items.append({"role": role, "citation": {"line": line, "quote": quote}, "summary": quote})
            response["relation_inventory"] = {"complete": True, "limitations": [], "items": items}
        else:
            response["findings"] = _findings(self.result_line)
            if part["mode"] == "GLOBAL_RELATIONS":
                assert {self.method_line, self.result_line} <= set(part["allowed_lines"])
                response["global_relations"] = {
                    "complete": True, "covered_segment_ids": part["source_segment_ids"],
                    "checks": [{"relation": "Compare methods with the concluding claim.",
                                "reasoning": response["findings"][0]["reasoning"],
                                "citations": response["findings"][0]["citations"], "assessment": "POTENTIAL_CONFLICT"}],
                }
        return _reply(response, self.kind, self.read(prompt, model))


class LocalRunner(ReplayRunner):
    """A local model that takes a number or sign for a token, and four letters or spaces. A longer request than its
    context it refuses, if asked to and able to; else it reads half of what the context holds, as Ollama does."""
    limit, kind = 24000, "LOCAL"

    def __init__(self, method_line, result_line, largest_context=32768, refuses=True):
        super().__init__(method_line, result_line)
        self.largest_context, self.refuses, self.refused = largest_context, refuses, 0

    def execute_structured_chat(self, *, prompt, model, **more):
        plain = sum(char.isalpha() or char == " " for char in prompt)
        tokens = len(prompt) - plain + plain // 4
        self.context = min(model["runtime_context_tokens"], self.largest_context)  # it is not left to the program
        self.tokens = tokens if tokens < self.context else self.context // 2
        if tokens >= self.context and self.refuses and model["whole_request_only"]:
            self.prompts.append(prompt)
            self.refused += 1
            return {"status": "FAILED", "reason": "LOCAL_REQUEST_EXCEEDS_CONTEXT", "external_model_calls": 1}
        return super().execute_structured_chat(prompt=prompt, model=model, **more)

    def read(self, prompt, model):
        return self.tokens


def _setup(tmp_path, text, runner, node=REPORT_CONDITIONS):
    root = tmp_path / "core"
    job_root = root / "review-1"
    job_root.mkdir(parents=True)
    source = job_root / "synthetic.md"
    source.write_bytes(text.encode("utf-8"))
    bound = []
    config = {"nodes": {LOGIC_NODE: node}, "literature_review": {"logic_selected": True}}
    item = {"source_name": source.name}
    job = {"attempt_id": "attempt-1", "control_state": "RUNNING",
           "snapshots": {"workflow_definition": {"content": {}}, "workflow_config": {"content": config}}}
    facade = SimpleNamespace(get_job=lambda _: job, store=SimpleNamespace(read_job=lambda _: job),
                             record_node_progress=lambda *_: None)
    worker = SimpleNamespace(places=MaterialPlaces(lambda _: root), facade=facade, inbox=SimpleNamespace(store=SimpleNamespace(read_item=lambda _: item)),
                             source_path=lambda _: source, execution_checkpoint=lambda _: None,
                             execution_interrupt=lambda _: False, bind_artifact=lambda _c, artifact: bound.append(artifact))
    context = SimpleNamespace(job_id="review-1", item_id="item-1", run_root=job_root, artifact_root=job_root / "artifacts", workflow_config=config,
                              source_name=source.name, source_sha256=sha256(source.read_bytes()).hexdigest().upper())
    return ReviewService(worker, runner), context, source, bound


@pytest.mark.parametrize("long_source", [False, True])
def test_review_worker_publishes_grounded_logic_and_local_number_findings(tmp_path, long_source):
    lines = [METHOD, "", "| Group | n/N (%) |", "| --- | --- |", "| A | 2/5 (70.0%) |", ""]
    if long_source:
        # Unique Unicode/escaped text forces a real split and exercises wire size.
        lines.extend(f'Method archive "{i}" · 記録 {sha256(str(i).encode()).hexdigest()}'
                     for i in range(50))
    lines.append(RESULT)
    runner = ReplayRunner(1, len(lines))
    service, context, source, bound = _setup(tmp_path, "\n".join(lines), runner)
    ready = service.prepare_raw(context, source)
    assert ready["logic_state"] == "QUEUED"
    data_state = service.data(context)
    data = service.store.report(data_state["data_report_id"])
    assert len(runner.prompts) == 0 and data["external_model_calls"] == 0
    assert [(check["status"], check["calculation"]["expected"]) for check in data["checks"]] == [
        ("INCONSISTENT", "40"),
    ]
    assert service.claim() == context.job_id
    state = service.run_claimed(context.job_id)
    assert state["logic_state"] == ("COMPLETED_LIMITED" if long_source else "COMPLETED"), state
    report = service.store.report(state["logic_report_id"])
    assert report["data_report_id"] == data["report_id"]
    assert report["findings"][0]["level"] == "PRIORITY"
    assert report["scope"]["global_relationship_check"]["status"] == ("CHECKED" if long_source else "FULL_SOURCE_CHECKED")
    assert report["requests"] == len(runner.prompts) == len(ready["segments"])
    assert runner.prompts[-1]["segment"]["mode"] == ("GLOBAL_RELATIONS" if long_source else "FULL_DOCUMENT")
    assert runner.prompts[0]["data_calculations"]["checks"][0]["status"] == "INCONSISTENT"
    assert {artifact.kind for artifact in bound} == {"CORE_DATA_REVIEW", "CORE_DATA_REVIEW_RECORD",
                                                    "CORE_LOGIC_REVIEW", "CORE_LOGIC_REVIEW_RECORD"}


def _paper(lines):
    return "\n".join([METHOD, *(f'Method archive "{i}" · {sha256(str(i).encode()).hexdigest()}' for i in range(lines)), RESULT])


def _numbers(rows):
    """A table of numbers, as in a supplement: nearly every character is a token of its own."""
    return "\n".join([METHOD, *("| " + " | ".join(f"{(row * 7919 + column * 104729) % 100000 / 1000:.3f}" for column in range(8)) + " |"
                                for row in range(rows)), RESULT])


@pytest.mark.parametrize("text", [_paper(20), _paper(900), _numbers(700)], ids=["short", "long", "numbers"])
def test_a_local_model_reviews_a_paper(tmp_path, text):
    lines = len(text.splitlines())
    runner = LocalRunner(1, lines)
    service, context, source, _bound = _setup(tmp_path, text, runner, LOCAL_MODEL)
    ready = service.prepare_raw(context, source)
    assert ready["logic_state"] == "QUEUED", ready
    service.data(context, enabled=False)
    assert service.claim() == context.job_id
    state = service.run_claimed(context.job_id)
    assert state["logic_state"] == ("COMPLETED" if lines == 22 else "COMPLETED_LIMITED"), state
    report = service.store.report(state["logic_report_id"])
    assert (report["model"]["profile_kind"], report["model"]["model_name"]) == ("LOCAL", MODEL)
    assert report["requests"] == len(runner.prompts) == (1 if lines == 22 else len(ready["segments"])) and (lines == 22 or len(runner.prompts) > 2)
    assert report["scope"]["segments"][-1]["end_line"] == lines


@pytest.mark.parametrize("text", [_paper(900), _numbers(700)], ids=["words", "numbers"])
@pytest.mark.parametrize("largest, refuses", [(4096, True), (4096, False), (8192, False)])
def test_what_a_local_model_left_out_is_not_called_reviewed(tmp_path, text, largest, refuses):
    """Its context is smaller than the request. One that does not refuse it says nothing but how much it read."""
    runner = LocalRunner(1, len(text.splitlines()), largest_context=largest, refuses=refuses)
    service, context, source, _bound = _setup(tmp_path, text, runner, LOCAL_MODEL)
    service.prepare_raw(context, source)
    service.data(context, enabled=False)
    service.claim()
    state = service.run_claimed(context.job_id)
    assert (state["logic_state"], state["reason_code"], runner.refused) == ("FAILED", "LOGIC_LOCAL_MODEL_READ_ONLY_A_PART", int(refuses)), state
    assert not state.get("logic_report_id") and len(runner.prompts) == 1
    # It costs nothing to try again: no question whether it was paid for.
    assert service.control(context.job_id, "retry", state["revision"])["logic_state"] == "QUEUED"


@pytest.mark.parametrize("node, after", [(LOCAL_MODEL, "QUEUED"), (REPORT_CONDITIONS, "UNCERTAIN")])
def test_a_request_that_was_cut_off_is_sent_again_by_itself_only_to_a_local_model(tmp_path, node, after):
    service, context, source, _bound = _setup(tmp_path, METHOD + "\n" + RESULT, ReplayRunner(1, 2), node)
    service.prepare_raw(context, source)
    service.store.update(context.job_id, "REQUEST_PREPARED", {"logic_state": "SENDING", "response_path": "none.json"})
    assert ReviewService(service.worker, service.runner).store.get(context.job_id)["logic_state"] == after


def test_a_saved_response_is_reused_even_when_rebuilding_the_new_prompt_would_not_fit(tmp_path):
    runner = ReplayRunner(1, 2)
    service, context, source, _ = _setup(tmp_path, METHOD + "\n" + RESULT, runner)
    service.prepare_raw(context, source)
    service.data(context, enabled=False)
    path = context.run_root / "logic_responses" / "1-segment-1-0.json"
    path.parent.mkdir()
    response = {"completed": True, "scope_summary": "Supplied source.", "limitations": [], "findings": _findings(2)}
    path.write_text(json.dumps(_reply(response)), encoding="utf-8")
    service.store.update(context.job_id, "REQUEST_PREPARED", {"logic_state": "SENDING", "response_path": str(path),
                                                             "input_capacity_chars": 1})
    restarted = ReviewService(service.worker, runner)
    assert restarted.claim() == context.job_id
    state = restarted.run_claimed(context.job_id)
    assert state["logic_state"] == "COMPLETED", state
    assert not runner.prompts
