"""What a research question is answered from: the search words a chat model writes first, what the search finds in the
whole project, the documents read in full, and how much of it is shown and kept
(research/workspace/answering.py, search_words.py, context_selection.compose).

The project holds made-up papers; the model is a stand-in that keeps the prompts it was given.
"""
from __future__ import annotations

import hashlib
import json

import pytest

from memorive.models.gateway.research_prompt_cache import decode_research_prompt
from memorive.research.workspace import search_words
from memorive.research.workspace.service import ResearchWorkspace

CHAT = {"profile_ref": "api:chat", "eligible": True, "profile_kind": "API", "binding_hash": "c", "model_name": "chat"}
CHEAP = {"profile_ref": "api:cheap", "eligible": True, "profile_kind": "API", "binding_hash": "d", "model_name": "cheap"}
RECEIPT = {"status": "PASS", "token_usage": {"input_tokens": 3}}
FILLER = "The instrument was calibrated before every session and samples were stored at four degrees. " * 4


class Model:
    def __init__(self):
        self.word_calls, self.prompts, self.words, self.error = [], [], ["overpotential", "electrode"], None

    def __call__(self, *, profile_ref, prompt, job_id, response_schema):
        if "words" in response_schema["properties"]:
            self.word_calls.append({"profile_ref": profile_ref, "prompt": prompt, "job_id": job_id})
            if self.error:
                raise self.error
            return {"response": {"words": self.words}, "model_name": "m", "execution_receipt": RECEIPT}
        self.prompts.append(prompt)
        if "missing" in response_schema["properties"]:
            return {"response": {"missing": "a paper", "background": ""}, "model_name": "m", "execution_receipt": RECEIPT}
        ids = [e["id"] for e in decode_research_prompt(prompt)["evidence"]]
        return {"response": {"answer": "See the excerpt. " * 20, "citations": ids[:1], "needs_agent": False}, "model_name": "m",
                "execution_receipt": RECEIPT}

    def evidence(self):
        return decode_research_prompt(self.prompts[-1])["evidence"]


class Desk:
    def __init__(self, tmp_path):
        self.model = Model()
        self.ws = ResearchWorkspace(tmp_path / "workspace", catalog=lambda: [dict(CHAT), dict(CHEAP)], model=self.model)
        self.library = tmp_path / "library"
        self.library.mkdir()
        self.thread = self.ws.thread_create()["id"]
        self.project = self.ws.thread_get(self.thread)["project"]
        self.set(profile_ref="api:chat")
        self.asked = 0

    def set(self, thread=None, **changes):
        thread = self.ws.thread_get(thread or self.thread)
        self.ws.attachments.configure(thread["id"], thread["revision"], changes)

    def add(self, title, text):
        path = self.library / f"{title}.md"
        path.write_text(text, encoding="utf-8")
        return self.ws.index.add_library_file(self.project, path=path, root=self.library, external_id=path.name, title=title,
                                              material_layer="cleaned", document_id=title,
                                              expected_hash=hashlib.sha256(path.read_bytes()).hexdigest())["id"]

    def many(self, count):
        return [self.add(f"Paper {n}", "\n\n".join([FILLER, f"Sample {n} held {n}.5 kPa for an hour.", FILLER])) for n in range(count)]

    def weights(self, **changes):
        saved = self.ws.weights.settings(None)
        self.ws.weights.save(dict(saved["config"], **changes), saved["revision"])

    def ask(self, question, thread=None, **more):
        self.asked += 1
        job = self.ws.ask(thread or self.thread, question, f"request-{self.asked:04d}", **more)
        for future in list(self.ws.futures.values()):
            future.result(timeout=120)
        job = self.ws.job_status(job["id"])
        answers = [m for m in self.ws.thread_get(thread or self.thread)["messages"] if m["role"] == "assistant"]
        return job, answers[-1] if answers else None


