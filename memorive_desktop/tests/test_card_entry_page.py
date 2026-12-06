"""The research page's way back from an Agent's ids to the paper (ui/integrated/routes/chat/card-entry.js), run with
Node.js by card_entry_page.js on a stand-in page: the places of a passage counted in code points and cut in the page's
strings (with emoji), ids read the ways an Agent writes them, and the entry of the first Agent task of
samples/card_entries/first_agent_task.json opened from its ids, each call of the page answered by the real research
workspace (the desktop's way in), in the project that holds the card and the paper's text, in the one that holds only
the card, and with ids no project holds."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from tests.test_card_entry_access import ANCHOR, CARD_ONLY, ENTRY_ID, PAPER_ID, TASK, VERSION_ID, WITH_PAPER, Desk

SCRIPT = Path(__file__).with_name("card_entry_page.js")
DESKTOP = Path(__file__).resolve().parents[1]
IDS = {"paper_id": PAPER_ID, "card_version_id": VERSION_ID, "entry_id": ENTRY_ID, "anchor_id": ANCHOR}


def run(scenario, given=None, desk=None):
    """Runs the page script; each line it writes is a call of the page, answered on its stdin as the window's service
    answers it, until it says it is done."""
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js is required to run the page scripts")
    command = [node, str(SCRIPT), scenario] + ([json.dumps(given, ensure_ascii=False)] if given else [])
    page = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            text=True, encoding="utf-8")
    calls = []
    for line in page.stdout:
        asked = json.loads(line)
        if asked.get("done"):
            break
        calls.append(asked["method"])
        try:
            reply = {"result": desk.window(asked["method"], **asked["params"])}
        except ValueError as error:  # the service's failure codes reach the page as the error's message
            reply = {"error": str(error)}
        page.stdin.write(json.dumps(reply, ensure_ascii=False) + "\n")
        page.stdin.flush()
    page.stdin.close()
    assert page.wait(timeout=60) == 0, page.stderr.read()
    return calls


def check_key(status):
    """The word of an entry's check, as the page names it."""
    if status.get("needs_review") and status.get("credibility") != "flagged":
        return "chat.entry.review"
    return "library.card.check." + status.get("credibility", "unknown")


@pytest.fixture
def desk(tmp_path):
    made = Desk(tmp_path)
    yield made
    made.ws.close()


def test_a_place_is_cut_in_code_points_and_ids_are_read_as_written():
    run("ranges")


def test_every_part_a_place_can_lack_has_its_words():
    """What a located place still lacks (entry_evidence.py, `missing`) is shown by the word chat.entry.part.<part>; a
    part without one would show its key."""
    locating = (DESKTOP / "source/memorive/research/workspace/entry_evidence.py").read_text(encoding="utf-8")
    parts = {a or b for a, b in re.findall(r"missing\.append\('(\w+)'\)|\('(\w+)', '\w+_header'\)", locating)}
    assert parts >= {"row_name", "col_name", "condition", "table"}
    words = (DESKTOP / "ui/integrated/routes/chat/messages.js").read_text(encoding="utf-8")
    assert not [part for part in parts if f"'chat.entry.part.{part}':" not in words]


def test_ids_in_an_agents_sentence_open_the_place_in_the_table(desk):
    entry = desk.window("memo.read_card_entry", project="default", **{k: v for k, v in IDS.items() if k != "anchor_id"})
    evidence = desk.window("memo.read_entry_evidence", project="default", **IDS)
    sentence = f"论文 {PAPER_ID}，卡片版本 {VERSION_ID}，条目 {ENTRY_ID}，出处 {ANCHOR}。"
    calls = run("paste", {
        "project": "default", "paste": sentence, "anchor_id": ANCHOR,
        "expected": {"title": TASK["paper"]["title"], "value": TASK["entry"]["value"] + TASK["entry"]["unit"],
                     "metric": TASK["entry"]["metric"], "check": check_key(entry["status"]), "quote": TASK["entry"]["quote"],
                     "status": "chat.entry.status." + WITH_PAPER["located"]["status"],
                     "ranges": WITH_PAPER["located"]["ranges"], "value_cell": TASK["entry"]["value"],
                     "open": evidence["open"][0]["arguments"]}}, desk)
    # The entry and its place at once from the paste; the place read again only when its row opens it again.
    assert calls == ["memo.state", "memo.read_card_entry", "memo.read_entry_evidence", "memo.read_entry_evidence"]


def test_with_only_the_card_the_page_says_the_paper_was_not_read(desk):
    call = json.dumps({"method": "memo.read_entry_evidence", "arguments": {"project": desk.card_only, **IDS}})
    entry = desk.window("memo.read_card_entry", project=desk.card_only, **{k: v for k, v in IDS.items() if k != "anchor_id"})
    assert entry["evidence"] == [] and CARD_ONLY["methods"]["memo.read_card_entry"]["evidence"] == []
    run("card-only", {
        "project": desk.card_only, "paste": call, "anchor_id": ANCHOR,
        "expected": {"title": TASK["paper"]["title"], "value": TASK["entry"]["value"] + TASK["entry"]["unit"],
                     "metric": TASK["entry"]["metric"], "check": check_key(entry["status"]), "quote": TASK["entry"]["quote"]}}, desk)


def test_ids_no_project_holds_are_said_to_be_missing(desk):
    other = "00000000-0000-5000-8000-000000000000"
    named = ", ".join(f"{name}: {value}" for name, value in IDS.items())
    calls = run("misses", {"project": "default", "pastes": [
        [json.dumps({**IDS, "entry_id": other}), "chat.entry.gone"],
        [json.dumps({**IDS, "project": "project_gone"}), "chat.entry.project_unknown"],
        ["project: **Card only**, " + named, "chat.entry.project_unknown"],
        ["project: , " + named, "chat.entry.project_unknown"],
        [json.dumps({**IDS, "anchor_id": "/key_data/99"}), "chat.entry.no_such_place"],
    ]}, desk)
    # Words with no ids and a project named that is not one of the program's call nothing; the entry with an anchor it
    # does not have is read, its place is not.
    assert calls == ["memo.state"] + ["memo.read_card_entry"] * 2
