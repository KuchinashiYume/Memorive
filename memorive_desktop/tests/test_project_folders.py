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
from memorive.research.workspace.project_folders import BEGIN, END, ProjectFolders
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

    assert [c["role"] for c in shown["changes"]] == ["link", "agents"]
    assert done["status"] == "BOUND"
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

    assert sorted(c["role"] for c in shown["changes"]) == ["agents", "claude", "link"]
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
    inner = repo / "paper"
    inner.mkdir()

    _bind(ws, inner)

    exclude = (repo / ".git" / "info" / "exclude").read_text(encoding="utf-8")
    assert "/paper/.memorive/\n" in exclude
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

    assert sorted(c["role"] for c in shown["changes"]) == ["agents", "claude", "link"]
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
def test_a_subfolder_named_with_brackets_is_kept_out_of_git_and_the_exclude_comes_first(ws, repo):
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    inner = repo / "Thesis [2026]"
    inner.mkdir()

    shown, _done = _bind(ws, inner)

    assert [c["role"] for c in shown["changes"]] == ["git_exclude", "link", "agents"]
    ignored = subprocess.run(["git", "-C", str(repo), "check-ignore", "Thesis [2026]/.memorive/project.json"],
                             capture_output=True, text=True)
    assert ignored.returncode == 0, ignored.stdout + ignored.stderr
