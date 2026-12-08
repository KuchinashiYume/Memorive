"""One sentence of an answer taken in a connected app (research/workspace/companion.py: connector.cite, connector.draft with answer):
the sentences a selection is in, the sources they cite, and the version of the answer it was read from. The model is a stand-in.
"""
from __future__ import annotations

import pytest

from memorive.models.gateway.research_prompt_cache import decode_research_prompt
from memorive.platform.records.notes import encode_note, read_note
from memorive.research.workspace.service import ResearchWorkspace

CHAT = {"profile_ref": "api:chat", "eligible": True, "profile_kind": "API", "binding_hash": "c", "model_name": "chat"}
RECEIPT = {"model_name": "m", "execution_receipt": {"status": "PASS", "token_usage": {"input_tokens": 3}}}
DRAFT = {"title": "t", "claim": "c", "scope": "s", "limitations": "l"}


class Desk:
    """Three notes; the stand-in answers with what said holds, citing growth as [1] and pressure as [2], never zinc. In a
    data folder (workspace: data/workspace/research_workspace) the drafts are kept in knowledge files as well."""

    def __init__(self, root, workspace="workspace"):
        self.ws = ResearchWorkspace(root / workspace, catalog=lambda: [dict(CHAT)], model=self.model)
        vault = root / "vault"
        vault.mkdir()
        (vault / "growth.md").write_text("# Growth\n\nGrowth doubled at 37 C in every flask.\n", encoding="utf-8")
        (vault / "pressure.md").write_text("# Pressure\n\nThe pressure rose by 1.8 kPa in every flask.\n", encoding="utf-8")
        (vault / "zinc.md").write_text("# Zinc\n\nZinc was added to every flask.\n", encoding="utf-8")
        self.connection = self.ws.connections.save("default", "Notes", "obsidian", str(vault), writeback=True)
        preview = self.ws.connections.preview(self.connection["id"], paths=["growth.md", "pressure.md", "zinc.md"])
        self.ws.connections.commit(preview["id"], preview["preview_hash"])
        self.said = "Growth doubled [1]. The pressure rose by **1.8 kPa** [2]."

    def model(self, *, profile_ref, prompt, job_id, response_schema):
        if "words" in response_schema.get("properties", {}):
            return dict(RECEIPT, response={"words": ["growth", "pressure", "flask"]})
        ids = [i for _, i in sorted({e["title"]: e["id"] for e in decode_research_prompt(prompt)["evidence"]}.items())]
        return dict(RECEIPT, response={"answer": self.said, "citations": ids[:2], "needs_agent": False})

    def call(self, method, **params):
        return self.ws.connections.companion("connector." + method, {"connection_id": self.connection["id"], **params})

    def answered(self):
        """A conversation of the whole project with one answer: its thread id and answer id."""
        thread = self.ws.thread_create()
        self.ws.attachments.configure(thread["id"], thread["revision"], {"profile_ref": "api:chat", "include_project": True})
        self.ws.ask(thread["id"], "What changed in the flasks?", "request-0001")
        for future in list(self.ws.futures.values()):
            future.result(timeout=60)
        [answer] = [m for m in self.ws.thread_get(thread["id"])["messages"] if m["role"] == "assistant"]
        assert [c["title"] for c in answer["citations"]] == ["growth", "pressure"], answer
        return thread["id"], answer["id"]

    def cite(self, thread, answer, text, version=1):
        found = self.call("cite", thread_id=thread, message_id=answer, answer_version=version, text=text)
        titles = {s["id"]: s["title"] for s in found["sources"]}
        return found, [titles[i] for i in found["chosen"]]


@pytest.fixture
def desk(tmp_path):
    made = Desk(tmp_path)
    yield made
    made.ws.close()


@pytest.fixture
def filed(tmp_path):
    made = Desk(tmp_path, "data/workspace/research_workspace")
    yield made
    made.ws.close()


def test_an_answer_in_the_view_says_which_version_it_is(desk):
    thread, answer = desk.answered()
    shown = desk.call("view", thread_id=thread)["thread"]["items"]["messages"]
    assert [(m["role"], m.get("answer_version")) for m in shown] == [("user", None), ("assistant", 1)]


