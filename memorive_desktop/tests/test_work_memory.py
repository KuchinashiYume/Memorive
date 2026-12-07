"""The working memory of a project (research/workspace/work_memory.py), as two agents with a limited grant have it: through the messages of
developer_protocol.py. Nothing is sent and no model is asked.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from memorive.research.workspace.developer_api import ACCESS_PRESETS, METHOD_SCOPE, SCOPES
from memorive.research.workspace.work_memory import DESCRIPTIONS, PAGE_CHARS, SCHEMAS
from tests.test_connected_questions import Desk
from tests.test_developer_access import Agent, client

PAGE = Path(__file__).resolve().parents[1] / "ui/integrated/routes/settings/developer-clients.js"


@pytest.fixture
def desk(tmp_path):
    made = Desk(tmp_path)
    yield made
    made.ws.close()


class Named(Agent):
    """An agent with a client of its own name; call() gives the value, or the error as an exception."""

    def __init__(self, desk, name, *scopes):
        saved = desk.ws.developer.save({"name": name, "enabled": True, "projects": ["default"], "connection_ids": [], "scopes": list(scopes)})
        super().__init__(desk, saved["id"])

    def do(self, tool, **arguments):
        failed, text = self.call(tool, **({} if tool == "memo_work_list" else {"project": "default"}) | arguments)
        if failed:
            raise ValueError(text)
        return json.loads(text)


@pytest.fixture
def claude(desk):
    return Named(desk, "Claude", "read", "work")


@pytest.fixture
def codex(desk):
    return Named(desk, "Codex", "read", "work")


def begin(agent, name="Last reply missing after switching branches", **more):
    return agent.do("memo_work_update", name=name, **more)


def texts(found):
    return [r["text"] for r in found]


def test_another_agent_goes_on_and_corrects_a_suspicion(desk, claude, codex):
    made = begin(claude, next_step="Compare the two recordings", records=[
        {"kind": "progress", "text": "Reproduced. The end of the page was loaded, so that is not it.", "source": "commit 1a2b3c"},
        {"kind": "assessment", "text": "I suspect the wrong branch node is chosen."}])
    work = codex.do("memo_work_list")["projects"][0]["works"]
    assert [(w["name"], w["status"], w["next_step"], w["last_by"]) for w in work] == [
        ("Last reply missing after switching branches", "active", "Compare the two recordings", "Claude")]
    found = codex.do("memo_work_resume", work_id=work[0]["work_id"])
    assert texts(found["records"]) == ["Reproduced. The end of the page was loaded, so that is not it.", "I suspect the wrong branch node is chosen."]
    assert found["records"][0]["source"] == "commit 1a2b3c" and {r["by"] for r in found["records"]} == {"Claude"}
    suspicion = found["records"][1]
    codex.do("memo_work_update", work_id=made["work"]["work_id"], version=made["work"]["version"], next_step="Write the test", records=[
        {"record_id": suspicion["record_id"], "version": suspicion["version"], "text": "The node is right; the reply is cut off by the 2 s wait."}])

    again = claude.do("memo_work_resume", work_id=made["work"]["work_id"])
    assert again["work"]["next_step"] == "Write the test" and again["work"]["last_by"] == "Codex"
    now = again["records"][1]
    assert (now["text"], now["by"], now["first_by"], now["version"], now["kind"]) == (
        "The node is right; the reply is cut off by the 2 s wait.", "Codex", "Claude", 2, "assessment")
    before = claude.do("memo_work_resume", work_id=made["work"]["work_id"], versions_of=now["record_id"])["versions"]
    assert [(v["version"], v["text"], v["by"]) for v in before] == [
        (1, "I suspect the wrong branch node is chosen.", "Claude"), (2, "The node is right; the reply is cut off by the 2 s wait.", "Codex")]
    steps = claude.do("memo_work_resume", work_id=made["work"]["work_id"], versions_of=made["work"]["work_id"])["versions"]
    assert [v["next_step"] for v in steps] == ["Compare the two recordings", "Write the test"]


def test_without_the_permission_nothing_is_read_or_written(desk, claude):
    work = begin(claude)["work"]["work_id"]
    without = Named(desk, "Other", *(s for s in SCOPES if s != "work"))
    assert set(SCHEMAS) == {m for m, scope in METHOD_SCOPE.items() if scope == "work"} == set(DESCRIPTIONS)
    tools = {m.replace(".", "_") for m in SCHEMAS}
    assert not tools & set(without.tools()) and tools <= set(claude.tools())
    for tool, arguments in (("memo_work_list", {}), ("memo_work_resume", {"work_id": work}), ("memo_work_update", {"name": "x"}),
                            ("memo_work_search", {"query": "reply"})):
        with pytest.raises(ValueError, match="CLIENT_SCOPE_DENIED:work"):
            without.do(tool, **arguments)
    assert len(desk.ws.store.list("work")) == 1


def test_a_project_the_client_may_not_use_stays_closed(desk, claude):
    desk.ws.project_save("Second", project="second")
    desk.ws.developer.work.update("second", {"client_id": "c", "name": "Other"}, name="Theirs")
    theirs = desk.ws.store.list("work", "second")[0]["id"]
    assert [p["project"] for p in claude.do("memo_work_list")["projects"]] == ["default"]
    for tool, arguments in (("memo_work_list", {}), ("memo_work_resume", {"work_id": theirs}), ("memo_work_update", {"name": "x"}),
                            ("memo_work_search", {"query": "theirs"})):
        with pytest.raises(ValueError, match="CLIENT_PROJECT_DENIED"):
            claude.do(tool, **arguments | {"project": "second"})
    # Nor through a project it may use.
    for call in (lambda: claude.do("memo_work_resume", work_id=theirs), lambda: claude.do("memo_work_update", work_id=theirs, version=1, name="Mine")):
        with pytest.raises(ValueError, match="WORK_NOT_FOUND"):
            call()


def test_a_change_made_without_having_read_the_latest_version_is_refused(desk, claude, codex):
    made = begin(claude, records=[{"kind": "assessment", "text": "A"}])
    work, record = made["work"], made["records"][0]
    codex.do("memo_work_update", work_id=work["work_id"], version=1, next_step="B", records=[dict(record_id=record["record_id"], version=1, text="B")])
    for arguments, code in (({"version": 1, "next_step": "C"}, "WORK_VERSION_CONFLICT"), ({"status": "done"}, "WORK_VERSION_CONFLICT"),
                            ({"records": [dict(record_id=record["record_id"], version=1, text="C")]}, "RECORD_VERSION_CONFLICT"),
                            ({"records": [dict(record_id=record["record_id"], text="C")]}, "RECORD_VERSION_CONFLICT"),
                            ({"records": [{"kind": "progress", "text": "C"}, {"record_id": "work_0-r1", "version": 1, "text": "C"}]}, "RECORD_NOT_FOUND")):
        with pytest.raises(ValueError, match=code):
            claude.do("memo_work_update", work_id=work["work_id"], **arguments)
    now = claude.do("memo_work_resume", work_id=work["work_id"])
    assert now["work"]["next_step"] == "B" and texts(now["records"]) == ["B"]


def test_saying_the_same_again_makes_no_version(desk, claude, codex):
    made = begin(claude, next_step="B", records=[{"kind": "assessment", "text": "A", "source": "run 7"}])
    record = made["records"][0]
    codex.do("memo_work_update", work_id=made["work"]["work_id"], version=1, next_step="B",
             records=[dict(record_id=record["record_id"], version=1, text="A")])
    now = codex.do("memo_work_resume", work_id=made["work"]["work_id"])
    assert now["work"]["version"] == 1 and now["work"]["last_by"] == "Claude"
    assert [(r["version"], r["by"], r["source"]) for r in now["records"]] == [(1, "Claude", "run 7")]
    assert len(desk.ws.store.list("work_version")) == 2


def test_a_convention_comes_when_it_applies(desk, claude):
    made = begin(claude, name="Page", records=[
        {"kind": "convention", "text": "Answers in Chinese", "applies": "conversation", "source": "the user: 答复用中文"},
        {"kind": "convention", "text": "The user looks at the page first", "applies": "action", "action": "before a page is merged into main"},
        {"kind": "progress", "text": "The page is drawn"}])
    other = begin(claude, name="Back end")
    for work in (made, other):
        found = claude.do("memo_work_resume", work_id=work["work"]["work_id"])
        assert texts(found["conventions"]) == ["Answers in Chinese"] and found["conventions"][0]["work_id"] == made["work"]["work_id"]
        assert "before_action" in found["before_you_act"]
    assert texts(claude.do("memo_work_resume", work_id=made["work"]["work_id"])["records"]) == ["The page is drawn"]
    # In whatever words the action is told: an agent in Chinese gets it as well.
    for query in ("merge the page into main", "合并页面"):
        held = claude.do("memo_work_search", query=query, before_action=True)["results"]
        assert [(r["text"], r["action"], r["work"]) for r in held] == [("The user looks at the page first", "before a page is merged into main", "Page")]
    for wrong in ({"kind": "convention", "text": "x"}, {"kind": "convention", "text": "x", "applies": "action"}):
        with pytest.raises(ValueError, match="CONVENTION_APPLIES_REQUIRED"):
            begin(claude, name="Wrong", records=[wrong])
    assert {w["name"] for w in claude.do("memo_work_list")["projects"][0]["works"]} == {"Page", "Back end"}


def test_a_search_finds_across_works_and_leaves_out_what_does_not_fit(desk, claude):
    begin(claude, name="浏览器录入", records=[{"kind": "progress", "text": "排除了页尾还没加载；怀疑选错了分支节点"},
                                         {"kind": "lesson", "text": "同一篇会重复录入，要按消息编号认"}])
    begin(claude, name="Zotero import", records=[{"kind": "lesson", "text": "Zotero 里同一篇重复导入，按条目键认"}])
    found = claude.do("memo_work_search", query="浏览器和 Zotero 两个入口遇到过相似的重复录入吗")["results"]
    assert {r["work"] for r in found if r.get("kind") == "lesson"} == {"浏览器录入", "Zotero import"}
    assert not [r for r in found if r.get("kind") == "progress"]
    assert claude.do("memo_work_search", query="How is the colour of the sidebar chosen")["results"] == []
    assert [r["name"] for r in claude.do("memo_work_search", query="zotero import")["results"] if "kind" not in r] == ["Zotero import"]


def test_rewording_and_reading_do_not_move_a_record_to_the_front(desk, claude):
    works = [begin(claude, name=n, records=[{"kind": "lesson", "text": "duplicate import " + n}]) for n in ("first", "second", "third")]
    order = lambda: [w["name"] for w in claude.do("memo_work_list")["projects"][0]["works"]]
    found = lambda: [r["work"] for r in claude.do("memo_work_search", query="duplicate import")["results"] if "kind" in r]
    assert order() == found() == ["first", "second", "third"]
    third = works[2]
    claude.do("memo_work_update", work_id=third["work"]["work_id"], version=1, next_step="go on",
              records=[dict(third["records"][0], text="import duplicate third")])
    for _ in range(3):
        claude.do("memo_work_resume", work_id=third["work"]["work_id"])
    assert order() == found() == ["first", "second", "third"]


def test_works_that_are_done_are_counted_and_asked_for(desk, claude):
    made, rest = begin(claude, name="Old"), begin(claude, name="Put aside")
    begin(claude, name="Now")
    claude.do("memo_work_update", work_id=made["work"]["work_id"], version=1, status="done")
    claude.do("memo_work_update", work_id=rest["work"]["work_id"], version=1, status="paused")
    listed = claude.do("memo_work_list")["projects"][0]
    assert [(w["name"], w["status"]) for w in listed["works"]] == [("Now", "active"), ("Put aside", "paused")] and listed["done"] == 1
    assert [w["name"] for w in claude.do("memo_work_list", status="done")["projects"][0]["works"]] == ["Old"]


def test_a_long_work_is_told_in_parts_the_newest_first(desk, claude):
    long = "x" * 3900
    made = begin(claude, records=[{"kind": "progress", "text": f"{n} {long}"} for n in range(1, 10)])
    identity, seen, before = made["work"]["work_id"], [], {}
    while True:
        part = claude.do("memo_work_resume", work_id=identity, **before)
        numbers = [int(r["text"].split()[0]) for r in part["records"]]
        assert numbers == sorted(numbers) and sum(len(r["text"]) for r in part["records"]) <= PAGE_CHARS
        seen = numbers + seen
        if not part["earlier_records"]:
            break
        before = {"before": part["records"][0]["record_id"]}
    assert seen == list(range(1, 10)) and "conventions" not in part
    with pytest.raises(ValueError, match="RECORD_NOT_FOUND"):
        claude.do("memo_work_resume", work_id=identity, before="work_0-r1")


def test_an_excerpt_goes_with_a_record(desk, claude):
    row = claude.do("memo_search", query="pressure rise")["results"][0]
    made = begin(claude, records=[{"kind": "assessment", "text": "It drifts", "evidence_ids": [row["id"]]}])
    kept = claude.do("memo_work_resume", work_id=made["work"]["work_id"])["records"][0]["evidence"][0]
    assert (kept["id"], kept["title"]) == (row["id"], row["title"])
    assert claude.do("memo_read_evidence", evidence_id=kept["id"], expected_hash=kept["content_hash"])["text"] == row["text"]
    claude.do("memo_work_update", work_id=made["work"]["work_id"], records=[dict(made["records"][0], text="It drifts by 2 %")])
    assert claude.do("memo_work_resume", work_id=made["work"]["work_id"])["records"][0]["evidence"] == [kept]
    with pytest.raises(ValueError, match="CLIENT_SCOPE_DENIED:read"):
        begin(Named(desk, "Writer", "work"), records=[{"kind": "assessment", "text": "x", "evidence_ids": [row["id"]]}])


def test_what_is_kept_says_its_format_and_who_wrote(desk, claude):
    begin(claude, records=[{"kind": "decision", "text": "Keep the adapter", "source": "the user: 先留着"}])
    store, me = desk.ws.store, {"client_id": claude.protocol.client_id, "name": "Claude"}
    kept = {kind: store.list(kind) for kind in ("work", "work_record", "work_version")}
    assert {kind: {r["schema_version"] for r in rows} for kind, rows in kept.items()} == {
        "work": {"MemoWork-v1"}, "work_record": {"MemoWorkRecord-v1"}, "work_version": {"MemoWorkVersion-v1"}}
    assert all(r["by"] == me for rows in kept.values() for r in rows) and "confirmed" not in json.dumps(kept)
    assert store.list("memory") == []


def test_the_permission_is_off_unless_chosen(desk):
    # A client made in the page (an agent switched on or added) starts on the read preset; only 接着做 (continue)
    # carries the work scope.
    text = PAGE.read_text("utf-8")
    assert "const reading=()=>[...presets.find(p=>p.id==='read').scopes];" in text
    assert text.count("projects:['*'],connection_ids:[],scopes:reading()") == 2
    presets = {p["id"]: p["scopes"] for p in ACCESS_PRESETS}
    assert presets["read"] == ["read", "events"] and [i for i, s in presets.items() if "work" in s] == ["continue"]
    assert all(set(s) <= set(SCOPES) for s in presets.values())
    assert not set(SCHEMAS) & set(desk.ws.developer.call(client(desk, "read", "events"), "memo.capabilities")["methods"])


def test_an_agent_is_told_when_to_use_it_and_only_the_update_writes(desk, claude):
    # Not every agent shows what the server says of itself, so the tools say it as well.
    said = claude.ask("initialize")["result"]["instructions"]
    assert "memo_work_list" in said and "before_action" in said
    assert "memo_work" not in Named(desk, "Other", "read").ask("initialize")["result"]["instructions"]
    tools = claude.tools()
    assert "continue" in tools["memo_work_list"]["description"] and "before you merge" in tools["memo_work_search"]["description"]
    assert {t for t in tools if t.startswith("memo_work_") and not tools[t]["annotations"]["readOnlyHint"]} == {"memo_work_update"}
    assert all("(beta)" in tools[t]["description"] for t in tools if t.startswith("memo_work_"))


def _resting_on_the_meeting(claude):
    row = next(r for r in claude.do("memo_search", query="doubted pressure rise")["results"] if "doubted" in r["text"])
    made = begin(claude, next_step="Measure again", records=[{"kind": "assessment", "text": "The rise was doubted",
                                                              "evidence_ids": [row["id"]]}])
    return made["work"]["work_id"]


def test_a_record_whose_excerpt_changed_says_so(desk, claude):
    work_id = _resting_on_the_meeting(claude)
    assert "state" not in claude.do("memo_work_resume", work_id=work_id)["records"][0]["evidence"][0]

    (desk.vault / "meeting.md").write_text("# Meeting\n\nThe pressure rise of 1.8 kPa is confirmed.\n", encoding="utf-8")

    record = claude.do("memo_work_resume", work_id=work_id)["records"][0]
    assert record["evidence"][0]["state"] == "changed" and record["evidence_changed"] == 1
    found = claude.do("memo_work_search", query="rise was doubted")["results"][0]
    assert found["evidence"][0]["state"] == "changed"


def test_a_record_whose_excerpt_is_gone_says_so(desk, claude):
    work_id = _resting_on_the_meeting(claude)

    (desk.vault / "meeting.md").unlink()
    desk.bring(desk.notes, paths=["papers/coated.pdf"])

    record = claude.do("memo_work_resume", work_id=work_id)["records"][0]
    assert record["evidence"][0]["state"] == "gone" and record["evidence_gone"] == 1


def test_the_report_for_an_issue_has_numbers_and_nothing_that_was_written(desk, claude):
    work_id = _resting_on_the_meeting(claude)
    claude.do("memo_work_update", work_id=work_id, records=[{"kind": "convention", "text": "Answer in Chinese.", "applies": "conversation"}])
    begin(claude, name="Paused one", status="paused")
    (desk.vault / "meeting.md").write_text("# Meeting\n\nThe pressure rise of 1.8 kPa is confirmed.\n", encoding="utf-8")

    report = claude.do("memo_work_report")

    assert report["works"] == {"active": 1, "paused": 1, "done": 0}
    assert report["records"] == {"assessment": 1, "convention": 1}
    assert (report["records_resting_on_excerpts"], report["resting_on_changed_excerpts"], report["resting_on_excerpts_gone"]) == (1, 1, 0)
    sizes = report["resume_characters"]
    assert sizes["works"] == 2 and 0 < sizes["smallest"] <= sizes["median"] <= sizes["largest"]
    said = json.dumps(report, ensure_ascii=False)
    for written in ("rise was doubted", "Answer in Chinese", "Paused one", "Measure again", work_id, "Claude"):
        assert written not in said


def test_a_kind_edited_by_hand_in_the_files_does_not_reach_the_report(desk, claude):
    begin(claude, records=[{"kind": "decision", "text": "Use the second way."}])
    with desk.ws.store.tx() as db:  # as a hand edit of work/records/*.jsonl brings it to the database at the next start
        row = db.execute("SELECT id, body FROM objects WHERE kind='work_record'").fetchone()
        db.execute("UPDATE objects SET body=? WHERE kind='work_record' AND id=?",
                   (json.dumps(dict(json.loads(row["body"]), kind="Call Dr. Wang at 555 0123"), ensure_ascii=False), row["id"]))

    report = claude.do("memo_work_report")

    assert report["records"] == {"other": 1} and "Wang" not in json.dumps(report, ensure_ascii=False)


def test_a_status_edited_by_hand_in_the_files_is_listed_last_and_counted_as_other(desk, claude):
    begin(claude)
    with desk.ws.store.tx() as db:  # as a hand edit of work/works.jsonl brings it to the database at the next start
        row = db.execute("SELECT id, body FROM objects WHERE kind='work'").fetchone()
        db.execute("UPDATE objects SET body=? WHERE kind='work' AND id=?",
                   (json.dumps(dict(json.loads(row["body"]), status="archived by Dr. Wang"), ensure_ascii=False), row["id"]))

    [listed] = claude.do("memo_work_list")["projects"]
    assert [w["status"] for w in listed["works"]] == ["archived by Dr. Wang"]
    report = claude.do("memo_work_report")
    assert report["works"]["other"] == 1 and "Wang" not in json.dumps(report, ensure_ascii=False)
