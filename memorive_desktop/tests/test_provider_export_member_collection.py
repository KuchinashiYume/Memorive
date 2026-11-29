import pytest
from memorive.sessions.refinement import provider_adapter as adapter

@pytest.mark.parametrize("members",["abc","",b"ab",None,{"a":"v"}])
def test_export_rejects_members_whose_shape_is_not_an_array(members):
    value={"provider_profile":adapter.SYNTHETIC_PROFILE,"conversations":[],"archive_members":members}
    with pytest.raises(adapter.ConversationContractError,match="^ARCHIVE_MEMBERS_MUST_BE_ARRAY$"):
        adapter.validate_provider_export(value)

@pytest.mark.parametrize("members",[[],["a","b"],("a","b")])
def test_export_keeps_existing_accepted_member_sequences(members):
    value={"provider_profile":adapter.SYNTHETIC_PROFILE,"conversations":[],"archive_members":members}
    assert adapter.validate_provider_export(value)==value
