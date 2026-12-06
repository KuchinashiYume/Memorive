"""The research page's 论文卡片 tab (ui/integrated/routes/chat/papers.js) reading a paper by its card, run with Node.js
by paper_reading_page.js on a stand-in page: the places of a passage counted in code points and cut in the page's
strings (with emoji), and the first Agent task of samples/card_entries/first_agent_task.json done on the page, each
call of the page answered by the real research workspace (the desktop's way in), in the project that holds the card
and the paper's text and in the one that holds only the card."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from tests.test_card_entry_access import ANCHOR, CARD_ONLY, ENTRY_ID, PAPER_ID, TASK, WITH_PAPER, Desk

SCRIPT = Path(__file__).with_name("paper_reading_page.js")
ENTRIES = CARD_ONLY["methods"]["memo.card_entries"]["entries"]  # the same with the paper's text (as_with_card_and_paper)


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


@pytest.fixture
def desk(tmp_path):
    made = Desk(tmp_path)
    yield made
    made.ws.close()


def test_a_place_is_cut_in_code_points():
    run("ranges")


def test_the_page_reads_the_entry_and_marks_its_place_in_the_table(desk):
    evidence = desk.window("memo.read_entry_evidence", project="default", paper_id=PAPER_ID, card_version_id=TASK["version"]["card_version_id"],
                           entry_id=ENTRY_ID, anchor_id=ANCHOR)
    calls = run("walk", {
        "project": "default", "query": TASK["entry"]["value"], "paper_id": PAPER_ID, "entry_id": ENTRY_ID, "anchor_id": ANCHOR,
        "expected": {"card_state": "chat.papers.card", "entries": ENTRIES, "title": TASK["paper"]["title"],
                     "quote": TASK["entry"]["quote"], "status": "chat.papers.status." + WITH_PAPER["located"]["status"],
                     "ranges": WITH_PAPER["located"]["ranges"], "open": evidence["open"][0]["arguments"]}}, desk)
    # Each step called what the one before gave: no other reading, and the place opened once.
    assert calls == ["memo.paper_search", "memo.card_entries", "memo.read_card_entry", "memo.read_entry_evidence"]


def test_with_only_the_card_the_page_says_the_paper_was_not_read(desk):
    searched = CARD_ONLY["methods"]["memo.paper_search"]
    run("card-only", {
        "project": desk.card_only, "missed": searched[0]["query"], "query": searched[1]["query"], "paper_id": PAPER_ID,
        "entry_id": ENTRY_ID, "anchor_id": ANCHOR,
        "expected": {"card_state": "chat.papers.card_only", "entries": ENTRIES, "title": TASK["paper"]["title"],
                     "quote": TASK["entry"]["quote"]}}, desk)
