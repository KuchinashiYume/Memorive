"""Model the accessible viewport of a long synthetic conversation, with no native UI."""
from types import SimpleNamespace

import pytest

from memorive.sessions import edge_visible_ui as ui


@pytest.mark.parametrize("visible", [4,461,500])
def test_complete_scroll_collection_covers_every_turn_and_restores_position(monkeypatch,visible):
    total=1000
    original=37.5
    state=SimpleNamespace(position=original)
    class Pattern:
        @property
        def Current(self):
            return SimpleNamespace(VerticalScrollPercent=state.position,
                VerticalViewSize=100*visible/total,VerticallyScrollable=True)
        def SetScrollPercent(self,horizontal,vertical):
            state.position=vertical
        def Scroll(self,horizontal,vertical):
            state.position=min(100,state.position+100*visible/(total-visible))
    pattern=Pattern()
    element=SimpleNamespace(GetCurrentPattern=lambda key:pattern)
    class Reader(ui.EdgeDeepSeekVisibleUIReader):
        @classmethod
        def _scroll_target(cls,document,api):
            return element,pattern
        @classmethod
        def _visible_text_nodes(cls,document,api):
            start=int((total-visible)*state.position/100)
            return [{"role":"user" if i%2==0 else "assistant","text":f"row-{i:04d}"}
                    for i in range(start,start+visible)]
    monkeypatch.setattr(ui.time,"sleep",lambda _:None)
    api={"ScrollPattern":SimpleNamespace(NoScroll=-1,Pattern=object()),
         "ScrollAmount":SimpleNamespace(NoAmount=object(),LargeIncrement=object())}
    observed=Reader._messages_for_document(object(),api,"synthetic")
    assert state.position==original
    assert [row["text"] for row in observed]==[f"row-{i:04d}" for i in range(total)]
