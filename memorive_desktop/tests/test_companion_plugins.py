"""The companions as they are shipped, in stand-ins for Obsidian and Zotero (companion_hosts.js), with Memorive itself as the process
they start. The model is a stand-in; nothing is sent.
"""
from __future__ import annotations

import importlib.util
import json
import re
import shutil
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

import pytest

from tests.test_connected_questions import Desk as Questions
from tests.test_connected_sources import pdf

ROOT = Path(__file__).resolve().parents[1]
SHARED = ROOT / "integrations" / "shared"
PLUGINS = {"obsidian": ROOT / "integrations/obsidian/memorive-companion", "zotero": ROOT / "integrations/zotero/memorive-companion"}
ENTRY = ROOT / "source/memorive/research/workspace/agent_entry.py"


class Desk(Questions):
    """A project with a vault and a Zotero library, and Memorive open (its pump runs while a plugin does)."""

    def plugin(self, host, scenario, open_=True, **request):
        node = shutil.which("node")
        if node is None:
            pytest.skip("node is not installed")
        program = self.root / "Programs"
        program.mkdir(exist_ok=True)
        (program / "Memorive.exe").write_bytes(b"")
        workspace = str(self.ws.store.root)
        asked = {"host": host, "plugin": str(PLUGINS[host]), "shared": str(SHARED), "entry": str(ENTRY), "python": sys.executable,
                 "installed": str(program), "vault": str(self.vault), "library": str(self.storage.parent), "scenario": scenario,
                 "data": {"workspace": workspace}, **request}
        asked["prefs"] = {"extensions.memorive.workspace": workspace, **request.get("prefs", {})}
        (self.root / "request.json").write_text(json.dumps(asked), encoding="utf-8")
        with open(self.root / "said.txt", "w", encoding="utf-8") as said:
            process = subprocess.Popen([node, str(Path(__file__).with_name("companion_hosts.js")), str(self.root / "request.json")],
                                       stdout=said, stderr=subprocess.STDOUT)
            end = time.monotonic() + 150
            while process.poll() is None and time.monotonic() < end:
                if open_:
                    try:
                        self.connections.pump()
                    except sqlite3.Error:  # as the desktop's own loop does (desktop_connections.py)
                        pass
                time.sleep(.05)
            if process.poll() is None:
                process.kill()
        answer = json.loads((self.root / "said.txt").read_text(encoding="utf-8").strip().splitlines()[-1])
        assert "error" not in answer, answer["error"]
        return answer


@pytest.fixture
def desk(tmp_path):
    made = Desk(tmp_path)
    yield made
    made.ws.close()


def texts():
    return dict(re.findall(r"^  '([\w.]+)': \[(.*)\],$", (SHARED / "strings.js").read_text(encoding="utf-8"), re.M))


# what is shipped

def test_the_files_obsidian_loads_are_made_of_their_sources():
    spec = importlib.util.spec_from_file_location("package_companions", ROOT / "tools/package_companions.py")
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    for name, text in tool.obsidian_files(PLUGINS["obsidian"]).items():
        assert (PLUGINS["obsidian"] / name).read_text(encoding="utf-8") == text, "run tools/package_companions.py --build"


def test_every_text_is_there_in_the_three_languages():
    known = texts()
    assert all(len(re.findall(r"(?:'(?:[^'\\]|\\.)*'|\"(?:[^\"\\]|\\.)*\")", row)) == 3 for row in known.values())
    used = set()
    for path in [SHARED / "panel.js", PLUGINS["obsidian"] / "plugin.source.js", *PLUGINS["zotero"].glob("*.js"), PLUGINS["zotero"] / "preferences.xhtml"]:
        text = path.read_text(encoding="utf-8")
        used |= set(re.findall(r"\bt\('([a-z]+\.\w+)'", text)) | set(re.findall(r"\bt\(\"([a-z]+\.\w+)\"", text)) | set(re.findall(r'data-memo="([\w.]+)"', text))
        used |= set(re.findall(r"['\"]((?:state|action|menu|scope|outputs|documents|tasks|column)\.\w+)['\"]", text))
    assert used and not used - set(known)


def test_every_refusal_the_plugins_make_is_said_in_words():
    made = set()
    for path in [SHARED / "panel.js", SHARED / "bridge.js", PLUGINS["obsidian"] / "plugin.source.js", PLUGINS["zotero"] / "main.js"]:
        made |= set(re.findall(r"Error\(['\"]([A-Z_]{6,})['\"]\)", path.read_text(encoding="utf-8")))
    assert made and not {code for code in made if "error." + code not in texts()}


def test_the_zotero_companion_has_its_names_in_the_three_languages():
    said = [(PLUGINS["zotero"] / "locale" / language / "memorive.ftl").read_text(encoding="utf-8") for language in ("en-US", "zh-CN", "ja-JP")]
    names = [set(re.findall(r"^([\w-]+) =", text, re.M)) for text in said]
    used = set(re.findall(r"l10nID: \"([\w-]+)\"", (PLUGINS["zotero"] / "main.js").read_text(encoding="utf-8")))
    assert names[0] == names[1] == names[2] == used


# the calls

def bridge(scenario):
    """MemoBridge with made-up processes and a made-up clock."""
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed")
    code = """
const { MemoBridge } = require(process.argv[1]);
const begun = [], timers = [];
const b = new MemoBridge((heard, ended) => {
  const p = { lines: [], ended, write(t) { this.lines.push(JSON.parse(t)); }, kill() { p.killed = true; ended(''); }, close() { p.closed = true; ended(''); },
    answer(i, extra) { heard(JSON.stringify({ id: p.lines[i].id, ...extra }) + '\\n'); } };
  begun.push(p);
  return p;
}, { setTimeout: (act, ms) => { timers.push({ act, ms }); return timers.length - 1; }, clearTimeout: i => { if (timers[i]) timers[i].off = true; } });
const tick = () => new Promise(r => setTimeout(r, 5));
(async () => {""" + scenario + """})().then(out => console.log(JSON.stringify(out)));"""
    run = subprocess.run([node, "-e", code, str(SHARED / "bridge.js")], capture_output=True, text=True, encoding="utf-8", timeout=30)
    assert run.returncode == 0, run.stderr
    return json.loads(run.stdout)


