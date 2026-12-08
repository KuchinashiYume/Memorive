"""The evidence index (memorive/research/workspace/evidence.py): documents become numbered excerpts,
and an excerpt is read only while the file it came from is unchanged.

Material comes in two ways: a file added from the library (add_library_file, kept as a snapshot
under the workspace) and the files of a project's own folder (refresh). Everything here is written
in a temporary folder.
"""
from __future__ import annotations

import ctypes
import hashlib
import os
import re
import shutil
from ctypes import wintypes
from pathlib import Path

import pytest

from memorive.platform.windows_paths import windows_io_path
from memorive.research.workspace.service import ResearchWorkspace
from memorive.research.workspace.store import digest
from tests.modules.document_processing.made_pdf import text_pdf
from tests.test_pdf_reader import encrypted

LINE = "Growth of strain K12 was measured every hour at 25 C, 30 C and 37 C in the same medium."
PAPER = "\n".join(f"{number:03d} {LINE}" for number in range(1, 61))  # about 5,500 characters


@pytest.fixture
def workspace(tmp_path):
    opened = ResearchWorkspace(tmp_path / "workspace", catalog=lambda: [])
    yield opened
    opened.close()


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def add_paper(workspace, folder: Path, name="k12.md", text=PAPER, external_id="k12"):
    folder.mkdir(exist_ok=True)
    paper = folder / name
    paper.write_bytes(text.encode("utf-8"))
    return workspace.index.add_library_file(
        "default", path=paper, root=folder, external_id=external_id,
        expected_hash=sha256(paper.read_bytes()), title="K12", material_layer="cleaned")


def excerpts(workspace, artifact_id):
    with workspace.store.tx() as db:
        rows = db.execute("SELECT * FROM chunks WHERE artifact_id=? ORDER BY line_start", (artifact_id,)).fetchall()
    return [dict(row) for row in rows]


def snapshots(workspace):
    return sorted((workspace.store.root / "library_snapshots").iterdir())


def test_a_library_file_becomes_excerpts_of_whole_lines(workspace, tmp_path):
    material = add_paper(workspace, tmp_path / "library")
    rows = excerpts(workspace, material["id"])
    assert material["chunks"] == len(rows) == 3  # an excerpt closes once it reaches 1,800 characters
    lines = PAPER.split("\n")
    assert [(row["line_start"], row["line_end"]) for row in rows] == [(1, 20), (21, 40), (41, 60)]
    for row in rows:
        assert row["text"] == "\n".join(lines[row["line_start"] - 1:row["line_end"]])
        assert row["hash"] == digest(row["text"])  # recorded with the excerpt; nothing checks it on reading
    # The workspace keeps its own copy, named by the content's hash.
    [snapshot] = snapshots(workspace)
    assert snapshot.name == sha256(PAPER.encode("utf-8")) + ".md" and material["path"] == str(snapshot)


def test_an_excerpt_is_read_with_its_place_in_the_document(workspace, tmp_path):
    material = add_paper(workspace, tmp_path / "library")
    first = excerpts(workspace, material["id"])[0]
    excerpt = workspace.index.read(first["id"], "default", expected_hash=material["content_hash"])
    assert (excerpt["artifact_id"], excerpt["line_start"], excerpt["line_end"]) == (material["id"], 1, 20)
    assert excerpt["text"] == first["text"] and excerpt["material_layer"] == "cleaned"
    with pytest.raises(ValueError, match="EVIDENCE_VERSION_CONFLICT"):
        workspace.index.read(first["id"], "default", expected_hash="0" * 64)



def test_the_page_markers_of_a_markdown_file_give_its_excerpts_their_pages(workspace, tmp_path):
    # Document processing writes <!-- memorive:page:N --> ahead of page N's lines. A marker ends an
    # excerpt and stays out of its text; lines are still counted through the file. The excerpts used to
    # be one page-less excerpt with the markers in its text.
    text = "\n".join(["# K12", "<!-- memorive:page:8 -->", "Growth at 25 C.", "Growth at 30 C.",
                      "<!-- memorive:page:9 -->", "Growth at 37 C."])
    material = add_paper(workspace, tmp_path / "library", text=text)
    rows = excerpts(workspace, material["id"])
    assert [(row["page"], row["line_start"], row["line_end"], row["text"]) for row in rows] == [
        (None, 1, 1, "# K12"), (8, 3, 4, "Growth at 25 C.\nGrowth at 30 C."), (9, 6, 6, "Growth at 37 C.")]
    excerpt = workspace.index.read(rows[1]["id"], "default")
    assert (excerpt["page"], excerpt["line_start"], excerpt["line_end"]) == (8, 3, 4)


