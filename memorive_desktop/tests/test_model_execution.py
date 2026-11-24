"""Running a configured model for a feature: freeze the chosen profile, then send the request once.

Research Q&A, reports, the AI briefing, retrieval embeddings and picture transcription all go
through the settings service in two calls: *_freeze copies the model profile chosen in Settings
into a snapshot file, *_execute sends the request for that snapshot. These tests use a local
model profile and a stand-in request sender (the model validation runner), so nothing leaves the
computer.
"""
from __future__ import annotations

import base64
import json
from pathlib import Path

import pytest

from memorive.desktop.settings.capability import CapabilityProjection
from memorive.desktop.settings.contracts import default_settings
from memorive.desktop.settings.controller import SettingsController
from memorive.desktop.settings.credentials import CredentialReferenceManager
from memorive.desktop.settings.directory_policy import DirectoryPolicy
from memorive.desktop.settings.store import SettingsStore

RUN_ID = "research-" + "a" * 24
CHAT = {"profile_ref": "local:chat", "execution_eligible": True, "exact_identity_available": True, "capability": "CHAT",
        "connection_status": "AVAILABLE", "model_name": "local-chat", "display_name": "Local chat"}
EMBEDDING = dict(CHAT, profile_ref="local:embed", capability="EMBEDDING", model_name="local-embed", display_name="Local embed")
SCHEMA = {"type": "object", "properties": {"answer": {"type": "string"}}, "required": ["answer"]}
PASS = {"status": "PASS", "reason": "OK", "execution_receipt": {"status": "PASS"}}


def transient_failure():
    return {"status": "FAILED", "reason": "HTTP_503", "execution_receipt": {"transport_diagnostic": {"http_status": 503}}}


class Runner:
    """Stands in for the model validation runner, which sends the actual requests."""

    def __init__(self, *results):
        self.results = list(results) or [dict(PASS)]
        self.calls = []

    def _next(self, kind, request):
        self.calls.append((kind, request))
        return dict(self.results.pop(0) if len(self.results) > 1 else self.results[0])

    def execute_structured_chat(self, **request):
        return self._next("chat", request)

    def execute_embeddings(self, **request):
        return self._next("embeddings", request)

    def execute_ocr_image(self, **request):
        return self._next("image", request)


@pytest.fixture
def waits(monkeypatch):
    """Record the waits between tries (retry.wait_before_retry) instead of sleeping."""
    from memorive.models.execution import retry
    seen = []
    monkeypatch.setattr(retry, "wait_before_retry", seen.append)
    return seen


def make_controller(root: Path, runner: Runner) -> SettingsController:
    store = SettingsStore(root / "profile", default_factory=lambda: default_settings(workspace_root=str(root), artifact_root=str(root)))
    controller = SettingsController(
        store=store, credentials=CredentialReferenceManager(), capabilities=CapabilityProjection([], revision="test"),
        directory_policy=DirectoryPolicy([root]), model_validation_runner=runner,
        local_profile_resolver=lambda ref: {"local:chat": dict(CHAT), "local:embed": dict(EMBEDDING)}.get(ref))
    return controller


def test_a_frozen_research_question_is_sent_once(tmp_path):
    runner = Runner()
    controller = make_controller(tmp_path, runner)
    frozen = controller.research_chat_freeze(run_id=RUN_ID, profile_ref="local:chat")
    assert (frozen["profile_kind"], frozen["model_name"]) == ("LOCAL", "local-chat")
    result = controller.research_chat_execute(snapshot_id=frozen["snapshot_id"], prompt="What changed?", response_schema=SCHEMA)
    assert result["status"] == "PASS" and result["report_snapshot_id"] == frozen["snapshot_id"]
    [(kind, request)] = runner.calls
    assert kind == "chat" and request["purpose"] == "research_chat" and request["profile_kind"] == "LOCAL"
    folder = tmp_path / "profile" / "research_chat_profiles"
    assert (folder / (frozen["snapshot_id"] + ".result.json")).is_file()
    # The claim file keeps a second send of the same snapshot from happening, even after a crash.
    with pytest.raises(ValueError, match="REPORT_MODEL_ALREADY_SENT"):
        controller.research_chat_execute(snapshot_id=frozen["snapshot_id"], prompt="What changed?", response_schema=SCHEMA)
    assert len(runner.calls) == 1


