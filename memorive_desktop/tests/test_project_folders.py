"""A project bound to a folder of the user's own (research/workspace/project_folders.py, DATA_FILES.md).

Memo writes .memorive/project.json and a part of AGENTS.md (and of CLAUDE.md where there is one) between two
marker lines, only what the preview showed, nothing outside those lines, and no local path into a file a
repository would carry.
"""
from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess

import pytest

from memorive.platform.records import lines
from memorive.research.workspace import project_folders
from memorive.research.workspace.project_folders import BEGIN, END, ProjectFolders, start_following
from memorive.research.workspace.work_files import INBOX_START
from memorive.research.workspace.service import ResearchWorkspace
from memorive.research.workspace.work_memory import WorkMemory

CLAUDE = {"client_id": "dev_claude", "name": "Claude"}


@pytest.fixture
def ws(tmp_path):
    made = ResearchWorkspace(tmp_path / "data" / "workspace" / "research_workspace", recover=True)
    yield made
    made.close()


@pytest.fixture
def repo(tmp_path):
    folder = tmp_path / "code" / "my repo"
    folder.mkdir(parents=True)
    return folder


def _bind(ws, folder, action="bind"):
    folders = ProjectFolders(ws)
    shown = folders.preview("default", str(folder), action)
    return shown, folders.apply("default", str(folder), action, shown["token"])


def _memory(ws):
    (found,) = [p for p in (ws.store.files.root / "projects").iterdir() if (p / "project.json").is_file()]
    return found


def test_binding_writes_the_link_and_a_part_of_agents_md_that_names_no_local_path(ws, repo, tmp_path):
    shown, done = _bind(ws, repo)

    assert [c["role"] for c in shown["changes"]] == ["git_ignore", "link", "agents"]
    assert done["status"] == "BOUND"
    assert (repo / ".memorive" / ".gitignore").read_bytes() == b"*\n"
    link = json.loads((repo / ".memorive" / "project.json").read_text(encoding="utf-8"))
    assert link["project"] == "default" and link["memory_folder"] == str(_memory(ws))
    for page in ("state", "conventions", "inbox"):  # a project with no work yet gets the pages it points to
        assert link[page].startswith(str(_memory(ws))) and Path(link[page]).is_file()
    agents = (repo / "AGENTS.md").read_text(encoding="utf-8")
    assert agents.startswith(BEGIN) and agents.rstrip().endswith(END)
    assert str(tmp_path) not in agents and "\\" not in agents
    assert not (repo / "CLAUDE.md").exists()  # Claude Code reads AGENTS.md while there is no CLAUDE.md
    assert ws.store.get("project", "default")["folders"][0]["path"] == str(repo.resolve())
    assert "folders" in json.loads((_memory(ws) / "project.json").read_text(encoding="utf-8"))


def test_the_users_text_stays_as_it_was_with_its_line_ends(ws, repo):
    mine = b"\xef\xbb\xbf# Our rules\r\n\r\nRun the tests before you push.\r\n"
    (repo / "AGENTS.md").write_bytes(mine)

    _bind(ws, repo)
    written = (repo / "AGENTS.md").read_bytes()
    assert written.startswith(mine) and b"\r\n" + END.encode() + b"\r\n" in written
    assert b"\n" not in written.replace(b"\r\n", b"")

    again = ProjectFolders(ws).preview("default", str(repo))
    assert again["changes"] == [] and again["bound"] is True

    _bind(ws, repo, "unbind")
    assert (repo / "AGENTS.md").read_bytes() == mine
    assert not (repo / ".memorive").exists()
    assert "folders" not in ws.store.get("project", "default")


def test_a_folder_with_claude_md_gets_the_part_there_too_with_an_import(ws, repo):
    (repo / "CLAUDE.md").write_text("Use pnpm.\n", encoding="utf-8")

    shown, _done = _bind(ws, repo)

    assert sorted(c["role"] for c in shown["changes"]) == ["agents", "claude", "git_ignore", "link"]
    claude = (repo / "CLAUDE.md").read_text(encoding="utf-8")
    assert claude.startswith("Use pnpm.\n\n" + BEGIN) and "\n@.memorive/project.json\n" in claude
    assert "@" not in (repo / "AGENTS.md").read_text(encoding="utf-8")


