"""A paper's original takes its space once.

The inbox keeps the original, the working copy has it as [PDF], and the products of each job have it again. On one
NTFS drive these are names of one read-only file (documents/storage/files.keep_one); on another drive a copy. Copies
made before, or brought back from another drive, become names of one file by merging (storage.merge_originals).
"""
from __future__ import annotations

import hashlib
import os
import threading
import time
from pathlib import Path
from unittest import mock

import pytest

from memorive.documents.processing import document_convert_convert
from memorive.documents.processing.types import ConvertReport, IngestMeta, RawObject
from memorive.documents.storage import files
from memorive.platform.folders import BUILT_IN, StorageError
from data_move import copying
from tests.test_storage_moves import FOLDER, PAPER, PDF, Desk

BIG = b"%PDF one original " * 8000  # above what the data move asks the name of


def sha(data):
    return hashlib.sha256(data).hexdigest().upper()


def writable(path: Path) -> bool:
    return os.access(path, os.W_OK)


@pytest.fixture
def original(tmp_path):
    path = tmp_path / "bound" / "paper.pdf"
    path.parent.mkdir()
    path.write_bytes(BIG)
    return path


# ── keeping one ──

def test_a_second_name_shares_the_file_and_is_read_only(original, tmp_path):
    working = tmp_path / "working" / "[PDF] Paper.pdf"
    product = tmp_path / "products" / "[PDF] Paper.pdf"

    assert files.keep_one(original, working) == "linked"
    assert files.keep_one(working, product) == "linked"

    assert os.stat(original).st_nlink == 3
    assert os.path.samefile(original, product)
    assert {files.sha256_of(path) for path in (original, working, product)} == {sha(BIG)}
    assert not any(writable(path) for path in (original, working, product))
    with pytest.raises(PermissionError):
        product.open("ab")


def test_removing_one_name_leaves_the_others_whole_and_read_only(original, tmp_path):
    working = tmp_path / "working" / "[PDF] Paper.pdf"
    files.keep_one(original, working)

    assert files.remove_file(original)

    assert not original.exists()
    assert working.read_bytes() == BIG
    assert not writable(working)
    files.remove_folder(working.parent)  # a read-only file does not keep a folder of the program's own
    assert not working.parent.exists()


def test_where_there_can_be_no_link_the_original_is_copied_read_only(original, tmp_path):
    target = tmp_path / "other drive" / "[PDF] Paper.pdf"

    with mock.patch.object(files.os, "link", side_effect=OSError(17, "not the same device")):
        assert files.keep_one(original, target) == "copied"

    assert target.read_bytes() == BIG
    assert not os.path.samefile(original, target)
    assert not writable(target)


def test_a_file_already_there_gives_way_to_the_original(original, tmp_path):
    target = tmp_path / "working" / "[PDF] Paper.pdf"
    target.parent.mkdir()
    target.write_bytes(b"an older conversion")
    files.read_only(target)

    files.keep_one(original, target)

    assert os.path.samefile(original, target)
    assert files.keep_one(original, target) == "linked"  # again: nothing changes
    assert not list(target.parent.glob(files.LINK_PREFIX + "*"))


def test_an_equal_copy_becomes_a_name_and_frees_its_space(original, tmp_path):
    copy = tmp_path / "[PDF] Paper.pdf"
    copy.write_bytes(BIG)

    assert files.replace_with_link(original, copy) == len(BIG)

    assert os.path.samefile(original, copy)
    assert not writable(copy)
    assert files.replace_with_link(original, copy) == 0


def test_a_copy_that_differs_is_not_replaced(original, tmp_path):
    other = tmp_path / "[PDF] Other.pdf"
    other.write_bytes(BIG[:-1] + b"!")

    with pytest.raises(StorageError):
        files.replace_with_link(original, other)

    assert other.read_bytes() == BIG[:-1] + b"!"
    assert not os.path.samefile(original, other)


@pytest.mark.parametrize("fault", [OSError(28, "No space left on device"), KeyboardInterrupt()])
def test_a_merge_that_is_interrupted_leaves_both_names_as_they_were(original, tmp_path, fault):
    copy = tmp_path / "[PDF] Paper.pdf"
    copy.write_bytes(BIG)

    with pytest.raises(type(fault)), mock.patch.object(files.os, "replace", side_effect=fault):
        files.replace_with_link(original, copy)

    assert files.sha256_of(original) == files.sha256_of(copy) == sha(BIG)
    assert not os.path.samefile(original, copy)
    assert not list(tmp_path.glob(files.LINK_PREFIX + "*"))
    assert os.stat(original).st_nlink == 1


# ── processing ──

class _Engine:
    def convert(self, raw):
        text = "".join(f"<!-- memorive:page:{page} -->\n\n{'Readable scientific text 123. ' * 40}\n\n"
                       for page in range(1, 4))
        return text, ConvertReport(engine="fake_clean", pages_total=3, pages_failed=[], warnings=[])


class _Registry:
    def ensure(self, paper_id, folder):
        pass

    def commit(self, paper_id, folder, *, confirmed=True):
        pass


