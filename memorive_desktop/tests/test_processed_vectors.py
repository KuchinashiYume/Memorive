"""The search of research Q&A with the vectors step 02 made when the papers were processed (research/ranking/
processed_vectors.py and piece_vectors.py): how a piece gets its vector, when they are taken over, that no text of the
material is sent anywhere, and when the question is.

The project holds made-up papers; the vector model is a stand-in that knows three topics, in any language.
"""
from __future__ import annotations

import hashlib
import sqlite3
from contextlib import closing

import numpy as np
import pytest

from memorive.documents.processing import chunk_vectors
from memorive.platform.naming import paper_id_of_source
from memorive.research.ranking.piece_vectors import SPACE_OF_PROCESSING
from memorive.research.ranking.processed_vectors import PROCESSING, averaged
from memorive.research.ranking.research_policy import DEFAULT
from memorive.research.workspace.service import ResearchWorkspace

STEP_02 = {"profile_ref": "local:bge", "profile_kind": "LOCAL", "model_name": "bge-m3:latest", "display_name": "bge-m3", "eligible": True, "binding_hash": "v"}
CLOUD = dict(STEP_02, profile_ref="api:embed", profile_kind="API", model_name="BAAI/bge-m3")
TOPICS = (("awake", "熬夜", "sleep"), ("electrode", "电极", "cathode"), ("biochar", "生物炭", "charred"))
FILLER = "The instrument was calibrated before every session and samples were stored at four degrees. " * 3
PAPERS = {
    "Sleep study": "Adults kept awake for one night made 23% more errors on the n-back task.",
    "Electrode study": "The phosphide electrode reached the current at an overpotential of 87 mV.",
    "Soil study": "Biochar lowered nitrous oxide emission by 41% in the paddy plots.",
}


def topic_vector(text):
    return [float(any(w in text.lower() for w in topic)) + .01 for topic in TOPICS]


class Desk:
    """A project whose papers were processed: their files, and what step 02 kept of them."""

    def __init__(self, tmp_path):
        self.asked = []
        self.ws = ResearchWorkspace(tmp_path / "workspace", catalog=lambda: [], recover=True)
        self.ws.processing_embedding = lambda: dict(STEP_02)
        self.ws.embedding_catalog = lambda: [dict(STEP_02), dict(CLOUD)]
        self.ws.embedding_model = self.embedding
        self.ws.chunk_vectors = tmp_path / "runtime" / "vector-store" / chunk_vectors.FILE
        self.project = self.ws.thread_create()["project"]
        self.library = tmp_path / "library"
        self.library.mkdir()

    def embedding(self, *, profile_ref, inputs, job_id):
        self.asked.append((profile_ref, list(inputs)))
        return {"status": "PASS", "embeddings": [topic_vector(t) for t in inputs], "execution_receipt": {"status": "PASS", "behavior_sha256": "b"}}

    def add(self, title, *paragraphs, processed=True, name="", source=None):
        path = self.library / f"{title}{name}.md"
        path.write_text("\n\n".join(paragraphs), encoding="utf-8")
        source = source or hashlib.sha256(title.encode()).hexdigest()
        row = self.ws.index.add_library_file(self.project, path=path, root=self.library, external_id=path.name, title=title,
                                             material_layer="cleaned", document_id="doc_" + source, source_content_hash=source,
                                             expected_hash=hashlib.sha256(path.read_bytes()).hexdigest())
        if processed:
            self.process(title, *paragraphs, source=source)
        return row

    def process(self, title, *paragraphs, source=None):
        source = source or hashlib.sha256(title.encode()).hexdigest()
        chunk_vectors.keep(self.ws.chunk_vectors, paper_id_of_source(source), paragraphs, [topic_vector(p) for p in paragraphs], model="bge-m3")

    def three(self):
        for title, sentence in PAPERS.items():
            self.add(title, FILLER, sentence, FILLER)

    def settle(self):
        started = self.ws.make_vectors(self.project)
        self.ws.vectors.thread and self.ws.vectors.thread.join(30)
        return started

    def search(self, question, **more):
        return self.ws.index.search(question, self.project, **more)

    def titles(self, question, **more):
        return [r["title"] for r in self.search(question, **more)["results"]]

    def choose(self, ref):
        saved = self.ws.weights.settings(None)
        self.ws.weight_save(dict(saved["config"], embedding_profile_ref=ref), saved["revision"])
        self.ws.vectors.thread and self.ws.vectors.thread.join(30)

    def rows(self):
        with closing(sqlite3.connect(self.ws.vectors.path)) as db:
            return db.execute("SELECT space,vector FROM vectors WHERE project=?", (self.project,)).fetchall()