def test_the_kept_result_of_a_research_question_is_read_back_without_sending(tmp_path):
    """After a restart the research workspace asks for the result a snapshot already has
    (settings.research_chat_result); nothing is sent again."""
    runner = Runner()
    controller = make_controller(tmp_path, runner)
    frozen = controller.research_chat_freeze(run_id=RUN_ID, profile_ref="local:chat")
    assert controller.research_chat_result(snapshot_id=frozen["snapshot_id"]) is None
    sent = controller.research_chat_execute(snapshot_id=frozen["snapshot_id"], prompt="What changed?", response_schema=SCHEMA)
    assert controller.research_chat_result(snapshot_id=frozen["snapshot_id"]) == sent
    assert len(runner.calls) == 1


def test_a_research_question_is_tried_again_after_a_temporary_failure(tmp_path, waits):
    runner = Runner(transient_failure(), transient_failure(), dict(PASS))
    controller = make_controller(tmp_path, runner)
    frozen = controller.research_chat_freeze(run_id=RUN_ID, profile_ref="local:chat")
    result = controller.research_chat_execute(snapshot_id=frozen["snapshot_id"], prompt="What changed?", response_schema=SCHEMA)
    assert result["status"] == "PASS" and len(runner.calls) == 3
    assert [a["status"] for a in result["recovery_attempts"]] == ["FAILED", "FAILED", "PASS"]
    assert waits == [0, 1]  # 1 s before the second try, 2 s before the third


def test_a_research_question_is_not_tried_again_after_a_lasting_failure(tmp_path, waits):
    runner = Runner({"status": "FAILED", "reason": "API_AUTHENTICATION_FAILED", "execution_receipt": {}})
    controller = make_controller(tmp_path, runner)
    frozen = controller.research_chat_freeze(run_id=RUN_ID, profile_ref="local:chat")
    result = controller.research_chat_execute(snapshot_id=frozen["snapshot_id"], prompt="What changed?", response_schema=SCHEMA)
    assert result["status"] == "FAILED" and len(runner.calls) == 1 and waits == []


# A reply to a research question that cannot be used

ANSWER = {"type": "object", "required": ["answer", "citations"], "properties": {
    "answer": {"type": "string"}, "citations": {"type": "array", "items": {"type": "string", "enum": ["ev_a", "ev_b"]}},
    "knowledge_draft": {"type": "object"}}}
GOOD = {"answer": "It rose [1].", "citations": ["ev_a"]}


def replied(value):
    return dict(PASS, response=value)


def failed(reason, **diagnostic):
    return {"status": "FAILED", "reason": reason, "execution_receipt": {"transport_diagnostic": diagnostic}}


def ask(tmp_path, *results, schema=ANSWER):
    runner = Runner(*results)
    controller = make_controller(tmp_path, runner)
    counted = []
    controller.research_chat_execution.count_calls = counted.append
    frozen = controller.research_chat_freeze(run_id=RUN_ID, profile_ref="local:chat")
    result = controller.research_chat_execute(snapshot_id=frozen["snapshot_id"], prompt="What changed?", response_schema=schema)
    return result, [request["prompt"] for _, request in runner.calls], counted


@pytest.mark.parametrize("reply, code, said", [
    ("text", "CHAT_RESPONSE_INVALID", "not a JSON object"),
    ({"citations": []}, "CHAT_RESPONSE_INVALID", '"answer" was missing'),
    ({"answer": ["It rose."], "citations": []}, "CHAT_RESPONSE_INVALID", '"answer" was missing or not a text'),
    ({"answer": "It rose."}, "CHAT_RESPONSE_INVALID", '"citations" was missing'),
    ({"answer": "It rose.", "citations": "ev_a"}, "CHAT_RESPONSE_INVALID", "not a list"),
    ({"answer": "It rose.", "citations": ["ev_a", "ev_c"]}, "CHAT_CITATION_NOT_IN_CONTEXT", "no supplied excerpt"),
    ({"answer": "It rose.", "citations": [1]}, "CHAT_CITATION_NOT_IN_CONTEXT", "no supplied excerpt"),
    ({"answer": "  ", "citations": []}, "CHAT_RESPONSE_EMPTY", "was empty"),
])
def test_a_reply_that_cannot_be_used_is_asked_for_again_with_what_was_wrong(tmp_path, waits, reply, code, said):
    result, prompts, counted = ask(tmp_path, replied(reply), replied(GOOD))
    assert result["response"] == GOOD and len(prompts) == 2 and len(counted) == 2
    assert prompts[0] == "What changed?" and prompts[1].startswith("What changed?") and said in prompts[1]
    assert [(a["status"], a["reason"]) for a in result["recovery_attempts"]] == [("PASS", code), ("PASS", "OK")]