def test_claude_md_that_imports_agents_md_is_left_alone(ws, repo):
    (repo / "CLAUDE.md").write_text("@AGENTS.md\n", encoding="utf-8")
    _bind(ws, repo)
    assert (repo / "CLAUDE.md").read_text(encoding="utf-8") == "@AGENTS.md\n"
    assert BEGIN in (repo / "AGENTS.md").read_text(encoding="utf-8")


@pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed")
def test_in_a_git_repository_the_link_stays_out_of_git(ws, repo):
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    exclude = (repo / ".git" / "info" / "exclude").read_bytes()
    inner = repo / "paper"
    inner.mkdir()

    _bind(ws, inner)

    assert (repo / ".git" / "info" / "exclude").read_bytes() == exclude  # nothing of memo's in the repository's own files
    ignored = subprocess.run(["git", "-C", str(repo), "check-ignore", "paper/.memorive/project.json"], capture_output=True, text=True)
    assert ignored.returncode == 0
    status = subprocess.run(["git", "-C", str(repo), "status", "--porcelain", "-uall"], capture_output=True, text=True).stdout
    assert status.split() == ["??", "paper/AGENTS.md"]


def test_a_file_changed_after_the_preview_is_not_written(ws, repo):
    folders = ProjectFolders(ws)
    shown = folders.preview("default", str(repo))
    (repo / "AGENTS.md").write_text("Written meanwhile.\n", encoding="utf-8")

    with pytest.raises(ValueError, match="PROJECT_FOLDER_CHANGED"):
        folders.apply("default", str(repo), "bind", shown["token"])
    assert (repo / "AGENTS.md").read_text(encoding="utf-8") == "Written meanwhile.\n"
    assert not (repo / ".memorive").exists() and "folders" not in ws.store.get("project", "default")


def test_a_marker_line_the_user_changed_is_not_guessed(ws, repo):
    (repo / "AGENTS.md").write_text("Mine\n\n" + BEGIN + "\nold part, its end line deleted\n", encoding="utf-8")
    with pytest.raises(ValueError, match="PROJECT_FOLDER_MARKERS_BROKEN"):
        ProjectFolders(ws).preview("default", str(repo))


def test_a_write_that_fails_puts_back_what_was_written(ws, repo, monkeypatch):
    (repo / "AGENTS.md").write_text("Mine\n", encoding="utf-8")
    before = ws.store.snapshot(["project"])
    real = lines.write_atomic

    def full(path, data, **kw):
        if path.name == "AGENTS.md":
            raise OSError(28, "No space left on device")
        return real(path, data, **kw)

    monkeypatch.setattr(project_folders, "write_atomic", full)
    with pytest.raises(OSError):
        _bind(ws, repo)
    assert not (repo / ".memorive" / "project.json").exists()
    assert (repo / "AGENTS.md").read_text(encoding="utf-8") == "Mine\n"
    assert ws.store.snapshot(["project"]) == before


def test_a_folder_bound_to_another_project_or_in_the_data_folder_is_refused(ws, repo, tmp_path):
    (repo / ".memorive").mkdir()
    (repo / ".memorive" / "project.json").write_text(json.dumps({"project": "project_other"}), encoding="utf-8")
    with pytest.raises(ValueError, match="PROJECT_FOLDER_BOUND_ELSEWHERE"):
        ProjectFolders(ws).preview("default", str(repo))
    with pytest.raises(ValueError, match="PROJECT_FOLDER_IN_DATA"):
        ProjectFolders(ws).preview("default", str(_memory(ws)))


def test_a_folder_that_is_gone_can_still_be_unbound(ws, repo):
    _bind(ws, repo)
    shutil.rmtree(repo)
    shown, done = _bind(ws, repo, "unbind")
    assert shown["changes"] == [] and done["status"] == "UNBOUND"
    assert "folders" not in ws.store.get("project", "default")


