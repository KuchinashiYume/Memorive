"""The rendered conversation can scroll inside a larger stationary browser document."""
from types import SimpleNamespace as NS

import pytest

from memorive.sessions.edge_visible_ui import EdgeDeepSeekVisibleUIReader as Reader, VisibleUiCaptureError


class Collection(list):
    Count = property(len)


class Element:
    def __init__(self, kind, css="", *, children=(), span=(0, 0), width=800, scrollable=False):
        self.children = list(children)
        self.next = None
        for left, right in zip(self.children, self.children[1:]):
            left.next = right
        self.span = span
        self.Current = NS(ControlType=kind, ClassName=css, IsOffscreen=False,
                          BoundingRectangle=NS(Left=0, Top=0, Width=width, Height=700))
        self.pattern = NS(Current=NS(VerticalViewSize=35.0 if scrollable else 100.0,
                                     VerticallyScrollable=scrollable))

    def GetCurrentPattern(self, _):
        return self.pattern

    def FindAll(self, _, condition):
        found = Collection()
        for child in self.children:
            if condition is None or child.Current.ControlType == condition:
                found.append(child)
            found.extend(child.FindAll(None, condition))
        return found

    def FindFirst(self, scope, condition):
        return next(iter(self.FindAll(scope, condition)), None)


API = {
    "TreeScope": NS(Descendants=1),
    "Condition": NS(TrueCondition=None),
    "ControlType": NS(Group="Group", Image="Image", Text="Text"),
    "ScrollPattern": NS(Pattern="Scroll"),
    "RawViewWalker": NS(GetFirstChild=lambda e: next(iter(e.children), None),
                        GetNextSibling=lambda e: e.next),
    "TextEndpoint": NS(Start=0, End=1),
    "AutomationElement": NS(ControlTypeProperty="control"),
    "PropertyCondition": lambda key, value: value,
}


@pytest.mark.parametrize("can_scroll", [True, False])
def test_conversation_list_wins_over_stationary_document_and_independent_sidebar(can_scroll):
    chat = Element("Group", "ds-virtual-list ds-scroll-area", width=760, scrollable=can_scroll)
    menu = Element("Group", "navigation", width=250, scrollable=True)
    document = Element("Document", children=[menu, chat], width=1100)

    assert Reader._scroll_target(document, API) == (chat, chat.pattern)


class Range:
    def __init__(self, text, span):
        self.text = text
        self.limits = list(span)

    def Clone(self):
        return Range(self.text, self.limits)

    def GetText(self, _):
        return self.text[self.limits[0]:self.limits[1]]

    def MoveEndpointByRange(self, endpoint, other, other_endpoint):
        self.limits[endpoint] = other.limits[other_endpoint]


def test_each_bubble_is_one_turn_and_only_source_controls_are_removed():
    status = "搜索到 3 个网页"
    paragraph = "Keep the number 3 and the words 3 个网页. "
    badge = "[3]"
    more = "Then read section 3."
    answer = status + paragraph + badge + more
    question = "3 个网页"
    text = question + answer

    def span(value, offset=0):
        start = text.index(value, offset)
        return start, start + len(value)

    user = Element("Group", "ds-message", span=span(question), children=[
        Element("Group", "ds-user-message", span=span(question))])
    panel = Element("Group", span=span(status), children=[Element("Image")])
    marker = Element("Group", "ds-markdown-cite", span=span(badge))
    body = Element("Group", "ds-markdown-paragraph", span=span(paragraph + badge + more),
                   children=[Element("Text", span=span(paragraph)), marker,
                             Element("Text", span=span(more))])
    assistant = Element("Group", "ds-message", span=span(answer, len(question)), children=[panel, body])
    scroller = Element("Group", "ds-virtual-list", children=[user, assistant])
    text_pattern = NS(RangeFromChild=lambda e: Range(text, e.span))

    assert Reader._deepseek_page_turns(scroller, text_pattern, API) == [
        {"role": "user", "text": question}, {"role": "assistant", "text": paragraph + more}]


def test_unrecognized_bubble_cannot_be_reported_as_a_complete_answer():
    unknown = Element("Group", "ds-message", children=[Element("Group")])
    with pytest.raises(VisibleUiCaptureError, match="TURN_BOUNDARY_UNRESOLVED"):
        Reader._deepseek_bubble(unknown, NS(RangeFromChild=lambda e: Range("", e.span)), API)
