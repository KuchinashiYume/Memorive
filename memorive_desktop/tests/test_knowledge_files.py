"""Knowledge and background memory kept in files (memorive/research/workspace/knowledge_files.py, DATA_FILES.md).

Every write of these kinds reaches its file before the database commits; the rows can be made again from the files
with the same revisions, states and references, the note an accepted entry made included; a stop between the file
and the commit is made good at the next start; forgetting a memory leaves its text in no line. Everything is written
in a temporary data folder.
"""
from __future__ import annotations

import errno
import hashlib
import shutil

import pytest

from memorive.platform.language import freeze
from memorive.platform.records import read_lines, read_note
from memorive.research.knowledge_feedback import research_ingest
from memorive.research.workspace.service import ResearchWorkspace

PAPER = "\n".join(f"{n:03d} Growth of strain K12 was measured every hour at 37 C in the same medium." for n in range(1, 41))


@pytest.fixture
def data_root(tmp_path):
    return tmp_path / "data"


def open_workspace(data_root, recover=False):
    return ResearchWorkspace(data_root / "workspace" / "research_workspace", catalog=lambda: [], recover=recover)


@pytest.fixture
def workspace(data_root):
    opened = open_workspace(data_root)
    yield opened
    opened.close()


def add_paper(workspace, folder):
    folder.mkdir(exist_ok=True)
    paper = folder / "k12.md"
    paper.write_bytes(PAPER.encode("utf-8"))
    return workspace.index.add_library_file(
        "default", path=paper, root=folder, external_id="k12.md",
        expected_hash=hashlib.sha256(paper.read_bytes()).hexdigest(), title="K12", material_layer="cleaned")


@pytest.fixture
def cited(workspace, tmp_path):
    row = add_paper(workspace, tmp_path / "library")
    with workspace.store.tx() as db:
        ids = [r["id"] for r in db.execute("SELECT id FROM chunks WHERE artifact_id=? ORDER BY line_start", (row["id"],))]
    return ids[:2]


def propose(workspace, evidence, **changes):
    fields = dict(project="default", title="K12 doubles at 37 C", claim="Growth doubled after 20 minutes.",
                  scope="Strain K12 in one medium.", limitations="One laboratory, three runs.", evidence_ids=evidence)
    fields.update(changes)
    return workspace.feedback.propose(**fields)


def accept(workspace, draft):
    return workspace.feedback.review(draft["id"], expected_revision=draft["revision"],
                                     proposal_hash=draft["proposal_hash"], decision="accept", confirmed=True)


def project_folder(data_root):
    [folder] = (data_root / "projects").glob("[[]P-*")
    return folder


def headers(folder):
    return {read_note(p).header["id"]: read_note(p).header for p in folder.glob("*.md")}


def everything(workspace):
    """What the files must give back: knowledge and memory, the note rows knowledge made and their excerpts."""
    rows = workspace.store.snapshot(["feedback", "memory"])
    notes = [r for r in workspace.store.snapshot(["artifact"]) if '"feedback_id"' in r[5]]
    with workspace.store.read() as db:
        chunks = sorted(tuple(r) for r in db.execute(
            f"SELECT * FROM chunks WHERE artifact_id IN ({','.join('?' * len(notes))})", [n[1] for n in notes]))
    # The note row's time of change is not kept in a file; everything else is.
    return rows, [n[:4] + n[5:] for n in notes], chunks


def a_little_of_everything(workspace, cited):
    first = accept(workspace, propose(workspace, cited))
    second = accept(workspace, propose(workspace, cited, claim="Growth doubled after 21 minutes.", predecessor=first["id"]))
    rejected = propose(workspace, cited, title="Another")
    workspace.feedback.review(rejected["id"], expected_revision=rejected["revision"], proposal_hash=rejected["proposal_hash"],
                              decision="reject", confirmed=True)
    pending = propose(workspace, cited, title="Still pending")
    built_on = accept(workspace, propose(workspace, [second["evidence_id"]], title="Built on the second"))
    kept = workspace.memory_save("Report temperatures in Celsius.")
    gone = workspace.memory_save("Use SI units.", scope="user")
    workspace.memory_forget(gone["id"], gone["revision"])
    return dict(first=first, second=second, rejected=rejected, pending=pending, built_on=built_on, kept=kept, gone=gone)