def test_a_rename_and_a_rebuild_keep_the_folders(ws, repo):
    _bind(ws, repo)
    row = ws.store.get("project", "default")
    ws.project_save("Renamed", project="default", expected_revision=row["revision"])
    assert ws.store.get("project", "default")["folders"][0]["path"] == str(repo.resolve())

    ws.store.rebuild_from_files()
    assert ws.store.get("project", "default")["folders"][0]["path"] == str(repo.resolve())


def test_the_pages_the_link_names_are_those_work_memory_writes(ws, repo):
    _bind(ws, repo)
    WorkMemory(ws).update("default", CLAUDE, name="Last reply missing", next_step="Compare the recordings")
    link = json.loads((repo / ".memorive" / "project.json").read_text(encoding="utf-8"))
    state = open(link["state"], encoding="utf-8").read()
    assert "Last reply missing" in state and "Next: Compare the recordings" in state


@pytest.mark.parametrize("mine", [b"# Rules\nUse pnpm.\r\n", b"Rules\n\n\n", b"\xef\xbb\xbfA\r\nB\r\n"])
def test_bind_and_unbind_give_the_users_bytes_back(ws, repo, mine):
    (repo / "AGENTS.md").write_bytes(mine)  # mixed line ends, trailing blank lines, BOM and CRLF
    _bind(ws, repo)
    written = (repo / "AGENTS.md").read_bytes()
    assert written.startswith(mine)  # nothing of the user's text changed, its line ends neither
    _bind(ws, repo, "unbind")
    assert (repo / "AGENTS.md").read_bytes() == mine


def test_an_agents_md_memo_made_goes_with_the_unbind(ws, repo):
    _bind(ws, repo)
    assert (repo / "AGENTS.md").is_file()
    _bind(ws, repo, "unbind")
    assert not (repo / "AGENTS.md").exists() and not (repo / ".memorive").exists()


def test_a_claude_md_above_the_folder_makes_memo_write_one_in_it(ws, repo):
    (repo / "CLAUDE.md").write_text("Repository rules.\n", encoding="utf-8")  # turns AGENTS.md off below it too
    inner = repo / "paper"
    inner.mkdir()

    shown, _done = _bind(ws, inner)

    assert sorted(c["role"] for c in shown["changes"]) == ["agents", "claude", "git_ignore", "link"]
    claude = (inner / "CLAUDE.md").read_text(encoding="utf-8")
    assert claude.startswith(BEGIN) and "\n@.memorive/project.json\n" in claude
    assert (repo / "CLAUDE.md").read_text(encoding="utf-8") == "Repository rules.\n"
    _bind(ws, inner, "unbind")
    assert not (inner / "CLAUDE.md").exists()


def test_a_claude_md_that_is_a_checked_out_link_to_agents_md_is_left_alone(ws, repo):
    (repo / "CLAUDE.md").write_bytes(b"AGENTS.md")  # Git for Windows writes a symlink as this one-line file
    _bind(ws, repo)
    assert (repo / "CLAUDE.md").read_bytes() == b"AGENTS.md"


def test_unbinding_takes_the_part_out_of_every_instruction_file(ws, repo):
    (repo / ".claude").mkdir()
    (repo / ".claude" / "CLAUDE.md").write_text("Mine.\n", encoding="utf-8")
    _bind(ws, repo)
    assert BEGIN in (repo / ".claude" / "CLAUDE.md").read_text(encoding="utf-8")
    (repo / "CLAUDE.md").write_text("Made later by /init.\n", encoding="utf-8")  # now the one Claude Code reads

    _bind(ws, repo, "unbind")

    assert (repo / ".claude" / "CLAUDE.md").read_text(encoding="utf-8") == "Mine.\n"
    assert (repo / "CLAUDE.md").read_text(encoding="utf-8") == "Made later by /init.\n"