@pytest.mark.parametrize("text", ["The pressure rose by 1.8 kPa.", "pressure rose by **1.8 kPa** [2]", "rose by\n1.8 kPa [2]"])
def test_one_sentence_takes_only_the_source_it_cites(desk, text):
    thread, answer = desk.answered()
    found, chosen = desk.cite(thread, answer, text)
    assert (found["answer_version"], found["current"], found["places"], chosen) == (1, True, 1, ["pressure"])
    assert found["sentences"] == ["The pressure rose by **1.8 kPa** [2]."] and len(found["sources"]) == 2


def test_a_selection_over_two_sentences_takes_both_sources(desk):
    thread, answer = desk.answered()
    found, chosen = desk.cite(thread, answer, "doubled. The pressure")
    assert (found["places"], len(found["sentences"]), chosen) == (1, 2, ["growth", "pressure"])


def test_a_sentence_said_twice_chooses_nothing(desk):
    desk.said = "Growth doubled [1]. Growth doubled [2]."
    thread, answer = desk.answered()
    found, chosen = desk.cite(thread, answer, "Growth doubled.")
    assert (found["places"], found["sentences"], chosen, len(found["sources"])) == (2, [], [], 2)


def test_an_answer_without_numbers_chooses_nothing_but_lists_its_sources(desk):
    desk.said = "Growth doubled and the pressure rose by 1.8 kPa."
    thread, answer = desk.answered()
    found, chosen = desk.cite(thread, answer, "the pressure rose")
    assert (found["places"], found["sentences"], chosen) == (1, [desk.said], [])
    assert [s["title"] for s in found["sources"]] == ["growth", "pressure"]


def test_text_that_is_not_in_the_answer_is_found_nowhere(desk):
    thread, answer = desk.answered()
    found, chosen = desk.cite(thread, answer, "The temperature fell.")
    assert (found["places"], found["sentences"], chosen, len(found["sources"])) == (0, [], [], 2)


def test_an_older_version_is_read_by_its_number_after_an_edit(desk):
    thread, answer = desk.answered()
    history = desk.ws.call("memo.answer_history", {"thread_id": thread, "answer_id": answer}, desktop=True)
    desk.ws.call("memo.answer_save", {"thread_id": thread, "answer_id": answer, "text": "Growth doubled [1]. Nothing else was measured.",
                                      "expected_version_id": history["current_version_id"]}, desktop=True)
    old, chosen = desk.cite(thread, answer, "The pressure rose by 1.8 kPa.")
    assert (old["answer_version"], old["current"], old["places"], chosen) == (1, False, 1, ["pressure"])
    new, chosen = desk.cite(thread, answer, "The pressure rose by 1.8 kPa.", version=2)
    assert (new["current"], new["places"], chosen) == (True, 0, [])
    assert desk.call("view", thread_id=thread)["thread"]["items"]["messages"][-1]["answer_version"] == 2
    for version in (3, 0, "1"):
        with pytest.raises(ValueError, match="ANSWER_VERSION_NOT_FOUND"):
            desk.cite(thread, answer, "Growth doubled.", version=version)


def test_only_an_answer_of_a_conversation_of_this_connection_is_read(desk):
    thread, answer = desk.answered()
    question = desk.ws.thread_get(thread)["messages"][0]["id"]
    with pytest.raises(ValueError, match="ANSWER_NOT_FOUND"):
        desk.cite(thread, question, "What changed")
    for text in ("", "  ", None, "x" * 100000):
        with pytest.raises(ValueError, match="CITE_TEXT_INVALID"):
            desk.cite(thread, answer, text)
    private = desk.ws.thread_create(title="private", temporary=True)["id"]
    with pytest.raises(ValueError, match="THREAD_NOT_FOUND"):
        desk.cite(private, answer, "Growth doubled.")
    other = desk.ws.thread_create(project=desk.ws.project_save("Other")["id"])["id"]
    with pytest.raises(ValueError, match="PROJECT_SCOPE_MISMATCH"):
        desk.cite(other, answer, "Growth doubled.")