def test_adding_an_unchanged_file_again_keeps_the_excerpts_answers_cite(workspace, tmp_path, monkeypatch):
    # A version that did not read page markers cut a marked Markdown file into one page-less excerpt. Adding the
    # same file again used to cut it anew with pages and drop that excerpt, so citations of it were not found.
    from memorive.research.workspace import evidence
    text = "\n".join(["<!-- memorive:page:8 -->", "Growth at 25 C.", "<!-- memorive:page:9 -->", "Growth at 37 C."])
    monkeypatch.setattr(evidence, "PAGE_MARKER", re.compile(r"(?!)"))  # cut as that version did
    material = add_paper(workspace, tmp_path / "library", text=text)
    [old] = excerpts(workspace, material["id"])
    monkeypatch.undo()
    again = add_paper(workspace, tmp_path / "library", text=text)
    assert [row["id"] for row in excerpts(workspace, again["id"])] == [old["id"]] and again["chunks"] == 1
    assert workspace.index.read(old["id"], "default")["text"] == old["text"]


def test_an_unchanged_file_added_again_is_not_read_again(workspace, tmp_path, monkeypatch):
    """A library of a later version may not read a PDF the earlier one read; its excerpts stay all the same."""
    from memorive.research.workspace import evidence
    material = add_paper(workspace, tmp_path / "library")
    before = [row["id"] for row in excerpts(workspace, material["id"])]

    def unreadable(path, raw):
        raise ValueError("SOURCE_PDF_UNREADABLE")

    monkeypatch.setattr(evidence, "source_pages", unreadable)
    again = add_paper(workspace, tmp_path / "library")
    assert [row["id"] for row in excerpts(workspace, again["id"])] == before and again["chunks"] == len(before)


def test_an_excerpt_of_a_changed_file_is_not_read(workspace, tmp_path):
    material = add_paper(workspace, tmp_path / "library")
    first = excerpts(workspace, material["id"])[0]
    [snapshot] = snapshots(workspace)
    snapshot.write_bytes(b"changed after it was indexed")
    with pytest.raises(ValueError, match="EVIDENCE_STALE"):
        workspace.index.read(first["id"], "default")


def test_adding_the_same_file_again_checks_the_snapshot_already_on_disk(workspace, tmp_path):
    add_paper(workspace, tmp_path / "library")
    add_paper(workspace, tmp_path / "library", external_id="k12-again")
    assert len(snapshots(workspace)) == 1  # one copy per content
    [snapshot] = snapshots(workspace)
    snapshot.write_bytes(b"replaced on disk")
    with pytest.raises(ValueError, match="LIBRARY_SOURCE_HASH_MISMATCH"):
        add_paper(workspace, tmp_path / "library", external_id="k12-third")


def test_a_project_folder_is_indexed_without_private_folders_or_settings(workspace, tmp_path):
    vault = tmp_path / "vault"
    (vault / "notes").mkdir(parents=True)
    (vault / "notes" / "k12.md").write_bytes(PAPER.encode("utf-8"))
    (vault / "notes" / "k12.card.json").write_bytes(b'{"claim": "growth doubles"}')
    (vault / "settings.json").write_bytes(b'{"token": "not for the index"}')
    for private in (".git", "node_modules", ".obsidian"):
        (vault / private).mkdir()
        (vault / private / "inside.md").write_bytes(b"never indexed")
    project = workspace.project_save("Vault", vault=str(vault))["id"]
    result = workspace.index.refresh(project)
    assert (result["status"], result["indexed"], result["failures"]) == ("PASS", 2, [])
    sources = {a["title"]: a for a in workspace.store.list("artifact", project)}
    assert set(sources) == {"k12", "k12.card"}
    rows = excerpts(workspace, sources["k12"]["id"])
    assert [(row["line_start"], row["line_end"]) for row in rows] == [(1, 20), (21, 40), (41, 60)]
    # An edited note is stale until the folder is indexed again.
    (vault / "notes" / "k12.md").write_bytes(b"edited")
    with pytest.raises(ValueError, match="EVIDENCE_STALE"):
        workspace.index.read(rows[0]["id"], project)
    workspace.index.refresh(project)
    [row] = excerpts(workspace, sources["k12"]["id"])
    assert workspace.index.read(row["id"], project)["text"] == "edited"