def test_unbinding_a_folder_another_project_holds_now_only_lets_this_project_go(ws, repo):
    _bind(ws, repo)
    link = repo / ".memorive" / "project.json"
    other = json.loads(link.read_text(encoding="utf-8"))
    other["project"] = "project_other"
    link.write_text(json.dumps(other), encoding="utf-8")
    agents = (repo / "AGENTS.md").read_bytes()

    shown, done = _bind(ws, repo, "unbind")

    assert shown["changes"] == [] and done["status"] == "UNBOUND"
    assert (repo / "AGENTS.md").read_bytes() == agents and json.loads(link.read_text(encoding="utf-8"))["project"] == "project_other"
    assert "folders" not in ws.store.get("project", "default")


@pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed")
def test_a_subfolder_named_with_brackets_is_kept_out_of_git_and_the_gitignore_comes_first(ws, repo):
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    inner = repo / "Thesis [2026]"
    inner.mkdir()

    shown, _done = _bind(ws, inner)

    assert [c["role"] for c in shown["changes"]] == ["git_ignore", "link", "agents"]
    ignored = subprocess.run(["git", "-C", str(repo), "check-ignore", "Thesis [2026]/.memorive/project.json"],
                             capture_output=True, text=True)
    assert ignored.returncode == 0, ignored.stdout + ignored.stderr

def _staged(repo):
    subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True)
    return subprocess.run(["git", "-C", str(repo), "diff", "--cached", "--name-only"], capture_output=True, text=True).stdout.split()


@pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed")
def test_a_repository_made_after_the_binding_or_moved_around_the_folder_leaves_the_link_out(ws, repo, tmp_path):
    (repo / "notes.txt").write_text("draft\n", encoding="utf-8")
    _bind(ws, repo)
    subprocess.run(["git", "init", "-q", str(repo)], check=True)  # the user makes it a repository later
    assert sorted(_staged(repo)) == ["AGENTS.md", "notes.txt"]

    other = tmp_path / "paper"
    other.mkdir()
    _bind(ws, other)
    outer = tmp_path / "group repo"
    subprocess.run(["git", "init", "-q", str(outer)], check=True)
    shutil.move(str(other), str(outer / "paper"))  # the bound folder moved into a repository
    assert _staged(outer) == ["paper/AGENTS.md"]


def test_a_gitignore_left_by_a_bind_that_stopped_is_used_or_taken_away(ws, repo):
    (repo / ".memorive").mkdir()
    (repo / ".memorive" / ".gitignore").write_bytes(b"*\n")  # written first; the program stopped before the link
    again = ProjectFolders(ws).preview("default", str(repo))
    assert [c["role"] for c in again["changes"]] == ["link", "agents"]

    shown, _done = _bind(ws, repo, "unbind")
    assert [c["role"] for c in shown["changes"]] == ["git_ignore"]
    assert not (repo / ".memorive").exists()


def _moved(ws, tmp_path, where="moved"):
    """The data folder copied to another place (a portable copy, another drive) and opened there."""
    ws.close()
    shutil.copytree(tmp_path / "data", tmp_path / where / "data")
    return _open(tmp_path / where)


def _open(root):
    return ResearchWorkspace(root / "data" / "workspace" / "research_workspace", recover=True)


def _follow(ws):
    return ProjectFolders(ws).follow_moves()


def _inbox(ws):
    return (_memory(ws) / "inbox.md").read_text(encoding="utf-8")


def _note(ws, *notes):
    (_memory(ws) / "inbox.md").write_text(INBOX_START + "\n\n".join(notes) + "\n", encoding="utf-8")


def _link(folder):
    return json.loads((folder / ".memorive" / "project.json").read_text(encoding="utf-8"))