def test_an_accepted_entry_is_a_file_with_its_row(workspace, cited, data_root):
    note = accept(workspace, propose(workspace, cited))
    [(path, header)] = [(p, read_note(p).header) for p in (project_folder(data_root) / "knowledge").glob("*.md")]
    assert path.name.startswith("[K-") and path.name.endswith("] K12 doubles at 37 C.md")
    assert header["id"] == note["id"] and header["status"] == "active" and header["revision"] == note["revision"]
    assert header["basis"] == [{"ref": i} for i in sorted(cited)]
    assert header["note"] == "workspace/research_workspace/feedback_artifacts/" + note["artifact_id"] + ".md"
    assert "Growth doubled after 20 minutes." in read_note(path).body


def test_a_replaced_version_moves_to_history(workspace, cited, data_root):
    first = accept(workspace, propose(workspace, cited))
    second = accept(workspace, propose(workspace, cited, claim="Growth doubled after 21 minutes.", predecessor=first["id"]))
    folder = project_folder(data_root) / "knowledge"
    assert set(headers(folder)) == {second["id"]} and set(headers(folder / "history")) == {first["id"]}
    old = headers(folder / "history")[first["id"]]
    assert old["status"] == "retracted" and old["superseded_by"] == second["id"]
    assert headers(folder)[second["id"]]["replaces"] == first["id"]


def test_judgments_follow_both_versions_through_files_and_rebuild(workspace, cited, data_root, monkeypatch):
    times = [f"2026-12-07T00:00:0{i}+00:00" for i in range(6)]
    monkeypatch.setattr(research_ingest, "now", iter(times).__next__)

    def desktop(method, **fields):
        return workspace.call("memo." + method, fields, desktop=True)

    def approve(draft, reason):
        return desktop("feedback_review", identity=draft["id"], expected_revision=draft["revision"],
                       proposal_hash=draft["proposal_hash"], decision="accept", confirmed=True, reason=reason)

    first = desktop("propose_feedback", project="default", title="Incubation time", claim="Growth doubled in 20 minutes.",
                    scope="One medium.", limitations="One lab.", evidence_ids=cited, reason="  First reading.  ")
    accepted = approve(first, "Supported by the initial record.")
    assert approve(first, "Repeated review.") == accepted
    second = desktop("feedback_revise", identity=first["id"], expected_revision=accepted["revision"],
                     changes={"claim": "Growth doubled in 21 minutes."}, reason="The timing was corrected.")
    accepted_second = approve(second, "The correction is traceable.")
    desktop("feedback_retract", identity=second["id"], expected_revision=accepted_second["revision"],
            confirmed=True, reason="  Source withdrawn.  ")

    old_fields = {
        "reason": "First reading.",
        "proposer": {"as": "user"},
        "judgments": [
            {"decision": "accept", "by": {"as": "user"}, "at": times[1], "reason": "Supported by the initial record."},
            {"decision": "supersede", "by": {"as": "user"}, "at": times[4], "reason": None, "successor": second["id"]},
        ],
    }
    new_fields = {
        "reason": "The timing was corrected.",
        "proposer": {"as": "user"},
        "basis_version": {"id": first["id"], "proposal_hash": first["proposal_hash"]},
        "judgments": [
            {"decision": "accept", "by": {"as": "user"}, "at": times[3], "reason": "The correction is traceable."},
            {"decision": "retract", "by": {"as": "user"}, "at": times[5], "reason": "Source withdrawn."},
        ],
    }
    folder = project_folder(data_root) / "knowledge"
    old_header = headers(folder / "history")[first["id"]]
    new_header = headers(folder)[second["id"]]
    assert "basis_version" not in old_header and old_header["superseded_by"] == second["id"]
    assert old_header["status"] == new_header["status"] == "retracted"
    for expected, header in ((old_fields, old_header), (new_fields, new_header)):
        assert {k: header[k] for k in expected} == expected
        assert header["by"] == {"as": "user", "who": "user"}

    assert workspace.store.rebuild_from_files()["problems"] == []
    for identity, expected in ((first["id"], old_fields), (second["id"], new_fields)):
        row = workspace.store.get("feedback", identity)
        assert {k: row[k] for k in expected} == expected
    assert "basis_version" not in workspace.store.get("feedback", first["id"])


@pytest.mark.parametrize(("language", "limitations", "heading"), [
    ("zh-CN", "局限", "理由"), ("en-US", "Limitations", "Reason"), ("ja-JP", "限界", "理由"),
])
def test_a_knowledge_file_shows_an_optional_reason_after_limitations(workspace, cited, data_root, language,
                                                            limitations, heading):
    context = freeze({"revision": 0, "settings": {"preferences": {"language": language}}})
    without = propose(workspace, cited, reason=" ", language_context=context)
    with_reason = propose(workspace, cited, origin="external_agent",
                          proposer={"as": "agent", "client_id": "client_example", "name": "Field reader"},
                          reason="Additional context.", language_context=context)
    folder = project_folder(data_root) / "knowledge"
    files = {note.header["id"]: note for note in map(read_note, folder.glob("*.md"))}
    assert "reason" not in files[without["id"]].header and f"## {heading}" not in files[without["id"]].body
    note = files[with_reason["id"]]
    assert note.body.endswith(f"## {limitations}\n\nOne laboratory, three runs.\n\n## {heading}\n\nAdditional context.\n\n")
    assert note.header["by"] == {"as": "agent", "who": "Field reader"}


