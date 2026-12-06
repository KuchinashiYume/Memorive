"""How research Q&A finds excerpts (research/ranking/research_ranking.py): by the question's words, by the words a chat
model wrote for it, by rare words and, when the user chose a vector model, by vectors; joined by rank.

The project holds made-up papers in English. The vector model is a stand-in that knows three topics, in any language.
"""
from __future__ import annotations

import hashlib
import sqlite3

import pytest

from memorive.research.ranking import research_ranking
from memorive.research.workspace.service import ResearchWorkspace

VECTOR = {"profile_ref": "local:bge", "profile_kind": "LOCAL", "model_name": "bge-m3", "display_name": "bge-m3", "eligible": True, "binding_hash": "v"}
TOPICS = (("awake", "熬夜", "sleep"), ("electrode", "电极", "cathode"), ("biochar", "生物炭", "charred"))
PAPERS = {
    "Sleep study": "Adults kept awake for one night made 23% more errors on the n-back task.",
    "Electrode study": "The phosphide electrode reached the current at an overpotential of 87 mV.",
    "Soil study": "Biochar lowered nitrous oxide emission by 41% in the paddy plots.",
}
FILLER = "The instrument was calibrated before every session and samples were stored at four degrees. " * 3


def embedding(*, profile_ref, inputs, job_id):
    vectors = [[float(any(w in text.lower() for w in topic)) + .01 for topic in TOPICS] for text in inputs]
    return {"status": "PASS", "embeddings": vectors, "execution_receipt": {"status": "PASS", "behavior_sha256": "b"}}


@pytest.fixture
def project(tmp_path):
    ws = ResearchWorkspace(tmp_path / "workspace", catalog=lambda: [], recover=True)
    ws.embedding_catalog = lambda: [dict(VECTOR)]
    ws.embedding_model = embedding
    ws.library = tmp_path / "library"
    ws.library.mkdir()
    ws.project = ws.thread_create()["project"]
    for title, sentence in PAPERS.items():
        add(ws, title, "\n\n".join([FILLER, sentence, FILLER]))
    yield ws
    ws.close()


def add(ws, title, text, *, document=None, layer="cleaned"):
    path = ws.library / f"{title} {layer}.md"
    path.write_text(text, encoding="utf-8")
    return ws.index.add_library_file(ws.project, path=path, root=ws.library, external_id=path.name, title=title,
                                     material_layer=layer, document_id=document or title,
                                     expected_hash=hashlib.sha256(path.read_bytes()).hexdigest())


def use_vectors(ws, profile="local:bge"):
    saved = ws.weights.settings(None)
    ws.weight_save(dict(saved["config"], embedding_profile_ref=profile), saved["revision"])
    ws.vectors.thread and ws.vectors.thread.join(30)


def titles(result):
    return [r["title"] for r in result["results"]]


def test_a_chinese_question_finds_an_english_paper_by_the_words_a_model_wrote(project):
    assert titles(project.index.search("熬夜会怎样？", project.project)) == []
    found = project.index.search("熬夜会怎样？", project.project, words=["kept awake", "sleep loss", "errors"])
    assert titles(found)[0] == "Sleep study"


def test_a_number_is_found_as_it_stands(project):
    assert titles(project.index.search("哪里是 87 mV？", project.project))[0] == "Electrode study"
    assert titles(project.index.search("41%", project.project))[0] == "Soil study"


def test_vectors_find_a_paper_that_shares_no_word_with_the_question(project):
    use_vectors(project)
    found = project.index.search("熬夜会怎样？", project.project)
    assert titles(found)[0] == "Sleep study" and found["engine"].startswith("dense_and_lexical")
    assert found["vector_coverage"]["with_vector"] == found["vector_coverage"]["pieces"] > 0


def test_words_and_vectors_together_agree_on_the_first(project):
    use_vectors(project)
    found = project.index.search("电极的过电位", project.project, words=["overpotential", "electrode"])
    assert titles(found)[0] == "Electrode study"
    assert found["results"][0]["ranking"]["signals"]["Similarity"]["value"] == pytest.approx(1)


