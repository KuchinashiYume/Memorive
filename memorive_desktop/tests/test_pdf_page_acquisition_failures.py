from unittest.mock import Mock
import pytest
from memorive.platform.pdf import characters
from memorive.platform.pdf.reader import PdfReader

@pytest.mark.parametrize("failure",["get_size","get_rotation","has_pictures","render","to_pil","convert"])
def test_failed_page_operation_releases_only_acquired_handles(monkeypatch,failure):
    class FailedOperation(RuntimeError): pass
    page=Mock()
    bitmap=page.render.return_value
    page.get_size.return_value=(100,220)
    bitmap.to_pil.return_value.convert.return_value=object()
    actions={"get_size":page.get_size,"get_rotation":page.get_rotation,"render":page.render,
             "to_pil":bitmap.to_pil,"convert":bitmap.to_pil.return_value.convert,"has_pictures":Mock()}
    failure_value=FailedOperation(failure)
    actions[failure].side_effect=failure_value
    monkeypatch.setattr(characters,"has_pictures",actions["has_pictures"])
    reader=object.__new__(PdfReader)
    reader._page=lambda _:page
    entry=reader.box if failure.startswith("get_") else reader.has_pictures if failure=="has_pictures" else reader.png
    with pytest.raises(FailedOperation) as raised:
        entry(1)
    assert raised.value is failure_value
    page.close.assert_called_once_with()
    assert bitmap.close.call_count==int(failure in ("to_pil","convert"))

def test_page_that_cannot_be_acquired_keeps_its_error():
    reader=object.__new__(PdfReader)
    reader._page=Mock(side_effect=IndexError("missing page"))
    with pytest.raises(IndexError,match="missing page"):
        reader.png(5)
