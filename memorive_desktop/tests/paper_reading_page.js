// Runs the research page's real 论文卡片 tab (base.js, evidence.js, papers.js) on a small stand-in page. In "ranges"
// the passage of a place is cut with code points of the supplementary planes (emoji) before its ranges. In "walk"
// and "card-only" the page reads the sample project of test_paper_reading_page.py: each call of the page is written
// to stdout as a line of JSON and the reply, made by the real research workspace, is read from stdin, so the page
// follows the answers the service gives today. A message shows as its key, so the test reads which message shows.
//   usage: node paper_reading_page.js ranges
//          node paper_reading_page.js walk|card-only '<json: project, query, paper_id, entry_id, anchor_id, expected>'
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
const panel = make('aside', 'memo-evidence-panel'), papers = make('section', 'memo-paper-panel'), query = make('input', 'memo-paper-query'),
  body = make('div', 'memo-paper-body'), said = make('div', 'memo-evidence-status');
papers.append(query, body);
panel.append(papers, said);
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
  words: {paperTitle: title => title, materialTitle: title => title},
};
const source = path.join(__dirname, '../ui/integrated/routes/chat');
for (const name of ['base.js', 'evidence.js', 'papers.js']) require(path.join(source, name));
const chat = Memorive.chatPage;

// Until the page has drawn what an action asked for: the replies come one by one, in turns of the event loop.
async function until(test) {
  for (let i = 0; i < 400 && !test(); i++) await new Promise(resolve => setTimeout(resolve, 5));
  assert.ok(test(), 'the page did not get there');
}
// The words a part of the page says: each key, or the text written.
const words = e => e.all().filter(x => x !== e && !x.children.length).map(x => x.textContent).filter(Boolean);
// What the passage of a place has in bold for a role: its bold pieces of that role, joined.
const inBold = (passage, role) => passage.querySelectorAll('strong').filter(s => s.dataset.roles.split(' ').includes(role)).map(s => s.textContent).join('');
const codePoints = (text, start, end) => Array.from(text).slice(start, end).join('');

async function find(words_) {
  query.value = words_;
  query.fire('keydown', {key: 'Enter'});
}

