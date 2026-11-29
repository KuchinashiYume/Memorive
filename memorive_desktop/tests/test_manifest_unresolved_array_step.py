import pytest

from memorive.research.reports.authority import ManifestIntegrityError, _pointer


@pytest.mark.parametrize(
    "token", ["²", "①", "9" * 5000, "3", "-1", "+1", ""],
    ids=["superscript", "circled", "too-long", "outside-range", "negative", "explicit-plus", "empty"],
)
def test_bad_array_step_stays_in_the_manifest_error_domain(token):
    with pytest.raises(ManifestIntegrityError, match="^JSON Pointer list step is unresolved$"):
        _pointer({"x": ["zero", "one"]}, "/x/" + token)


@pytest.mark.parametrize("token", ["1", "01", "１", "١"])
def test_existing_decimal_indices_still_resolve(token):
    assert _pointer({"x": ["zero", "one"]}, "/x/" + token) == "one"


def test_object_keys_are_not_array_indices():
    assert _pointer({"²": {"a/b": 5}}, "/²/a~1b") == 5