def test_bringing_papers_in_holds_up_no_search_and_time_counts_for_the_call_at_hand():
    assert bridge("""
  const commit = b.call('commit'), search = b.call('search', { query: 'x' }), view = b.call('view').catch(e => e.message);
  await tick();
  const on = () => timers.filter(t => !t.off).map(t => t.ms / 60000);
  const out = { processes: begun.map(p => p.lines.map(l => l.method)), time: on() };
  begun[1].answer(0, { result: 1 });
  out.search = await search;
  out.after = on();
  timers.filter(t => !t.off && t.ms < 7200000).forEach(t => t.act());
  out.view = await view;
  out.killed = begun.map(p => !!p.killed);
  begun[0].answer(0, { result: 2 });
  out.commit = await commit;
  return out;""") == {"processes": [["connector.commit"], ["connector.search", "connector.view"]], "time": [120, 2], "search": 1, "after": [120, 2],
                       "view": "PROGRAM_TIMEOUT", "killed": [False, True], "commit": 2}


def test_a_call_that_met_the_end_of_the_process_is_made_once_more():
    assert bridge("""
  const search = b.call('search');
  await tick();
  begun[0].ended('');
  await tick();
  const out = { begun: begun.length };
  begun[1].answer(0, { result: 'found' });
  out.search = await search;
  const lost = b.call('search').catch(e => e.message);
  await tick();
  begun[1].ended('Error: MEMO_WORKSPACE_NOT_INITIALIZED');
  out.lost = await lost;
  const twice = b.call('view').catch(e => e.message);
  await tick();
  begun[2].ended('');
  await tick();
  begun[3].ended('');
  out.twice = await twice;
  return out;""") == {"begun": 2, "search": "found", "lost": "MEMO_WORKSPACE_NOT_INITIALIZED", "twice": "PROGRAM_ENDED"}


# Obsidian

def test_a_note_is_added_found_asked_and_quoted_in_obsidian(desk):
    (desk.vault / "new.md").write_text("---\nauthor: Lin\n---\n# New\n\nA coat of chitosan lowered the pressure rise.\n", encoding="utf-8")
    got = desk.plugin("obsidian", """
        const p = await h.open('new.md'), say = () => p.ui.status.textContent, out = {};
        await h.until(() => p.state.connection && p.root.lines('memo-name').length, 'connected by itself');
        out.project = p.root.lines('memo-project');
        out.chips = p.root.lines('memo-chip');
        await p.root.button('Add to the project').click();
        out.offered = p.root.lines('memo-pick');
        await p.root.button('Add the selected').click();
        out.added = say();
        out.chipsThen = p.root.lines('memo-chip')[0];
        out.scope = p.root.lines('memo-on');
        p.ui.question.value = 'chitosan pressure';
        await p.ui.question.fire('keydown', { key: 'Enter' });
        out.found = await h.until(() => p.root.lines('memo-card').length && p.root.lines('memo-card'));
        await p.root.button('Whole project').click();
        p.ui.question.value = 'pressure rise per day';
        await p.root.button('Search').click();
        out.foundAll = p.ui.found.querySelectorAll('.memo-name').map(e => e.textContent).sort();
        await p.ui.found.button('coated').click();
        out.opened = h.opened.slice();
        const card = p.ui.found.children.find(c => c.textContent.includes('coated'));
        await card.button('Insert quotation').click();
        p.ui.question.value = 'How much was the pressure rise?';
        await p.root.button('Ask').click();
        out.sent = say();
        await h.until(() => p.state.thread && p.state.thread.messages.length === 2 && !p.state.thread.busy, 'the answer');
        await h.until(() => p.root.lines('memo-answer').length);
        out.answer = p.root.lines('memo-answer')[0];
        out.sources = p.ui.thread.querySelectorAll('li').map(e => e.textContent);
        await p.ui.thread.querySelector('li').button(out.sources[0]).click();
        out.openedThen = h.opened.slice(-1);
        await p.root.button('Write into a note').click();
        out.note = h.fs.readFileSync(h.abs('new.md'), 'utf8');
        out.threads = p.ui.threads.children.map(o => o.textContent);
        return out;""", properties={"new.md": {"author": "Lin", "tags": ["#fouling"]}})
    out = got["out"]
    assert out["project"] == ["默认研究项目"] and out["chips"][0] == "Not in the project"
    assert out["offered"] == ["new"] and out["added"] == "1 added" and out["chipsThen"] == "Searchable" and out["scope"] == ["This file"]
    assert len(out["found"]) == 1 and "chitosan" in out["found"][0] and "My note" in out["found"][0]
    assert {"coated", "meeting", "new"} >= set(out["foundAll"]) >= {"coated", "meeting"}
    assert out["opened"] == ["papers/coated.pdf#page=2"]
    assert "> They showed" in out["note"] or "> The pressure rise was 1.8 kPa per day." in out["note"]
    assert "[[papers/coated.pdf#page=2|coated, p. 2]]" in out["note"]
    assert out["sent"] == "Asked; waiting for the answer…" and "1.8 kPa [1]" in out["answer"] and len(out["sources"]) == 2
    assert out["openedThen"][0].split("#")[0] in {"papers/coated.pdf", "meeting.md", "new.md"}
    assert "## How much was the pressure rise?" in out["note"] and out["threads"][0] == "New conversation" and len(out["threads"]) == 2
    document = next(d for d in desk.documents() if d["title"] == "new")
    assert document["authors"] == ["Lin"] and document["source_key"] == "new.md"
    # one process for all of it, and one for what can take long
    assert got["started"] == 2 * [["--memo-agent", "--workspace", str(desk.ws.store.root), "--connector-serve"]]


