import pytest

from memorive.documents.card_review.judgment import Conclusion, judgment_verify


@pytest.mark.parametrize("lang", [None, "ja"])
@pytest.mark.parametrize("claim_text", ["The symbol is __CITED_CHUNKS__.",
                                        "The label is __OUTPUT_LANGUAGE__.",
                                        "The symbol is named in the source."])
def test_judgment_submits_the_exact_claim_and_cited_source(lang, claim_text):
    calls = []
    source = "The document prints __CONCLUSION__, __CITED_CHUNKS__, and __OUTPUT_LANGUAGE__."
    def reply(payload):
        calls.append(payload)
        return '{"agrees":true,"disputes":[]}'

    conclusion = Conclusion(claim_text, ["p#1"], manual_override=True)
    outcome = judgment_verify(conclusion, {"p#1": source, "p#2": "unselected text"},
                              data_ownership="self", output_language=lang, gpt_call=reply)
    [payload] = calls
    prompt = payload["messages"][0]["content"]
    assert claim_text in prompt
    assert source in prompt and "unselected text" not in prompt
    assert outcome["agrees"] and outcome["gpt_sent"] and outcome["conclusion"] == claim_text