def test_a_draft_from_an_answer_names_its_version_and_cites_only_its_sources(desk):
    thread, answer = desk.answered()
    found, _ = desk.cite(thread, answer, "The pressure rose by 1.8 kPa.")
    taken = {"thread_id": thread, "message_id": answer, "answer_version": 1}
    draft = desk.call("draft", **DRAFT, evidence_ids=found["chosen"], answer=taken)
    assert desk.ws.store.get("feedback", draft["id"])["answer"] == {"thread_id": thread, "answer_id": answer, "answer_version": 1, "sentences": []}
    # Without the answer the same draft is another one, as drafts were before; with it again, the same one.
    plain = desk.call("draft", **DRAFT, evidence_ids=found["chosen"])
    assert plain["id"] != draft["id"] and "answer" not in desk.ws.store.get("feedback", plain["id"])
    assert desk.call("draft", **DRAFT, evidence_ids=found["chosen"], answer=taken)["id"] == draft["id"]
    # A source the answer did not cite, a version that is not there, an answer named in part.
    elsewhere = desk.ws.connections.search(desk.connection["id"], "flask")["results"]
    outside = [r["id"] for r in elsewhere if r["title"] == "zinc"]
    assert outside and found["chosen"]
    for evidence, given, error in ((outside[:1], taken, "DRAFT_EVIDENCE_NOT_IN_ANSWER"),
                                   (found["chosen"] + outside[:1], taken, "DRAFT_EVIDENCE_NOT_IN_ANSWER"),
                                   (found["chosen"], dict(taken, answer_version=4), "ANSWER_VERSION_NOT_FOUND"),
                                   (found["chosen"], {"thread_id": thread, "message_id": answer}, "DRAFT_ANSWER_INVALID")):
        with pytest.raises(ValueError, match=error):
            desk.call("draft", **DRAFT, evidence_ids=evidence, answer=given)


def test_a_draft_keeps_the_sentences_it_was_taken_from_and_gives_them_with_the_paper(desk):
    thread, answer = desk.answered()
    found, _ = desk.cite(thread, answer, "The pressure rose by 1.8 kPa.")
    taken = {"thread_id": thread, "message_id": answer, "answer_version": 1}
    chose = desk.call("draft", **DRAFT, evidence_ids=found["chosen"], answer=dict(taken, text="rose by 1.8 kPa"))
    named = desk.call("draft", **dict(DRAFT, title="Without the words"), evidence_ids=found["chosen"], answer=taken)
    plain = desk.call("draft", **dict(DRAFT, title="Not from an answer"), evidence_ids=found["chosen"])
    twice = desk.call("draft", **dict(DRAFT, title="Said twice"), evidence_ids=found["chosen"], answer=dict(taken, text="every"))
    for text, keys in (("", taken), ("  ", taken), (7, taken), ("x", dict(taken, extra=1))):
        with pytest.raises(ValueError, match="DRAFT_ANSWER_INVALID"):
            desk.call("draft", **dict(DRAFT, title="Refused"), evidence_ids=found["chosen"], answer=dict(keys, text=text))
    # The answer edited since: the draft still names version 1 and what it said then.
    history = desk.ws.call("memo.answer_history", {"thread_id": thread, "answer_id": answer}, desktop=True)
    desk.ws.call("memo.answer_save", {"thread_id": thread, "answer_id": answer, "text": "Growth doubled [1].",
                                      "expected_version_id": history["current_version_id"]}, desktop=True)
    paper = next(d["id"] for d in desk.call("view")["documents"]["items"] if d["title"] == "pressure")
    shown = lambda: {i["id"]: i.get("answer") for i in desk.call("outputs", source_id=paper)["items"] if i["kind"].startswith("KNOWLEDGE_")}
    assert shown() == {chose["id"]: dict(taken, sentences=["The pressure rose by **1.8 kPa** [2]."]), named["id"]: dict(taken, sentences=[]),
                       plain["id"]: None, twice["id"]: dict(taken, sentences=[])}
    # Its conversation forgotten: the drafts still name the version, and nothing of what it said.
    desk.ws.thread_forget(thread, desk.ws.thread_get(thread)["revision"])
    assert shown() == {chose["id"]: dict(taken, sentences=[]), named["id"]: dict(taken, sentences=[]),
                       plain["id"]: None, twice["id"]: dict(taken, sentences=[])}