@pytest.fixture
def indexed_vault(workspace, tmp_path):
    """A project folder with two notes, each in a folder of its own, indexed once."""
    vault = tmp_path / "vault"
    for name in ("near", "far"):
        (vault / name).mkdir(parents=True)
        (vault / name / f"{name}.md").write_bytes(f"{name} as first read".encode("utf-8"))
    project = workspace.project_save("Vault", vault=str(vault))["id"]
    assert workspace.index.refresh(project)["status"] == "PASS"
    return project, vault


def cited(workspace, project, title):
    [artifact] = [a for a in workspace.store.list("artifact", project) if a["title"] == title]
    return excerpts(workspace, artifact["id"])[0]["id"]


@pytest.mark.skipif(os.name != "nt", reason="folder junctions are of Windows")
def test_a_folder_junction_is_not_walked(workspace, tmp_path):
    import _winapi
    vault, elsewhere = tmp_path / "vault", tmp_path / "attachments"
    (vault / "notes").mkdir(parents=True)
    elsewhere.mkdir()
    (vault / "notes" / "mine.md").write_text("# Mine\n\nThe membrane was coated.", "utf-8")
    (elsewhere / "theirs.md").write_text("# Theirs\n\nNot of this project.", "utf-8")
    _winapi.CreateJunction(str(elsewhere), str(vault / "linked"))
    _winapi.CreateJunction(str(vault), str(vault / "notes" / "up"))  # without end, if it were walked
    project = workspace.project_save("V", vault=str(vault))["id"]
    result = workspace.index.refresh(project)
    assert (result["indexed"], result["failures"]) == (1, [])
    assert [a["title"] for a in workspace.store.list("artifact", project)] == ["mine"]
    for name in ("linked", "notes/up"):
        os.rmdir(vault / name)


def test_a_damaged_pdf_does_not_stop_the_folder_from_being_indexed(workspace, indexed_vault):
    # The PDF library's own error is no ValueError: it used to end the refresh at the first damaged file.
    project, vault = indexed_vault
    (vault / "damaged.pdf").write_bytes(b"this is not a PDF")
    (vault / "near" / "near.md").write_bytes(b"near, edited")
    result = workspace.index.refresh(project)
    assert (result["status"], result["indexed"]) == ("PARTIAL", 2)
    # Never material, the file has no id; the window shows it by its path.
    assert result["failures"] == [{"code": "UNREADABLE", "path": "damaged.pdf", "artifact_id": None,
                                   "detail": "SOURCE_PDF_UNREADABLE"}]
    assert workspace.index.read(cited(workspace, project, "near"), project)["text"] == "near, edited"


def test_a_folder_that_cannot_be_listed_now_keeps_its_material(workspace, indexed_vault, monkeypatch):
    # A network folder may be out of reach for a moment. The walk passed over it without a word, its material
    # was marked unavailable and the refresh reported success.
    project, vault = indexed_vault
    far = cited(workspace, project, "far")
    (vault / "near" / "near.md").write_bytes(b"near, edited")
    listing = os.scandir

    def refuse(path="."):
        if Path(path).name == "far":
            raise PermissionError(13, "out of reach", str(path))
        return listing(path)

    monkeypatch.setattr(os, "scandir", refuse)
    result = workspace.index.refresh(project)
    assert (result["status"], result["indexed"], [f["path"] for f in result["failures"]]) == ("PARTIAL", 1, ["far"])
    monkeypatch.undo()
    assert workspace.index.read(far, project)["text"] == "far as first read"
    assert workspace.index.read(cited(workspace, project, "near"), project)["text"] == "near, edited"
    assert workspace.index.refresh(project)["status"] == "PASS"


