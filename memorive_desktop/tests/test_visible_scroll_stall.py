from types import SimpleNamespace

import pytest
from memorive.sessions import edge_visible_ui as ui


@pytest.mark.parametrize("limit", [50.0, 99.98])
@pytest.mark.parametrize("delayed", [False, True])
def test_stalled_increment_is_bounded_and_restores_position(monkeypatch, limit, delayed):
    class Pattern:
        position = 22.0
        increments = 0
        reads = 0

        @property
        def Current(self):
            if self.increments:
                self.reads += 1
                if delayed and self.reads >= 3:
                    self.position = 100.0
            return SimpleNamespace(VerticalScrollPercent=self.position, VerticalViewSize=60.0,
                                   VerticallyScrollable=True)

        def SetScrollPercent(self, horizontal, vertical):
            self.position = min(vertical, limit)

        def Scroll(self, horizontal, vertical):
            self.increments += 1

    pattern = Pattern()
    element = SimpleNamespace(GetCurrentPattern=lambda key: pattern)
    class Reader(ui.EdgeDeepSeekVisibleUIReader):
        @classmethod
        def _scroll_target(cls, document, api):
            return element, pattern

        @classmethod
        def _visible_text_nodes(cls, document, api):
            return [{"role": "user", "text": "start"}, {"role": "assistant", "text": "reply"}]

    monkeypatch.setattr(ui.time, "sleep", lambda duration: None)
    api = {"ScrollPattern": SimpleNamespace(NoScroll=-1, Pattern=object()),
           "ScrollAmount": SimpleNamespace(NoAmount=0, LargeIncrement=1)}
    if delayed:
        assert Reader._turn_pages_for_document(None, api)
    else:
        with pytest.raises(ui.VisibleUiCaptureError, match="DEEPSEEK_FULL_SCROLL_STALLED"):
            Reader._turn_pages_for_document(None, api)
    assert pattern.increments == 1
    assert pattern.position == 22.0
