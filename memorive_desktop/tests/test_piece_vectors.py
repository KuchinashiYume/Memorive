"""The vectors that help the search of research Q&A along when the user chose a vector model
(research/ranking/piece_vectors.py): what a question uses, and when missing ones are made.

The embedding function is a stand-in: a text's vector counts the letters a, b and c in it.
"""
from __future__ import annotations

import threading
import time

import pytest

from memorive.research.ranking.piece_vectors import Piece, PieceVectors, space_of

LOCAL = {"profile_ref": "local:bge", "profile_kind": "LOCAL", "model_name": "bge-m3:latest", "display_name": "bge-m3", "eligible": True}
CLOUD = {"profile_ref": "api:bge", "profile_kind": "API", "model_name": "BAAI/bge-m3", "display_name": "bge-m3 (cloud)", "eligible": True}
OTHER_CLOUD = dict(CLOUD, profile_ref="api:other", model_name="other-embedding")


class Embedding:
    def __init__(self):
        self.asked, self.change = [], lambda result: result
        self.go = threading.Event()
        self.go.set()

    def __call__(self, *, profile_ref, inputs, job_id):
        self.asked.append(list(inputs))
        assert self.go.wait(30)
        vectors = [[float(t.count(c)) + .1 for c in "abc"] for t in inputs]
        return self.change({"status": "PASS", "embeddings": vectors, "execution_receipt": {"status": "PASS", "behavior_sha256": "b"}})


class Setting:
    """The project's material and the vector model the user chose."""

    def __init__(self, tmp_path, model=LOCAL):
        self.model, self.texts, self.busy, self.stored = model, ["aaa", "bbb", "ccc"], False, []
        self.embedding = Embedding()
        self.vectors = self.open(tmp_path)

    def open(self, root):
        return PieceVectors(root, embed=self.embedding, model_of=lambda ref: self.model if self.model and ref == self.model["profile_ref"] else None,
                            pieces_of=lambda project: [Piece(t, t, None) for t in self.texts], profile_of=lambda project: self.model and self.model["profile_ref"],
                            busy=lambda: self.busy, on_stored=self.stored.append)

    def wait(self, state="IDLE"):
        for _ in range(600):
            if self.vectors.status("p")["state"] == state:
                return self.vectors.status("p")
            time.sleep(.02)
        raise AssertionError(self.vectors.status("p"))

    def scores(self, query="a"):
        return self.vectors.scores("p", self.model["profile_ref"], query, self.texts)


@pytest.fixture
def setting(tmp_path):
    made = Setting(tmp_path)
    yield made
    made.embedding.go.set()
    made.busy = False
    made.vectors.close()


def test_a_question_uses_the_vectors_there_are_and_makes_none(setting):
    close, have, receipt = setting.scores()
    assert (list(close), have, receipt, setting.embedding.asked) == ([0, 0, 0], 0, None, [])  # not even the question's
    assert setting.vectors.request("p")
    setting.wait()
    setting.texts.append("abc")
    close, have, receipt = setting.scores("aa")
    assert have == 3 and receipt["status"] == "PASS" and setting.embedding.asked[-1] == ["aa"]
    assert close[0] > close[1] and close[0] > .95 and close[3] == 0


def test_a_run_makes_only_what_is_missing_and_removes_what_is_gone(setting):
    setting.vectors.request("p")
    assert setting.wait() | {"model": "bge-m3"} == {"state": "IDLE", "done": 3, "total": 3, "error": None, "profile_ref": "local:bge",
                                                    "profile_kind": "LOCAL", "model": "bge-m3"}
    setting.texts[0] = "a changed"
    setting.vectors.request("p")
    for _ in range(600):
        if len(setting.embedding.asked) == 2 and setting.vectors.status("p")["state"] == "IDLE":
            break
        time.sleep(.02)
    assert setting.embedding.asked == [["aaa", "bbb", "ccc"], ["a changed"]]
    stored, matrix = setting.vectors._matrix("p", space_of("bge-m3"))
    assert len(stored) == len(matrix) == 3 and setting.stored == ["p", "p"]