def test_it_is_asked_at_most_three_times_whatever_goes_wrong(tmp_path, waits):
    bad = {"answer": "", "citations": []}
    result, prompts, counted = ask(tmp_path, transient_failure(), replied(bad), replied(bad), replied(GOOD))
    assert result["response"] == bad and len(prompts) == 3 and len(counted) == 3  # the last reply, for the caller to refuse
    # After a failed connection nothing is wrong with what was asked.
    assert prompts[1] == "What changed?" and "was empty" in prompts[2]


def test_a_reply_that_is_not_complete_json_is_asked_for_again_with_that(tmp_path, waits):
    result, prompts, _ = ask(tmp_path, failed("STRUCTURED_CHAT_RESPONSE_INVALID"), replied(GOOD))
    assert result["response"] == GOOD and "not one complete JSON object" in prompts[1]


def test_an_answer_that_was_cut_off_is_asked_for_once_more_and_shorter(tmp_path, waits):
    cut = failed("STRUCTURED_CHAT_RESPONSE_INVALID", finish_reason="length")
    result, prompts, _ = ask(tmp_path, cut, replied(GOOD))
    assert result["response"] == GOOD and "Write a shorter answer" in prompts[1]
    result, prompts, _ = ask(tmp_path / "again", cut, cut, replied(GOOD))
    assert result["status"] == "FAILED" and len(prompts) == 2


def test_a_draft_that_is_not_as_it_should_be_costs_no_answer(tmp_path, waits):
    reply = dict(GOOD, knowledge_draft="nothing", research_notes=7)
    result, prompts, _ = ask(tmp_path, replied(reply), replied(GOOD))
    assert result["response"] == reply and len(prompts) == 1


def test_only_an_answer_is_looked_at(tmp_path, waits):
    words = {"type": "object", "properties": {"words": {"type": "array"}}, "required": ["words"]}
    result, prompts, _ = ask(tmp_path, replied({"words": 5}), replied({"words": []}), schema=words)
    assert result["response"] == {"words": 5} and len(prompts) == 1


def test_a_cancelled_question_is_not_asked_for_again(tmp_path, waits):
    from memorive.models.calls.ledger import ExecutionControlSignal, execution_control

    def checks():
        yield
        raise ExecutionControlSignal("CANCELLED")
    check = checks()
    runner = Runner(replied({"answer": "", "citations": []}), replied(GOOD))
    controller = make_controller(tmp_path, runner)
    frozen = controller.research_chat_freeze(run_id=RUN_ID, profile_ref="local:chat")
    with pytest.raises(ExecutionControlSignal), execution_control(lambda: next(check)):
        controller.research_chat_execute(snapshot_id=frozen["snapshot_id"], prompt="What changed?", response_schema=ANSWER)
    assert len(runner.calls) == 1


def test_a_profile_that_is_not_available_is_refused(tmp_path):
    controller = make_controller(tmp_path, Runner())
    with pytest.raises(ValueError, match="REPORT_MODEL_UNAVAILABLE"):
        controller.research_chat_freeze(run_id=RUN_ID, profile_ref="local:missing")
    with pytest.raises(ValueError, match="REPORT_MODEL_UNAVAILABLE"):  # an embedding model cannot answer
        controller.research_chat_freeze(run_id=RUN_ID, profile_ref="local:embed")


def test_a_report_is_sent_once_with_its_period(tmp_path):
    runner = Runner()
    controller = make_controller(tmp_path, runner)
    frozen = controller.report_profile_freeze(run_id=RUN_ID, period="weekly", profile_ref="local:chat")
    controller.report_profile_execute(snapshot_id=frozen["snapshot_id"], prompt="Summarise the week.", response_schema=SCHEMA)
    [(_, request)] = runner.calls
    assert request["purpose"] == "report_weekly"