def test_a_question_never_makes_the_vectors_of_the_material(project):
    made = []
    project.embedding_model = lambda **call: made.append(call["inputs"]) or embedding(**call)
    saved = project.weights.settings(None)
    project.weights.save(dict(saved["config"], embedding_profile_ref="local:bge"), saved["revision"])  # no background run
    found = project.index.search("overpotential", project.project)
    assert titles(found)[0] == "Electrode study" and made == []
    assert found["vector_coverage"]["with_vector"] == 0 and found["engine"].startswith("lexical")


def test_when_the_vector_model_fails_the_words_still_answer(project):
    use_vectors(project)

    def fails(**call):
        raise ValueError("EMBEDDING_PROVIDER_DOWN")

    project.embedding_model = fails
    found = project.index.search("overpotential", project.project)
    assert titles(found)[0] == "Electrode study"
    assert found["warnings"] == [{"component": "Similarity", "code": "EMBEDDING_PROVIDER_DOWN", "fallback": "lexical"}]


def test_material_added_later_is_found_by_words_until_it_has_vectors(project):
    use_vectors(project)
    add(project, "New study", FILLER + "The charred mass held water.")
    assert "New study" in titles(project.index.search("charred mass", project.project))
    found = project.index.search("生物炭", project.project)
    assert titles(found)[0] == "Soil study" and found["vector_coverage"]["with_vector"] < found["vector_coverage"]["pieces"]


@pytest.mark.parametrize("words", [["charred mass", "biochar"], []])
def test_material_without_vectors_does_not_come_after_all_that_have_one(project, words):
    for n in range(30):
        add(project, f"Other {n}", f"{FILLER} The charred sample {n} was kept for an hour.")
    use_vectors(project)
    project.make_vectors = lambda *a, **b: False  # the note gets none
    add(project, "Note", f"The charred mass of biochar held water for {FILLER}")
    assert titles(project.index.search("charred mass of biochar held water", project.project, words=words))[0] == "Note"


def test_each_result_names_the_part_the_question_was_found_in(project):
    text = "\n".join([FILLER] * 4 + ["The overpotential was 87 mV here."])
    add(project, "Long study", text)
    row = next(r for r in project.index.search("overpotential 87 mV", project.project)["results"] if r["title"] == "Long study")
    assert "overpotential was 87 mV" in "".join(row["text"][a:b] for a, b in row["matched"])
    assert sum(b - a for a, b in row["matched"]) < len(row["text"])


def test_one_document_does_not_take_all_places_while_others_have_something(project):
    for n in range(12):
        add(project, f"Part {n}", f"{FILLER}\nThe overpotential of sample {n} was {n} mV. " + " ".join(f"w{n}x{i}" for i in range(60)), document="one paper")
    found = project.index.search("overpotential", project.project, limit=8, per_document=3)
    assert [t.startswith("Part") for t in titles(found)].count(True) >= 3 and "Electrode study" in titles(found)
    assert "Electrode study" in titles(found)[:4]
    assert len(found["results"]) == 8  # the rest of the document fills what others leave


def test_the_same_passage_of_two_layers_of_a_paper_is_taken_once(project):
    passage = FILLER + "\nThe overpotential fell to 12 mV after coating."
    add(project, "Coating study", passage, document="coating", layer="original")
    add(project, "Coating study", passage, document="coating", layer="cleaned")
    found = project.index.search("overpotential coating", project.project, limit=2, per_document=6)
    assert sorted(titles(found)) == ["Coating study", "Electrode study"]


def test_only_the_chosen_material_is_searched(project):
    chosen = [a["id"] for a in project.store.list("artifact", project.project) if a["title"] == "Soil study"]
    assert titles(project.index.search("overpotential emission", project.project, artifact_ids=chosen)) == ["Soil study"]


def test_a_changed_file_is_left_out_and_counted(project):
    for snapshot in (project.store.root / "library_snapshots").iterdir():
        if "phosphide" in snapshot.read_text(encoding="utf-8"):
            snapshot.write_text("changed", encoding="utf-8")
    found = project.index.search("overpotential emission", project.project)
    assert titles(found) == ["Soil study"] and found["stale_excluded"] == 1