@pytest.mark.skipif(os.name != "nt", reason="holds a file the way a Windows program does")
def test_a_file_another_program_holds_keeps_its_material(workspace, indexed_vault):
    project, vault = indexed_vault
    far = cited(workspace, project, "far")
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateFileW.restype = wintypes.HANDLE
    held = kernel.CreateFileW(str(vault / "far" / "far.md"), 0x80000000, 0, None, 3, 0, None)
    try:
        result = workspace.index.refresh(project)
    finally:
        kernel.CloseHandle(wintypes.HANDLE(held))
    [failure] = result["failures"]
    assert (result["status"], result["indexed"], failure["code"], failure["path"]) == ("PARTIAL", 1, "UNREADABLE", "far/far.md")
    assert failure["artifact_id"] == next(a["id"] for a in workspace.store.list("artifact", project) if a["title"] == "far")
    assert workspace.index.read(far, project)["text"] == "far as first read"


def test_a_deleted_file_still_becomes_unavailable(workspace, indexed_vault):
    project, vault = indexed_vault
    far = cited(workspace, project, "far")
    shutil.rmtree(vault / "far")
    assert workspace.index.refresh(project)["status"] == "PASS"
    with pytest.raises(ValueError, match="EVIDENCE_INACTIVE"):
        workspace.index.read(far, project)


def test_an_unchanged_pdf_is_not_read_page_by_page_again(workspace, tmp_path, monkeypatch):
    from memorive.research.workspace import evidence
    vault = tmp_path / "vault"
    vault.mkdir()
    text_pdf(vault / "k12.pdf", "Growth of strain K12 doubled at 37 C.")
    project = workspace.project_save("Vault", vault=str(vault))["id"]
    assert workspace.index.refresh(project)["status"] == "PASS"
    monkeypatch.setattr(evidence, "source_pages", lambda path, raw: pytest.fail("read again"))
    result = workspace.index.refresh(project)
    assert (result["status"], result["indexed"]) == ("PASS", 1)


def settle(*paths, at=1_700_000_000):
    """Gives files a time of change long past, as files nobody is writing have (seconds since 1970)."""
    for path in paths:
        os.utime(path, (at, at))


def test_a_file_as_it_was_is_not_read_again(workspace, indexed_vault, monkeypatch):
    # The window looks the folder over each time materials change: a large folder must not be read again each time.
    from memorive.research.workspace import evidence
    project, vault = indexed_vault
    near, far = vault / "near" / "near.md", vault / "far" / "far.md"
    settle(near, far)
    assert workspace.index.refresh(project)["status"] == "PASS"
    epoch = workspace.store.get("project", project)["index_epoch"]
    read, source_bytes = [], evidence.source_bytes
    monkeypatch.setattr(evidence, "source_bytes", lambda path: read.append(path.name) or source_bytes(path))
    assert workspace.index.refresh(project) == {"status": "PASS", "indexed": 2, "failures": [], "project": project}
    assert read == []
    assert workspace.store.get("project", project)["index_epoch"] == epoch  # nothing new: answers stay as they were
    settle(near, at=1_700_000_100)  # touched, the same text
    workspace.index.refresh(project)
    workspace.index.refresh(project)
    assert read == ["near.md"]
    near.write_bytes(b"near, edited")
    settle(near)
    workspace.index.refresh(project)
    assert read == ["near.md", "near.md"]
    assert workspace.index.read(cited(workspace, project, "near"), project)["text"] == "near, edited"
    # Written just now, a file may change again within one tick of its clock and keep its size and time.
    near.write_bytes(b"near, edit 2")
    workspace.index.refresh(project)
    near.write_bytes(b"near, edit 3")
    workspace.index.refresh(project)
    assert workspace.index.read(cited(workspace, project, "near"), project)["text"] == "near, edit 3"


