"""What an Agent's host found when it last loaded Memorive (research/workspace/client_receipts.py): the MCP server a
host starts with an access's id (developer_protocol.py) asks what the access may do and opens one source with it, and
the table of Agents (agent_connect.py, memo.agent_detect) shows that on the access's row as reach.

The hosts are this test: the MCP messages a host sends, here or to agent_entry.py started as the host's config says.
The workspace and its two papers are test_connected_questions.Desk, a Zotero library with the reader's own notes
test_private_notes.Desk; PATH, the home folder and the account's AppData folders are the test's own, so no Agent of
this computer is listed or written to.
"""
from __future__ import annotations

import contextlib
import json
import os
import subprocess

import pytest

from memorive.platform import windows_paths
from memorive.research.workspace import client_receipts, developer_protocol
from memorive.research.workspace.developer_api import CLIENT_FIELDS
from memorive.research.workspace.developer_protocol import ScopedProtocol
from tests.test_connected_questions import Desk
from tests.test_private_notes import Desk as Zotero


@pytest.fixture
def here(tmp_path, monkeypatch):
    """This computer for the test: PATH, the home folder, the account's AppData folders (as the environment and
    known_folder give them) and CODEX_HOME are in the test's folder. The home folder."""
    programs, home = tmp_path / "programs", tmp_path / "agent_home"
    programs.mkdir()
    home.mkdir()
    account = {"LOCALAPPDATA": home / "AppData/Local", "APPDATA": home / "AppData/Roaming", "USERPROFILE": home}
    monkeypatch.setenv("PATH", str(programs))
    monkeypatch.setenv("HOME", str(home))
    for name, folder in account.items():
        monkeypatch.setenv(name, str(folder))
    monkeypatch.setenv("CODEX_HOME", str(home / ".codex"))
    monkeypatch.setattr(windows_paths, "known_folder", account.get)
    return home


@pytest.fixture
def desk(tmp_path, here):
    made = Desk(tmp_path)
    made.home = here
    yield made
    made.ws.close()


@pytest.fixture
def zotero(tmp_path, here):
    made = Zotero(tmp_path)
    yield made
    made.ws.close()


def access(desk, scopes=("read", "events"), projects=("*",)):
    return desk.ws.developer.save({"name": "Lab Agent", "enabled": True, "agent": "", "projects": list(projects),
                                   "connection_ids": [], "scopes": list(scopes)})


def change(desk, c, **fields):
    return desk.ws.developer.save(dict({k: c[k] for k in CLIENT_FIELDS}, **fields), c["id"], c["revision"])


def reach(desk, client_id):
    rows = desk.ws.call("memo.agent_detect", {}, desktop=True)["agents"]
    return next(r for r in rows if r["client_id"] == client_id)["reach"]


def load(desk, client_id, name="host"):
    """A host loading Memorive with this access: initialize, then initialized. The protocol, for its calls after."""
    host = ScopedProtocol(desk.ws, client_id)
    host.handle({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                 "params": {"protocolVersion": "2025-06-18", "clientInfo": {"name": name, "version": "1.0"}}})
    host.handle({"jsonrpc": "2.0", "method": "notifications/initialized"})
    return host


def test_an_access_waits_for_its_host_and_then_shows_that_the_host_reads_evidence(desk):
    c = access(desk)
    assert reach(desk, c["id"])["state"] == "waiting"
    load(desk, c["id"], "codex-mcp-client")
    shown = reach(desk, c["id"])
    assert (shown["state"], shown["host"]["name"]) == ("evidence", "codex-mcp-client")


