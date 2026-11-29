import json

from memorive.research.opportunities import finder
from test_research_opportunities import research


def test_a_focus_with_braces_reaches_the_model_as_entered(research):
    runtime = research.make(lambda prompt: {"opportunities": []})
    focus = "Compare literal {{papers}} and {{known}} labels."
    state = research.run(runtime, "focus-with-braces", focus=focus)
    assert state["status"] == "SUCCEEDED" and state["result"]["model_calls"] == 1
    prompt, = runtime.host.service.prompts
    assert focus in prompt
    sheets = json.loads(prompt.split("Fact sheets:\n")[1])
    assert len(sheets) == 3
    assert prompt.count('"id": "P1.1"') == 1


def test_known_title_and_quoted_paper_text_round_trip_as_data():
    group = [{"paper": "P1", "title": "Data {{known}}", "facts": [
        {"id": "P1.1", "field": "method", "text": "literal {{focus}}"}]}]
    known = [{"kind": "gap", "title": "Describe {{papers}} in a template", "papers": ["P1"]}]
    prompt = finder.prompt(group, focus="", language_instruction="Plain writing.", known=known)
    prefix, data = prompt.split("Fact sheets:\n")
    assert json.loads(data) == group
    assert json.dumps(known, ensure_ascii=False, indent=1) in prefix
    assert '"id": "P1.1"' not in prefix