def test_the_same_model_under_another_name_address_or_provider_keeps_its_vectors(setting):
    setting.vectors.request("p")
    setting.wait()
    setting.model = dict(LOCAL, profile_ref="local:renamed", display_name="my model", binding_hash="checked again")
    assert setting.scores()[1] == 3
    setting.model = dict(CLOUD, model_name="BAAI/bge-m3")
    assert setting.scores()[1] == 3
    setting.model = dict(CLOUD, model_name="text-embedding-3-large")
    assert setting.scores()[1] == 0


def test_after_another_model_is_chosen_the_vectors_of_the_first_go(setting):
    setting.vectors.request("p")
    setting.wait()
    setting.model = dict(LOCAL, model_name="other-model")
    setting.vectors.request("p")
    for _ in range(600):
        if setting.vectors.status("p") | {"state": "IDLE"} == setting.vectors.status("p") and setting.vectors.status("p")["done"] == 3:
            break
        time.sleep(.02)
    assert setting.scores()[1] == 3
    assert setting.vectors._matrix("p", space_of("bge-m3"))[0] == {}


@pytest.mark.parametrize("one, other, same", [
    ("bge-m3:latest", "BAAI/bge-m3", True), ("Pro/BAAI/bge-m3", "bge-m3", True), ("Qwen/Qwen3-Embedding-8B", "qwen3-embedding-8b", True),
    ("qwen3-embedding:0.6b", "qwen3-embedding:8b", False), ("text-embedding-3-small", "text-embedding-3-large", False)])
def test_another_size_of_a_model_is_another_model(one, other, same):
    assert (space_of(one) == space_of(other)) == same


def test_only_a_text_without_a_vector_scores_nothing(setting):
    setting.vectors.request("p")
    setting.wait()
    setting.embedding.change = lambda result: dict(result, embeddings=[[-1., -1., -1.]])  # unlike every text there is
    setting.texts.append("no vector yet")
    values, have, _ = setting.scores("another")
    assert have == 3 and all(values[:3] > 0) and values[3] == 0


def test_a_cloud_model_begins_only_when_the_user_presses_start(tmp_path):
    setting = Setting(tmp_path, CLOUD)
    assert setting.vectors.request("p") is False
    assert setting.embedding.asked == [] and setting.vectors.status("p")["state"] == "IDLE"
    assert setting.vectors.request("p", by_user=True)
    assert setting.wait()["done"] == 3
    setting.texts.append("new")
    assert setting.vectors.request("p") is False  # new material waits for the user as well
    setting.vectors.close()


class Choice:
    """A user who changes the vector model while the first run is held up."""

    def __init__(self, root, model):
        self.model, self.sent, self.go = model, [], threading.Event()
        self.vectors = PieceVectors(root, embed=self.embed, model_of=lambda ref: {m["profile_ref"]: m for m in (LOCAL, CLOUD, OTHER_CLOUD)}.get(ref),
                                    pieces_of=lambda project: [Piece(f"{project} text {n}", "", None) for n in range(70)], profile_of=lambda project: self.model["profile_ref"])

    def embed(self, *, profile_ref, inputs, job_id):
        self.sent.append(profile_ref)
        assert self.go.wait(30)
        return {"status": "PASS", "embeddings": [[.1, .2]] * len(inputs), "execution_receipt": {"status": "PASS", "behavior_sha256": "b"}}

    def finish(self):
        while not self.sent:
            time.sleep(.02)
        self.go.set()
        self.vectors.thread and self.vectors.thread.join(30)
        self.vectors.close()


@pytest.mark.parametrize("waiting", ["another project", "the same project"])
def test_what_waits_behind_a_local_run_is_not_sent_to_a_cloud_model_chosen_meanwhile(tmp_path, waiting):
    choice = Choice(tmp_path, LOCAL)
    choice.vectors.request("a")
    while not choice.sent:
        time.sleep(.02)
    choice.vectors.request("b" if waiting == "another project" else "a")  # by itself, behind the run
    choice.model = CLOUD  # chosen, not started
    assert [choice.vectors.request(p) for p in "ab"] == [False, False]
    choice.finish()
    assert set(choice.sent) == {LOCAL["profile_ref"]}