def test_after_the_data_folder_moved_the_link_follows_with_the_notes_left_in_the_old_inbox(ws, repo, tmp_path):
    _bind(ws, repo)
    old = _memory(ws)
    _note(ws, "Waiting when the data was copied.")
    agents = (repo / "AGENTS.md").read_bytes()
    moved = _moved(ws, tmp_path)
    try:
        # memo did not run at the new place yet: an agent goes by the old link and writes into the old inbox
        (old / "inbox.md").write_text(INBOX_START + "Waiting when the data was copied.\n\nWritten after the copy.\n",
                                      encoding="utf-8")
        old_inbox = (old / "inbox.md").read_bytes()

        start_following(moved).join(30)  # as the desktop starts it

        new = _memory(moved)
        assert new != old
        assert (_link(repo)["memory_folder"], _link(repo)["inbox"]) == (str(new), str(new / "inbox.md"))
        inbox = _inbox(moved)
        assert inbox.count("Waiting when the data was copied.") == 1 and inbox.count("Written after the copy.") == 1
        assert f"Notes from {old / 'inbox.md'}" in inbox  # where they came from
        assert (old / "inbox.md").read_bytes() == old_inbox  # the old files stay
        assert (repo / "AGENTS.md").read_bytes() == agents  # the part names no path
        assert moved.store.get("project", "default")["folders"][0]["data_root"] == str(moved.store.files.root)
        assert _follow(moved) == []  # nothing new
    finally:
        moved.close()


def test_a_start_that_stopped_before_the_link_adds_the_notes_once(ws, repo, tmp_path, monkeypatch):
    _bind(ws, repo)
    old = _memory(ws)
    moved = _moved(ws, tmp_path)
    try:
        (old / "inbox.md").write_text(INBOX_START + "Written after the copy.\n", encoding="utf-8")
        real = lines.write_atomic

        def stopped(path, data, **kw):
            if path.name == "project.json" and path.parent.name == ".memorive":
                raise OSError(28, "No space left on device")
            return real(path, data, **kw)

        monkeypatch.setattr(project_folders, "write_atomic", stopped)
        [tried] = _follow(moved)
        assert tried["problem"].startswith("OSError")
        monkeypatch.setattr(project_folders, "write_atomic", real)

        [done] = _follow(moved)  # the next start

        assert done["notes"] is False  # added the first time
        assert _inbox(moved).count("Written after the copy.") == 1 and _link(repo)["memory_folder"] == str(_memory(moved))
    finally:
        moved.close()


def test_notes_an_agent_filed_meanwhile_are_not_added_again_when_another_folder_follows_later(ws, repo, tmp_path):
    usb = tmp_path / "usb repo"
    usb.mkdir()
    _bind(ws, repo)
    _bind(ws, usb)
    old = _memory(ws)
    moved = _moved(ws, tmp_path)
    try:
        (old / "inbox.md").write_text(INBOX_START + "Written after the copy.\n", encoding="utf-8")
        shutil.move(str(usb), str(tmp_path / "unplugged"))
        assert [d["folder"] for d in _follow(moved)] == [str(repo.resolve())]
        _note(moved)  # an agent filed the note; memo emptied the inbox
        shutil.move(str(tmp_path / "unplugged"), str(usb))  # plugged in again

        [done] = _follow(moved)

        assert done["folder"] == str(usb.resolve()) and done["notes"] is False
        assert "Written after the copy." not in _inbox(moved)
    finally:
        moved.close()


def test_the_old_inbox_is_looked_at_again_while_it_is_there(ws, repo, tmp_path):
    _bind(ws, repo)
    old = _memory(ws)
    moved = _moved(ws, tmp_path)
    try:
        _follow(moved)
        # an agent that had read the old link before the move writes there still
        (old / "inbox.md").write_text(INBOX_START + "Written late.\n", encoding="utf-8")

        assert _follow(moved) == [{"folder": None, "from": str(old / "inbox.md"), "notes": True}]
        assert _follow(moved) == []
        assert _inbox(moved).count("Written late.") == 1
    finally:
        moved.close()


def test_going_back_and_forth_between_two_copies_does_not_multiply_the_notes(ws, repo, tmp_path):
    _bind(ws, repo)
    _note(ws, "Waiting.")
    copy = _moved(ws, tmp_path)  # a portable copy, the installed data stays where it was
    try:
        _follow(copy)
    finally:
        copy.close()
    for root in (tmp_path, tmp_path / "moved", tmp_path):  # used in turn
        opened = _open(root)
        try:
            _follow(opened)
            assert _inbox(opened).count("Waiting.") == 1
            assert _link(repo)["memory_folder"] == str(_memory(opened))
        finally:
            opened.close()