@pytest.fixture
def desk(tmp_path):
    made = Desk(tmp_path)
    yield made
    made.ws.close()


# A piece's vector

def test_a_piece_has_the_mean_of_the_chunks_that_stand_in_it_each_by_how_much():
    long, short = "one two three four five six seven eight nine ten", "red green blue yellow"
    vectors = np.asarray([[1, 0], [0, 1], [5, 5]], dtype=np.float16)
    rows, found = averaged([long, f"{long} {short}", "nothing of it is here at all"], [long, short, "other words stand in this one"], vectors)
    assert found == [True, True, False] and np.allclose(rows[0], [1, 0])
    shares = np.asarray([8, 2]) / 10  # runs of three words: eight of the long one, two of the short one
    assert np.allclose(rows[1], shares / np.linalg.norm(shares), atol=1e-3) and not rows[2].any()


def test_a_chunk_of_which_only_a_few_words_stand_there_does_not_count():
    said = "we thank the staff for their help"
    chunk = said + " and " + " ".join(f"word{n}" for n in range(60))
    _, found = averaged([said + " " + " ".join(f"other{n}" for n in range(60))], [chunk], np.ones((1, 4), np.float16))
    assert found == [False]


def test_chinese_text_is_matched_as_well():
    text = "涂了多巴胺的中空纤维膜，跨膜压每天上升一点八千帕，比没有涂的慢。"
    rows, found = averaged([text + "其后又做了别的试验。"], [text, "这一段说的是完全不同的别的事情。"], np.asarray([[1, 0], [0, 1]], np.float16))
    assert found == [True] and np.allclose(rows[0], [1, 0])


# Taking them over

def test_a_processed_paper_is_found_by_its_vectors_and_only_the_question_is_sent(desk):
    desk.three()
    desk.settle()
    assert desk.asked == []  # nothing of the material
    found = desk.search("熬夜会怎样？")
    assert found["results"][0]["title"] == "Sleep study" and found["engine"].startswith("dense_and_lexical")
    assert desk.asked == [("local:bge", ["熬夜会怎样？"])] and found["warnings"] == []


def test_the_pdf_of_the_paper_has_them_too_by_its_content(desk):
    source = hashlib.sha256(b"the pdf").hexdigest()
    sentence = PAPERS["Sleep study"]
    desk.add("Sleep study", FILLER, sentence, FILLER, source=source)
    desk.add("Sleep study", "Page 1 of the journal", FILLER, sentence, FILLER, name=" original", source=source, processed=False)
    desk.settle()
    found = desk.search("熬夜会怎样？", limit=8)
    assert found["vector_coverage"]["with_vector"] == found["vector_coverage"]["pieces"] and len(found["results"]) >= 2


def test_a_question_before_they_are_taken_over_is_searched_by_words_and_starts_it(desk):
    desk.three()
    assert desk.titles("87 mV")[0] == "Electrode study" and desk.asked == []
    assert desk.search("熬夜会怎样？")["vector_coverage"] is None
    desk.ask = desk.ws.ask(desk.ws.thread_create()["id"], "熬夜会怎样？", "request-0001")
    for future in list(desk.ws.futures.values()):
        future.result(timeout=60)
    desk.ws.vectors.thread and desk.ws.vectors.thread.join(30)
    assert desk.titles("熬夜会怎样？")[0] == "Sleep study"


def test_it_runs_again_only_when_material_was_added_or_a_paper_processed(desk):
    desk.three()
    assert desk.settle() and not desk.settle()
    desk.add("New study", FILLER, "The charred mass held water.", processed=False)
    assert desk.settle() and not desk.settle()
    assert "New study" not in desk.titles("生物炭")[:1]
    desk.process("New study", FILLER, "The charred mass held water.")
    assert desk.settle() and not desk.settle()
    assert {"New study", "Soil study"} <= set(desk.titles("生物炭")[:2])