def test_memory_lines_go_to_the_project_or_the_global_file(workspace, data_root):
    project = workspace.memory_save("Report temperatures in Celsius.")
    shared = workspace.memory_save("Prefer primary sources.", scope="user")
    local = read_lines(project_folder(data_root) / "memory.jsonl").records
    common = read_lines(data_root / "global" / "memory.jsonl").records
    assert [(r["id"], r["text"], r["revision"]) for r in local] == [(project["id"], "Report temperatures in Celsius.", 1)]
    assert [(r["id"], r["scope"], r["memory_kind"]) for r in common] == [(shared["id"], "user", "preference_or_project_context")]


def test_forgetting_leaves_the_text_in_no_line(workspace, data_root):
    memory = workspace.memory_save("Report temperatures in Celsius.")
    memory = workspace.memory_save("Report temperatures in Kelvin.", memory_id=memory["id"], expected_revision=memory["revision"])
    workspace.memory_forget(memory["id"], memory["revision"])
    path = project_folder(data_root) / "memory.jsonl"
    text = path.read_text(encoding="utf-8")
    assert "Celsius" not in text and "Kelvin" not in text
    assert [r["revision"] for r in read_lines(path).records] == [1, 2, 3]
    [redaction] = read_lines(data_root / "ledger" / "redactions.jsonl").records
    assert redaction["id"] == memory["id"] and redaction["reason"] == "forgotten" and "text" not in redaction


def test_a_rebuild_from_files_gives_the_same_rows(workspace, cited):
    a_little_of_everything(workspace, cited)
    before = everything(workspace)
    report = workspace.store.rebuild_from_files()
    assert report["problems"] == [] and report["duplicates"] == []
    assert report["records"]["feedback"] == 5 and report["records"]["memory"] == 2
    assert everything(workspace) == before


def test_a_lost_database_comes_back_with_the_notes_knowledge_made(data_root, cited, workspace, tmp_path):
    made = a_little_of_everything(workspace, cited)
    before = everything(workspace)
    workspace.close()
    for path in (data_root / "workspace" / "research_workspace").glob("research_workspace_v1.sqlite3*"):
        path.unlink()
    again = open_workspace(data_root, recover=True)
    try:
        assert again.store.get("feedback", made["first"]["id"])["state"] == "retracted"
        rows, notes, chunks = everything(again)
        assert rows == before[0] and notes == before[1]
        assert set(chunks) <= set(before[2]) and len(chunks) == len(before[1])
        # The paper the notes cite is not kept in these files: once it is read in again, the notes are evidence again.
        add_paper(again, tmp_path / "library")
        assert again.index.read(made["second"]["evidence_id"], "default")["artifact_id"] == made["second"]["artifact_id"]
        assert again.store.get("feedback", made["built_on"]["id"])["parents"][0]["id"] == made["second"]["evidence_id"]
    finally:
        again.close()


def stop_before_the_commit(workspace, monkeypatch):
    """The process ends after the files, before the database commits: nothing runs after that, the putting back
    of a failed write included."""
    import contextlib
    import memorive.platform.records.lines as lines
    write = workspace.store.files.write_files

    def written_then_stopped(entries, db=None, **options):
        write(entries, db, **options)
        raise KeyboardInterrupt

    monkeypatch.setattr(lines, "undo_on_error", contextlib.nullcontext)
    monkeypatch.setattr(workspace.store.files, "write_files", written_then_stopped)