async function test(scenario, given) {
  if (scenario === 'ranges') {
    // The sample string of the data rules (C and E share it; its é is an e and a combining accent): the second 5.71%
    // is code points [13, 18), UTF-16 [15, 20).
    const text = '甲\u{1F9EA}é|5.71%|乙\u{1F600}5.71%';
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
    assert.equal(passage.querySelector('.memo-paper-value').textContent, '5.71');
    assert.equal(passage.childNodes[0].text, codePoints(text, 0, 11));
    // The blank lines an excerpt starts and ends with are not drawn; the places stay where the service put them.
    const edged = chat.markedPassage('\n\n甲\u{1F600}乙\n', [{start: 4, end: 5, role: 'quote'}]);
    assert.equal(edged.textContent, '甲\u{1F600}乙');
    assert.equal(inBold(edged, 'quote'), '乙');
    // The words searched, in bold in an excerpt whatever their case, the longer first; a dot is a dot, not any letter.
    const found = chat.wordsInBold('Top-5 error 5.71%, 5x71 and top-5 \u{1F600}5.71', ' 5.71  TOP-5 top ');
    assert.equal(found.textContent, 'Top-5 error 5.71%, 5x71 and top-5 \u{1F600}5.71');
    assert.deepEqual(found.querySelectorAll('strong').map(s => s.textContent), ['Top-5', '5.71', 'top-5', '5.71']);
    assert.equal(chat.wordsInBold('a (b) [c]', '(b) [c]').querySelectorAll('strong').length, 2);
    assert.equal(chat.wordsInBold('as written', '').querySelector('strong'), null);
    return;
  }
  chat.project = given.project;
  papers.hidden = false;
  chat.showPapers();
  await until(() => body.querySelector('.memo-empty-state'));
  assert.deepEqual(words(body), ['chat.papers.empty']);
  if (scenario === 'card-only') {
    // A word only in the paper's text: the paper's text is not the project's, so nothing is found.
    await find(given.missed);
    await until(() => body.querySelector('.memo-empty-state')?.textContent === 'chat.papers.none');
  }
  await find(given.query);
  await until(() => body.querySelector(`.memo-paper-row[data-paper-id="${given.paper_id}"]`));
  const row = body.querySelector(`.memo-paper-row[data-paper-id="${given.paper_id}"]`);
  assert.ok(words(row.querySelector('.memo-paper-facts')).includes(given.expected.card_state));
  if (scenario === 'card-only') assert.ok(!words(row).includes('chat.papers.reason.original'));
  // The excerpts are folded under their count; open, the words searched are in bold in them, and the fold stays open
  // when the tab is drawn again.
  const excerpts = row.querySelector('.memo-paper-excerpts'), fold = row.querySelector('.memo-paper-fold');
  assert.equal(excerpts.hidden, true);
  assert.equal(fold.getAttribute('aria-expanded'), 'false');
  assert.equal(fold.querySelector('.count-badge').textContent, String(excerpts.querySelectorAll('.memo-paper-excerpt').length));
  await fold.click();
  assert.equal(excerpts.hidden, false);
  assert.equal(fold.getAttribute('aria-expanded'), 'true');
  const bold = excerpts.querySelectorAll('strong').map(s => s.textContent.toLowerCase());
  assert.ok(bold.length && bold.every(b => b === given.query.toLowerCase()), bold.join(','));
  chat.showPapers();
  assert.equal(body.querySelector(`.memo-paper-row[data-paper-id="${given.paper_id}"] .memo-paper-excerpts`).hidden, false);
  await row.querySelector('button.memo-material-title').click();
  await until(() => body.querySelector('.memo-paper-entry'));
  assert.equal(body.querySelectorAll('.memo-paper-entry').length, given.expected.entries);
  assert.deepEqual(words(body).slice(0, 2), ['chat.papers.back.papers', given.expected.title]);
  await body.querySelector(`.memo-paper-entry[data-entry-id="${given.entry_id}"]`).click();
  await until(() => body.querySelector('.memo-paper-place'));
  const place = body.querySelector(`.memo-paper-place[data-anchor-id="${given.anchor_id}"]`);
  const opener = place.querySelector('.memo-paper-quote');
  assert.equal(opener.textContent, given.expected.quote);
  await opener.click();
  await until(() => place.querySelector('.memo-paper-evidence'));
  const evidence = place.querySelector('.memo-paper-evidence');
  assert.equal(opener.getAttribute('aria-expanded'), 'true');
  if (scenario === 'card-only') {
    // Only the card's quote, said to be the card's: no place, no count of places, nothing to open outside.
    assert.deepEqual(words(evidence), ['chat.papers.card_only.read', given.expected.quote]);
    assert.equal(evidence.querySelector('strong'), null);
    assert.equal(evidence.querySelector('.memo-paper-outside'), null);
  } else {
    // The place in the paper: its state and page, the quote, the row's name and the value in bold where the service
    // put them, and the passage opened outside with the service's own call.
    const state = evidence.querySelector('.memo-paper-state');
    assert.equal(words(state)[0], given.expected.status);
    const passage = evidence.querySelector('.memo-paper-passage');
    for (const {role, text} of given.expected.ranges) assert.equal(inBold(passage, role), text, role);
    await evidence.querySelector('.memo-paper-outside').click();
    assert.deepEqual(opened, [given.expected.open]);
    // The same place again closes it; back to the entries and to the papers found.
    await opener.click();
    assert.equal(place.querySelector('.memo-paper-evidence'), null);
  }
  await body.querySelector('.memo-quiet-button').click();
  assert.ok(body.querySelector(`.memo-paper-entry[data-entry-id="${given.entry_id}"]`));
  await body.querySelector('.memo-quiet-button').click();
  assert.ok(body.querySelector(`.memo-paper-row[data-paper-id="${given.paper_id}"]`));
  assert.equal(said.textContent, '');
}

test(process.argv[2], process.argv[3] ? JSON.parse(process.argv[3]) : null).then(() => {
  process.stdout.write(JSON.stringify({done: true}) + '\n');
  process.exit(0);
}, error => {
  process.stderr.write(String(error?.stack || error) + '\n');
  process.exit(1);
});
