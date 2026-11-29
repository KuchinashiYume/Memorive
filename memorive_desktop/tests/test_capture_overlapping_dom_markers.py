"""The page and the recorder can see the same DOM turn through two independent markers."""
import json
from pathlib import Path
import shutil
import subprocess

import pytest


def test_marker_and_heading_on_one_turn_keep_both_roles_in_page_order(tmp_path):
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js is not installed")
    extension = Path(__file__).resolve().parents[1] / "source" / "memorive" / "sessions" / "companion" / "extension"
    script = tmp_path / "capture.cjs"
    script.write_text(r"""
const path = require("path");
const extension = process.argv[2];
global.location = new URL("https://chatgpt.com/c/synthetic");
global.Node = {TEXT_NODE: 3, DOCUMENT_POSITION_FOLLOWING: 4};
global.getComputedStyle = () => ({display: "block", visibility: "visible"});
global.Element = class {
  constructor(tag, attrs, children, order) {
    Object.assign(this, {tagName: tag.toUpperCase(), attrs, childNodes: children, order, nodeType: 1});
    this.children = children.filter(c => c.nodeType === 1);
    this.children.forEach(c => c.parentElement = this);
  }
  get textContent() { return this.childNodes.map(x => x.textContent).join(""); }
  getAttribute(key) { return this.attrs[key] ?? null; }
  getBoundingClientRect() { return {width: 160, height: 60}; }
  contains(node) { return this === node || this.children.some(child => child.contains(node)); }
  matches(selector) { return selector.split(",").some(raw => raw.trim().toUpperCase() === this.tagName); }
  closest() { return null; }
  querySelectorAll(selector) { return selector === "[data-conversation-role]" ? this.children : []; }
  compareDocumentPosition(other) { return this.order < other.order ? 4 : 2; }
};
const text = s => ({nodeType: 3, nodeValue: s, textContent: s});
const roles = ["user", "assistant", "user", "assistant"];
const turns = roles.map((role, i) => new Element("article", {"data-message-author-role": role}, [
  new Element("h4", {"data-conversation-role": role}, [text(role)], i),
  text(role === "user" ? "Repeat question" : "Answer " + i)
], i));
let listener;
global.window = {addEventListener() {}, removeEventListener() {}};
global.document = {
  title: "Synthetic", body: {innerText: ""}, addEventListener() {}, querySelector: () => null,
  querySelectorAll(selector) {
    if (selector === "[data-conversation-role]") return turns.map(t => t.children[0]);
    return turns.filter(turn => selector === '[data-message-author-role="' + turn.getAttribute("data-message-author-role") + '"]');
  }
};
let saved;
global.chrome = {runtime: {
  onMessage: {addListener(fn) {listener = fn;}, removeListener() {}},
  async sendMessage(msg) {saved = msg.conversation.messages; return {ok: true};}
}};
for (const file of ["site_profiles.js","recording.js","content.js"]) require(path.join(extension, file));
const ask = fields => new Promise(resolve => listener(fields, {}, resolve));
(async () => {
  const page = await ask({type: "MEMORIVE_CAPTURE_CURRENT_PAGE_GENERIC"});
  const start = await ask({type: "MEMORIVE_RECORDING_START", token:"synthetic", deadline:Date.now()+120000});
  const stop = await ask({type: "MEMORIVE_RECORDING_STOP", token:"synthetic"});
  console.log(JSON.stringify({page,start,stop,saved}));
})().catch(e => {console.error(e); process.exitCode=1;});
""", encoding="utf8")
    result = subprocess.run([node, str(script), str(extension)], capture_output=True, text=True,
                            encoding="utf8", timeout=12, check=True)
    reply = json.loads(result.stdout)
    assert reply["page"]["ok"], reply["page"]
    expected = [("user", "Repeat question"), ("assistant", "Answer 1"),
                ("user", "Repeat question"), ("assistant", "Answer 3")]
    assert [(row["role"], row["text"]) for row in reply["page"]["conversation"]["messages"]] == expected
    assert reply["start"]["state"]["message_count"] == 4
    assert reply["stop"]["state"]["status"] == "SAVED"
    assert [(row["role"], row["text"]) for row in reply["saved"]] == expected
