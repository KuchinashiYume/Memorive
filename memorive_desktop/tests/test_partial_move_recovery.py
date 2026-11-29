"""A move can lose its final directory name after only part of the old location was cleared."""
from pathlib import Path

import pytest

from memorive.documents.storage import files
from test_storage_moves import BUILT_IN, Desk, FOLDER, WHOLE, lose_the_names


@pytest.mark.parametrize("to_data", [False, True], ids=["removable-drive", "built-in"])
def test_recover_full_copy_with_only_one_equal_file_left_in_former_place(tmp_path, to_data, monkeypatch):
    desk = Desk(tmp_path)
    if to_data:
        desk.move()
    old = desk.places.products("job-1")
    keep = old / FOLDER / "[Card] Paper.md"
    with monkeypatch.context() as patch:
        remove = files.remove_file
        patch.setattr(files, "remove_file", lambda path: False if Path(path) == keep else remove(path))
        desk.move(BUILT_IN if to_data else desk.location.id)
    assert set(files.files_in(old)) == {f"{FOLDER}/{keep.name}"}
    assert desk.products() == WHOLE
    assert desk.storage.register().cleanups
    lose_the_names(desk.places.products("job-1"))

    desk.mover.remove_remains()

    assert desk.products() == WHOLE
    assert keep.read_bytes() == WHOLE[f"{FOLDER}/{keep.name}"]


def test_complementary_files_recover_and_both_ambiguous_versions_survive(tmp_path, monkeypatch):
    desk = Desk(tmp_path)
    old = desk.places.products("job-1")
    with monkeypatch.context() as patch:
        patch.setattr(desk.mover, "_clear", lambda *args: None)
        desk.move()
    final = desk.places.products("job-1")
    (final / FOLDER / "personal.txt").write_bytes(b"new side")
    (old / FOLDER / "personal.txt").write_bytes(b"former side")
    lose_the_names(final)
    staged, = [d for d in final.parent.iterdir() if d.name.endswith(".moving")]
    card = f"{FOLDER}/[Card] Paper.md"
    only_on_old = f"{FOLDER}/[CleanMD] Paper.md"
    (old / card).unlink()
    (staged / only_on_old).unlink()

    desk.mover.remove_remains()
    assert not final.exists()
    assert (staged / FOLDER / "personal.txt").read_bytes() == b"new side"
    assert (old / FOLDER / "personal.txt").read_bytes() == b"former side"
    assert desk.mover.states and next(iter(desk.mover.states.values()))["error"] == "STORAGE_COPY_DIFFERS"

    # The owner resolves the ambiguous extra file; the known products can now be recovered.
    (old / FOLDER / "personal.txt").rename(old / FOLDER / "old notes.txt")
    desk.mover.remove_remains()
    recovered = desk.products()
    assert {name: recovered[name] for name in WHOLE} == WHOLE
    assert recovered[f"{FOLDER}/personal.txt"] == b"new side"
    assert recovered[f"{FOLDER}/old notes.txt"] == b"former side"


def test_neither_copy_matches_the_bound_artifact(tmp_path, monkeypatch):
    desk = Desk(tmp_path)
    old = desk.places.products("job-1")
    with monkeypatch.context() as patch:
        patch.setattr(desk.mover, "_clear", lambda *args: None)
        desk.move()
    final = desk.places.products("job-1")
    card = f"{FOLDER}/[Card] Paper.md"
    (final / card).write_bytes(b"staged unrecognized data")
    (old / card).write_bytes(b"other unrecognized data")
    lose_the_names(final)
    desk.mover.remove_remains()
    assert not final.exists()
    staged, = [d for d in final.parent.iterdir() if d.name.endswith(".moving")]
    assert (staged / card).read_bytes() == b"staged unrecognized data"
    assert (old / card).read_bytes() == b"other unrecognized data"