def test_a_host_that_starts_memorive_as_its_config_says_leaves_the_receipt(desk):
    c = access(desk)
    command = desk.ws.call("memo.developer_config", {"client_id": c["id"]}, desktop=True)["command"] + ["--mcp"]
    said = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18", "clientInfo": {"name": "claude-code", "version": "2"}}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}]
    done = subprocess.run(command, input="".join(json.dumps(m) + "\n" for m in said), capture_output=True, encoding="utf-8",
                          timeout=120, env=dict(os.environ, PYTHONUTF8="1"))
    assert done.returncode == 0, done.stderr
    answers = [json.loads(line) for line in done.stdout.splitlines()]
    assert [a["id"] for a in answers] == [1, 2] and "memo_read_evidence" in {t["name"] for t in answers[1]["result"]["tools"]}
    shown = reach(desk, c["id"])
    assert (shown["state"], shown["host"]["name"]) == ("evidence", "claude-code")


def test_a_project_with_nothing_to_read_stops_at_connected_until_a_call_after_it_has_material(desk, monkeypatch):
    empty = desk.ws.project_save("Empty project")
    c = access(desk, projects=(empty["id"],))
    host = load(desk, c["id"])
    assert reach(desk, c["id"])["state"] == "empty"
    since = desk.ws.store.get("developer_client", c["id"])["on_since"]
    change(desk, c, projects=["default"])   # material it may read now
    assert since and desk.ws.store.get("developer_client", c["id"])["on_since"] == since   # still on since the same time
    monkeypatch.setattr(developer_protocol, "RECHECK", 0)
    host.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "memo_capabilities", "arguments": {}}})
    assert reach(desk, c["id"])["state"] == "evidence"


def test_an_access_that_may_not_read_says_so(desk):
    c = access(desk, scopes=("events",))
    load(desk, c["id"])
    assert reach(desk, c["id"])["state"] == "denied"


def test_switched_off_and_on_again_it_waits_for_its_host_again_and_keeps_its_id(desk):
    c = access(desk)
    load(desk, c["id"])
    off = change(desk, c, enabled=False)
    load(desk, c["id"])   # a host still set up with the access while it is off
    on = change(desk, off, enabled=True)
    assert on["id"] == c["id"] and reach(desk, c["id"])["state"] == "waiting"
    load(desk, c["id"])
    assert reach(desk, c["id"])["state"] == "evidence"
    desk.ws.developer.delete(c["id"], desk.ws.store.get("developer_client", c["id"])["revision"])
    assert desk.ws.store.get(client_receipts.KIND, c["id"]) is None


def test_excerpts_that_cannot_be_opened_are_shown_and_the_host_goes_on(desk, monkeypatch):
    tried = []

    def stale(evidence_id, project, **more):
        tried.append(evidence_id)
        raise ValueError("EVIDENCE_STALE")

    monkeypatch.setattr(desk.ws.index, "read", stale)
    c = access(desk)
    host = load(desk, c["id"])
    shown = reach(desk, c["id"])
    assert (shown["state"], shown["error"]) == ("failed", "EVIDENCE_STALE") and 0 < len(tried) == len(set(tried)) <= client_receipts.TRIES
    # No more than TRIES excerpts are tried.
    monkeypatch.setattr(client_receipts, "TRIES", 1)
    monkeypatch.setattr(developer_protocol, "RECHECK", 0)
    tried.clear()
    host.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "memo_capabilities", "arguments": {}}})
    assert len(tried) == 1
    assert "memo_read_evidence" in {t["name"] for t in host.handle({"jsonrpc": "2.0", "id": 3, "method": "tools/list"})["result"]["tools"]}


def test_a_switch_that_only_writes_the_config_waits_and_the_host_reading_it_connects(desk):
    """An Agent Memorive adds itself to by its config file: the user's other servers stay, the row waits until the host
    starts Memorive as the file says, and switched off and on again the file names the same access."""
    (desk.home / ".gemini" / "antigravity").mkdir(parents=True)
    config = desk.home / ".gemini" / "config" / "mcp_config.json"
    config.parent.mkdir(parents=True)
    config.write_text(json.dumps({"mcpServers": {"other": {"command": "other.exe", "args": []}}}), encoding="utf-8")
    row = desk.ws.call("memo.agent_connect", {"id": "antigravity"}, desktop=True)
    assert row["connected"] and row["error"] is None, row
    servers = json.loads(config.read_text(encoding="utf-8"))["mcpServers"]
    args = servers["memorive"]["args"]
    assert "other" in servers and reach(desk, row["client_id"])["state"] == "waiting"
    load(desk, args[args.index("--client") + 1])
    assert reach(desk, row["client_id"])["state"] == "evidence"
    desk.ws.call("memo.agent_disconnect", {"id": "antigravity"}, desktop=True)
    again = desk.ws.call("memo.agent_connect", {"id": "antigravity"}, desktop=True)
    servers = json.loads(config.read_text(encoding="utf-8"))["mcpServers"]
    assert again["client_id"] == row["client_id"] and servers["memorive"]["args"] == args and "other" in servers
    assert reach(desk, row["client_id"])["state"] == "waiting"


