"""Research conversations and their answers kept in files (memorive/research/workspace/chat_files.py, DATA_FILES.md).

A conversation lies in projects/[P-…]/chats/[C-…] <title>/: its messages, its archive state, every saved version of
its answers and its other records. The rows can be made again from these files with the same revisions, the
archive state included; forgetting a conversation takes its files away and it does not come back; a temporary
conversation leaves no files. Everything is written in a temporary data folder.
"""
from __future__ import annotations

import copy

import pytest

from memorive.platform.records import read_lines, read_note
from memorive.research.workspace.service import ResearchWorkspace

RECEIPT = {"status": "PASS", "behavior_sha256": "b" * 64, "token_usage": {"input_tokens": 5}}
PROFILE = {"profile_ref": "api:chat", "eligible": True, "profile_kind": "API", "binding_hash": "h1", "model_name": "model-a"}
KINDS = ["thread", "answer_save", "answer_history", "answer_review", "answer_feedback"]


class _Model:
    def __call__(self, *, response_schema=None, **kwargs):
        if "missing" in ((response_schema or {}).get("properties") or {}):
            response = {"missing": "A paper on growth at two temperatures.", "background": ""}
        else:
            response = {"answer": "Growth doubled.", "citations": []}
        return {"response": response, "execution_receipt": RECEIPT, "model_name": "model-a"}


@pytest.fixture
def data_root(tmp_path):
    return tmp_path / "data"


def open_workspace(data_root, recover=False):
    return ResearchWorkspace(data_root / "workspace" / "research_workspace", catalog=lambda: [dict(PROFILE)],
                             model=_Model(), recover=recover)


@pytest.fixture
def ws(data_root):
    opened = open_workspace(data_root)
    yield opened
    opened.close()


def conversation(ws, title="Growth at 37 C", temporary=False):
    thread = ws.thread_create(title=title, temporary=temporary)
    ws.attachments.configure(thread["id"], thread["revision"], {"profile_ref": "api:chat"})
    return thread["id"]


def ask(ws, thread_id, question="What changed in the results?", request_id="request-0001"):
    job = ws.ask(thread_id, question, request_id)
    for future in list(ws.futures.values()):
        future.result(timeout=60)
    assert ws.job_status(job["id"])["status"] == "COMPLETE"
    return [m for m in ws.thread_get(thread_id)["messages"] if m["role"] == "assistant"][-1]


def chat_folders(data_root):
    return sorted((data_root / "projects").glob("*/chats/*/"))


def rows(ws):
    """What the files must give back: the conversations, their records and their archive state."""
    with ws.store.read() as db:
        access = sorted(tuple(r) for r in db.execute("SELECT * FROM conversation_access"))
    return ws.store.snapshot(KINDS), access


def a_conversation_with_versions(ws):
    thread_id = conversation(ws)
    answer = ask(ws, thread_id)
    ask(ws, thread_id, "And at 30 C?", "request-0002")
    history = ws.saves.history(thread_id, answer["id"])
    latest = history["versions"][-1]["version_id"]
    ws.saves.save(thread_id, answer["id"], "Growth doubled after 20 minutes.", latest)
    return thread_id, answer


def test_a_conversation_is_a_folder_with_its_messages_and_versions(ws, data_root):
    thread_id, answer = a_conversation_with_versions(ws)
    [folder] = chat_folders(data_root)
    assert folder.name.startswith("[C-") and folder.name.endswith("] Growth at 37 C")  # the title when it was made
    lines = read_lines(folder / "messages.jsonl")
    assert lines.problems == []
    kinds = {r["kind"] for r in lines.records}
    assert kinds == {"chat", "message", "chat_state"}
    messages = {r["id"] for r in lines.records if r["kind"] == "message"}
    assert messages == {m["id"] for m in ws.thread_get(thread_id)["messages"]}
    versions = sorted((folder / "answers").glob("*.md"))
    assert [p.name.split("] ")[1] for p in versions if read_note(p).header["record"]["answer_id"] == answer["id"]] == ["v1.md", "v2.md"]
    assert read_note(versions[-1]).body == "Growth doubled after 20 minutes.\n" or any(
        read_note(p).body == "Growth doubled after 20 minutes.\n" for p in versions)


