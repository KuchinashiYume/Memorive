// Runs the research page's real way back from an Agent's ids to the paper (base.js, evidence.js, card-entry.js) on a
// small stand-in page. In "ranges" the passage of a place is cut with code points of the supplementary planes (emoji)
// before its ranges, and ids are read from the ways an Agent writes them. In "paste", "card-only" and "misses" the page
// reads the sample projects of test_card_entry_page.py: each call of the page is written to stdout as a line of JSON
// and the reply, made by the real research workspace, is read from stdin, so the page follows the answers the service
// gives today. A message shows as its key, so the test reads which message shows.
//   usage: node card_entry_page.js ranges
//          node card_entry_page.js paste|card-only|misses '<json: project, paste(s), expected>'
const assert = require('node:assert/strict');
const path = require('node:path');
const readline = require('node:readline');

// ---- the page: elements with the parts the scripts use
class El {
  constructor(tag) {
    Object.assign(this, {tagName: tag.toUpperCase(), childNodes: [], attrs: {}, dataset: {}, className: '', id: '', hidden: false,
      disabled: false, parentNode: null, value: '', title: '', listeners: {}, scrollTop: 0});
  }
  get children() { return this.childNodes.filter(c => c instanceof El); }
  get isConnected() { let e = this; while (e.parentNode) e = e.parentNode; return e === page.documentElement; }
  append(...nodes) { for (const n of nodes) { const node = n instanceof El ? n : {text: String(n)}; node.parentNode = this; this.childNodes.push(node); } }
  replaceChildren(...nodes) { this.childNodes.forEach(c => { c.parentNode = null; }); this.childNodes = []; this.append(...nodes); }
  remove() { if (this.parentNode) { this.parentNode.childNodes = this.parentNode.childNodes.filter(c => c !== this); this.parentNode = null; } }
  get textContent() { return this.childNodes.map(c => c instanceof El ? c.textContent : c.text).join(''); }
  set textContent(v) { this.replaceChildren(...(v === '' || v == null ? [] : [String(v)])); }
  setAttribute(k, v) { this.attrs[k] = String(v); }
  getAttribute(k) { return this.attrs[k] ?? null; }
  addEventListener(type, fn) { (this.listeners[type] ||= []).push(fn); }
  fire(type, event = {}) { for (const fn of this.listeners[type] || []) fn({preventDefault() {}, ...event}); }
  scrollIntoView() {}
  select() { this.selected = true; }
  get classList() {
    const list = () => this.className.split(/\s+/).filter(Boolean), set = l => { this.className = l.join(' '); };
    return {contains: c => list().includes(c), add: c => set([...new Set([...list(), c])]), remove: c => set(list().filter(x => x !== c)),
      toggle: (c, on) => set([...list().filter(x => x !== c), ...(on ? [c] : [])])};
  }
  // One compound selector: tag, #id, .class and [data-name="value"] parts.
  is(selector) {
    return (selector.match(/[#.]?[\w-]+|\[[^\]]+\]/g) || []).every(part => {
      if (part[0] === '#') return this.id === part.slice(1);
      if (part[0] === '.') return this.classList.contains(part.slice(1));
      if (part[0] === '[') {
        const [, name, value] = part.match(/^\[data-([\w-]+)="(.*)"\]$/);
        return this.dataset[name.replace(/-(\w)/g, (_, c) => c.toUpperCase())] === value;
      }
      return this.tagName === part.toUpperCase();
    });
  }
  matches(selector) {  // descendant selectors: each part on an ancestor, the last on the element itself
    const parts = selector.trim().split(/\s+/);
    if (!this.is(parts.pop())) return false;
    for (let e = this.parentNode; parts.length && e instanceof El; e = e.parentNode) if (e.is(parts[parts.length - 1])) parts.pop();
    return !parts.length;
  }
  all() { return [this, ...this.children.flatMap(c => c.all())]; }
  querySelector(s) { return this.all().slice(1).find(e => e.matches(s)) || null; }
  querySelectorAll(s) { return this.all().slice(1).filter(e => e.matches(s)); }
  closest(s) { for (let e = this; e instanceof El; e = e.parentNode) if (e.matches(s)) return e; return null; }
  click() { return this.onclick?.(); }
}
const make = (tag, id) => Object.assign(new El(tag), {id: id || ''});
const page = {createElement: tag => new El(tag), documentElement: make('html')};
page.querySelector = s => page.documentElement.querySelector(s);
const panel = make('aside', 'memo-evidence-panel'), references = make('section', 'memo-reference-panel'),
  field = make('input', 'memo-entry-ids'), list = make('div', 'memo-evidence-list'), said = make('div', 'memo-evidence-status');
references.append(field, list);
panel.append(references, said);
page.documentElement.append(panel);

// ---- the service: the reply of each call comes from the test on stdin
const lines = readline.createInterface({input: process.stdin})[Symbol.asyncIterator]();
const opened = [];
global.document = page;
global.window = {pywebview: {api: {memo_open_evidence: async args => opened.push(args)}}};
global.Memorive = {
  i18n: {
    set: (e, key, values, attribute) => attribute ? e.setAttribute(attribute, key) : (e.textContent = key),
    text: key => key,
    marks: () => ({comma: '、'}),
  },
  service: {call: async (method, params) => {
    process.stdout.write(JSON.stringify({method, params}) + '\n');
    const reply = JSON.parse((await lines.next()).value);
    if (reply.error) throw Error(reply.error);
    return reply.result;
  }},
  // A material's title without its kind after it, as shared/words.js writes a paper's title: the card's kind is
  // known there, the sample's other layer names are not.
  words: {paperTitle: title => title.replace(/ · card$/i, ''), materialTitle: title => title},
};
const source = path.join(__dirname, '../ui/integrated/routes/chat');
for (const name of ['base.js', 'evidence.js', 'card-entry.js']) require(path.join(source, name));
const chat = Memorive.chatPage;

// Until the page has drawn what an action asked for: the replies come one by one, in turns of the event loop.
async function until(test) {
  for (let i = 0; i < 400 && !test(); i++) await new Promise(resolve => setTimeout(resolve, 5));
  assert.ok(test(), 'the page did not get there');
}
const settled = () => new Promise(resolve => setTimeout(resolve, 60));
// The words a part of the page says: each key, or the text written.
const words = e => e.all().filter(x => x !== e && !x.children.length).map(x => x.textContent).filter(Boolean);
// What the passage of a place has in bold for a role: its bold pieces of that role, joined.
const inBold = (passage, role) => passage.querySelectorAll('strong').filter(s => s.dataset.roles.split(' ').includes(role)).map(s => s.textContent).join('');
const codePoints = (text, start, end) => Array.from(text).slice(start, end).join('');

async function paste(text) {
  field.value = text;
  field.fire('paste');
}
// The project open on the page, as the page holds it.
async function openProject(project) {
  chat.project = project;
  chat.state = await Memorive.service.call('memo.state', {project});
}

async function test(scenario, given) {
  if (scenario === 'ranges') {
    // The sample string of the data rules (C and E share it; its é is an e and a combining accent): the second 5.71%
    // is code points [13, 18), UTF-16 [15, 20).
    const text = '甲\u{1F9EA}e\u0301|5.71%|乙\u{1F600}5.71%';
    assert.deepEqual(chat.utf16(text, [{start: 13, end: 18, role: 'quote'}]), [{start: 15, end: 20, role: 'quote'}]);
    assert.equal(text.slice(15, 20), '5.71%');
    // A range over the emoji itself takes both halves of it; ranges outside the text are cut to it, empty ones dropped.
    assert.deepEqual(chat.utf16(text, [{start: 1, end: 2, role: 'quote'}, {start: 16, end: 99, role: 'value_cell'}, {start: 5, end: 5, role: 'quote'}]),
      [{start: 1, end: 3, role: 'quote'}, {start: 18, end: 20, role: 'value_cell'}]);
    // Drawn: the quote in bold, the value inside it underlined as well, the text around it as written.
    const passage = chat.markedPassage(text, [{start: 11, end: 18, role: 'quote'}, {start: 13, end: 17, role: 'value_cell'}]);
    assert.equal(passage.textContent, text);
    assert.equal(inBold(passage, 'quote'), codePoints(text, 11, 18));
    assert.equal(inBold(passage, 'value_cell'), '5.71');
    assert.equal(passage.querySelector('.memo-entry-value').textContent, '5.71');
    assert.equal(passage.childNodes[0].text, codePoints(text, 0, 11));
    // The blank lines an excerpt starts and ends with are not drawn; the places stay where the service put them.
    const edged = chat.markedPassage('\n\n甲\u{1F600}乙\n', [{start: 4, end: 5, role: 'quote'}]);
    assert.equal(edged.textContent, '甲\u{1F600}乙');
    assert.equal(inBold(edged, 'quote'), '乙');
    // Ids as an Agent writes them: a call's arguments, names with a value after : = or ：, or the ids alone in a
    // sentence; a sentence's last stop is not part of an id.
    const ids = {project: 'project_ab12', paper_id: 'core-product-8393cd0c90e65ad93e45e44f', card_version_id: 'da69'.padEnd(64, '0'),
      entry_id: '9f5aca32-63c5-5507-b1ad-4a23a670afa5', anchor_id: '/key_data/6'};
    assert.deepEqual(chat.idsIn(JSON.stringify({method: 'memo.read_entry_evidence', arguments: ids})), ids);
    assert.deepEqual(chat.idsIn(`paper_id: ${ids.paper_id}, card_version_id = ${ids.card_version_id}; entry_id：${ids.entry_id}；anchor_id: ${ids.anchor_id}.`),
      {paper_id: ids.paper_id, card_version_id: ids.card_version_id, entry_id: ids.entry_id, anchor_id: ids.anchor_id});
    assert.deepEqual(chat.idsIn(`论文 ${ids.paper_id}，卡片版本 ${ids.card_version_id}，条目 ${ids.entry_id}，出处 \`${ids.anchor_id}\`。`),
      {paper_id: ids.paper_id, card_version_id: ids.card_version_id, entry_id: ids.entry_id, anchor_id: ids.anchor_id});
    assert.deepEqual(chat.idsIn('5.71% in Table 3, 12/06'), {});
    // In Markdown bold or with underscores around them, and a call whose arguments are an escaped JSON string: the
    // marks and escapes are no part of an id, and the project is kept.
    const shown = Object.entries(ids).map(([name, id]) => `${name}: **${id}**`).join(', ');
    assert.deepEqual(chat.idsIn(shown), ids);
    assert.deepEqual(chat.idsIn(Object.entries(ids).map(([name, id]) => `**${name}**: ${id}`).join(', ')), ids);
    assert.deepEqual(chat.idsIn(`__project__: ${ids.project}, paper_id: __${ids.paper_id}__, card_version_id: ${ids.card_version_id}, entry_id: ${ids.entry_id}, anchor_id: ${ids.anchor_id}`), ids);
    const named = {...ids, project: 'default'};  // a project id that has not the shape of a new one
    assert.deepEqual(chat.idsIn(JSON.stringify({name: 'memo_read_entry_evidence', arguments: JSON.stringify(named)})), named);
    // By shape the last one written counts, and a web address is no anchor.
    assert.deepEqual(chat.idsIn(`源文件 ${'1e'.padEnd(64, 'f')}，见 https://example.org/paper。论文 ${ids.paper_id}，卡片版本 ${ids.card_version_id}，条目 ${ids.entry_id}，出处 ${ids.anchor_id}`),
      {paper_id: ids.paper_id, card_version_id: ids.card_version_id, entry_id: ids.entry_id, anchor_id: ids.anchor_id});
    assert.equal(chat.idsIn(`见 https://example.org/paper/6`).anchor_id, undefined);
    // A project named whose value cannot be read is not the open project: it is said to be unreadable.
    assert.equal(chat.idsIn(`project: , paper_id: ${ids.paper_id}, card_version_id: ${ids.card_version_id}, entry_id: ${ids.entry_id}`).project, null);
    return;
  }
  await openProject(given.open || given.project);
  chat.renderEvidence();
  if (scenario === 'misses') {
    // Words with no ids: nothing is read, the page says it found none.
    await paste('top-5 error 5.71%');
    await settled();
    assert.equal(said.textContent, 'chat.entry.unknown');
    // Ids this project does not hold, an anchor the entry does not have, a project the ids name that is unknown or
    // cannot be read: each said as it is.
    for (const [text, message] of given.pastes) {
      said.textContent = '';
      await paste(text);
      await until(() => said.textContent);
      assert.equal(said.textContent, message, text);
    }
    // The entry with an anchor it does not have is drawn, its places folded.
    assert.ok(list.querySelector('.memo-entry'));
    assert.equal(list.querySelector('.memo-entry-evidence'), null);
    return;
  }
  await paste(given.paste);
  await until(() => list.querySelector('.memo-entry-evidence'));
  const expected = given.expected, entry = list.querySelector('.memo-entry');
  // The entry in the references' place: back to them, the paper's title, the entry's check as a dot with its word on
  // hover, its kind and its value.
  assert.deepEqual(words(entry).slice(0, 4), ['‹ 返回引用', expected.title, 'library.card.numbers', expected.value]);
  assert.equal(entry.querySelector('.memo-entry-value-line').textContent, expected.value + ' · ' + expected.metric);
  const check = entry.querySelector('.memo-entry-facts .status-dot');
  assert.equal(check.getAttribute('tip'), expected.check);
  assert.equal(check.textContent, '');
  // The place named is open already, its row turned open; the chevron on the row says it folds.
  const place = entry.querySelector(`.memo-entry-place[data-anchor-id="${given.anchor_id}"]`), row = place.querySelector('.memo-entry-anchor');
  assert.equal(row.getAttribute('aria-expanded'), 'true');
  assert.ok(row.querySelector('.desktop-menu-chevron'));
  assert.equal(row.querySelector('.memo-entry-quote').textContent, expected.quote);
  const evidence = place.querySelector('.memo-entry-evidence');
  assert.equal(field.selected, true);  // the next paste takes the place of these ids
  if (scenario === 'card-only') {
    // Only the card's quote, said to be the card's: no place, nothing in bold, nothing to open outside.
    assert.deepEqual(words(evidence), ['chat.entry.card_only', expected.quote]);
    assert.equal(evidence.querySelector('strong'), null);
    assert.equal(evidence.querySelector('.memo-entry-outside'), null);
  } else {
    // The place in the paper: its state as a dot alone, its page, the quote, the row's name and the value in bold
    // where the service put them, and the passage opened outside with the service's own call.
    const state = evidence.querySelector('.memo-entry-facts .status-dot');
    assert.equal(state.getAttribute('tip'), expected.status);
    assert.equal(state.textContent, '');
    assert.ok(words(evidence).includes('library.card.page'));
    const passage = evidence.querySelector('.memo-entry-passage');
    for (const {role, text} of expected.ranges) assert.equal(inBold(passage, role), text, role);
    assert.equal(passage.querySelector('.memo-entry-value').textContent, expected.value_cell);
    await evidence.querySelector('.memo-entry-outside').click();
    assert.deepEqual(opened, [expected.open]);
  }
  // The row folds the place and opens it again.
  await row.click();
  assert.equal(place.querySelector('.memo-entry-evidence'), null);
  assert.equal(row.getAttribute('aria-expanded'), 'false');
  await row.click();
  assert.ok(place.querySelector('.memo-entry-evidence'));
  assert.equal(said.textContent, '');
  // Back: the references as they were, the field empty for the next ids.
  await entry.querySelector('.memo-quiet-button').click();
  assert.equal(list.querySelector('.memo-entry'), null);
  assert.ok(list.querySelector('.memo-empty-state'));
  assert.equal(field.value, '');
}

test(process.argv[2], process.argv[3] ? JSON.parse(process.argv[3]) : null).then(() => {
  process.stdout.write(JSON.stringify({done: true}) + '\n');
  process.exit(0);
}, error => {
  process.stderr.write(String(error?.stack || error) + '\n');
  process.exit(1);
});