def test_excerpts_the_words_rank_alike_keep_their_order_when_their_rows_are_written_again(tmp_path):
    """A rebuild writes the excerpt rows again in another order. Excerpts the words rank alike go by their ids, so the
    search answers as before: the same excerpts in the same order with the same scores."""
    def opened():
        ws = ResearchWorkspace(tmp_path / "workspace", catalog=lambda: [], recover=True)
        ws.library = tmp_path / "library"
        return ws

    def found(ws, project):
        return [(r["id"], r["score"]) for r in ws.index.search("37.5 kPa", project)["results"]]

    ws = opened()
    ws.library.mkdir()
    ws.project = project = ws.thread_create()["project"]
    # Three excerpts of one paper (each ends with the long line), whose words fit the question alike.
    add(ws, "Plots", "\n".join(f"The membrane of plot {plot} held 37.5 kPa.\n{FILLER * 7}" for plot in ("P1", "P2", "P3")))
    before = found(ws, project)
    ws.close()
    # Ranked alike by their words, each has its own place and score, in the order of the ids.
    assert len({score for _, score in before}) == 3 and [i for i, _ in before] == sorted(i for i, _ in before)
    database = sqlite3.connect(tmp_path / "workspace" / "research_workspace_v1.sqlite3")
    with database:
        rows = database.execute("SELECT * FROM chunks ORDER BY rowid DESC").fetchall()
        database.execute("DELETE FROM chunks")
        database.executemany(f"INSERT INTO chunks VALUES ({','.join('?' * len(rows[0]))})", rows)
    database.close()
    ws = opened()
    try:
        assert found(ws, project) == before
    finally:
        ws.close()

def test_an_empty_project_gives_nothing(tmp_path):
    ws = ResearchWorkspace(tmp_path / "empty", catalog=lambda: [])
    try:
        found = ws.index.search("anything", ws.thread_create()["project"], words=["word"])
        assert found["results"] == [] and found["vector_coverage"] is None
    finally:
        ws.close()


def test_the_weight_preview_searches_by_words_only(project):
    use_vectors(project)
    project.embedding_model = None  # would fail if it were called
    preview = project.weight_preview(project.project, "overpotential", project.weights.settings(None)["config"])
    assert titles(preview["before"])[0] == "Electrode study" and preview["before"]["engine"].startswith("lexical")


def test_the_pieces_given_to_the_vectors_are_those_searched(project):
    use_vectors(project)
    found = project.index.search("overpotential", project.project)
    assert len(research_ranking.project_pieces(project.index, project.project)) == found["vector_coverage"]["pieces"]


def test_old_vectors_kept_per_excerpt_are_removed_once_the_new_are_there(project):
    project.store.put("research_vector", "old", project.project, {"vector": [1.0], "profile_ref": "x"})
    use_vectors(project)
    project.vectors.thread and project.vectors.thread.join(30)
    assert project.store.list("research_vector", project.project) == []


def test_the_settings_page_sees_the_state_and_starts_and_stops(project):
    call = lambda action: project.call("memo.vectors", {"project": project.project, "action": action}, desktop=True)
    assert call("status")["state"] == "UNAVAILABLE"  # step 02 has no vector model here
    use_vectors(project)
    state = call("status")
    assert (state["state"], state["profile_kind"], state["done"]) == ("IDLE", "LOCAL", state["total"]) and state["total"] > 0
    assert call("stop")["state"] == "STOPPED"
    with pytest.raises(ValueError, match="VECTOR_ACTION_INVALID"):
        call("erase")
    with pytest.raises(ValueError, match="METHOD_NOT_ALLOWED"):
        project.call("memo.vectors", {"project": project.project, "action": "status"})  # not for external agents


def test_a_process_that_does_not_own_the_desktop_makes_no_vectors(project, tmp_path):
    other = ResearchWorkspace(tmp_path / "workspace", catalog=lambda: [])
    try:
        other.embedding_catalog = lambda: [dict(VECTOR)]
        assert other.make_vectors(other.store.list("project")[0]["id"], by_user=True) is False
    finally:
        other.close()