def test_what_the_vault_does_is_followed(desk):
    out = desk.plugin("obsidian", """
        const p = await h.open('meeting.md'), out = {};
        await h.until(() => p.state.documents.length === 2);
        h.fs.writeFileSync(h.abs('meeting.md'), '# Meeting\\n\\nWe doubted the calibration of the gauge.\\n');
        await h.fire('vault', 'modify', h.find('meeting.md'));
        await h.until(async () => {
          p.ui.question.value = 'calibration';
          await p.root.button('Search').click();
          return p.root.lines('memo-card').some(c => c.includes('calibration'));
        }, 'the edit');
        out.found = p.root.lines('memo-card').length;
        h.fs.renameSync(h.abs('meeting.md'), h.abs('notes of the meeting.md'));
        h.app.active = 'notes of the meeting.md';
        await h.fire('vault', 'rename', h.find('notes of the meeting.md'), 'meeting.md');
        await h.until(() => p.state.documents.some(d => d.source_key === 'notes of the meeting.md'), 'the new name');
        await h.fire('workspace', 'file-open');
        out.chip = p.root.lines('memo-chip')[0];
        h.fs.unlinkSync(h.abs('papers/coated.pdf'));
        await h.fire('vault', 'delete', { path: 'papers/coated.pdf' });
        await h.until(() => p.state.documents.find(d => d.title === 'coated').state === 'unavailable', 'the loss');
        p.ui.documents.box.open = true;
        await p.ui.documents.box.fire('toggle');
        out.list = p.root.lines('memo-item');
        const row = p.ui.documents.body.all().find(e => e.classList.contains('memo-item') && e.textContent.includes('coated'));
        await row.button('Remove').click();
        out.after = p.state.documents.map(d => d.title);
        return out;""")["out"]
    assert out["found"] == 1 and out["chip"] == "Searchable"
    assert any("coated" in row and "The source is missing" in row for row in out["list"]) and out["after"] == ["notes of the meeting"]
    assert {d["title"]: d["source_key"] for d in desk.documents() if d["state"] != "removed"} == {"notes of the meeting": "notes of the meeting.md"}


def test_what_is_being_written_is_saved_and_read_before_a_question(desk):
    out = desk.plugin("obsidian", """
        const p = await h.open('meeting.md'), out = {};
        await h.until(() => p.state.documents.length === 2);
        h.app.writing = [{ file: h.find('meeting.md'), save: async () => h.fs.writeFileSync(h.abs('meeting.md'), '# Meeting\\n\\nThe gauge was off.\\n') }];
        p.ui.question.value = 'gauge';
        await p.root.button('Search').click();
        out.found = p.root.lines('memo-card');
        h.app.writing[0].save = async () => h.fs.writeFileSync(h.abs('meeting.md'), '# Meeting\\n\\nThe pressure rise was 1.8 kPa, we said.\\n');
        p.ui.question.value = 'How much was the pressure rise?';
        await p.root.button('Ask').click();
        await h.until(() => p.state.thread && p.state.thread.messages.length === 2 && !p.state.thread.busy, 'the answer');
        out.answer = p.root.lines('memo-answer');
        return out;""")["out"]
    assert len(out["found"]) == 1 and "The gauge was off." in out["found"][0] and "1.8 kPa" in out["answer"][0]


def test_a_folder_is_added_after_a_look_and_one_bad_file_does_not_stop_it(desk):
    for name in ("a.md", "b.txt"):
        (desk.vault / "Reading").mkdir(exist_ok=True)
        (desk.vault / "Reading" / name).write_text("Membranes foul.\n", encoding="utf-8")
    (desk.vault / "Reading" / "broken.pdf").write_bytes(b"no pdf")
    (desk.vault / "Reading" / "table.xlsx").write_bytes(b"x")
    out = desk.plugin("obsidian", """
        const p = await h.open('meeting.md'), items = [], out = {};
        await h.until(() => p.state.documents.length === 2);
        const menu = { addItem: act => act({ setTitle(x) { this.title = x; return this; }, setIcon() { return this; }, onClick(f) { items.push({ title: this.title, act: f }); return this; } }) };
        await h.fire('workspace', 'file-menu', menu, h.find('Reading'));
        out.menu = items.map(i => i.title);
        items[0].act();
        out.offered = await h.until(() => p.root.lines('memo-pick').length && p.root.lines('memo-pick'));
        await p.root.button('Add the selected').click();
        out.said = p.ui.status.textContent;
        out.now = p.state.documents.map(d => d.title).sort();
        p.ui.tasks.box.open = true;
        await p.ui.tasks.box.fire('toggle');
        out.tasks = p.ui.tasks.body.children.map(c => c.textContent);
        return out;""")["out"]
    assert out["menu"] == ["Add to the Memo project (3)"] and len(out["offered"]) == 3
    assert out["said"] == "1 could not be added: The PDF is damaged" and {"a", "b"} < set(out["now"]) and "damaged" in out["tasks"][0]


def test_the_whole_vault_is_added_without_what_memorive_wrote_and_an_answer_runs_nothing(desk):
    (desk.vault / "Memorive").mkdir()
    (desk.vault / "Memorive" / "How much.md").write_text("# How much\n\nThe rise was 1.8 kPa [1].\n", encoding="utf-8")
    out = desk.plugin("obsidian", """
        const p = await h.open('meeting.md'), out = {}, paths = list => h.plugin.files(list).map(f => f.path).sort();
        out.whole = paths([h.find('')]);
        out.own = paths([h.find('Memorive')]);
        const el = p.ui.status;
        h.plugin.host({ register() {}, contentEl: {} }).markdown(el, 'Look:\\n```dataviewjs\\nrun()\\n```\\ndone');
        out.shown = el.textContent;
        return out;""")["out"]
    assert out["whole"] == ["meeting.md", "papers/coated.pdf"] and out["own"] == ["Memorive/How much.md"]
    assert out["shown"] == "Look:\n```\nrun()\n```\ndone"