@pytest.mark.parametrize("kept", [True, False])
def test_converting_the_inbox_copy_shares_it_and_any_other_source_is_copied(original, tmp_path, kept):
    raw = RawObject(path=original, meta=IngestMeta(source=str(original), imported_at="2026-11-28T00:00:00+08:00",
                                                   data_ownership="self", doc_type="literature", original_format="pdf"))
    with (mock.patch.object(document_convert_convert, "get_engine", return_value=_Engine()),
          mock.patch.object(document_convert_convert, "PaperIdRegistry", return_value=_Registry()),
          mock.patch.object(document_convert_convert, "library_root", return_value=tmp_path / "library"),
          mock.patch.object(document_convert_convert, "log"), mock.patch.object(document_convert_convert, "log_error")):
        result = document_convert_convert.convert(raw, paper_id="Paper2026", title="Paper", engine="fake_clean",
                                                  allow_short=True, source_is_kept=kept)

    assert result.pdf_path.read_bytes() == BIG
    assert os.path.samefile(original, result.pdf_path) is kept
    assert writable(original) is not kept


# ── merging what is there ──

def _names(desk, job="job-1"):
    return [desk.inbox_file, desk.working_copy / "[PDF] Paper.pdf",
            desk.places.products(job) / FOLDER / "[PDF] Paper.pdf"]


def test_merging_makes_the_copies_of_a_paper_one_file(tmp_path):
    desk = Desk(tmp_path)

    merged = desk.copies.merge_originals(PAPER)

    names = _names(desk)
    assert merged == {"linked": 2, "bytes": 2 * len(PDF), "left": 0}
    assert all(os.path.samefile(names[0], name) for name in names)
    assert all(name.read_bytes() == PDF for name in names)
    assert desk.copies.merge_originals(PAPER) == {"linked": 0, "bytes": 0, "left": 0}


def test_merging_leaves_a_copy_that_is_not_the_papers_original(tmp_path):
    desk = Desk(tmp_path)
    foreign = desk.working_copy / "[PDF] Paper.pdf"
    foreign.write_bytes(b"not the paper")

    merged = desk.copies.merge_originals(PAPER)

    assert merged["linked"] == 1 and merged["left"] == 1
    assert foreign.read_bytes() == b"not the paper"


def _merged_by_the_mover(desk):
    """Ask for the merge as the settings page does and let the mover's own thread do it; what storage.list then says."""
    stopping = threading.Event()
    mover = threading.Thread(target=desk.mover.run, args=(stopping,), daemon=True)
    asked = desk.service.call("storage.merge_originals", {})
    mover.start()
    try:
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            merging = desk.service.call("storage.list", {})["merging"]
            if merging["state"] == "DONE":
                return asked, merging
            time.sleep(0.05)
        raise AssertionError("the merge did not finish")
    finally:
        stopping.set()
        mover.join(5)


def test_the_merge_action_goes_over_every_paper_and_says_what_it_freed(tmp_path):
    desk = Desk(tmp_path)

    asked, merging = _merged_by_the_mover(desk)

    assert asked["state"] == "WAITING"
    # One paper with three names of its original: the inbox's stays, the working copy's [PDF] and the job
    # product's [PDF] become links to it, so two copies of the PDF's size are freed.
    assert merging == {"state": "DONE", "papers": 1, "linked": 2, "bytes": 2 * len(PDF), "left": 0, "busy": 0}


def test_a_paper_at_work_is_left_by_the_merge(tmp_path):
    desk = Desk(tmp_path)
    desk.busy.add(PAPER)

    _asked, merging = _merged_by_the_mover(desk)

    assert merging["busy"] == 1 and merging["linked"] == 0
    assert not os.path.samefile(*_names(desk)[:2])


def test_a_paper_brought_back_from_another_drive_is_one_file_again(tmp_path):
    desk = Desk(tmp_path)
    desk.copies.merge_originals(PAPER)
    desk.move()
    assert not desk.inbox_file.exists()

    desk.move(BUILT_IN)

    names = _names(desk)
    assert all(name.is_file() for name in names)
    assert all(os.path.samefile(names[0], name) for name in names)
    assert all(name.read_bytes() == PDF for name in names)


# ── moving the data folder ──

def test_the_data_folder_moves_with_its_originals_kept_once(tmp_path):
    data = tmp_path / "data"
    (data / "bound").mkdir(parents=True)
    (data / "bound" / "paper.pdf").write_bytes(BIG)
    files.keep_one(data / "bound" / "paper.pdf", data / "library" / "[PDF] Paper.pdf")
    (data / "small.txt").write_bytes(b"small")

    here = copying.tree(data)
    assert here.bytes == len(BIG) + len(b"small")
    copying.copy_data(data, tmp_path / "copy", lambda size: None)

    copy = tmp_path / "copy"
    assert os.path.samefile(copy / "bound" / "paper.pdf", copy / "library" / "[PDF] Paper.pdf")
    assert (copy / "library" / "[PDF] Paper.pdf").read_bytes() == BIG
    assert copying.tree(copy).bytes == here.bytes