def test_a_bound_folder_on_the_data_folders_drive_is_found_under_its_new_letter(ws, repo, tmp_path):
    drive = Path(str(tmp_path)).drive
    if len(drive) != 2 or drive.upper() == "Q:":
        pytest.skip("needs a drive letter other than Q:")
    _bind(ws, repo)
    root = str(ws.store.files.root)
    row = ws.store.get("project", "default")
    body = {k: v for k, v in row.items() if k not in ("id", "revision")}
    # as if data and repository were on a USB stick that was Q: and is now this drive
    body["folders"] = [dict(body["folders"][0], path="Q:" + str(repo.resolve())[2:], data_root="Q:" + root[2:])]
    ws.store.put("project", "default", "default", body, expected=row["revision"])
    link = _link(repo)
    link["memory_folder"] = "Q:" + link["memory_folder"][2:]
    (repo / ".memorive" / "project.json").write_text(json.dumps(link), encoding="utf-8")

    [done] = _follow(ws)

    assert done["folder"] == str(repo.resolve()) and _link(repo)["memory_folder"] == str(_memory(ws))
    assert ws.store.get("project", "default")["folders"][0]["path"] == str(repo.resolve())


def test_a_folder_not_there_or_held_by_another_project_is_left_for_the_next_start(ws, repo, tmp_path):
    other = tmp_path / "other"
    other.mkdir()
    _bind(ws, repo)
    _bind(ws, other)
    moved = _moved(ws, tmp_path)
    try:
        held = _link(other)
        held["project"] = "project_other"
        (other / ".memorive" / "project.json").write_text(json.dumps(held), encoding="utf-8")
        shutil.move(str(repo), str(tmp_path / "unplugged"))  # a drive not plugged in

        assert _follow(moved) == []
        assert _link(other) == held

        shutil.move(str(tmp_path / "unplugged"), str(repo))  # plugged in at the next start
        [done] = _follow(moved)
        assert done["folder"] == str(repo.resolve()) and _link(repo)["memory_folder"] == str(_memory(moved))
    finally:
        moved.close()


def test_an_unbind_while_the_start_follows_the_folder_is_not_undone(ws, repo, tmp_path, monkeypatch):
    _bind(ws, repo)
    moved = _moved(ws, tmp_path)
    try:
        real = project_folders._carry_notes

        def unbound_meanwhile(*args):
            _bind(moved, repo, "unbind")  # the user, in the settings, while the start reads a slow old inbox
            return real(*args)

        monkeypatch.setattr(project_folders, "_carry_notes", unbound_meanwhile)
        assert _follow(moved) == []
        assert not (repo / ".memorive").exists() and "folders" not in moved.store.get("project", "default")
    finally:
        moved.close()


def test_an_unbind_takes_a_leftover_copy_of_the_link_and_keeps_the_gitignore_over_other_files(ws, repo, tmp_path):
    _bind(ws, repo)
    leftover = repo / ".memorive" / ("." + "0123456789abcdef" * 2 + ".tmp")  # the program stopped inside a write
    leftover.write_bytes((repo / ".memorive" / "project.json").read_bytes())

    shown, _done = _bind(ws, repo, "unbind")

    assert [c["role"] for c in shown["changes"]] == ["link", "leftover", "git_ignore", "agents"]
    assert not (repo / ".memorive").exists()

    _bind(ws, repo)
    mine = repo / ".memorive" / "mine.txt"
    mine.write_text("not memo's\n", encoding="utf-8")
    _bind(ws, repo, "unbind")
    assert mine.read_text(encoding="utf-8") == "not memo's\n"
    assert (repo / ".memorive" / ".gitignore").read_bytes() == b"*\n"  # mine.txt stays out of Git too