def test_the_results_note_keeps_what_the_reader_wrote(desk):
    (desk.vault / "lin.md").write_text("# Lin\n\nFibres.\n", encoding="utf-8")
    desk.bring(desk.notes, items=[{"title": "Lin on fibres", "path": "lin.md", "authors": ["Lin"], "year": "2024"}])
    out = desk.plugin("obsidian", """
        const p = await h.open('lin.md'), out = {};
        await h.until(() => p.state.documents.length === 3);
        p.ui.outputs.box.open = true;
        await p.ui.outputs.box.fire('toggle');
        await h.until(() => p.ui.outputs.body.querySelector('summary'), 'the results');
        out.parts = p.ui.outputs.body.querySelectorAll('summary').map(e => e.textContent);
        await p.root.button('Write into the results note').click();
        out.said = p.ui.status.textContent;
        const file = h.abs('Memorive/Lin on fibres (Memo).md');
        h.fs.appendFileSync(file, '\\nMine.\\n');
        await p.root.button('Write into the results note').click();
        out.again = h.fs.readFileSync(file, 'utf8');
        h.fs.writeFileSync(file, out.again.replace('Lin (2024)', 'Lin, corrected'));
        await p.root.button('Write into the results note').click();
        out.conflict = p.ui.status.textContent;
        out.kept = h.fs.readFileSync(file, 'utf8').includes('Lin, corrected');
        out.files = h.fs.readdirSync(h.abs('Memorive')).length;
        return out;""")["out"]
    assert out["parts"] == ["书目"] and "Written" in out["said"] and out["again"].count("Mine.") == 1 and "Lin (2024)" in out["again"]
    assert "not overwritten" in out["conflict"] and out["kept"] is True and out["files"] == 2
    # Memorive's own properties head the note it wrote, and the next write-back keeps them and the reader's text.
    header = out["again"].split("---\n")[1]
    assert 'memo_kind: "paper"' in header and 'memo_status: "active"' in header and 'memo_basis: ["[[lin.md]]"]' in header


def test_the_reader_s_own_properties_stay_when_memorive_writes_its_own(desk):
    (desk.vault / "lin.md").write_text("# Lin\n\nFibres.\n", encoding="utf-8")
    desk.bring(desk.notes, items=[{"title": "Lin on fibres", "path": "lin.md", "authors": ["Lin"], "year": "2024"}])
    out = desk.plugin("obsidian", """
        const p = await h.open('lin.md'), out = {};
        await h.until(() => p.state.documents.length === 3);
        p.ui.outputs.box.open = true;
        await p.ui.outputs.box.fire('toggle');
        await h.until(() => p.ui.outputs.body.querySelector('summary'), 'the results');
        await p.root.button('Write into the results note').click();
        const file = h.abs('Memorive/Lin on fibres (Memo).md'), text = h.fs.readFileSync(file, 'utf8');
        h.fs.writeFileSync(file, text.replace('---\\n', '---\\nrating: 5\\n'));
        await p.root.button('Write into the results note').click();
        out.said = p.ui.status.textContent;
        out.text = h.fs.readFileSync(file, 'utf8');
        return out;""")["out"]
    assert "Written" in out["said"]
    header = out["text"].split("---\n")[1]
    assert header.startswith("rating: 5\n") and header.count("memo_id:") == 1


def test_a_panel_says_what_is_wrong_and_goes_on_when_it_is_right(desk):
    out = desk.plugin("obsidian", """
        const out = {}, installed = h.request.installed;
        h.plugin.found = '';
        const p = await h.open('meeting.md');
        out.missing = p.root.lines('memo-connect');
        h.plugin.found = installed + '\\\\Memorive.exe';
        await p.root.button('Try again').click();
        await h.until(() => p.state.connection && p.state.documents.length === 2);
        h.plugin.bridge.lanes.quick.process.kill();
        await h.wait(300);
        p.ui.question.value = 'pressure';
        await p.root.button('Whole project').click();
        await p.root.button('Search').click();
        out.found = p.root.lines('memo-card').length;
        p.ui.question.value = '';
        await p.root.button('Search').click();
        out.empty = p.ui.status.textContent;
        out.warn = p.ui.status.className;
        return out;""", language="en")["out"]
    assert "Memorive was not found" in out["missing"][0] and out["found"] == 2
    assert out["empty"] == "Write something first" and out["warn"] == "memo-status memo-warn"


def test_the_memory_folder_is_offered_in_obsidian_and_said_when_there_is_none(desk):
    # This workspace lies outside a data folder: there is no memory folder, and the panel says so in words.
    out = desk.plugin("obsidian", """
        const p = await h.open('meeting.md'), out = {};
        await h.until(() => p.state.connection && p.state.documents.length === 2);
        out.command = h.plugin.commandsMade.some(c => c.id === 'open-memory-folder');
        await p.root.button('Memory folder').click();
        await h.until(() => p.ui.status.textContent, 'the answer');
        out.said = p.ui.status.textContent;
        out.opened = h.opened.slice();
        return out;""", language="en")["out"]
    assert out["command"] is True and out["opened"] == []
    assert out["said"] == "This workspace is not in a Memorive data folder, so it has no memory folder"