def test_a_host_that_stays_open_follows_the_switch_and_the_scopes_of_its_access(desk, monkeypatch):
    c = access(desk)
    host = load(desk, c["id"])
    monkeypatch.setattr(developer_protocol, "RECHECK", 0)

    def called():
        host.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "memo_capabilities", "arguments": {}}})
        return reach(desk, c["id"])["state"]
    on = change(desk, change(desk, c, enabled=False), enabled=True)
    assert reach(desk, c["id"])["state"] == "waiting" and called() == "evidence"
    change(desk, on, scopes=["events"])
    assert called() == "denied"


def test_an_excerpt_whose_file_is_gone_did_not_open_and_the_next_one_is_tried(desk):
    (desk.vault / "late.md").write_text("# Late\n\nThe pressure was measured again.\n", encoding="utf-8")
    desk.bring(desk.notes, paths=["late.md"])
    (desk.vault / "late.md").unlink()   # moved since, or on a drive that is offline now
    c = access(desk)
    load(desk, c["id"])
    assert reach(desk, c["id"])["state"] == "evidence"


def test_the_readers_own_notes_it_is_not_given_are_passed_over_however_many_came_since(zotero):
    zotero.bring("default", *(zotero.note(note_key=f"NOTE{n:04d}", source_key=f"ITEM0001:note:NOTE{n:04d}", title=f"Coated fibres · {n}",
                                          note=f"读后记 {n}", tags=["待读"]) for n in range(2, 52)))
    c = zotero.client(scopes=("read", "events"))
    load(zotero, c["id"])
    assert reach(zotero, c["id"])["state"] == "evidence"


def test_a_check_that_opens_the_newest_paper_reads_nothing_of_the_papers_behind_it(desk, monkeypatch):
    """A check takes the papers newest first, each paper's first excerpt when its turn comes, and stops at the first
    that opens: with a long paper brought behind the newest, its work (counted once every 5 steps of the database)
    grows by less than one count for each excerpt behind, fewer steps than reading them would take."""
    c = access(desk)
    host = load(desk, c["id"])
    monkeypatch.setattr(developer_protocol, "RECHECK", 0)
    read, steps = desk.ws.store.read, []

    @contextlib.contextmanager
    def counted():
        with read() as db:
            db.set_progress_handler(lambda: steps.append(1), 5)
            yield db

    def excerpts():
        with read() as db:
            return db.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]

    def checked():
        steps.clear()
        monkeypatch.setattr(desk.ws.store, "read", counted)
        host.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "memo_capabilities", "arguments": {}}})
        monkeypatch.setattr(desk.ws.store, "read", read)
        assert reach(desk, c["id"])["state"] == "evidence"
        return len(steps)

    def bring(name, text):
        (desk.vault / f"{name}.md").write_text(text, encoding="utf-8")
        desk.bring(desk.notes, paths=[f"{name}.md"])
    bring("first", "# First\n\nThe pressure was measured again.\n")
    few, before = checked(), excerpts()
    bring("long", "# Long\n\n" + "\n\n".join(f"## Day {n}\n\nThe pressure rose by {n} Pa on day {n} of the run." for n in range(6000)))
    behind = excerpts() - before
    assert behind > 100
    bring("second", "# Second\n\nThe pressure was measured once more.\n")
    many = checked()
    assert many - few < behind, (few, many, behind)
