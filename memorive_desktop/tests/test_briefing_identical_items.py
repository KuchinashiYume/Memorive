"""A permitted repeated item keeps its own position in the published Markdown."""
from copy import deepcopy
from test_briefing_report_shape import ITEM, report


def test_equal_items_have_distinct_ordinals():
    items = [deepcopy(ITEM), dict(ITEM, title="Middle"), deepcopy(ITEM)]
    result = report({"mainline":None, "items":items, "trend":None})
    headings = [s for s in result["markdown"].splitlines() if s.startswith("## ")]
    assert headings == ["## 1. A release", "## 2. Middle", "## 3. A release"]
    assert result["items"] == items and result["used_source_ids"] == ["src-1"]
