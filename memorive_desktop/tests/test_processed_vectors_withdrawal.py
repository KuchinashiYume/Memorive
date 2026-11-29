"""Search should use step 02 vectors only while a matching paper supplies them."""
import hashlib

import pytest

from memorive.documents.processing import chunk_vectors
from memorive.platform.naming import paper_id_of_source
from tests.test_processed_vectors import Desk, FILLER, PAPERS


@pytest.fixture
def desk(tmp_path):
    desk = Desk(tmp_path)
    yield desk
    desk.ws.close()


def test_withdrawing_a_processed_paper_keeps_its_text_searchable_and_removes_only_its_vectors(desk):
    desk.three()
    assert desk.settle()
    before = desk.search("87 mV")["vector_coverage"]
    assert before["with_vector"] == before["pieces"]
    source = hashlib.sha256(b"Sleep study").hexdigest()
    chunk_vectors.forget(desk.ws.chunk_vectors, paper_id_of_source(source))
    assert desk.settle()
    status = desk.ws.vectors.status(desk.project)
    assert 0 < status["without"] < before["pieces"]
    found = desk.search("kept awake for one night")
    assert any(r["title"] == "Sleep study" for r in found["results"])
    assert found["vector_coverage"] == {"pieces": before["pieces"], "with_vector": status["done"]}
    assert status["done"] + status["without"] == before["pieces"]
    assert [inputs for _, inputs in desk.asked] == [["87 mV"], ["kept awake for one night"]]


@pytest.mark.parametrize("processed_first", [True, False])
def test_identical_search_text_can_use_either_available_processed_copy(desk, processed_first):
    for i, processed in enumerate([processed_first, not processed_first]):
        desk.add("Same study", FILLER, PAPERS["Sleep study"], source=hashlib.sha256(str(i).encode()).hexdigest(),
                 name=str(i), processed=processed)
    assert desk.settle()
    status = desk.ws.vectors.status(desk.project)
    assert status["done"] == status["total"] > 0 and status["without"] == 0
    found = desk.search("sleep")
    assert found["vector_coverage"]["with_vector"] == found["vector_coverage"]["pieces"] > 0
    assert desk.asked == [("local:bge", ["sleep"])]