def test_a_note_that_is_only_read_is_not_written_into(desk):
    out = desk.plugin("obsidian", """
        const p = await h.open('meeting.md'), out = {}, before = h.fs.readFileSync(h.abs('meeting.md'), 'utf8');
        await h.until(() => p.state.documents.length === 2);
        h.app.mode = 'preview';
        p.ui.question.value = 'pressure';
        await p.root.button('Search').click();
        await p.ui.found.button('Copy quotation').click();
        out.copied = h.app.copied;
        out.same = h.fs.readFileSync(h.abs('meeting.md'), 'utf8') === before;
        return out;""")["out"]
    assert out["same"] is True and "We doubted" in out["copied"] and "[[meeting.md|meeting]]" in out["copied"]


def test_a_connection_that_is_gone_is_chosen_anew(desk):
    out = desk.plugin("obsidian", """
        const p = await h.open('meeting.md'), out = {};
        await h.until(() => p.state.documents.length === 2);
        out.chosen = h.request.data.connection;
        h.plugin.settings.connection = 'conn_gone';
        await p.refresh();
        await h.until(() => p.state.connection && h.plugin.settings.connection === out.chosen, 'the connection');
        out.documents = p.state.documents.length;
        return out;""")["out"]
    assert out["chosen"] == desk.notes["id"] and out["documents"] == 2


def test_with_memo_closed_a_question_waits(desk):
    out = desk.plugin("obsidian", """
        const p = await h.open('meeting.md'), out = {};
        await h.until(() => p.state.documents.length === 2);
        p.ui.question.value = 'How much?';
        await p.root.button('提问').click();
        out.said = p.ui.status.textContent;
        p.ui.tasks.box.open = true;
        await p.ui.tasks.box.fire('toggle');
        out.tasks = p.root.lines('memo-card');
        return out;""", open_=False, language="zh")["out"]
    assert out["said"] == "等 Memo 打开以后开始" and len(out["tasks"]) == 1 and "How much?" in out["tasks"][0]


# Zotero

NOTE = {"type": "note", "key": "NOTE0001", "parent": "ITEM0001", "note": "<p>I doubt the pressure rise.</p><p>Ask Ada.</p>"}
ANNOTATION = {"type": "annotation", "key": "ANNO0001", "parent": "PDF00001", "annotationText": "rise of 1.8 kPa per day", "annotationComment": "I doubt this number.",
              "annotationPosition": '{"pageIndex": 1}'}
PAPER = {"type": "paper", "key": "ITEM0001", "fields": {"title": "Coated fibres", "date": "2024-05-01", "DOI": "10.1/x", "abstractNote": "They coated fibres.", "citationKey": "ada2024"},
         "creators": [{"firstName": "Ada", "lastName": "Example"}], "tags": ["fouling"]}


def library(desk, *more):
    path = Path(desk.paper()["path"])
    return [PAPER, {"type": "file", "key": "PDF00001", "parent": "ITEM0001", "path": str(path), "attachmentFilename": "coated.pdf"}, ANNOTATION, NOTE,
            {"type": "note", "key": "NOTE0002", "parent": "ITEM0001", "note": "<p>Made by Memo.</p>", "tags": ["Memorive"]}, *more]


def test_a_paper_is_added_with_its_notes_and_annotations_in_zotero(desk):
    out = desk.plugin("zotero", """
        const p = await h.open(h.byKey('ITEM0001')), out = {};
        out.prefs = [h.prefs['extensions.memorive.connectionName'], h.made.menus.map(m => m.target)];
        out.chip = p.root.lines('memo-chip');
        await p.root.button('Add to the project').click();
        out.offered = p.root.lines('memo-pick');
        await p.root.button('Add the selected').click();
        out.added = p.ui.status.textContent;
        out.then = p.root.lines('memo-chip')[0];
        out.column = [h.made.columns[0].dataProvider(h.byKey('ITEM0001')), h.made.columns[0].dataProvider(h.byKey('PDF00001'))];
        p.ui.question.value = 'pressure rise doubt number';
        await p.root.button('Search').click();
        out.kinds = p.ui.found.querySelectorAll('.memo-chip').map(e => e.textContent);
        const mine = p.ui.found.children.find(c => c.textContent.includes('My comment'));
        out.card = mine.textContent;
        await mine.button('Coated fibres').click();
        out.opened = h.opened.slice();
        await mine.button('Copy quotation').click();
        out.copied = h.Zotero.copied;
        return out;""", items=library(desk))["out"]
    assert out["prefs"] == ["Library · 默认研究项目", ["main/library/item", "main/library/collection"]]
    assert out["chip"] == ["Not in the project"] and out["added"] == "2 added" and out["then"] == "Searchable"
    assert [row.split("1 annotations")[0] for row in out["offered"]][0] == "Coated fibres" and len(out["offered"]) == 2
    assert out["column"] == ["Searchable", "Searchable"] and {"Paper", "Document", "My note", "My annotation"} & set(out["kinds"])
    assert "rise of 1.8 kPa per day" in out["card"] and "I doubt this number." in out["card"]
    assert out["opened"] == ["zotero://open-pdf/library/items/PDF00001?page=2&annotation=ANNO0001"] and "Coated fibres" in out["copied"]
    found = {d["source_key"]: d for d in desk.documents() if d["connection_id"] == desk.library["id"]}
    assert set(found) == {"ITEM0001:PDF00001", "ITEM0001:note:NOTE0001"}
    paper = found["ITEM0001:PDF00001"]
    assert (paper["authors"], paper["year"], paper["doi"], paper["citation_key"]) == (["Ada Example"], "2024", "10.1/x", "ada2024")
    # The creators as Zotero holds them, for the short name: the family name is not cut out of a joined string.
    assert paper["creators"] == [{"creatorType": "author", "lastName": "Example", "firstName": "Ada"}]