def test_a_cancelled_ai_briefing_is_not_sent(tmp_path):
    runner = Runner()
    controller = make_controller(tmp_path, runner)
    frozen = controller.ai_briefing_freeze(run_id=RUN_ID, profile_ref="local:chat")
    assert controller.ai_briefing_cancel(snapshot_id=frozen["snapshot_id"]) == {"status": "CANCELLING"}
    result = controller.ai_briefing_execute(snapshot_id=frozen["snapshot_id"], prompt="Brief me.", response_schema=SCHEMA)
    assert (result["status"], result["reason"]) == ("CANCELLED", "AI_MODEL_CANCELLED")
    assert runner.calls == []


def test_retrieval_embeddings_use_an_embedding_profile(tmp_path):
    runner = Runner({"status": "PASS", "embeddings": [[0.0, 1.0]], "execution_receipt": {"status": "PASS"}})
    controller = make_controller(tmp_path, runner)
    frozen = controller.research_embedding_freeze(run_id=RUN_ID, profile_ref="local:embed")
    result = controller.research_embedding_execute(snapshot_id=frozen["snapshot_id"], inputs=["growth at 37 C"])
    [(kind, request)] = runner.calls
    assert kind == "embeddings" and request["inputs"] == ["growth at 37 C"] and request["purpose"] == "research_retrieval"
    assert result["snapshot_id"] == frozen["snapshot_id"] and result["embeddings"] == [[0.0, 1.0]]
    # The file that counts the call does not hold the vectors: a project has thousands of them.
    kept = json.loads((tmp_path / "profile" / "research_embedding_profiles" / (frozen["snapshot_id"] + ".result.json")).read_text(encoding="utf-8"))
    assert kept["execution_receipt"] == {"status": "PASS"} and "embeddings" not in kept


@pytest.mark.parametrize("kind, service, model, changed", [
    ("API", {"provider": "DeepSeek"}, {"model_name": "m", "tier": "maximum", "thinking": True, "reasoning_effort": "max", "thinking_budget_tokens": 9000},
     {"model_name": "m", "tier": "economy", "thinking": False}),
    ("CLI", {"adapter_id": "codex_cli"}, {"model_name": "m", "thinking_mode": "high"}, {"model_name": "m", "thinking_mode": "low"}),
    ("CLI", {"adapter_id": "claude_code"}, {"model_name": "m", "thinking_mode": ""}, {"model_name": "m", "thinking_mode": "low"}),
    ("CLI", {"adapter_id": "command_template"}, {"model_name": "m", "thinking_mode": "deep"}, {"model_name": "m", "thinking_mode": "deep"}),
    ("LOCAL", {}, {"model_name": "m"}, {"model_name": "m"}),
])
def test_a_small_helper_request_is_sent_with_the_least_thinking(kind, service, model, changed):
    from memorive.models.execution.runs import least_thinking
    before = dict(model)
    assert least_thinking(kind, service, model) == changed and model == before


def test_a_light_request_is_another_snapshot_of_the_same_profile(tmp_path):
    runner = Runner()
    controller = make_controller(tmp_path, runner)
    full = controller.research_chat_freeze(run_id=RUN_ID, profile_ref="local:chat")
    light = controller.research_chat_freeze(run_id="research-" + "b" * 24, profile_ref="local:chat", light=True)
    assert light["snapshot_id"] != full["snapshot_id"] and light["model_name"] == full["model_name"]
    controller.research_chat_execute(snapshot_id=light["snapshot_id"], prompt="Words?", response_schema=SCHEMA)
    assert runner.calls[0][1]["model"]["model_name"] == "local-chat"


def test_a_picture_is_transcribed_with_the_chat_profile(tmp_path):
    runner = Runner({"status": "PASS", "text": "Figure 1"})
    controller = make_controller(tmp_path, runner)
    frozen = controller.research_chat_freeze(run_id=RUN_ID, profile_ref="local:chat")
    image = base64.b64encode(b"\x89PNG not really").decode("ascii")
    result = controller.research_image_execute(snapshot_id=frozen["snapshot_id"], image_base64=image, mime_type="image/png")
    [(kind, request)] = runner.calls
    assert kind == "image" and request["purpose"] == "research_attachment" and request["mime_type"] == "image/png"
    assert result["snapshot_id"] == frozen["snapshot_id"]
