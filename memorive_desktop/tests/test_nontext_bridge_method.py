import pytest
from memorive.desktop.api.product_api import ProductApi

@pytest.mark.parametrize("method",[[],{},None,17])
def test_invalid_method_uses_existing_bridge_error(method):
    api=object.__new__(ProductApi)
    api._data_moving=False
    with pytest.raises(ValueError,match="^product method is not allowlisted$"):
        api.call(method)

def test_active_move_still_takes_precedence():
    api=object.__new__(ProductApi)
    api._data_moving=True
    with pytest.raises(RuntimeError,match="^DATA_MOVE_UNDER_WAY$"):
        api.call([])