def test_what_could_not_be_read_has_a_fixed_code(workspace, tmp_path):
    vault = tmp_path / "vault"
    vault.mkdir()
    (vault / "note.md").write_bytes(b"a note that stays readable")
    text_pdf(vault / "k12.pdf", "Growth of strain K12 doubled at 37 C.")
    project = workspace.project_save("Vault", vault=str(vault))["id"]
    workspace.index.refresh(project)
    material = {a["title"]: a["id"] for a in workspace.store.list("artifact", project)}
    (vault / "k12.pdf").write_bytes(b"replaced by something that is not a PDF")
    with open(vault / "large.md", "wb") as large:
        large.truncate(24 * 1024 * 1024 + 1)
    (vault / "locked.pdf").write_bytes(encrypted(b"secret"))
    result = workspace.index.refresh(project)
    assert (result["status"], result["indexed"]) == ("PARTIAL", 1)
    assert {(f["path"], f["code"], f["artifact_id"]) for f in result["failures"]} == {
        ("k12.pdf", "UNREADABLE", material["k12"]), ("large.md", "TOO_LARGE", None),
        ("locked.pdf", "ENCRYPTED", None)}
    assert workspace.state(project)["index_refresh"]["failures"] == result["failures"]
    # The folder itself gone (moved, its drive out): what was read stays as it was.
    vault.rename(tmp_path / "moved")
    result = workspace.index.refresh(project)
    assert (result["status"], [f["code"] for f in result["failures"]]) == ("FAILED", ["NOT_FOUND"])
    assert workspace.store.get("artifact", material["note"])["state"] == "active"


def test_a_material_that_cannot_be_read_now_stays_that_material(workspace, tmp_path):
    # Grown too large or given a password: it keeps its own row in the materials list, with its own code.
    vault = tmp_path / "vault"
    vault.mkdir()
    (vault / "growing.md").write_bytes(b"a note that grows later")
    text_pdf(vault / "k12.pdf", "Growth of strain K12 doubled at 37 C.")
    project = workspace.project_save("Vault", vault=str(vault))["id"]
    workspace.index.refresh(project)
    material = {a["title"]: a["id"] for a in workspace.store.list("artifact", project)}
    with open(vault / "growing.md", "r+b") as growing:
        growing.truncate(24 * 1024 * 1024 + 1)
    (vault / "k12.pdf").write_bytes(encrypted(b"secret"))
    result = workspace.index.refresh(project)
    assert {(f["path"], f["code"], f["artifact_id"]) for f in result["failures"]} == {
        ("growing.md", "TOO_LARGE", material["growing"]), ("k12.pdf", "ENCRYPTED", material["k12"])}
    assert {title: workspace.store.get("artifact", identity)["state"] for title, identity in material.items()} == {
        "growing": "active", "k12": "active"}

def test_changing_materials_looks_the_project_folder_over(workspace, indexed_vault, tmp_path):
    # The window has no refresh to press: adding a file to a conversation, or taking one out, looks the folder over.
    project, vault = indexed_vault
    (vault / "near" / "new.md").write_bytes(b"written while Memorive was open")
    thread = workspace.thread_create(project)
    note = tmp_path / "files" / "note.md"
    note.parent.mkdir()
    note.write_bytes(b"added to the conversation")
    workspace.call("memo.attach_files", {"thread_id": thread["id"], "paths": [str(note)]}, desktop=True)
    for future in list(workspace.futures.values()):
        future.result(timeout=60)
    sources = {a["title"]: a for a in workspace.store.list("artifact", project) if a["kind"] == "source"}
    assert set(sources) == {"near", "far", "new"}
    last = workspace.state(project)["index_refresh"]
    assert (last["status"], last["indexed"], last["failures"]) == ("PASS", 3, [])
    (vault / "near" / "new.md").unlink()
    current = workspace.store.get("thread", thread["id"])
    workspace.call("memo.material_remove", {"thread_id": thread["id"], "expected_revision": current["revision"],
                                            "artifact_ids": current["artifact_ids"]}, desktop=True)
    assert workspace.store.get("artifact", sources["new"]["id"])["state"] == "unavailable"