@pytest.fixture
def desk(tmp_path):
    made = Desk(tmp_path)
    yield made
    made.ws.close()


# How much a request holds

def test_a_request_to_a_service_may_hold_more_than_one_to_a_local_model(desk):
    desk.many(40)
    desk.ask("held kPa for an hour?")
    service = sum(len(e["text"]) for e in desk.model.evidence())
    desk.ws.catalog = lambda: [dict(CHAT), dict(CHEAP), dict(CHAT, profile_ref="local:chat", profile_kind="LOCAL")]
    local_thread = desk.ws.thread_create()["id"]
    desk.set(local_thread, profile_ref="local:chat")
    job, _ = desk.ask("held kPa for an hour?", local_thread)
    assert job["model_settings"]["context_chars"] == 24000
    assert sum(len(e["text"]) for e in desk.model.evidence()) < service
    assert desk.ws.settings()["context_chars"] == 40000


def test_a_number_the_user_set_counts_for_every_model(desk):
    desk.many(3)
    desk.ws.settings_save({"context_chars": 30000}, desk.ws.settings()["revision"])
    desk.ws.catalog = lambda: [dict(CHAT), dict(CHAT, profile_ref="local:chat", profile_kind="LOCAL")]
    for profile in ("api:chat", "local:chat"):
        thread = desk.ws.thread_create()["id"]
        desk.set(thread, profile_ref=profile)
        assert desk.ask("held kPa?", thread)[0]["model_settings"]["context_chars"] == 30000


@pytest.mark.parametrize("saved, now", [(24000, 40000), (16000, 16000), (64000, 64000)])
def test_the_earlier_default_moves_once_and_a_number_the_user_set_stays(tmp_path, saved, now):
    from memorive.research.workspace.store import Store
    store = Store(tmp_path / "workspace")
    earlier = {k: v for k, v in store.get("settings", "default").items() if k not in ("id", "revision", "context_default")}
    store.put("settings", "default", "", dict(earlier, context_chars=saved))
    assert Store(tmp_path / "workspace").get("settings", "default")["context_chars"] == now
    store.put("settings", "default", "", dict(store.get("settings", "default"), context_chars=24000))  # chosen later
    assert Store(tmp_path / "workspace").get("settings", "default")["context_chars"] == 24000


def test_the_topic_takes_no_more_of_a_large_request_than_of_a_small_one():
    from memorive.research.workspace.topic import topic_share
    assert [topic_share(n) for n in (12000, 24000, 40000, 64000)] == [2000, 4000, 4000, 4000]


# An answer the model gave only when asked again

def test_an_answer_says_how_often_the_model_was_asked_for_it(desk):
    desk.many(3)
    once, plain = desk.ask("held kPa?")[1], desk.ws.model
    desk.ws.model = lambda **call: dict(plain(**call), recovery_attempts=[{"attempt": 1}, {"attempt": 2}])
    assert "model_tries" not in once and desk.ask("held kPa again?")[1]["model_tries"] == 2


@pytest.mark.parametrize("reply, error", [
    ({"answer": "See [1].", "citations": ["ev_" + "0" * 32]}, "CHAT_CITATION_NOT_IN_CONTEXT"),
    ({"answer": " ", "citations": []}, "CHAT_RESPONSE_EMPTY"), ({"answer": 3, "citations": []}, "CHAT_RESPONSE_INVALID"),
    ({"answer": "See [1]."}, "CHAT_RESPONSE_INVALID")])
def test_an_answer_that_cannot_be_used_is_refused_as_before(desk, reply, error):
    desk.many(3)
    plain = desk.ws.model
    desk.ws.model = lambda **call: plain(**call) if "words" in call["response_schema"]["properties"] else dict(plain(**call), response=reply)
    job, answer = desk.ask("held kPa?")
    assert job["error"] == error and answer is None


# The search words

