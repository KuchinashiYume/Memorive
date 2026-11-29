"""Questions and quoted paper text are values, even when they name a template token."""
from dataclasses import replace
from types import SimpleNamespace

import pytest

from memorive.research.analysis.analysis import analyze, build_payload
from tests.modules.research_analysis.test_coverage_aware_analysis_p0 import block, pack, response


PAPER = "The notation __QUESTION__ and __OUTPUT_LANGUAGE__ is printed in the document."
QUESTION = "How does the paper use __BLOCKS__ and __OUTPUT_LANGUAGE__ in its notation?"


@pytest.mark.parametrize("language", [None, "en"])
def test_question_and_paper_are_preserved_through_the_analysis_call(language):
    entry = block("note", section="Methods", facet_ids=("performance",), source_role="direct_method", span_id="sample")
    context = pack(replace(entry, content=PAPER), coverage_status="complete")
    calls = []
    def reply(payload):
        calls.append(payload)
        return response([{"text": "The paper defines its notation.", "source_chunk_id": "note"}])
    result = analyze(context, QUESTION, model_call=reply, output_language=language)
    [payload] = calls
    prompt = payload["messages"][0]["content"]
    assert QUESTION in prompt and PAPER in prompt and result.question == QUESTION
    assert prompt.count(PAPER) == 1 and prompt.count(QUESTION) == 1
    assert result.literature_support[0].source_id["chunk_id"] == "note"


def test_empty_context_keeps_literal_question_tokens():
    payload = build_payload(SimpleNamespace(blocks=()), QUESTION, output_language="en")
    assert QUESTION in payload["messages"][0]["content"]
