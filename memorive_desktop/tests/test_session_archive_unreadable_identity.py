"""One damaged conversation's metadata must leave the other archived conversations available."""
import json

import pytest

from tests.test_session_files import FIRST, _archive, _batch, _folder


@pytest.mark.parametrize("damage", ["scalar", "array", "identity-list", "provider-object"])
def test_bad_session_metadata_is_reported_and_its_folder_is_preserved(tmp_path, damage):
    with _archive(tmp_path) as archive:
        archive.ingest(_batch(FIRST))
    valid = _folder(tmp_path)
    malformed = valid.parent / "[S-ZZZZ] Damaged"
    malformed.mkdir()
    original = json.loads((valid / "session.json").read_text(encoding="utf-8"))
    value = {"scalar": None, "array": [], "identity-list": {**original, "provider_conversation_id": ["lost"]},
             "provider-object": {**original, "provider": {"name": "lost"}}}[damage]
    bad = malformed / "session.json"
    contents = json.dumps(value).encode()
    bad.write_bytes(contents)
    with _archive(tmp_path) as again:
        assert any(issue == "SESSION_FILE_INVALID:" + malformed.name for issue in again.brought_up["problems"])
        assert again.brought_up["exported"] == 0
        assert again.count_sessions() == 1
        assert [row["content"] for row in again.get_messages("kimi", original["provider_conversation_id"])] == [
            message["content"] for message in FIRST]
    assert bad.read_bytes() == contents
    assert sorted(p.name for p in valid.parent.iterdir() if p.is_dir()) == sorted([valid.name, malformed.name, "runs"])
