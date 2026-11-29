from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event

import pytest

from memorive.models.gateway.prompts import PromptRegistry


def test_two_editors_retain_both_numbered_versions(tmp_path, monkeypatch):
    root = tmp_path / "prompts"
    slow, fast = PromptRegistry(root), PromptRegistry(root)
    original = fast.set("fixture", "first", "recorded")
    first_bytes = (root / "fixture" / "v1.md").read_bytes()
    seen, resume = Event(), Event()
    latest = slow.latest_version
    def delayed_latest(module):
        result = latest(module)
        seen.set()
        assert resume.wait(10)
        return result
    monkeypatch.setattr(slow, "latest_version", delayed_latest)
    with ThreadPoolExecutor(max_workers=1) as workers:
        pending = workers.submit(slow.set, "fixture", "later", "slow editor")
        try:
            assert seen.wait(10)
            second = fast.set("fixture", "earlier", "fast editor")
        finally:
            resume.set()
        third = pending.result(timeout=10)
    assert first_bytes == (root / "fixture" / "v1.md").read_bytes()
    assert [(r.version, r.body, r.note) for r in fast.history("fixture")] == [
        (1, "first", "recorded"), (2, "earlier", "fast editor"), (3, "later", "slow editor")]
    assert [fast.get("fixture", r.version) for r in [original, second, third]] == [original, second, third]


def test_failed_write_does_not_create_a_readable_prompt_version(tmp_path, monkeypatch):
    registry = PromptRegistry(tmp_path)
    folder = tmp_path / "fixture"
    folder.mkdir()
    (folder / "v1.md").write_bytes(b"legacy no front matter\n")
    write_text = Path.write_text
    def fail_while_writing(path, text, *args, **kwargs):
        write_text(path, text[:4], *args, **kwargs)
        raise OSError("synthetic short write")
    with monkeypatch.context() as patch:
        patch.setattr(Path, "write_text", fail_while_writing)
        with pytest.raises(OSError, match="synthetic short write"):
            registry.set("fixture", "body", "second")
    assert [entry.body for entry in registry.history("fixture")] == ["legacy no front matter"]
    assert sorted(p.name for p in folder.iterdir()) == ["v1.md"]
    assert registry.set("fixture", "retry").version == 2