def test_a_cloud_model_the_user_started_does_not_start_another_one(tmp_path):
    choice = Choice(tmp_path, CLOUD)
    choice.vectors.request("a", by_user=True)
    while not choice.sent:
        time.sleep(.02)
    choice.vectors.request("b", by_user=True)
    choice.model = OTHER_CLOUD
    choice.finish()
    assert set(choice.sent) == {CLOUD["profile_ref"]}


def test_the_start_of_the_user_counts_when_something_waited_already(tmp_path):
    choice = Choice(tmp_path, LOCAL)
    choice.vectors.request("a")
    while not choice.sent:
        time.sleep(.02)
    choice.vectors.request("b")
    choice.model = CLOUD
    assert choice.vectors.request("b", by_user=True)
    choice.finish()
    assert set(choice.sent) == {LOCAL["profile_ref"], CLOUD["profile_ref"]}


def test_once_stopped_it_begins_again_only_when_the_user_says_so(setting, tmp_path):
    setting.embedding.go.clear()
    setting.texts = [f"a{n}" for n in range(300)]
    setting.vectors.request("p")
    while not setting.embedding.asked:
        time.sleep(.02)
    setting.vectors.stop("p")
    setting.embedding.go.set()
    state = setting.wait("STOPPED")
    assert 0 < state["done"] < 300
    assert setting.vectors.request("p") is False
    assert setting.open(tmp_path).request("p") is False  # also after a restart
    assert setting.vectors.request("p", by_user=True)
    assert setting.wait()["done"] == 300


def test_a_question_being_answered_goes_first(setting):
    setting.busy = True
    setting.vectors.request("p")
    time.sleep(.5)
    assert setting.embedding.asked == [] and setting.vectors.status("p")["state"] == "RUNNING"
    setting.busy = False
    assert setting.wait()["done"] == 3


@pytest.mark.parametrize("change", [
    lambda r: dict(r, status="FAIL"),
    lambda r: dict(r, execution_receipt={"status": "PASS"}),
    lambda r: dict(r, embeddings=r["embeddings"][:-1]),
    lambda r: dict(r, embeddings=[[float("nan")] * 3 for _ in r["embeddings"]]),
])
def test_a_reply_that_is_not_one_good_vector_per_text_is_not_kept(setting, change):
    setting.embedding.change = change
    setting.vectors.request("p")
    state = setting.wait("ERROR")
    assert state["error"].startswith("EMBEDDING_") and setting.vectors._matrix("p", space_of("bge-m3"))[0] == {}
    setting.embedding.change = lambda r: r
    setting.vectors.request("p")  # tried again at the next question
    assert setting.wait()["done"] == 3


def test_a_question_vector_of_another_length_is_refused(setting):
    setting.vectors.request("p")
    setting.wait()
    setting.embedding.change = lambda r: dict(r, embeddings=[[1., 2.]])
    with pytest.raises(ValueError, match="EMBEDDING_DIMENSION_MISMATCH"):
        setting.scores()


def test_without_a_vector_model_nothing_begins(setting):
    setting.model = None
    assert setting.vectors.request("p", by_user=True) is False
    assert setting.vectors.status("p") == {"state": "OFF", "done": 0, "total": 0}


def test_a_model_that_cannot_be_used_now_is_reported(setting):
    setting.vectors.profile_of = lambda project: "api:gone"
    assert setting.vectors.request("p", by_user=True) is False
    assert setting.vectors.status("p")["state"] == "UNAVAILABLE"
    with pytest.raises(ValueError, match="EMBEDDING_PROFILE_UNAVAILABLE"):
        setting.vectors.scores("p", "api:gone", "a", setting.texts)


def test_projects_keep_their_own(setting):
    setting.vectors.request("p")
    setting.wait()
    assert setting.vectors.scores("other", "local:bge", "a", setting.texts)[1] == 0
