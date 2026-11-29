import pytest
from memorive.research.ranking.contracts import make_hashed_payload
from memorive.research.ranking.errors import EmbeddingProfileError
from memorive.research.ranking.semantic_field_profiles import validate_semantic_field_profile
from tests.modules.retrieval_weighting.test_semantic_field_profiles import semantic_profile


@pytest.mark.parametrize("name,same", [
    ("bge-m30:latest", False), ("bge-m3-other@sha256:abc", False), ("other", False),
    ("bge-m3", True), ("bge-m3".upper(), True), ("bge-m3:latest@sha256-test", True),
    ("bge-m3@sha256:test", True),
])
def test_returned_identity_binds_the_selected_model(name, same):
    profile = semantic_profile()
    del profile["content_hash"]
    profile["returned_model_identity"]["returned_identity"] = name
    profile = make_hashed_payload(profile)
    if same:
        assert validate_semantic_field_profile(profile) == profile
    else:
        with pytest.raises(EmbeddingProfileError, match="does not bind"):
            validate_semantic_field_profile(profile)
