from pathlib import Path
import pytest
from memorive.research.workspace import evidence


LIMIT = 24 * 1024 * 1024


@pytest.mark.parametrize("first, replacement, rejected", [
    (7, LIMIT + 3, True), (7, 47, False), (47, 7, False), (0, None, False),
    (LIMIT, None, False), (LIMIT + 1, None, True),
])
def test_source_budget_applies_to_the_bytes_delivered(tmp_path, monkeypatch, first, replacement, rejected):
    source = tmp_path / "source.txt"
    other = tmp_path / "replacement.txt"
    with source.open("wb") as stream:
        stream.truncate(first)
    if replacement is not None:
        with other.open("wb") as stream:
            stream.truncate(replacement)
    original_stat = Path.stat
    monkeypatch.setattr(evidence, "windows_io_path", lambda path: path)
    swapped = []
    def stat_then_replace(path, *args, **kwargs):
        info = original_stat(path, *args, **kwargs)
        if path == source and replacement is not None and not swapped:
            swapped.append(True)
            other.replace(source)
        return info
    monkeypatch.setattr(Path, "stat", stat_then_replace)
    if rejected:
        with pytest.raises(ValueError, match="^SOURCE_TOO_LARGE$"):
            evidence.source_bytes(source)
    else:
        raw = evidence.source_bytes(source)
        assert len(raw) == (first if replacement is None else replacement)
        assert not any(raw)
    assert bool(swapped) == (replacement is not None)
