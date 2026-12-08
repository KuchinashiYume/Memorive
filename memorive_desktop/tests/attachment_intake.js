// Runs the research page's real material list (base.js, materials.js) on a small stand-in page: a file added to the
// conversation can be taken into the library, and the list says what became of it, and what the project folder's
// look-over could not read. The service replies are the
// test's; a message shows as its key, so the test reads which message a state shows.
//   usage: node attachment_intake.js <scenario>
const assert = require('node:assert/strict');
const path = require('node:path');

// ---- the page: elements with the parts the two scripts use
class El {
  constructor(tag) { Object.assign(this, {tagName: tag.toUpperCase(), childNodes: [], attrs: {}, dataset: {}, className: '', id: '', hidden: false, disabled: false, parentNode: null}); }
  get children() { return this.childNodes.filter(c => c instanceof El); }
  get isConnected() { let e = this; while (e.parentNode) e = e.parentNode; return e === page.documentElement; }
  append(...nodes) { for (const n of nodes) { const node = n instanceof El ? n : {text: String(n)}; node.parentNode = this; this.childNodes.push(node); } }
  replaceChildren(...nodes) { this.childNodes.forEach(c => { c.parentNode = null; }); this.childNodes = []; this.append(...nodes); }
  insertBefore(node) { this.append(node); }
  get textContent() { return this.childNodes.map(c => c instanceof El ? c.textContent : c.text).join(''); }
  set textContent(v) { this.replaceChildren(...(v === '' || v == null ? [] : [String(v)])); }
  setAttribute(k, v) { this.attrs[k] = String(v); }
  getAttribute(k) { return this.attrs[k] ?? null; }
  get classList() {
    const list = () => this.className.split(/\s+/).filter(Boolean), set = l => { this.className = l.join(' '); };
    return {contains: c => list().includes(c), add: c => set([...new Set([...list(), c])]), toggle: (c, on) => set([...list().filter(x => x !== c), ...(on ? [c] : [])])};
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
const panel = make('div', 'memo-evidence-panel'), list = make('div', 'memo-material-list'), said = make('p', 'memo-evidence-status');
panel.append(list, make('div', 'memo-material-detail'), said);
page.documentElement.append(panel);

// ---- the service and the rest of the window, as the test sets them
const calls = [], opened = [], timers = [];
let replies = {};
global.document = page;
global.CSS = {escape: s => s};
global.setTimeout = fn => timers.push(fn);
global.Memorive = {
  i18n: {set: (e, key, values, attribute) => attribute ? e.setAttribute(attribute, key) : (e.textContent = key)},
  service: {call: async (method, params) => {
    calls.push([method, params]);
    const reply = replies[method];
    if (reply instanceof Error) throw reply;
    return typeof reply === 'function' ? reply(params) : reply;
  }},
  words: {paperTitle: title => title},
  app: {activate: name => opened.push(['route', name])},
  productBridge: {dispatch: async () => {}},
  libraryBridge: {openArtifactByLocator: async locator => opened.push(['paper', locator])},
  currentTaskBridge: {openTask: async job => opened.push(['task', job])},
};
const source = path.join(__dirname, '../ui/integrated/routes/chat');
require(path.join(source, 'base.js'));
require(path.join(source, 'materials.js'));
const chat = Memorive.chatPage;

const attachment = (id, title, project = 'default') => ({id, title, project, kind: 'attachment', state: 'active'});
function show(...artifacts) {
  chat.state = {artifacts};
  chat.thread = {id: 'chat_1', artifact_ids: artifacts.map(a => a.id)};
  chat.renderMaterials();
}
const settle = () => new Promise(resolve => setImmediate(resolve));
const line = id => list.querySelector(`.memo-intake-note[data-attachment-id="${id}"]`);
// What the line says: each state's word, each error, each button's name (an icon's name is its label).
const words = id => line(id).children.map(e => e.getAttribute?.('aria-label') || e.textContent);
const reading = (status, more = {}) => () => ({status, reason: null, item_id: 'item_1', job_id: null, library_locator: null, ...more});

async function test(scenario) {
  if (scenario === 'take-in') {
    // Not taken in: one entry. Taking it in sends the attachment and the project it belongs to; a paper that waits
    // for a card model says so, and can be taken in again.
    replies = {'memo.attachment_promotion': reading('NOT_TAKEN_IN'),
      'memo.attachment_promote': reading('CARD_NOT_MADE', {reason: 'INBOX_WORKFLOW_NOT_READY'})};
    show(attachment('a1', 'K12.md', 'other'), {id: 'lib1', title: 'From the library', kind: 'library', state: 'active'});
    await settle();
    assert.equal(list.querySelectorAll('.memo-intake-note').length, 1);  // only a file added to the conversation
    assert.deepEqual(words('a1'), ['chat.intake.take']);
    await line('a1').children[0].click();
    assert.deepEqual(calls.at(-1), ['memo.attachment_promote', {project: 'other', artifact_id: 'a1'}]);
    assert.deepEqual(words('a1'), ['chat.intake.waiting', 'chat.intake.reason.models', 'chat.intake.take']);
  } else if (scenario === 'states') {
    // Each state shows what it is and where to go on.
    const states = {
      ready: reading('CARD_READY', {job_id: 'job_r', library_locator: 'memorive://artifact/core-product-1'}),
      cancelled: reading('CANCELLED', {job_id: 'job_c'}),
      broken: reading('FAILED', {job_id: 'job_f'}),
      refused: reading('FAILED', {reason: 'IMPORT_FILE_EMPTY'}),
      removed: reading('REMOVED'),
      busy: reading('PROCESSING', {job_id: 'job_p'}),
    };
    replies = {'memo.attachment_promotion': ({artifact_id}) => states[artifact_id]()};
    show(...Object.keys(states).map(id => attachment(id, id + '.md')));
    await settle();
    assert.deepEqual(words('ready'), ['chat.intake.ready', 'chat.intake.open']);
    assert.deepEqual(words('cancelled'), ['chat.intake.cancelled', 'chat.intake.retry']);
    assert.deepEqual(words('broken'), ['chat.intake.failed.task', 'chat.intake.task']);
    assert.deepEqual(words('refused'), ['chat.intake.failed', 'chat.intake.inbox']);
    assert.deepEqual(words('removed'), ['chat.intake.removed', 'chat.intake.take']);
    assert.deepEqual(words('busy'), ['chat.intake.processing']);
    await line('ready').children[1].click();
    await line('cancelled').children[1].click();
    await line('broken').children[1].click();
    await line('refused').children[1].click();
    assert.deepEqual(opened, [['paper', 'memorive://artifact/core-product-1'], ['task', 'job_c'], ['task', 'job_f'], ['route', 'inbox']]);
  } else if (scenario === 'processing') {
    // A card being made is read again a few seconds later, while the list shows it; then it says it is ready.
    let state = 'PROCESSING';
    replies = {'memo.attachment_promotion': () => reading(state, {library_locator: state === 'CARD_READY' ? 'memorive://artifact/p' : null})()};
    show(attachment('a1', 'K12.md'));
    await settle();
    assert.equal(timers.length, 1);
    state = 'CARD_READY';
    timers.shift()();
    await settle();
    assert.deepEqual(words('a1'), ['chat.intake.ready', 'chat.intake.open']);
    // A row the list no longer shows when its time comes is not read again.
    state = 'PROCESSING';
    show(attachment('a2', 'Notes.md'));
    await settle();
    assert.equal(timers.length, 1);
    show();
    const before = calls.length;
    timers.shift()();
    await settle();
    assert.equal(calls.length, before);
  } else if (scenario === 'refused') {
    // A refusal the list can explain shows on the row, and the entry stays; one the page says itself goes to its
    // status line.
    replies = {'memo.attachment_promotion': reading('NOT_TAKEN_IN'), 'memo.attachment_promote': Error('IMPORT_FORMAT_UNSUPPORTED')};
    show(attachment('a1', 'photo.webp'));
    await settle();
    await line('a1').children[0].click();
    assert.deepEqual(words('a1'), ['chat.intake.error.format', 'chat.intake.take']);
    replies['memo.attachment_promote'] = Error('DESKTOP_SERVICE_NOT_CONNECTED');
    await line('a1').children[1].click();
    assert.equal(said.dataset.error, 'true');
    assert.equal(said.textContent, chat.errors.DESKTOP_SERVICE_NOT_CONNECTED);
    // A reading that fails offers the entry: taking it in finds the paper it became.
    replies = {'memo.attachment_promotion': Error('LIBRARY_INTAKE_UNAVAILABLE')};
    show(attachment('a2', 'K12.md'));
    await settle();
    assert.deepEqual(words('a2'), ['chat.intake.take']);
  } else if (scenario === 'unread') {
    // What the project folder's last look could not read (memo.state index_refresh): on the material's own row when
    // it is one, else a row with its path; a folder that is gone is said as the folder. Retry looks it over again.
    replies = {'memo.index_refresh': {status: 'PASS', indexed: 1, failures: []}};
    Object.assign(chat, {project: 'default', refresh: async () => {}});
    chat.state = {projects: [{id: 'default', vault: 'D:/notes'}],
      artifacts: [{id: 'm1', title: 'Locked.pdf', kind: 'source', state: 'active'}, {id: 'm2', title: 'Fine.md', kind: 'source', state: 'active'}],
      index_refresh: {status: 'PARTIAL', indexed: 1, failures: [
        {code: 'ENCRYPTED', path: 'Locked.pdf', artifact_id: 'm1', detail: 'PDF_PASSWORD_REQUIRED'},
        {code: 'NEEDS_OCR', path: 'scans/page.pdf', artifact_id: null, detail: 'SOURCE_REQUIRES_EXISTING_OCR'},
        {code: 'NOT_FOUND', path: 'D:/notes', artifact_id: null, detail: 'gone'}]}};
    chat.thread = {id: 'chat_1', artifact_ids: ['m1', 'm2']};
    chat.renderMaterials();
    const rows = list.children, why = row => row.querySelector('.memo-inline-error')?.textContent ?? null;
    assert.equal(rows.length, 4);
    assert.deepEqual(rows.map(why), ['chat.index.encrypted', null, 'chat.index.needs_ocr', 'chat.index.folder_gone']);
    assert.deepEqual(rows.slice(2).map(row => row.children[0].textContent), ['scans/page.pdf', 'D:/notes']);
    assert.equal(rows[0].querySelector('.status-dot').classList.contains('red'), true);
    assert.equal(rows[1].querySelector('.status-dot').classList.contains('green'), true);
    await rows[0].children.at(-1).click();
    assert.deepEqual(calls.at(-1), ['memo.index_refresh', {project: 'default'}]);
  } else throw Error(scenario);
}
test(process.argv[2]).catch(error => { console.error(error); process.exitCode = 1; });
