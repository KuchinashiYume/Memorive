"""A status cached during a run cannot authorize discarding the inbox's last original."""
import os

import pytest

from memorive.documents.storage import external
from test_originals_held_elsewhere_processing import Desk, PDF


@pytest.mark.parametrize("install_new_file", [False, True], ids=["same-file", "replacement"])
def test_keep_processed_original_if_sync_retains_size_and_modified_time(tmp_path, install_new_file):
    desk = Desk(tmp_path)
    held = desk.held()
    item = desk.add(desk.zotero, held)
    inbox_file = desk.copy_of(item)
    changed = PDF.replace(b"paper", b"other")
    assert changed != PDF and len(changed) == len(PDF)
    assert external.where(held) == (external.PRESENT, desk.zotero)
    earlier = desk.zotero.stat()

    def sync_pdf():
        updated = desk.zotero.with_suffix(".incoming") if install_new_file else desk.zotero
        updated.write_bytes(changed)
        os.utime(updated, ns=(earlier.st_atime_ns, earlier.st_mtime_ns))
        if install_new_file:
            updated.replace(desk.zotero)
        assert desk.zotero.stat().st_mtime_ns == earlier.st_mtime_ns

    desk.before_success = sync_pdf
    desk.run()
    assert desk.zotero.read_bytes() == changed
    assert inbox_file.is_file(), "the bytes that the job processed have no remaining original"
    assert inbox_file.read_bytes() == PDF


def test_release_checks_relocated_attachment_and_keeps_its_bytes(tmp_path, monkeypatch):
    desk = Desk(tmp_path)
    item = desk.add(desk.zotero, desk.held())
    moved = desk.zotero.with_name("renamed.pdf")
    monkeypatch.setitem(external._LOCATORS, "zotero", lambda held: moved)
    desk.before_success = lambda: desk.zotero.rename(moved)
    desk.run()
    assert moved.read_bytes() == PDF
    assert not desk.copy_of(item).exists()


def test_external_file_goes_offline_during_last_check(tmp_path, monkeypatch):
    from memorive.documents.storage import files

    desk = Desk(tmp_path)
    item = desk.add(desk.zotero, desk.held())

    def fail_read(path):
        raise OSError("synthetic disconnected drive")

    desk.before_success = lambda: monkeypatch.setattr(files, "sha256_of", fail_read)
    desk.run()
    assert desk.copy_of(item).read_bytes() == desk.zotero.read_bytes() == PDF