def test_an_answer_and_results_become_child_notes(desk):
    desk.bring(desk.library, items=[desk.paper(abstract="They coated fibres.")])
    out = desk.plugin("zotero", """
        const p = await h.open(h.byKey('ITEM0001')), out = {}, paper = h.byKey('ITEM0001');
        const notes = () => paper.children.filter(i => i.type === 'note' && i.hasTag('Memorive')), known = new Set(notes());
        p.ui.question.value = 'How much was the pressure rise?';
        await p.root.button('Ask').click();
        await h.until(() => p.state.thread && p.state.thread.messages.length === 2 && !p.state.thread.busy, 'the answer');
        await p.root.button('Save as a child note').click();
        out.saved = p.ui.status.textContent;
        const answer = notes().find(n => !known.has(n));
        out.answer = answer.note;
        known.add(answer);
        p.ui.outputs.box.open = true;
        await p.ui.outputs.box.fire('toggle');
        await h.until(() => p.ui.outputs.body.querySelector('summary'), 'the results');
        await p.root.button('Write into a child note').click();
        out.kept = p.ui.status.textContent;
        const results = notes().find(n => !known.has(n));
        out.first = results.note;
        results.note = results.note.replace(/\\n/g, '').replace('<p></p></div>', '<p>I doubt it.</p></div>');
        await p.root.button('Write into a child note').click();
        out.again = [p.ui.status.textContent, (results.note.match(/I doubt it\\./g) || []).length, notes().length];
        results.note = results.note.replace('They coated fibres.', 'I changed this.');
        await p.root.button('Write into a child note').click();
        out.conflict = [p.ui.status.textContent, results.note.includes('I changed this.'), notes().length];
        out.offer = (await h.plugin.records([paper])).map(r => r.source_key);
        return out;""", items=library(desk))["out"]
    assert out["saved"] == "Saved as a note" and "<h1>How much was the pressure rise?</h1>" in out["answer"] and "zotero://open-pdf" in out["answer"]
    assert "Written" in out["kept"] and "<h1>Coated fibres</h1>" in out["first"]
    assert "Written" in out["again"][0] and out["again"][1:] == [1, 3]
    assert "not overwritten" in out["conflict"][0] and out["conflict"][1:] == [True, 4]
    assert out["offer"] == ["ITEM0001:PDF00001", "ITEM0001:note:NOTE0001"]  # what Memorive wrote is not brought in


def test_what_changes_in_the_library_is_followed(desk):
    out = desk.plugin("zotero", """
        const p = await h.open(h.byKey('ITEM0001')), out = {}, look = () => p.state.documents.filter(d => d.item_key === 'ITEM0001');
        await h.until(() => look().length === 1);
        const annotation = h.byKey('ANNO0001');
        annotation.annotationComment = 'The calibration was off.';
        await h.changed('modify', annotation);
        await h.until(async () => {
          p.ui.question.value = 'calibration';
          await p.root.button('Search').click();
          return p.root.lines('memo-card').some(c => c.includes('calibration'));
        }, 'the annotation');
        out.found = p.root.lines('memo-card');
        const file = h.byKey('PDF00001');
        file.path = '';
        await h.changed('modify', file);
        await h.until(() => look()[0].state !== 'active', 'the loss');
        out.state = [look()[0].state, h.made.columns[0].dataProvider(h.byKey('ITEM0001'))];
        return out;""", items=library(desk), **added(desk))["out"]
    assert len(out["found"]) == 1 and "The calibration was off." in out["found"][0]
    assert out["state"][0] in {"changed", "unavailable"} and out["state"][1] == "The source changed"


def added(desk):
    """The paper of library() is in the project, as the plugin brings it in."""
    desk.bring(desk.library, items=[desk.paper(annotations=[{"id": "ANNO0001", "text": "rise of 1.8 kPa per day", "comment": "I doubt this number.", "page": 2}],
                                              title="Coated fibres")])
    return {}


def test_what_changed_while_zotero_was_closed_is_read_once(desk):
    added(desk)
    out = desk.plugin("zotero", """
        const out = {}, plugin = h.plugin;
        await plugin.look();
        h.byKey('ANNO0001').annotationComment = 'The calibration was off.';
        h.byKey('ANNO0001').dateModified = '2026-02-02 00:00:00';
        const sent = [], call = plugin.call.bind(plugin);
        plugin.call = (method, ...rest) => { sent.push(method); return call(method, ...rest); };
        out.first = await plugin.catchUp();
        out.second = await plugin.catchUp();
        out.sent = sent;
        return out;""", items=library(desk))["out"]
    assert out["first"] == 1 and out["second"] == 0 and out["sent"].count("update") == 1


def test_what_is_erased_in_zotero_is_not_found_any_more(desk):
    """Zotero erases an annotation at once: it tells of the attachment ('refresh'), then of the annotation, which is not there any more."""
    added(desk)
    out = desk.plugin("zotero", """
        const p = await h.open(h.byKey('ITEM0001')), out = {}, mine = () => p.state.documents.filter(d => d.item_key === 'ITEM0001');
        const search = async words => { p.ui.question.value = words; await p.root.button('Search').click(); return p.root.lines('memo-card').filter(c => c.startsWith('My')); };
        await h.until(() => mine().length === 1);
        await h.plugin.catchUp();
        const annotation = h.byKey('ANNO0001');
        out.before = await search('doubt this number');
        h.items.delete(annotation.id);
        await h.changed('refresh', h.byKey('PDF00001'));
        await h.changed('delete', annotation);
        out.after = await search('doubt this number');  // at once
        out.again = await h.plugin.catchUp();
        // While Zotero was closed, by a sync: nothing that is left is newer.
        h.items.set(annotation.id, annotation);
        await h.changed('add', annotation);
        await h.plugin.settle();
        out.back = await search('doubt this number');
        h.items.delete(annotation.id);
        out.later = [await h.plugin.catchUp(), await search('doubt this number')];
        // The paper itself is erased.
        for (const key of ['NOTE0001', 'NOTE0002', 'PDF00001', 'ITEM0001']) h.items.delete(h.byKey(key).id);
        out.gone = await h.plugin.catchUp();
        await h.until(() => mine().every(d => d.state !== 'active'), 'the paper that was erased');
        return out;""", items=library(desk))["out"]
    assert len(out["before"]) == 1 and out["after"] == [] and out["again"] == 0
    assert len(out["back"]) == 1 and out["later"] == [1, []]
    assert out["gone"] == 1


