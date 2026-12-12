"""A research answer must cite material supplied to the current request."""
import jsonschema
import pytest

from memorive.research.workspace.desktop import ANSWER_SCHEMA
from memorive.research.workspace.response_contract import bind_evidence


def test_answer_citations_and_retired_fields():
    bound = bind_evidence(ANSWER_SCHEMA, ["ev_a", "ev_b"])
    answer = dict(answer="Growth doubled.", citations=["ev_a"], needs_agent=False, knowledge_draft=None,
                  research_notes=[])
    jsonschema.validate(answer, bound)
    for change in (dict(citations=["ev_unknown"]), dict(citations=[{}]), dict(opportunities=[])):
        with pytest.raises(jsonschema.ValidationError):
            jsonschema.validate(dict(answer, **change), bound)