def test_only_changed_lines_are_appended(ws, data_root):
    thread_id = conversation(ws)
    ask(ws, thread_id)
    [folder] = chat_folders(data_root)
    before = len(read_lines(folder / "messages.jsonl").records)
    thread = ws.store.get("thread", thread_id)
    ws.conversations.update(thread_id, thread["revision"], {"title": "Renamed"})
    after = read_lines(folder / "messages.jsonl").records
    assert len(after) - before <= 2  # the conversation's own line, and its state if that changed
    assert chat_folders(data_root) == [folder]  # named once: a rename changes the line, not the folder


def test_a_rebuild_from_files_gives_the_same_rows(ws):
    thread_id, _ = a_conversation_with_versions(ws)
    other = conversation(ws, "Archived one")
    ask(ws, other, request_id="request-0003")
    thread = ws.store.get("thread", other)
    ws.conversations.update(other, thread["revision"], {"archived": True})
    before = rows(ws)
    report = ws.store.rebuild_from_files()
    assert report["problems"] == [] and report["duplicates"] == []
    assert rows(ws) == before
    assert ws.thread_get(other)["archived"] is True


def test_a_lost_database_comes_back_from_the_files(data_root, ws):
    thread_id, answer = a_conversation_with_versions(ws)
    thread = ws.store.get("thread", thread_id)
    ws.conversations.update(thread_id, thread["revision"], {"archived": True})
    title = ws.thread_get(thread_id)["title"]
    before = rows(ws)
    ws.close()
    for path in (data_root / "workspace" / "research_workspace").glob("research_workspace_v1.sqlite3*"):
        path.unlink()
    again = open_workspace(data_root, recover=True)
    try:
        assert rows(again)[0] == before[0]
        restored = again.thread_get(thread_id)
        assert restored["archived"] is True and restored["title"] == title
        listed = {archived: [t["id"] for t in again.conversations.page(archived=archived)["threads"]] for archived in (False, True)}
        assert thread_id in listed[True] and thread_id not in listed[False]  # the lists say what the conversation says
        assert [v["number"] for v in again.saves.history(thread_id, answer["id"])["versions"]] == [1, 2]
    finally:
        again.close()


def test_a_forgotten_conversation_leaves_no_text_and_does_not_come_back(data_root, ws):
    thread_id, _ = a_conversation_with_versions(ws)
    kept = conversation(ws, "Kept")
    ask(ws, kept, "Something else entirely?", request_id="request-0003")
    thread = ws.store.get("thread", thread_id)
    ws.thread_forget(thread_id, thread["revision"])
    folders = chat_folders(data_root)
    assert [f.name.endswith("] Kept") for f in folders] == [True]
    # The other conversation's answer keeps the questions it was asked with as its context (the database does too),
    # so only that conversation's folder may still hold them; no file of the forgotten one is left.
    holding = [p.relative_to(data_root).as_posix() for p in data_root.rglob("*")
               if p.is_file() and "sqlite3" not in p.name and folders[0] not in p.parents
               and any(t in p.read_bytes().decode("utf-8", "replace")
                       for t in ("Growth doubled after 20 minutes.", "What changed in the results?"))]
    assert holding == []
    assert "Growth doubled after 20 minutes." not in (folders[0] / "messages.jsonl").read_text(encoding="utf-8")
    ledger = read_lines(data_root / "ledger" / "redactions.jsonl").records
    assert {r["of_kind"] for r in ledger if r["id"] == thread_id} == {"thread"}
    assert all("text" not in r for r in ledger)
    ws.close()
    for _ in range(2):
        again = open_workspace(data_root, recover=True)
        try:
            assert again.store.get("thread", thread_id) is None
            assert not [r for r in again.store.list("answer_save") if r["thread_id"] == thread_id]
            again.store.rebuild_from_files()
            assert again.store.get("thread", thread_id) is None and again.store.get("thread", kept)
        finally:
            again.close()
    # Even with the database lost, the forgotten conversation stays forgotten.
    for path in (data_root / "workspace" / "research_workspace").glob("research_workspace_v1.sqlite3*"):
        path.unlink()
    again = open_workspace(data_root, recover=True)
    try:
        assert again.store.get("thread", thread_id) is None and again.store.get("thread", kept)
    finally:
        again.close()


