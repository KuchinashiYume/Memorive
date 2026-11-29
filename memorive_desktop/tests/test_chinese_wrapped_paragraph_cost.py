"""Wrapped Chinese paragraphs retain the same blocks without scanning the growing prefix again."""
import copy
import json
from types import SimpleNamespace

import pytest

from memorive.documents.processing import chinese_structure as structure


def block(text, page=1, end=None, kind="paragraph", section="Results"):
    return {"type": kind, "page": page, "page_end": page if end is None else end,
            "section": section, "lines": text, "source_anchor": {"source": "made-up"}}


@pytest.mark.parametrize("case", ["long", "empty", "boundaries", "sections", "references", "legacy", "bad lines", "bad page"])
def test_wrapped_paragraph_result_and_amount_of_prior_text_examined(case, monkeypatch, record_property):
    rows = {
        "long": [block(["中文段落续行" * 3]) for _ in range(400)],
        "empty": [],
        "boundaries": [block([]), block([" "]), block([" 开头", "   "]), block(["", "  下一行  "]),
                       block(["有标点。"]), block(["正文"]), block(["下一页"], 2), block(["跳页"], 5)],
        "sections": [block(["正文"]), block(["另一节"], section="Other"), block(["图注"], kind="figure_caption"),
                     block(["同一页"]), block(["Latin."], 2), block(["下一页"], 3)],
        "references": [block(["甲"], section="参考文献"), block(["乙"], section="参考文献")],
        "legacy": [block([" 无页码 "], 0), block([" 仍然合并 "], 0), block(["跨页"], 1)],
        "bad lines": [block(["Hi"]), block([None])],
        "bad page": [block(["正文"]), block(["下一页"], page="missing")],
    }[case]
    initial = copy.deepcopy(rows)
    real = structure.re
    lengths = []
    def measure(pattern, text, *args):
        if pattern == f"[{structure.HAN}]$":
            lengths.append(len(text))
        return real.search(pattern, text, *args)
    monkeypatch.setattr(structure, "re", SimpleNamespace(search=measure, match=real.match))
    try:
        merged = structure.merge_wrapped_paragraphs(rows)
    except (TypeError, ValueError) as exc:
        observation = {"error": type(exc).__name__, "message": str(exc)}
        assert case.startswith("bad")
    else:
        observation = {"result": merged}
        assert not case.startswith("bad")
    assert rows == initial
    record_property("result_and_order", json.dumps(observation, ensure_ascii=True))
    record_property("prefix_characters_examined", sum(lengths))
    if case == "long":
        assert merged == [dict(rows[0], lines=[line for row in rows for line in row["lines"]])]
        assert sum(lengths) <= len(rows) * len(rows[0]["lines"][0])