def test_a_forgotten_conversation_leaves_no_sentence_in_the_drafts_files(filed, tmp_path):
    """The knowledge files of drafts taken from an answer (one waiting, one rejected) hold its sentences until its
    conversation is forgotten, then no file does, also after the rows are made again from the files."""
    thread, answer = filed.answered()
    found, _ = filed.cite(thread, answer, "The pressure rose by 1.8 kPa.")
    taken = {"thread_id": thread, "message_id": answer, "answer_version": 1}
    waiting = filed.call("draft", **DRAFT, evidence_ids=found["chosen"], answer=dict(taken, text="rose by 1.8 kPa"))
    rejected = filed.call("draft", **dict(DRAFT, title="Rejected"), evidence_ids=found["chosen"], answer=dict(taken, text="1.8 kPa"))
    row = filed.ws.store.get("feedback", rejected["id"])
    filed.ws.feedback.review(rejected["id"], expected_revision=row["revision"], proposal_hash=row["proposal_hash"], decision="reject",
                             confirmed=True)
    said = "rose by **1.8 kPa**"
    holding = lambda: sorted(p.relative_to(tmp_path).as_posix() for p in (tmp_path / "data").rglob("*")
                             if p.is_file() and "sqlite3" not in p.name and said in p.read_bytes().decode("utf-8", "replace"))
    assert len([p for p in holding() if "/knowledge/" in p]) == 2
    filed.ws.thread_forget(thread, filed.ws.thread_get(thread)["revision"])
    assert holding() == []
    assert filed.ws.store.rebuild_from_files()["problems"] == []
    paper = next(d["id"] for d in filed.call("view")["documents"]["items"] if d["title"] == "pressure")
    shown = {i["id"]: i.get("answer") for i in filed.call("outputs", source_id=paper)["items"] if i["kind"].startswith("KNOWLEDGE_")}
    assert shown == {waiting["id"]: dict(taken, sentences=[]), rejected["id"]: dict(taken, sentences=[])}


@pytest.mark.parametrize("edit", [lambda answer: "the chat of Monday", lambda answer: {k: v for k, v in answer.items() if k != "answer_version"},
                                  lambda answer: dict(answer, sentences=[7])])
def test_an_answer_spoiled_in_the_drafts_knowledge_file_leaves_the_draft_without_it(filed, tmp_path, edit):
    thread, answer = filed.answered()
    found, _ = filed.cite(thread, answer, "The pressure rose by 1.8 kPa.")
    taken = {"thread_id": thread, "message_id": answer, "answer_version": 1}
    spoiled = filed.call("draft", **DRAFT, evidence_ids=found["chosen"], answer=dict(taken, text="rose by 1.8 kPa"))
    kept = filed.call("draft", **dict(DRAFT, title="Kept"), evidence_ids=found["chosen"], answer=taken)
    # The head of its file edited by hand, then the rows made again from the files.
    [path] = [p for p in tmp_path.rglob("knowledge/*.md") if read_note(p).header["id"] == spoiled["id"]]
    note = read_note(path)
    path.write_bytes(encode_note(dict(note.header, answer=edit(note.header["answer"])), note.body))
    assert filed.ws.store.rebuild_from_files()["problems"] == []
    paper = next(d["id"] for d in filed.call("view")["documents"]["items"] if d["title"] == "pressure")
    shown = {i["id"]: i.get("answer") for i in filed.call("outputs", source_id=paper)["items"] if i["kind"].startswith("KNOWLEDGE_")}
    assert shown == {spoiled["id"]: None, kept["id"]: dict(taken, sentences=[])}