def test_what_was_not_processed_is_found_by_its_words(desk):
    desk.three()
    desk.add("Note", "The harvest of the northern field was counted twice.", processed=False)
    desk.settle()
    assert desk.titles("harvest of the northern field")[0] == "Note"


def test_material_that_is_gone_leaves_nothing_behind(desk):
    desk.three()
    extra = desk.add("New study", FILLER, "The charred mass held water.")
    desk.settle()
    before = len(desk.rows())
    with desk.ws.store.tx() as db:
        db.execute("DELETE FROM chunks WHERE artifact_id=?", (extra["id"],))
    desk.settle()
    assert len(desk.rows()) == before - 1


def test_a_piece_no_chunk_stands_in_is_looked_at_once(desk):
    desk.add("Sleep study", FILLER, PAPERS["Sleep study"])
    desk.add("Sleep study", "A page that cleaning left out. " * 5, name=" original", processed=False)
    desk.settle()
    assert [row[1] for row in desk.rows()].count(b"") == 1
    found = desk.search("熬夜会怎样？")["vector_coverage"]
    assert found == {"pieces": 2, "with_vector": 1}


# The settings

def test_choosing_a_model_and_coming_back_takes_them_over_again(desk):
    desk.three()
    desk.settle()
    desk.choose("local:bge")
    assert {space for space, _ in desk.rows()} != {SPACE_OF_PROCESSING} and len(desk.asked) == 1
    desk.choose(PROCESSING)
    assert {space for space, _ in desk.rows()} == {SPACE_OF_PROCESSING} and len(desk.asked) == 1
    assert desk.titles("熬夜会怎样？")[0] == "Sleep study"


def test_it_is_what_one_has_without_choosing(desk):
    assert DEFAULT["embedding_profile_ref"] == PROCESSING == desk.ws.weights.settings(None)["config"]["embedding_profile_ref"]


@pytest.mark.parametrize("saved, read", [(None, PROCESSING), ("api:other", "api:other")])
def test_settings_saved_before_there_were_search_words_follow_step_02_unless_a_model_was_chosen(desk, saved, read):
    earlier = {k: v for k, v in DEFAULT.items() if k != "words_profile_ref"}
    desk.ws.store.put("weight_policy", "global", "", {"config": dict(earlier, embedding_profile_ref=saved), "inherit": False})
    assert desk.ws.weights.settings(None)["config"]["embedding_profile_ref"] == read


def test_using_no_vectors_stays_chosen(desk):
    desk.choose(None)
    assert desk.ws.weights.settings(None)["config"]["embedding_profile_ref"] is None
    desk.three()
    assert not desk.settle() and desk.titles("熬夜会怎样？") == [] and desk.asked == []


def test_without_a_vector_model_in_step_02_the_words_answer_and_nothing_is_said(desk):
    desk.three()
    desk.settle()
    desk.ws.processing_embedding = lambda: None
    found = desk.search("87 mV")
    assert found["results"][0]["title"] == "Electrode study" and found["warnings"] == [] and found["vector_coverage"] is None


def test_a_project_without_processed_papers_is_searched_by_words_and_nothing_is_sent(desk):
    desk.add("Note", "The harvest of the northern field was counted twice.", processed=False)
    desk.settle()
    assert desk.titles("harvest")[0] == "Note" and desk.asked == []


def test_the_settings_page_sees_how_many_pieces_have_a_vector_and_how_many_go_without(desk):
    status = lambda: desk.ws.call("memo.vectors", {"project": desk.project, "action": "status"}, desktop=True)
    desk.three()
    desk.add("Note", "The harvest was counted twice.", processed=False)
    assert (status()["state"], status()["done"], status()["total"], status()["without"]) == ("IDLE", 0, 6, 1)
    desk.settle()
    assert (status()["done"], status()["total"], status()["profile_kind"], status()["model"]) == (6, 6, "LOCAL", "bge-m3")
    desk.ws.processing_embedding = lambda: None
    assert status()["state"] == "UNAVAILABLE"


# Whether the question is sent

def test_no_other_search_sends_anything_to_a_service(desk):
    desk.three()
    desk.settle()
    desk.ws.processing_embedding = lambda: dict(CLOUD)
    config = desk.ws.weights.settings(None)["config"]
    found = desk.search("87 mV")
    assert found["results"][0]["title"] == "Electrode study" and found["warnings"] == []
    preview = desk.ws.weight_preview(desk.project, "87 mV", config)
    assert preview["after"]["results"] and preview["after"]["warnings"] == []
    desk.ws.call("memo.search", {"query": "87 mV", "project": desk.project})
    assert desk.asked == []