def test_the_words_find_an_english_paper_for_a_chinese_question_and_are_kept_with_the_answer(desk):
    desk.many(40)
    wanted = desk.add("Electrode study", f"{FILLER}\n\nThe phosphide electrode reached an overpotential of 87 mV.\n\n{FILLER}")
    job, answer = desk.ask("磷化钴电极析氢需要多大的过电位？")
    assert job["status"] == "COMPLETE" and answer["search_words"] == ["overpotential", "electrode"]
    assert wanted in {e["artifact_id"] for e in desk.model.evidence()} and "87 mV" in desk.model.prompts[0]
    assert answer["ranking_receipts"] == [RECEIPT] and answer["ranking_warnings"] == []


def test_the_request_carries_the_question_and_the_languages_but_none_of_the_material(desk):
    desk.add("English", FILLER + "secret sentence of the material")
    desk.add("中文", "膜污染随时间增加，温度影响显著。" * 10)
    desk.add("日本語", "膜の目詰まりは時間とともに増えます。" * 10)
    desk.ask("膜污染？")
    [call] = desk.model.word_calls
    assert "膜污染？" in call["prompt"] and "secret sentence" not in call["prompt"] and "温度影响" not in call["prompt"]
    for language in ("English: 1", "Chinese: 1", "Japanese: 1"):
        assert language in call["prompt"]
    assert search_words.re.fullmatch(r"research-[a-f0-9]{24}", call["job_id"])


JAPANESE, ENGLISH = ["低温発酵", "残糖", "糖濃度"], ["cold ferment", "residual sugar", "g per litre"]


def test_words_in_a_language_of_no_document_are_asked_for_once_more(desk):
    desk.add("English", FILLER * 4)
    desk.model.words, replies = JAPANESE, iter([ENGLISH])
    plain = desk.model

    def model(**call):
        result = plain(**call)
        if len(plain.word_calls) == 1 and "words" in call["response_schema"]["properties"]:
            plain.words = next(replies)
        return result
    desk.ws.model = model
    _, answer = desk.ask("低温発酵後の残糖はどのくらいですか？")
    first, second = plain.word_calls
    assert answer["search_words"] == ENGLISH + JAPANESE and answer["ranking_receipts"] == [RECEIPT, RECEIPT]
    assert second["prompt"].startswith(first["prompt"]) and "English: 1" in second["prompt"][len(first["prompt"]):]
    assert first["job_id"] != second["job_id"]


def test_it_is_not_asked_a_third_time_and_the_first_words_stay_when_the_second_request_fails(desk):
    desk.add("English", FILLER * 4)
    desk.model.words = JAPANESE
    assert desk.ask("残糖は？")[1]["search_words"] == JAPANESE and len(desk.model.word_calls) == 2
    plain = desk.model

    def model(**call):
        if len(plain.word_calls) == 3 and "words" in call["response_schema"]["properties"]:
            raise ValueError("CHAT_MODEL_EXECUTION_FAILED")
        return plain(**call)
    desk.ws.model = model
    job, answer = desk.ask("残糖はどのくらい？")
    assert job["status"] == "COMPLETE" and answer["search_words"] == JAPANESE and answer["ranking_warnings"] == []


@pytest.mark.parametrize("texts, words, again", [
    (["The samples were stored and the results are given."], ["sugar", "残糖", "ferment"], False),
    (["The samples were stored and the results are given."], ["sugar", "残糖", "糖濃度", "発酵"], True),
    (["试验在三十五度下进行，结果见表。"], ["sugar", "ferment"], True),
    (["试验在三十五度下进行，结果见表。"], ["残糖", "发酵"], False),
    (["膜の目詰まりは時間とともに増えます。"], ["残糖", "発酵"], False),
    (["The samples were stored and the results are given.", "試料は四度で保存されました。"], ["残糖", "発酵"], False),
    (["The samples were stored and the results are given."] * 30 + ["試料は四度で保存されました。"], ["残糖", "発酵"], True),
    (["Die Proben wurden bei vier Grad gelagert, und die Ergebnisse sind angegeben."], ["Zucker"], False),
    (["The samples were stored and the results are given."], ["41%", "87", "0.4 %"], False),
    (["The samples were stored and the results are given."], [], False),
])
def test_what_counts_as_the_language_of_the_documents(texts, words, again):
    assert (search_words.fitting(words, texts) < 1 / 3) == again