def _move(tmp_path):
    """The data folder copied to another place as a whole, the old one gone (a restored backup)."""
    shutil.copytree(tmp_path / "old", tmp_path / "moved")
    shutil.rmtree(tmp_path / "old")
    return ResearchWorkspace(tmp_path / "moved" / "workspace", catalog=lambda: [])


def test_an_excerpt_is_read_after_the_data_folder_moved(tmp_path):
    # Records keep absolute paths. The workspace's copy of a library file used to be looked for at the old place,
    # so no excerpt of it could be read after the data folder moved.
    opened = ResearchWorkspace(tmp_path / "old" / "workspace", catalog=lambda: [])
    material = add_paper(opened, tmp_path / "library")
    first = excerpts(opened, material["id"])[0]
    opened.close()
    moved = _move(tmp_path)
    try:
        excerpt = moved.index.read(first["id"], "default", expected_hash=material["content_hash"])
        assert excerpt["text"] == first["text"]
        assert Path(moved.index.file(excerpt["artifact_id"])).is_relative_to(moved.store.root)
    finally:
        moved.close()


@pytest.mark.parametrize("recorded", [Path, windows_io_path], ids=["plain path", "long path"])
def test_a_paper_with_a_page_layout_is_read_after_the_data_folder_moved(tmp_path, recorded):
    # The library gives its folders in the long Windows form, which shares no part with the plain path of the
    # workspace: such a layout was not found after a move.
    # The layout is in the library, outside the workspace but in the same data folder. Its recorded path used
    # to be looked up as it was, so every excerpt of such a paper failed after the data folder moved.
    from memorive.documents.processing.document_structure.bundle import build_bundle
    library = tmp_path / "old" / "library"
    library.mkdir(parents=True)
    pdf = text_pdf(library / "paper.pdf", "Samples were incubated at 37 C for 20 minutes.")
    rawmd = library / "paper.md"
    rawmd.write_text("Samples were incubated at 37 C for 20 minutes.\n", encoding="utf-8")
    build_bundle(pdf, rawmd, library / "structure", {"mode": "native"})
    opened = ResearchWorkspace(tmp_path / "old" / "workspace", catalog=lambda: [])
    material = opened.index.add_library_file(
        "default", path=recorded(rawmd), root=recorded(library), external_id="paper",
        expected_hash=sha256(rawmd.read_bytes()), title="Paper", material_layer="original",
        source_content_hash=sha256(pdf.read_bytes()), structure_bundle=recorded(library / "structure"))
    [first] = excerpts(opened, material["id"])
    places = opened.index.read(first["id"], "default").get("structure_refs")  # the read looks the layout up
    opened.close()
    moved = _move(tmp_path)
    try:
        assert moved.index.read(first["id"], "default").get("structure_refs") == places
    finally:
        moved.close()


def test_the_fields_of_a_card_are_read_after_the_data_folder_moved(tmp_path):
    # They were read at the recorded path: a card whose fields were not indexed yet dropped out of the search.
    from memorive.research.ranking.research_fields import ensure_fields
    opened = ResearchWorkspace(tmp_path / "old" / "workspace", catalog=lambda: [])
    card = add_paper(opened, tmp_path / "library", name="k12.card.json", text='{"schema_version": 5}')
    opened.close()
    moved = _move(tmp_path)
    try:
        found = ensure_fields(moved.index, {card["id"]: moved.store.get("artifact", card["id"])})
        assert (found["rejected"], found["warnings"]) == ([], [])
    finally:
        moved.close()


def test_a_recorded_path_goes_to_the_place_that_exists(tmp_path):
    # A folder of the workspace's name inside the workspace: the place below the first one exists, so the path
    # is not cut at the last one.
    opened = ResearchWorkspace(tmp_path / "workspace", catalog=lambda: [])
    try:
        inner = opened.store.root / "sub" / "workspace"
        inner.mkdir(parents=True)
        (inner / "a.md").write_text("x", encoding="utf-8")
        recorded = {"kind": "library", "path": "D:/old/workspace/sub/workspace/a.md"}
        assert opened.index.files.path(recorded) == inner / "a.md"
    finally:
        opened.close()
