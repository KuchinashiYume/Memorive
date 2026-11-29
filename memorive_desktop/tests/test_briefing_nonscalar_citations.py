"""Wrong citation element types from model JSON get the report's citation diagnostic."""
import pytest
from test_briefing_report_shape import ITEM, report


@pytest.mark.parametrize("ids", [[{"id":"src-1"}], [["src-1"]], ["src-1","src-1"], [7], ["absent"]])
def test_bad_citation_is_identified(ids):
    with pytest.raises(ValueError, match="^AI_REPORT_CITATION_INVALID$"):
        report({"mainline":None, "items":[dict(ITEM,source_ids=ids)], "trend":None})