@pytest.mark.parametrize("text, language", [
    ("The samples were stored at four degrees and the results are given in the table.", "English"),
    ("Die Proben wurden bei vier Grad gelagert, und die Ergebnisse sind in der Tabelle angegeben.", "German"),
    ("Les échantillons sont conservés à quatre degrés et les résultats sont donnés dans le tableau.", "French"),
    ("Las muestras se guardaron a cuatro grados y los resultados se dan en la tabla.", "Spanish"),
    ("试验在三十五度下进行，pH 为 7.2，结果见表 2。", "Chinese"),
    ("膜の目詰まりは時間とともに増えます。", "Japanese"),
    ("막 오염은 시간이 지남에 따라 증가한다.", "Korean"),
    ("12.5 7.3 A B", "English"),
])
def test_the_language_of_a_document_is_seen_by_its_letters_and_common_words(text, language):
    assert search_words.language_of(text) == language


def test_a_follow_up_is_written_for_with_the_questions_before_it(desk):
    desk.many(3)
    for question in ("First question about steel?", "Second question about copper?", "Third about zinc?", "And its strength?"):
        desk.ask(question)
    data = json.loads(desk.model.word_calls[-1]["prompt"].split("DATA\n", 1)[1])
    assert data == {"question": "And its strength?", "earlier_questions": ["Second question about copper?", "Third about zinc?"]}


@pytest.mark.parametrize("setting, asked", [("conversation", "api:chat"), ("api:cheap", "api:cheap")])
def test_the_setting_names_the_model_that_writes_them(desk, setting, asked):
    desk.many(1)
    desk.weights(words_profile_ref=setting)
    job, _ = desk.ask("Sample?")
    assert job["status"] == "COMPLETE" and [c["profile_ref"] for c in desk.model.word_calls] == [asked]


def test_they_are_written_by_the_function_for_small_requests_when_there_is_one(desk):
    desk.many(1)
    small = []
    desk.ws.words_model = lambda **request: small.append(request) or desk.model(**request)
    desk.ask("Sample?")
    assert len(small) == len(desk.model.word_calls) == 1 and len(desk.model.prompts) == 1


def test_none_are_written_when_the_setting_says_so_or_there_is_no_model_or_nothing_to_search(desk):
    assert desk.ask("Sample?")[0]["status"] == "COMPLETE"  # no material
    desk.many(1)
    desk.weights(words_profile_ref=None)
    desk.ask("Sample?")
    desk.weights(words_profile_ref="conversation")
    desk.set(profile_ref=None)
    desk.ask("Sample?")
    assert desk.model.word_calls == []


def test_settings_saved_before_there_were_search_words_use_the_conversations_model(desk):
    desk.many(1)
    config = desk.ws.weights.settings(None)["config"]
    config.pop("words_profile_ref")
    desk.ws.store.put("weight_policy", "global", "", {"config": config, "inherit": False})
    assert desk.ws.weights.settings(None)["config"]["words_profile_ref"] == "conversation"
    desk.ask("Sample?")
    assert len(desk.model.word_calls) == 1