def test_several_papers_are_looked_through_in_memorive(desk):
    path = str(desk.storage / "PDF00002" / "other.pdf")
    pdf(Path(path), "Other fibres.")
    items = library(desk, {"type": "paper", "key": "ITEM0002", "fields": {"title": "Other fibres"}}, {"type": "file", "key": "PDF00002", "parent": "ITEM0002", "path": path},
                    {"type": "paper", "key": "ITEM0003", "fields": {"title": "No file"}}, {"type": "file", "key": "PDF00003", "parent": "ITEM0003", "path": str(desk.root / "gone.pdf")},
                    {"type": "paper", "key": "ITEM0004", "fields": {"title": "A book", "abstractNote": "About fouling."}})
    got = desk.plugin("zotero", """
        const menu = h.made.menus[0].menus[0], papers = ['ITEM0001', 'PDF00001', 'ITEM0002', 'ITEM0003', 'ITEM0004'].map(h.byKey);
        menu.onCommand({}, { items: papers });
        await h.until(() => h.opened.length, 'Memo');
        return { opened: h.opened };""", items=items)
    assert got["notices"] == ["Looking…", "Sent to Memo: confirm it under Connections & sync (4)"] and got["out"]["opened"][0].endswith("Memorive.exe")
    [waiting] = [desk.connections.waiting(p["id"]) for p in desk.connections.state("default")["previews"]]
    shown = {row["title"]: row.get("problem") for row in waiting["items"]}
    assert shown["No file"] == "ATTACHMENT_MISSING" and shown["A book"] is None and len(shown) == 5


def test_a_group_library_is_its_own(desk):
    out = desk.plugin("zotero", """
        for (const i of h.items.values()) i.libraryID = 2;
        const p = await h.open(h.byKey('ITEM0001')), out = {};
        await p.root.button('Add to the project').click();
        await p.root.button('Add the selected').click();
        out.keys = p.state.documents.filter(d => d.item_key).map(d => d.source_key).sort();
        out.state = h.made.columns[0].dataProvider(h.byKey('ITEM0001'));
        p.ui.question.value = 'pressure rise doubt number';
        await p.root.button('Search').click();
        await p.ui.found.children.find(c => c.textContent.includes('My comment')).button('Coated fibres').click();
        out.opened = h.opened.slice();
        return out;""", items=library(desk))["out"]
    assert out["keys"] == ["777:ITEM0001:PDF00001", "777:ITEM0001:note:NOTE0001"] and out["state"] == "Searchable"
    assert out["opened"] == ["zotero://open-pdf/groups/777/items/PDF00001?page=2&annotation=ANNO0001"]


def test_marked_text_in_the_reader_is_found_or_asked(desk):
    added(desk)
    out = desk.plugin("zotero", """
        const p = await h.open(h.byKey('PDF00001')), out = {};
        const box = new h.El(h.doc, 'div');
        h.listeners.renderTextSelectionPopup({ reader: {}, doc: h.doc, params: { annotation: { text: 'pressure rise' } }, append: e => box.append(e) });
        out.buttons = box.querySelectorAll('button').map(b => b.textContent);
        await box.button('Find in the Memo project').click();
        await h.until(() => p.root.lines('memo-card').length);
        out.found = p.ui.question.value;
        out.pane = h.win.ZoteroContextPane.collapsed;
        await box.button('Ask about this').click();
        out.question = p.ui.question.value;
        out.asked = p.state.thread;
        const empty = new h.El(h.doc, 'div');
        h.listeners.renderTextSelectionPopup({ reader: {}, doc: h.doc, params: { annotation: { text: '' } }, append: e => empty.append(e) });
        out.empty = empty.childNodes.length;
        return out;""", items=library(desk))["out"]
    assert out["buttons"] == ["Find in the Memo project", "Ask about this"] and (out["found"], out["question"]) == ("pressure rise", "> pressure rise\n\n")
    assert out["pane"] is False and out["asked"] is None and out["empty"] == 0


def test_the_panel_is_for_papers_and_goes_with_the_plugin(desk):
    out = desk.plugin("zotero", """
        const out = {};
        const folder = new h.Item('paper', { key: 'FEED0001', isFeedItem: true });
        out.feed = await h.open(folder);
        const p = await h.open(h.byKey('PDF00001'));
        out.chip = p.root.lines('memo-chip')[0];
        h.sandbox.shutdown();
        out.left = [p.root.childNodes.length, h.Zotero.MemoriveCompanion === undefined, h.doc.documentElement.childNodes.length];
        h.end = () => {};
        return out;""", items=library(desk))["out"]
    assert out == {"feed": None, "chip": "Not in the project", "left": [0, True, 0]}


# both

def two_sentences(desk):
    """An answer of two sentences, each citing another material: [1] coated, [2] meeting."""
    def model(**asked):
        made = desk.model(**asked)
        if "answer" in made["response"]:
            made["response"]["answer"] = "The rise was 1.8 kPa per day [1]. It was doubted at the meeting [2]."
        return made
    desk.ws.model = model
    return desk.ask()


SELECT_SECOND = """
        const p = await h.open(%s), out = {};
        await h.until(() => p.state.connection && p.state.threads.length, 'connected');
        p.ui.threads.value = p.state.threads[0].id;
        await p.ui.threads.fire('change');
        await h.until(() => p.state.thread && p.state.thread.messages.length === 2, 'the answer');
        const card = p.ui.thread.querySelector('.memo-assistant'), body = card.querySelector('.memo-answer'), view = body.ownerDocument.defaultView;
        const draft = async () => { await card.button('Submit as a knowledge draft').click();
          return card.querySelectorAll('.memo-pick').map(l => [l.querySelector('input').checked, l.textContent.split(' · ')[0]]); };
        body.contains = node => node === body;
        view.getSelection = () => ({ rangeCount: 1, anchorNode: body, focusNode: body, toString: () => 'It was doubted at the meeting' });
        out.second = await draft();
        await card.button('Submit the draft').click();
        out.sent = p.ui.status.textContent;"""