def test_a_temporary_conversation_leaves_no_files(data_root, ws):
    thread_id = conversation(ws, "Just trying", temporary=True)
    answer = ask(ws, thread_id)
    history = ws.saves.history(thread_id, answer["id"])
    ws.saves.save(thread_id, answer["id"], "Edited in a temporary chat.", history["versions"][-1]["version_id"])
    assert chat_folders(data_root) == []
    text = "".join(p.read_text(encoding="utf-8") for p in (data_root / "projects").rglob("*") if p.is_file())
    assert "Edited in a temporary chat." not in text
    assert ws.store.bring_up_to_files()["exported"] == []


def test_a_stop_after_the_files_is_made_good_at_the_next_start(data_root, ws, monkeypatch):
    import contextlib
    import memorive.platform.records.lines as lines
    thread_id, answer = a_conversation_with_versions(ws)
    history = ws.saves.history(thread_id, answer["id"])
    write = ws.store.files.write_files

    def written_then_stopped(entries, db=None, **options):
        write(entries, db, **options)
        raise KeyboardInterrupt  # the process ends after the files, before the database commits

    monkeypatch.setattr(lines, "undo_on_error", contextlib.nullcontext)
    monkeypatch.setattr(ws.store.files, "write_files", written_then_stopped)
    with pytest.raises(KeyboardInterrupt):
        ws.saves.save(thread_id, answer["id"], "A third version.", history["versions"][-1]["version_id"])
    monkeypatch.undo()
    assert len(ws.saves.history(thread_id, answer["id"])["versions"]) == 2
    ws.close()
    again = open_workspace(data_root, recover=True)
    try:
        versions = again.saves.history(thread_id, answer["id"])["versions"]
        assert [v["number"] for v in versions] == [1, 2, 3]
        message = next(m for m in again.thread_get(thread_id)["messages"] if m["id"] == answer["id"])
        assert message["text"] == "A third version."
    finally:
        again.close()


def test_archiving_stopped_before_the_commit_is_made_good_at_the_next_start(data_root, ws, monkeypatch):
    import contextlib
    import memorive.platform.records.lines as lines
    thread_id, _answer = a_conversation_with_versions(ws)
    thread = ws.store.get("thread", thread_id)
    write = ws.store.files.write_files

    def written_then_stopped(entries, db=None, **options):
        write(entries, db, **options)
        raise KeyboardInterrupt  # the process ends after the files, before the database commits

    monkeypatch.setattr(lines, "undo_on_error", contextlib.nullcontext)
    monkeypatch.setattr(ws.store.files, "write_files", written_then_stopped)
    with pytest.raises(KeyboardInterrupt):
        ws.conversations.update(thread_id, thread["revision"], {"archived": True})
    monkeypatch.undo()
    assert not ws.thread_get(thread_id).get("archived")
    ws.close()
    again = open_workspace(data_root, recover=True)
    try:
        assert again.thread_get(thread_id)["archived"] is True
        assert thread_id in [t["id"] for t in again.conversations.page(archived=True)["threads"]]
    finally:
        again.close()


def test_rows_from_before_files_are_written_once(data_root, ws):
    import shutil
    a_conversation_with_versions(ws)
    before = rows(ws)
    ws.close()
    for name in ("projects", "index"):
        shutil.rmtree(data_root / name)
    for _ in range(2):
        open_workspace(data_root, recover=True).close()
    again = open_workspace(data_root)
    try:
        assert len(chat_folders(data_root)) == 1
        again.store.rebuild_from_files()
        assert rows(again) == before
    finally:
        again.close()



