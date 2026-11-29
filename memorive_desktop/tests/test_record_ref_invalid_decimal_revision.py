import pytest

from memorive.platform.records.ids import Ref, parse_ref


@pytest.mark.parametrize(
    "token", ["²", "①", "9" * 5000, "0", "-2", "", "+1"],
    ids=["superscript", "circled", "too-long", "zero", "negative", "empty", "explicit-plus"],
)
def test_invalid_revision_has_the_reference_error(token):
    with pytest.raises(ValueError, match="^RECORD_REF_INVALID$"):
        parse_ref("doc#part@" + token)


@pytest.mark.parametrize("token", ["1", "01", "１", "١"])
def test_previously_accepted_decimal_versions_still_round_trip(token):
    assert parse_ref("doc#part@" + token) == Ref("doc", "part", 1)