@pytest.mark.parametrize("chat, sent", [("API", True), ("CLI", True), ("LOCAL", False), (None, False)])
def test_a_question_for_an_agent_goes_to_a_service_only_where_the_conversation_has_one(desk, chat, sent):
    desk.three()
    desk.settle()
    desk.ws.processing_embedding = lambda: dict(CLOUD)
    agent = {"profile_ref": "cli:codex", "eligible": True, "profile_kind": "CLI", "adapter_id": "codex_cli", "binding_hash": "a", "model_name": "agent"}
    chats = [{"profile_ref": "chat", "eligible": True, "profile_kind": chat, "binding_hash": "x", "model_name": "m"}] if chat else []
    desk.ws.catalog = lambda: [*chats, agent]
    desk.ws.model = lambda **call: {"model_name": "m", "execution_receipt": {"status": "PASS"}, "response": {"words": []}}
    desk.ws.agent_model = lambda **call: {"model_name": "agent", "execution_receipt": {"status": "PASS"}, "response": {
        "answer": "It rose.", "citations": [], "needs_agent": False, "opportunities": []}}
    thread = desk.ws.thread_create()
    if chat:
        desk.ws.attachments.configure(thread["id"], thread["revision"], {"profile_ref": "chat"})
    desk.ws.agent_dispatch(thread["id"], "熬夜会怎样？", "request-0001", profile_ref="cli:codex")
    for future in list(desk.ws.futures.values()):
        future.result(timeout=60)
    assert desk.asked == ([("api:embed", ["熬夜会怎样？"])] if sent else [])


@pytest.mark.parametrize("chat, step_02, sent", [
    ("API", CLOUD, True), ("CLI", CLOUD, True), ("LOCAL", CLOUD, False), (None, CLOUD, False),
    ("API", STEP_02, True), ("LOCAL", STEP_02, True), (None, STEP_02, True)])
def test_the_question_goes_to_a_service_only_when_the_answer_comes_from_one(desk, chat, step_02, sent):
    desk.three()
    desk.settle()
    desk.ws.processing_embedding = lambda: dict(step_02)
    thread = desk.ws.thread_create()
    if chat:
        desk.ws.catalog = lambda: [{"profile_ref": "chat", "eligible": True, "profile_kind": chat, "binding_hash": "x", "model_name": "m"}]
        desk.ws.model = lambda **call: {"model_name": "m", "execution_receipt": {"status": "PASS", "token_usage": {"input_tokens": 1}},
                                        "response": {"words": []} if "words" in call["response_schema"]["properties"] else
                                        {"answer": "It rose.", "citations": [], "needs_agent": False}}
        desk.ws.attachments.configure(thread["id"], thread["revision"], {"profile_ref": "chat"})
    job = desk.ws.ask(thread["id"], "熬夜会怎样？", "request-0001")
    for future in list(desk.ws.futures.values()):
        future.result(timeout=60)
    assert desk.ws.job_status(job["id"])["status"] == "COMPLETE"
    assert desk.asked == ([(step_02["profile_ref"], ["熬夜会怎样？"])] if sent else [])


def test_disabling_and_reenabling_processing_keeps_old_vectors_and_new_words(desk):
    desk.three()
    desk.settle()
    old = desk.rows()
    assert old
    desk.ws.processing_enabled = lambda: False
    desk.ws.processing_embedding = lambda: None
    desk.add("New paper", "The measured height of the pear tree was recorded.", processed=False)
    assert not desk.settle()
    assert desk.ws.vector_control(desk.project, "status")["state"] == "OFF"
    assert desk.titles("pear tree")[0] == "New paper"
    assert desk.titles("87 mV")[0] == "Electrode study"
    assert not desk.asked and desk.rows() == old
    desk.ws.processing_enabled = lambda: True
    desk.ws.processing_embedding = lambda: dict(STEP_02)
    desk.settle()
    assert desk.titles("熬夜会怎样？")[0] == "Sleep study"
    assert "New paper" in desk.titles("pear tree")
    assert all(len(inputs) == 1 for _, inputs in desk.asked)