def test_the_other_records_of_a_conversation_rebuild_too(ws, data_root):
    thread_id = conversation(ws)
    answer = ask(ws, thread_id)
    with ws.store.tx() as db:
        ws.store.put("answer_review", "research-r1", "default", {"thread_id": thread_id, "answer_id": answer["id"],
                     "reviews": [{"claim": "Growth doubled.", "status": "SUPPORTED"}]}, db=db)
        ws.store.put("answer_history", f"{thread_id}-{answer['id']}-v1", "default",
                     {"thread_id": thread_id, "answer_id": answer["id"], "message": dict(answer), "saved_at": "2026-11-28T10:00:00+00:00"}, db=db)
        ws.store.put("answer_feedback", answer["id"], "default", {"thread_id": thread_id, "answer_id": answer["id"],
                     "feedback_id": "fb_x", "job_id": "job_x"}, db=db)
    [folder] = chat_folders(data_root)
    assert {p.name for p in folder.glob("answer_*.jsonl")} == {"answer_review.jsonl", "answer_history.jsonl", "answer_feedback.jsonl"}
    before = rows(ws)
    ws.store.rebuild_from_files()
    assert rows(ws) == before
    ws.thread_forget(thread_id, ws.store.get("thread", thread_id)["revision"])
    assert chat_folders(data_root) == []
    for kind in ("answer_review", "answer_history", "answer_feedback"):
        assert ws.store.list(kind) == []
    ws.store.rebuild_from_files()
    for kind in ("answer_review", "answer_history", "answer_feedback", "thread"):
        assert ws.store.list(kind) == []


def test_two_answers_whose_labels_collide_keep_their_own_version_files(ws, data_root):
    from memorive.platform.records import label
    thread_id = conversation(ws)
    ask(ws, thread_id)
    first, second, seen = None, None, {}
    for n in range(100000):  # two answer ids with the same four-character label
        identity = f"msg_collide{n}"
        tag = label("A", identity)
        if tag in seen:
            first, second = seen[tag], identity
            break
        seen[tag] = identity
    with ws.store.tx() as db:
        for answer_id in (first, second):
            for number in (1, 2):
                ws.store.put("answer_save", f"{thread_id}-{answer_id}-s{number}", "default", {
                    "thread_id": thread_id, "answer_id": answer_id, "number": number, "text": f"{answer_id} v{number}",
                    "citations": [], "version_id": f"{thread_id}-{answer_id}-s{number}"}, expected=0, db=db)
    [folder] = chat_folders(data_root)
    texts = sorted(read_note(p).body for p in (folder / "answers").glob("*.md"))
    assert texts == sorted(f"{a} v{n}\n" for a in (first, second) for n in (1, 2))
    tags = {read_note(p).header["record"]["answer_id"]: p.name.split("]")[0] for p in (folder / "answers").glob("*.md")}
    assert len({tags[first], tags[second]}) == 2
    before = rows(ws)
    ws.store.rebuild_from_files()
    assert rows(ws) == before


def test_a_forgotten_conversation_leaves_the_copy_kept_aside_too(data_root, ws):
    import shutil
    import sqlite3
    thread_id, _ = a_conversation_with_versions(ws)
    kept = conversation(ws, "Kept")
    ask(ws, kept, "Something else entirely?", request_id="request-0003")
    ws.close()
    # As after the update: the rows were there before their files; the first start keeps a copy aside, then exports.
    for name in ("projects", "index"):
        shutil.rmtree(data_root / name)
    again = open_workspace(data_root, recover=True)
    try:
        backup = again.store.root / again.store.BACKUP_NAME
        assert backup.exists()
        again.thread_forget(thread_id, again.store.get("thread", thread_id)["revision"])
    finally:
        again.close()
    copy = sqlite3.connect(backup)
    try:
        tables = [r[0] for r in copy.execute("SELECT name FROM sqlite_master WHERE type='table'")]
        holding = []
        for table in tables:
            columns = [r[1] for r in copy.execute(f"PRAGMA table_info({table})")]
            for column in columns:
                found = copy.execute(f"SELECT count(*) FROM {table} WHERE CAST({column} AS TEXT) LIKE ?",
                                     ("%Growth doubled after 20 minutes.%",)).fetchone()[0]
                if found:
                    holding.append(table + "." + column)
        assert holding == []
        assert copy.execute("SELECT count(*) FROM conversation_catalog WHERE id=?", (thread_id,)).fetchone()[0] == 0
        assert copy.execute("SELECT count(*) FROM objects WHERE kind='thread' AND id=?", (kept,)).fetchone()[0] == 1
    finally:
        copy.close()
