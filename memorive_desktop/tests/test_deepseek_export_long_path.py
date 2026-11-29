"""Official export import supports its documented path bound on a flat node mapping."""
import json

import pytest

from memorive.sessions.archive import ArchiveInputError, DeepSeekOfficialImporter

STAMP = "2026-08-20T00:00:00Z"


def _parse(tmp_path, mapping):
    path = tmp_path / "history.json"
    payload = [{"id": "course", "title": "Practice", "inserted_at": STAMP, "mapping": mapping}]
    path.write_text(json.dumps(payload), encoding="utf-8")
    batch = DeepSeekOfficialImporter.parse(path)
    assert batch.raw_bytes == path.read_bytes()
    conversation, = batch.conversations
    return conversation


def _chain(count):
    mapping = {"root": {"children": ["1"]}}
    for number in range(1, count + 1):
        mapping[str(number)] = {
            "children": [str(number + 1)] if number < count else [],
            "message": {"fragments": [{"type": "REQUEST" if number % 2 else "RESPONSE",
                                       "content": f"Turn {number}"}]},
        }
    return mapping


def test_long_linear_conversation_keeps_first_last_and_every_message(tmp_path):
    conversation = _parse(tmp_path, _chain(1300))
    assert conversation.completeness == "COMPLETE"
    assert [(item.content, item.role, item.message_id, item.occurred_at) for item in conversation.messages] == [
        (f"Turn {i}", "user" if i % 2 else "assistant", f"{i}:0", STAMP) for i in range(1, 1301)
    ]


@pytest.mark.parametrize(("mapping", "code"), [
    ({"root": {"children": ["b", "missing"]}, "b": {"children": ["root"]}}, "DEEPSEEK_MAPPING_CYCLE"),
    ({"root": {"children": ["missing", "root"]}}, "DEEPSEEK_MAPPING_NODE_INVALID"),
])
def test_branch_error_order_matches_export_order(tmp_path, mapping, code):
    with pytest.raises(ArchiveInputError) as caught:
        _parse(tmp_path, mapping)
    assert str(caught.value) == code


def test_shared_descendant_is_visited_on_each_branch(tmp_path):
    mapping = _chain(3)
    mapping["root"]["children"].append("alternate")
    mapping["alternate"] = {"children": ["2"], "message": {"fragments": [{"type": "REQUEST", "content": "other"}]}}
    assert [m.content for m in _parse(tmp_path, mapping).messages] == ["Turn 1", "Turn 2", "Turn 3"]


def test_export_path_limit_still_returns_the_archive_error(tmp_path):
    mapping = {str(i): {"parent": i - 1 if i else None, "children": [str(i + 1)]} for i in range(20001)}
    mapping["20000"]["children"] = []
    with pytest.raises(ArchiveInputError, match="^DEEPSEEK_MAPPING_LIMIT_EXCEEDED$"):
        _parse(tmp_path, mapping)