def test_a_stop_after_the_files_is_made_good_at_the_next_start(data_root, cited, workspace, monkeypatch):
    draft = propose(workspace, cited)
    memory = workspace.memory_save("Report temperatures in Celsius.")
    stop_before_the_commit(workspace, monkeypatch)
    with pytest.raises(KeyboardInterrupt):
        accept(workspace, draft)
    with pytest.raises(KeyboardInterrupt):
        workspace.memory_forget(memory["id"], memory["revision"])
    assert workspace.store.get("feedback", draft["id"])["state"] == "review_pending"
    assert workspace.store.get("memory", memory["id"])["active"]
    monkeypatch.undo()
    workspace.close()
    again = open_workspace(data_root, recover=True)
    try:
        row = again.store.get("feedback", draft["id"])
        assert row["state"] == "active" and row["revision"] == draft["revision"] + 1
        assert again.store.get("artifact", row["artifact_id"])["state"] == "active"
        assert again.index.read(row["evidence_id"], "default")["artifact_id"] == row["artifact_id"]
        forgotten = again.store.get("memory", memory["id"])
        assert not forgotten["active"] and forgotten["text"] == "" and forgotten["revision"] == memory["revision"] + 1
        assert "Celsius" not in (project_folder(data_root) / "memory.jsonl").read_text(encoding="utf-8")
        assert again.files_report["problems"] == []
    finally:
        again.close()


def test_a_full_disk_leaves_the_database_and_the_old_file(workspace, cited, data_root, monkeypatch):
    first = accept(workspace, propose(workspace, cited))
    draft = propose(workspace, cited, claim="Growth doubled after 21 minutes.", predecessor=first["id"])
    folder = project_folder(data_root) / "knowledge"
    before = {p.name: p.read_bytes() for p in folder.glob("*.md")}
    rows = workspace.store.snapshot(["feedback"])

    def full(*args, **kwargs):
        raise OSError(errno.ENOSPC, "No space left on device")

    import memorive.platform.records.notes as notes
    monkeypatch.setattr(notes, "write_atomic", full)
    with pytest.raises(OSError):
        accept(workspace, draft)
    assert workspace.store.snapshot(["feedback"]) == rows
    assert {p.name: p.read_bytes() for p in folder.glob("*.md")} == before
    assert not list((folder / "history").glob("*")) if (folder / "history").exists() else True
    assert not list(folder.glob(".*.tmp"))


def test_rows_from_before_files_are_written_once(data_root, workspace, cited):
    a_little_of_everything(workspace, cited)
    before = everything(workspace)
    workspace.close()
    # As before the update: the rows are there, their files are not.
    for name in ("projects", "global", "index"):
        shutil.rmtree(data_root / name)
    for _ in range(2):
        open_workspace(data_root, recover=True).close()
    again = open_workspace(data_root)
    try:
        assert len(list((project_folder(data_root) / "knowledge").rglob("*.md"))) == 5
        lines = [r["id"] for r in read_lines(project_folder(data_root) / "memory.jsonl").records]
        lines += [r["id"] for r in read_lines(data_root / "global" / "memory.jsonl").records]
        assert len(lines) == len(set(lines)) == 2
        assert "Use SI units." not in (data_root / "global" / "memory.jsonl").read_text(encoding="utf-8")
        again.store.rebuild_from_files()
        assert everything(again) == before
    finally:
        again.close()


def test_a_cut_off_line_is_reported_and_the_rest_stays(data_root, workspace):
    memory = workspace.memory_save("Report temperatures in Celsius.")
    path = project_folder(data_root) / "memory.jsonl"
    with path.open("ab") as stream:
        stream.write(b'{"id":"mem_half","kind":"mem')
    workspace.close()
    opened = open_workspace(data_root, recover=True)
    try:
        assert any(p.startswith("LINE_CUT_OFF") for p in opened.files_report["problems"])
        assert opened.store.get("memory", "mem_half") is None
        assert opened.store.get("memory", memory["id"])["text"] == "Report temperatures in Celsius."
        later = opened.memory_save("Use SI units.")
        assert [r["id"] for r in read_lines(path).records] == [memory["id"], later["id"]]
    finally:
        opened.close()


def test_a_damaged_entry_file_is_named(data_root, workspace, cited):
    first = accept(workspace, propose(workspace, cited))
    other = propose(workspace, cited, title="Still pending")
    damaged = next(p for p in (project_folder(data_root) / "knowledge").glob("*.md") if read_note(p).header["id"] == other["id"])
    damaged.write_text("---\nid: broken\n", encoding="utf-8")
    scan = workspace.store.files.scan()
    assert any(p.endswith(damaged.name) for p in scan.problems)
    assert ("feedback", first["id"]) in scan.entries