@pytest.mark.parametrize("change, code", [
    (lambda desk: setattr(desk.model, "error", ValueError("PROVIDER_DOWN")), "PROVIDER_DOWN"),
    (lambda desk: setattr(desk.model, "words", "not a list"), "SEARCH_WORDS_INVALID"),
    (lambda desk: desk.weights(words_profile_ref="api:gone"), "SEARCH_WORDS_MODEL_UNAVAILABLE"),
])
def test_when_they_cannot_be_written_the_question_is_searched_by_its_own_words(desk, change, code):
    desk.many(3)
    change(desk)
    job, answer = desk.ask("Which sample held 2.5 kPa?")
    assert job["status"] == "COMPLETE" and answer["search_words"] == []
    assert answer["ranking_warnings"] == [{"component": "Words", "code": code, "fallback": "question"}]
    assert "2.5 kPa" in desk.model.prompts[0]


def test_a_question_with_nothing_to_add_is_no_failure(desk):
    desk.many(3)
    desk.model.words = []
    _, answer = desk.ask("2.5 kPa")
    assert answer["search_words"] == [] and answer["ranking_warnings"] == []


def test_a_question_cancelled_while_the_words_are_written_is_not_answered(desk):
    desk.many(1)

    def cancel(**request):
        desk.ws.cancel(next(j["id"] for j in desk.ws.store.list("job", desk.project)))
        raise ValueError("too late")

    desk.ws.model = cancel
    job, answer = desk.ask("Sample?")
    assert (job["status"], answer, desk.model.prompts) == ("CANCELLED", None, [])


# What is searched and what is read in full

def test_a_large_project_is_answered_from_what_is_found_and_the_request_lists_no_ids(desk):
    ids = desk.many(60)
    saved = desk.ws.settings()
    desk.ws.store.put("settings", "default", "", dict(saved, context_chars=8000))
    job, answer = desk.ask("Which sample held 41.5 kPa?")
    assert (job["status"], job.get("error")) == ("COMPLETE", None)  # the list of ids alone used to fill the request
    prompt = desk.model.prompts[0]
    assert "41.5 kPa" in prompt and sum(i in prompt for i in ids) == len({e["artifact_id"] for e in desk.model.evidence()}) < 24
    assert decode_research_prompt(prompt)["source_scope"]["material_count"] == 60
    coverage = answer["evidence_context"]["coverage"]
    assert coverage["scope_ids"] is None and "60 份材料" in coverage["scope_notice"] and len(coverage["sources"]) < 25


def test_a_document_the_conversation_names_is_shown_even_when_nothing_in_it_matches(desk):
    desk.many(60)
    named = desk.add("Named", "Completely different words about pottery and glaze.")
    desk.set(artifact_ids=[named])
    _, answer = desk.ask("Which sample held 41.5 kPa?")
    shown = {e["artifact_id"] for e in desk.model.evidence()}
    assert named in shown and len(shown) > 1 and "41.5 kPa" in desk.model.prompts[0]
    assert answer["artifact_ids"] == [named]


def test_of_a_small_project_every_document_is_read(desk):
    ids = desk.many(6)
    _, answer = desk.ask("完全不相干的问题")
    assert {e["artifact_id"] for e in desk.model.evidence()} == set(ids)
    assert answer["evidence_context"]["coverage"]["scope_ids"] is not None


def test_a_changed_file_stops_a_question_about_it_but_not_one_about_the_project(desk):
    ids = desk.many(3)
    changed = desk.add("Changed", "Will change. " + FILLER)
    for snapshot in (desk.ws.store.root / "library_snapshots").iterdir():
        if "Will change" in snapshot.read_text(encoding="utf-8"):
            snapshot.write_text("other text", encoding="utf-8")
    assert desk.ask("Which sample held 1.5 kPa?")[0]["status"] == "COMPLETE"
    assert {e["artifact_id"] for e in desk.model.evidence()} == set(ids)
    job, _ = desk.ask("Which sample held 1.5 kPa?", artifact_ids=[changed])
    assert (job["status"], job["error"]) == ("ERROR", "EVIDENCE_STALE")