@pytest.mark.parametrize("host", ["obsidian", "zotero"])
def test_a_sentence_selected_in_an_answer_sends_only_its_sources_in_a_draft(desk, host):
    two_sentences(desk)
    out = desk.plugin(host, SELECT_SECOND % ("h.byKey('ITEM0001')" if host == "zotero" else "'meeting.md'") + """
        view.getSelection = () => '';
        out.none = await draft();
        out.why = card.querySelector('.memo-draft').querySelector('p').textContent;
        await card.button('Submit the draft').click();
        out.refused = p.ui.status.textContent;
        return out;""", **({"items": library(desk)} if host == "zotero" else {}))["out"]
    assert out["second"] == [[False, "[1] coated"], [True, "[2] meeting"]] and out["sent"].startswith("Submitted")
    assert out["none"] == [[False, "[1] coated"], [False, "[2] meeting"]] and out["refused"] == "Tick at least one source"
    assert out["why"] == "No sentence of this answer is selected: tick the sources to send"
    [made] = desk.ws.store.list("feedback", "default")
    assert ["doubted" in desk.ws.index.read(r["id"], "default")["text"] for r in made["parents"]] == [True]


def test_the_numbers_of_a_selected_sentence_are_checked_under_the_answer(desk):
    # Nothing selected: the check says to select a sentence. The first sentence: 1.8 stands in the coated paper's sentence on
    # page 2, out of a table; it opens there. The second states no number. A check again shows the new one only. The third:
    # 2.9 stands in a row with one cell more than its table has headings; that cell is shown without a column name.
    (desk.vault / "meeting.md").write_text("# Meeting\n\nWe doubted the pressure rise of 1.8 kPa.\n\nTable 1. Pressure rise by gauge (kPa).\n\n"
                                           "| gauge | day 1 |\n|---|---|\n| A | 1.8 |\n| B | 2.9 | 3.2 |\n", encoding="utf-8")
    desk.bring(desk.notes, paths=["meeting.md"])

    def model(**asked):
        made = desk.model(**asked)
        if "answer" in made["response"]:
            made["response"]["answer"] = "The rise was 1.8 kPa per day [1]. It was doubted at the meeting [2]. Gauge B read 2.9 kPa [2]."
        return made
    desk.ws.model = model
    desk.ask()
    out = desk.plugin("obsidian", SELECT_SECOND.split("        out.second")[0] % "'meeting.md'" + """
        view.getSelection = () => '';
        const checking = async words => { view.getSelection = () => ({ rangeCount: 1, anchorNode: body, focusNode: body, toString: () => words });
          await card.button('Check the numbers').click(); return card.querySelector('.memo-check'); };
        out.none = (await checking('')).lines('memo-muted');
        const box = await checking('The rise was 1.8 kPa per day');
        out.first = { quote: box.lines('memo-quote'), names: box.lines('memo-name'), chips: box.lines('memo-chip'), muted: box.lines('memo-muted') };
        await box.querySelector('.memo-card').querySelector('button').click();
        out.opened = h.opened.slice(-1);
        out.second = (await checking('It was doubted at the meeting')).lines('memo-muted');
        out.boxes = card.querySelectorAll('.memo-check').length;
        out.third = (await checking('Gauge B read 2.9 kPa')).lines('memo-muted');
        return out;""")["out"]
    assert out["none"] == ["Select a sentence of the answer, then Check the numbers"]
    first = out["first"]
    assert first["names"] == ["Checked against the paper", "1.8"] and first["chips"] == ["Found; the sentence names no row or column"]
    assert first["quote"][0].startswith("The rise was 1.8 kPa per day") and "The pressure rise was 1.8 kPa per day." in first["quote"]
    assert out["opened"] == ["papers/coated.pdf#page=2"]
    assert out["second"] == ["The sentence states no number"] and out["boxes"] == 1
    assert "day 1 2.9 · 3.2" in out["third"] and not any("null" in line for line in out["third"]), out["third"]


def test_a_draft_leads_back_to_its_answer_and_to_its_sentences_as_they_were(desk):
    thread = two_sentences(desk)
    desk.plugin("obsidian", SELECT_SECOND % "'meeting.md'" + """
        return out;""")
    answer = next(m for m in desk.ws.store.get("thread", thread)["messages"] if m["role"] == "assistant")
    desk.ws.saves.save(thread, answer["id"], "The rise was 1.8 kPa per day [1]. It was confirmed later [2].",
                       desk.ws.saves.history(thread, answer["id"])["current_version_id"])
    out = desk.plugin("obsidian", """
        const p = await h.open('meeting.md'), out = {};
        await h.until(() => p.state.connection && p.root.lines('memo-name').length, 'connected');
        p.ui.outputs.box.open = true;
        await p.ui.outputs.box.fire('toggle');
        await h.until(() => p.ui.outputs.body.querySelector('summary'), 'the results');
        await p.ui.outputs.body.button('Back to the answer').click();
        out.thread = p.state.threadId;
        out.answer = p.root.lines('memo-answer').filter(text => text.includes('1.8 kPa'));
        out.then = [p.ui.thread.lines('memo-muted').slice(-1)[0], ...p.ui.thread.lines('memo-quote')];
        return out;""")["out"]
    assert out["thread"] == thread and out["answer"] == ["The rise was 1.8 kPa per day [1]. It was confirmed later [2]."]
    assert out["then"] == ["The draft was taken from this answer as it was then:", "It was doubted at the meeting [2]."]