def test_a_revision_whose_second_file_fails_leaves_one_accepted_version(data_root, workspace, cited, monkeypatch):
    first = accept(workspace, propose(workspace, cited))
    draft = propose(workspace, cited, claim="Growth doubled after 21 minutes.", predecessor=first["id"])
    folder = project_folder(data_root) / "knowledge"
    before = {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob("*.md")}
    kind = workspace.store.files.kinds["feedback"]
    original = kind.write
    calls = []

    def second_fails(files, entry):
        calls.append(entry.id)
        if len(calls) == 2:  # the new version is written, the old one cannot be
            raise OSError(errno.ENOSPC, "No space left on device")
        return original(files, entry)

    monkeypatch.setattr(kind, "write", second_fails)
    with pytest.raises(OSError):
        accept(workspace, draft)
    monkeypatch.undo()
    assert calls == [draft["id"], first["id"]]
    assert {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob("*.md")} == before
    workspace.close()
    again = open_workspace(data_root, recover=True)
    try:
        assert [r["id"] for r in again.store.list("feedback") if r["state"] == "active"] == [first["id"]]
        assert again.store.get("feedback", draft["id"])["state"] == "review_pending"
    finally:
        again.close()


def test_forgetting_works_when_the_file_ends_in_a_cut_off_line(data_root, workspace):
    memory = workspace.memory_save("Report temperatures in Celsius.")
    path = project_folder(data_root) / "memory.jsonl"
    with path.open("ab") as stream:
        stream.write(b'{"id":"mem_half","kind":"mem')
    workspace.memory_forget(memory["id"], memory["revision"])
    assert "Celsius" not in path.read_text(encoding="utf-8")
    assert not workspace.store.get("memory", memory["id"])["active"]


@pytest.mark.parametrize("stop_after", [1, 2])
def test_a_stop_in_the_middle_of_forgetting_leaves_the_memory_or_its_forgetting(data_root, workspace, monkeypatch, stop_after):
    import contextlib
    import memorive.platform.records.lines as lines
    import memorive.research.workspace.knowledge_files as knowledge_files
    memory = workspace.memory_save("Report temperatures in Celsius.")
    writes = []

    def counted(write):
        def written_then_maybe_stopped(*args, **options):
            write(*args, **options)
            writes.append(args[0])
            if len(writes) == stop_after:
                raise KeyboardInterrupt  # the process ends here: nothing after it runs, no putting back either
        return written_then_maybe_stopped

    monkeypatch.setattr(lines, "undo_on_error", contextlib.nullcontext)
    monkeypatch.setattr(lines, "write_atomic", counted(lines.write_atomic))
    monkeypatch.setattr(knowledge_files, "append", counted(knowledge_files.append))
    with pytest.raises(KeyboardInterrupt):
        workspace.memory_forget(memory["id"], memory["revision"])
    monkeypatch.undo()
    workspace.close()
    for rebuild in (False, True):
        again = open_workspace(data_root, recover=True)
        try:
            if rebuild:
                again.store.rebuild_from_files()
            row = again.store.get("memory", memory["id"])
            assert (row["active"], row["text"]) in {(True, "Report temperatures in Celsius."), (False, "")}
        finally:
            again.close()


def test_a_deleted_memory_stays_deleted_after_a_start_and_a_rebuild(data_root, workspace):
    kept = workspace.memory_save("Report temperatures in Celsius.")
    gone = workspace.memory_save("Use SI units.")
    with workspace.store.tx() as db:
        workspace.store.delete("memory", gone["id"], db)
    path = project_folder(data_root) / "memory.jsonl"
    assert "Use SI units." not in path.read_text(encoding="utf-8")
    assert read_lines(path).records[-1]["deleted"] is True
    workspace.close()
    again = open_workspace(data_root, recover=True)
    try:
        assert again.store.get("memory", gone["id"]) is None
        again.store.rebuild_from_files()
        assert again.store.get("memory", gone["id"]) is None
        assert again.store.get("memory", kept["id"])["text"] == "Report temperatures in Celsius."
    finally:
        again.close()


def test_the_catalog_shows_status_basis_and_replaces_as_the_knowledge_files_do(workspace, cited):
    first = accept(workspace, propose(workspace, cited))
    second = accept(workspace, propose(workspace, cited, claim="Growth doubled after 21 minutes.", predecessor=first["id"]))
    catalog = workspace.store.files.catalog

    def shown():
        status = {r["id"]: r["status"] for i in (first["id"], second["id"]) for r in catalog.find(i) if r["kind"] == "feedback"}
        with catalog.tx() as db:
            relations = sorted(tuple(r) for r in db.execute(
                "SELECT relation, ref_id FROM refs WHERE id=? ORDER BY relation, ref_id", (second["id"],)))
        return status, relations

    expected = ({first["id"]: "retracted", second["id"]: "active"},
                sorted([("basis", i) for i in cited] + [("replaces", first["id"])]))
    assert shown() == expected
    assert second["id"] in {r["id"] for r in catalog.resting_on(cited[0])}
    workspace.store.rebuild_from_files()
    assert shown() == expected