def test_another_search_of_one_aspect_stays_in_what_a_project_question_found(desk):
    desk.many(60)
    desk.add("Electrode study", "The overpotential was 87 mV. Limitation: one electrode only. " + FILLER)
    _, answer = desk.ask("电极的过电位？")
    check = desk.ws.answer_evidence.check(desk.thread, answer["id"])
    found = {s["id"] for s in check["coverage"]["sources"]}
    again = desk.ws.answer_evidence.probe(desk.thread, answer["id"], check["binding"], "limitations")
    assert again["results"] and {r["artifact_id"] for r in again["results"]} <= found == set(again["artifact_ids"])


# How much is shown and kept

def test_the_conversation_stays_in_the_request_when_there_is_much_material(desk):
    desk.many(40)
    desk.ask("What held 3.5 kPa?")
    desk.ask("And which held 4.5 kPa?")
    dynamic = json.loads(desk.model.prompts[-1].split("\nDATA\n", 1)[1])
    assert [m["text"][:20] for m in dynamic["recent_messages"]] == ["What held 3.5 kPa?", "See the excerpt. See"]


def test_without_a_model_a_few_excerpts_are_listed(desk):
    desk.many(60)
    desk.set(profile_ref=None)
    _, answer = desk.ask("Which sample held kPa for an hour?")
    assert answer["engine"] == "evidence_only" and len(answer["citations"]) == 8 and "[8]" in answer["text"] and "[9]" not in answer["text"]


def test_an_answer_keeps_each_excerpt_once_and_no_list_of_the_project(desk):
    desk.many(60)
    job, answer = desk.ask("Which sample held 41.5 kPa?")
    assert answer["evidence_context"]["read"] and all(isinstance(i, str) for i in answer["evidence_context"]["read"])
    generation = answer["generation"]
    assert "results" not in generation["search"] and not {"evidence_context", "coverage_snapshot", "refs"} & set(generation)
    assert "sent_request" not in job and answer["artifact_ids"] == []
    assert len(json.dumps(answer)) < 200_000


@pytest.mark.parametrize("as_before", [False, True])
def test_an_answer_can_be_asked_again_with_its_evidence(desk, as_before):
    desk.many(60)
    _, first = desk.ask("Which sample held 41.5 kPa?")
    if as_before:  # an answer of an earlier version kept copies, and the search with its results
        with desk.ws.store.tx() as db:
            thread = desk.ws.store.get("thread", desk.thread, db=db)
            message = next(m for m in thread["messages"] if m["id"] == first["id"])
            message["generation"].update(evidence_context=message["evidence_context"], coverage_snapshot=message["evidence_context"]["coverage"],
                                         refs=message["evidence_context"]["retained"])
            message["generation"]["search"]["results"] = message["evidence_context"]["retained"]
            desk.ws.store.put("thread", desk.thread, thread["project"], thread, db=db)
    again = desk.ws.versions.retry(desk.thread, first["id"], "request-again")
    for future in list(desk.ws.futures.values()):
        future.result(timeout=120)
    job = desk.ws.job_status(again["id"])
    assert (job["status"], job.get("error")) == ("COMPLETE", None)
    assert len(desk.model.word_calls) == 1  # nothing is searched again
    evidence = [decode_research_prompt(p)["evidence"] for p in desk.model.prompts]
    assert evidence[0] == evidence[1]
    answers = [m for m in desk.ws.store.get("thread", desk.thread)["messages"] if m["role"] == "assistant"]
    assert [a["artifact_ids"] for a in answers] == [[], []]  # of a whole project neither version lists its material


def test_the_places_in_the_page_layout_are_kept_with_the_answer_but_not_sent(desk):
    desk.many(3)
    places = [{"block_id": f"b{n}", "source_sha256": "0" * 64, "character_start": n, "character_count": 20} for n in range(16)]
    desk.ws.index._places_in_page_layout = lambda artifact, text: places
    _, answer = desk.ask("Which sample held 1.5 kPa?")
    assert "block_id" not in desk.model.prompts[0]
    assert answer["evidence_context"]["retained"][0]["structure_refs"] == places
