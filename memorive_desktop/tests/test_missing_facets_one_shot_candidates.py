from types import SimpleNamespace
import pytest
from memorive.research.retrieval.structured_context import _missing_facets

@pytest.mark.parametrize("one_shot",[True,False])
def test_each_required_facet_sees_the_same_candidate_population(one_shot):
    rows=[SimpleNamespace(facet_ids=("b","a")),SimpleNamespace(facet_ids=("b",))]
    facets=tuple(SimpleNamespace(id=f,required=needed,min_evidence_blocks=n) for f,needed,n in
                 [("a",True,1),("unused",False,3),("b",True,2),("c",True,1)])
    assert _missing_facets(iter(rows) if one_shot else rows,facets)==("c",)

def test_optional_facets_do_not_consume_an_iterator():
    def unavailable():
        raise RuntimeError("unrequested input")
        yield
    assert _missing_facets(unavailable(),(SimpleNamespace(id="optional",required=False),))==()
