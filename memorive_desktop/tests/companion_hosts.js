"use strict";
/* Stand-ins for Obsidian and Zotero in which the companions run as they are shipped (integrations/): a small page, the parts of
   the two apps they use, and Memorive itself as the process they start. No real app is started.

   usage: node companion_hosts.js request.json    the last line it prints is the JSON the scenario returned
   request: {host, plugin (folder), entry (agent_entry.py), python, scenario (text of an async function body), ...} */
const fs = require("fs"), path = require("path"), vm = require("vm"), cp = require("child_process"), Module = require("module");
const request = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
const started = []; // how the plugin started Memorive
const wait = ms => new Promise(r => setTimeout(r, ms));
async function until(check, what = check, seconds = 60) {
  for (const end = Date.now() + seconds * 1000; Date.now() < end; await wait(40)) { const found = await check(); if (found) return found; }
  throw Error("not in time: " + what + (shown.panel ? " | " + shown.panel.ui.status.textContent : ""));
}
const shown = {}; // the panel opened last: what it says belongs to a wait that failed

// ---- the page
class El {
  constructor(doc, tag) { Object.assign(this, { ownerDocument: doc, tagName: String(tag).toUpperCase(), childNodes: [], attrs: {}, listeners: {}, style: {}, className: "", value: "", checked: false, disabled: false, hidden: false, open: false, parentNode: null }); }
  get children() { return this.childNodes.filter(c => c instanceof El); }
  get firstChild() { return this.childNodes[0] || null; }
  get lastElementChild() { return this.children[this.children.length - 1] || null; }
  get isConnected() { return true; }
  append(...nodes) { for (const n of nodes) { if (n instanceof El) n.parentNode = this; this.childNodes.push(n instanceof El ? n : { text: String(n), parentNode: this, remove() { this.parentNode.childNodes = this.parentNode.childNodes.filter(c => c !== this); } }); } }
  remove() { if (this.parentNode) this.parentNode.childNodes = this.parentNode.childNodes.filter(c => c !== this); this.parentNode = null; }
  replaceChildren(...nodes) { this.childNodes = []; this.append(...nodes); }
  get textContent() { return this.childNodes.map(c => (c instanceof El ? c.textContent : c.text)).join(""); }
  set textContent(v) { this.childNodes = []; if (v !== "") this.append(String(v)); }
  setAttribute(k, v) { this.attrs[k] = String(v); if (k === "value") this.value = String(v); }
  getAttribute(k) { return this.attrs[k] ?? null; }
  addEventListener(type, act) { (this.listeners[type] = this.listeners[type] || []).push(act); }
  async fire(type, event = {}) { for (const act of this.listeners[type] || []) await act({ preventDefault() {}, stopPropagation() {}, target: this, ...event }); }
  click() { return this.fire("click"); }
  all() { return [this, ...this.children.flatMap(c => c.all())]; }
  seen() { return this.hidden ? [] : [this, ...this.children.flatMap(c => c.seen())]; }
  matches(s) { return s.startsWith(".") ? this.classList.contains(s.slice(1)) : s.startsWith("#") ? this.id === s.slice(1) : s.startsWith("[") ? this.getAttribute(s.slice(1, -1).split("=")[0]) !== null : this.tagName === s.toUpperCase(); }
  querySelector(s) { return this.all().slice(1).find(e => e.matches(s)) || null; }
  querySelectorAll(s) { return this.all().slice(1).filter(e => e.matches(s)); }
  get classList() { const list = () => this.className.split(/\s+/).filter(Boolean), set = l => { this.className = l.join(" "); }; return { add: c => set([...new Set([...list(), c])]), contains: c => list().includes(c), toggle: (c, on) => set([...list().filter(x => x !== c), ...(on ? [c] : [])]) }; }
  getClientRects() { return [1]; }
  closest() { return null; }
  scrollIntoView() {}
  focus() { this.ownerDocument.activeElement = this; }
  setSelectionRange() {}
  createDiv() { const e = new El(this.ownerDocument, "div"); this.append(e); return e; }
  empty() { this.childNodes = []; }
  isShown() { return true; }
  button(text) { const found = this.seen().find(e => e.tagName === "BUTTON" && e.textContent === text); if (!found) throw Error("no button " + text + " in: " + this.textContent.slice(0, 400)); return found; }
  lines(cls) { return this.seen().filter(e => e.classList.contains(cls)).map(e => e.textContent); }
}
function page() {
  const doc = { activeElement: null, createElementNS: (ns, tag) => new El(doc, tag), createElement: tag => new El(doc, tag) };
  doc.defaultView = { setTimeout, clearTimeout, getSelection: () => "" };
  doc.documentElement = new El(doc, "html");
  doc.getElementById = id => doc.documentElement.all().find(e => e.id === id) || null;
  doc.querySelector = s => doc.documentElement.querySelector(s);
  return doc;
}

// ---- Memorive: what the plugin starts is the program, with the source of this tree
function memorive(program, args) {
  if (path.basename(program) !== "Memorive.exe") throw Error("unexpected program " + program);
  started.push(args);
  const at = args.indexOf("--memo-agent");
  return cp.spawn(request.python, ["-X", "utf8", request.entry, ...args.slice(0, at), ...args.slice(at + 1)], { windowsHide: true, stdio: ["pipe", "pipe", "pipe"] });
}

// ---- Obsidian
async function obsidian() {
  const base = request.vault, doc = page(), abs = p => path.join(base, p), events = { vault: {}, workspace: {} }, notices = [], opened = [], leaves = [];
  class TFile { constructor(p) { Object.assign(this, { path: p, name: p.split("/").pop() }); this.extension = this.name.split(".").pop(); this.basename = this.name.replace(/\.[^.]*$/, ""); } }
  class TFolder { constructor(p) { Object.assign(this, { path: p, name: p.split("/").pop() }); this.children = fs.readdirSync(abs(p)).map(n => find(p ? p + "/" + n : n)); } }
  class MarkdownView { constructor(file) { this.file = file; this.getMode = () => app.mode; this.editor = { replaceSelection: text => fs.appendFileSync(abs(file.path), text), getSelection: () => app.selected }; } }
  class Component { load() {} unload() {} }
  class ItemView { constructor(leaf) { this.leaf = leaf; this.contentEl = new El(doc, "div"); } register() {} }
  class Plugin {
    constructor(a, manifest) { Object.assign(this, { app: a, manifest, commandsMade: [], ended: [] }); }
    async loadData() { return request.data || null; }
    async saveData(d) { request.data = JSON.parse(JSON.stringify(d)); }
    addSettingTab(t) { this.tab = t; }
    addRibbonIcon(i, title, act) { this.ribbon = act; }
    addCommand(c) { this.commandsMade.push(c); }
    registerView(type, make) { app.views[type] = make; }
    registerEvent() {}
    register(act) { this.ended.push(act); }
  }
  const module_ = { Plugin, Component, ItemView, MarkdownView, TFile, TFolder, PluginSettingTab: class {}, Setting: class {}, Notice: class { constructor(m) { notices.push(m); } },
    MarkdownRenderer: { render: (a, text, element) => { element.textContent = text; } }, getLanguage: () => request.language || "en", normalizePath: p => p.replace(/\\/g, "/").replace(/\/+/g, "/").replace(/^\/|\/$/g, "") || "/" };
  const find = p => { const a = abs(p); return fs.existsSync(a) ? (fs.statSync(a).isDirectory() ? new TFolder(p) : new TFile(p)) : null; };
  const on = where => (name, act) => { (events[where][name] = events[where][name] || []).push(act); return {}; };
  const app = { views: {}, writing: [], mode: "source", active: null, selected: "", setting: { open() {}, openTabById() {} },
    metadataCache: { getFileCache: f => (request.properties || {})[f.path] ? { frontmatter: request.properties[f.path] } : null },
    vault: { adapter: { getBasePath: () => base }, getAbstractFileByPath: find, on: on("vault"),
      read: async f => fs.readFileSync(abs(f.path), "utf8"),
      process: async (f, act) => fs.writeFileSync(abs(f.path), act(fs.readFileSync(abs(f.path), "utf8"))),
      create: async (p, text) => { if (fs.existsSync(abs(p))) throw Error("exists"); fs.writeFileSync(abs(p), text); return find(p); },
      createFolder: async p => fs.mkdirSync(abs(p)) },
    fileManager: { processFrontMatter: async (f, act) => {
      const text = fs.readFileSync(abs(f.path), "utf8"), m = text.match(/^---\n([\s\S]*?)\n---\n/), header = {};
      for (const line of m ? m[1].split("\n") : []) { const at = line.indexOf(": "); if (at > 0) { const v = line.slice(at + 2); try { header[line.slice(0, at)] = JSON.parse(v); } catch (e) { header[line.slice(0, at)] = v; } } }
      act(header);
      const lines = Object.entries(header).map(([k, v]) => k + ": " + JSON.stringify(v));
      fs.writeFileSync(abs(f.path), "---\n" + lines.join("\n") + "\n---\n" + (m ? text.slice(m[0].length) : text));
    } },
    workspace: { on: on("workspace"), onLayoutReady: act => act(), getActiveFile: () => app.active && find(app.active), revealLeaf() {},
      getLeavesOfType: type => (type === "markdown" ? app.writing.map(view => ({ view })) : leaves.filter(l => l.type === type)),
      getRightLeaf: () => { const leaf = { async setViewState(s) { leaf.type = s.type; leaf.view = app.views[s.type](leaf); await leaf.view.onOpen(); } }; leaves.push(leaf); return leaf; },
      getLeaf: () => ({ openFile: async f => opened.push(f.path) }),
      getMostRecentLeaf: () => ({ view: app.active && app.active.endsWith(".md") ? new MarkdownView(find(app.active)) : null }),
      openLinkText: async link => opened.push(link) } };
  const load = Module._load;
  Module._load = function (name, ...rest) {
    if (name === "obsidian") return module_;
    if (name === "electron") return { shell: { openPath: p => opened.push(p) } };
    if (name === "child_process") return { spawn: (program, args) => (args.length ? memorive(program, args) : (opened.push(program), { unref() {} })), execFile: (file, args, options, done) => done(null, "    InstallLocation    REG_SZ    " + request.installed + "\r\n") };
    return load.call(this, name, ...rest);
  };
  globalThis.window = { open: uri => opened.push(uri), localStorage: { getItem: () => "en" } };
  Object.defineProperty(globalThis, "navigator", { value: { clipboard: { writeText: async t => { app.copied = t; } } }, configurable: true });
  const plugin = new (require(path.join(request.plugin, "main.js")))(app, { id: "memorive-companion", dir: "" });
  await plugin.onload();
  return { app, plugin, events, notices, opened, find, fs, abs, request, started, until, wait,
    fire: async (where, name, ...args) => { for (const act of events[where][name] || []) await act(...args); },
    open: async file => { app.active = file; const panel = await plugin.openPanel(); panel.changed(); await panel.refresh(); panel.root = panel.ui.head.parentNode; return shown.panel = panel; },
    end: () => plugin.ended.forEach(act => act()) };
}

// ---- Zotero
async function zotero() {
  const doc = page(), opened = [], notices = [], listeners = {}, notifier = [], prefs = { ...(request.prefs || {}) }, items = new Map(), made = { panes: [], menus: [], columns: [], preferences: [] };
  let number = 0;
  class Item {
    constructor(type, row = {}) {
      Object.assign(this, { type, fields: {}, tags: [], libraryID: 1, version: 1, deleted: false, dateModified: "2026-01-01 00:00:00", note: "", creators: [], ...row });
      if (row.key) this.put();
    }
    put() { this.id = this.id || ++number; this.key = this.key || "NEW" + String(number).padStart(5, "0"); items.set(this.id, this); }
    get parentItem() { return this.parentID ? items.get(this.parentID) : undefined; }
    get children() { return [...items.values()].filter(i => i.parentID === this.id && !i.deleted); }
    isRegularItem() { return this.type === "paper"; } isAttachment() { return this.type === "file"; } isNote() { return this.type === "note"; } isAnnotation() { return this.type === "annotation"; }
    isPDFAttachment() { return this.type === "file" && !this.other; }
    getField(n) { return this.fields[n] || ""; } getDisplayTitle() { return this.fields.title || ""; } getCreators() { return this.creators; }
    getTags() { return this.tags.map(tag => ({ tag })); } hasTag(t) { return this.tags.includes(t); } addTag(t) { if (!this.hasTag(t)) this.tags.push(t); }
    getAttachments() { return this.children.filter(i => i.type === "file").map(i => i.id); } getNotes() { return this.children.filter(i => i.type === "note").map(i => i.id); }
    getAnnotations() { return this.children.filter(i => i.type === "annotation"); }
    async getFilePathAsync() { return this.path && fs.existsSync(this.path) ? this.path : false; }
    getNote() { return this.note; } getNoteTitle() { return this.note.replace(/<[^>]+>/g, " ").trim().slice(0, 40); }
    // As Zotero's editor does it: what it does not know (comments) is gone.
    setNote(html) { this.note = html.replace(/<!--[\s\S]*?-->/g, ""); }
    async saveTx() { this.put(); this.dateModified = "2026-03-0" + Math.min(9, ++Item.saves) + " 00:00:00"; return this.id; }
  }
  Item.saves = 0;
  for (const row of request.items) {
    const item = new Item(row.type, { ...row, parentID: row.parent ? [...items.values()].find(i => i.key === row.parent).id : undefined });
    item.parent = undefined;
  }
  const byKey = key => [...items.values()].find(i => i.key === key);
  const Zotero = { locale: request.language || "en-US", DataDirectory: { dir: request.library },
    Prefs: { get: n => prefs[n], set: (n, v) => { prefs[n] = v; } }, debug() {}, launchURL: u => { if (u.startsWith("zotero:")) throw Error("NS_ERROR_ILLEGAL_VALUE"); opened.push(u); }, launchFile: f => opened.push(f), logError() {},
    Items: { get: ids => (Array.isArray(ids) ? ids.map(i => items.get(i)) : items.get(ids)), getByLibraryAndKey: (library, key) => [...items.values()].find(i => i.libraryID === library && i.key === key) || false },
    Libraries: { userLibraryID: 1, get: id => ({ libraryID: id, waitForDataLoad: async () => {}, ...(id === 1 ? { isGroup: false } : { isGroup: true, groupID: 777 }) }) }, Groups: { getLibraryIDFromGroupID: () => 2 },
    Date: { strToDate: d => ({ year: (/\d{4}/.exec(d) || [])[0] }) },
    CreatorTypes: { getName: id => ({ 1: "author", 2: "editor" })[id] || "" },
    Utilities: { randomString: n => "abcdefghijklmnopqrstuvwxyz".repeat(2).slice(0, n - 4) + String(1000 + Math.floor(Math.random() * 8999)), unescapeHTML: h => h.replace(/<[^>]+>/g, "").replace(/&amp;/g, "&").replace(/&lt;/g, "<"), Internal: { copyTextToClipboard: t => { Zotero.copied = t; }, openPreferences: id => opened.push(id) } },
    ProgressWindow: class { changeHeadline() {} addDescription(t) { notices.push(t); } show() {} startCloseTimer() {} },
    ItemPaneManager: { registerSection: o => { made.panes.push(o); return o.paneID; } }, MenuManager: { registerMenu: o => { made.menus.push(o); return o.menuID; } },
    ItemTreeManager: { registerColumn: async o => { made.columns.push(o); return o.dataKey; }, refreshColumns() { made.refreshed = (made.refreshed || 0) + 1; } },
    Reader: { registerEventListener: (type, act) => { listeners[type] = act; } }, Notifier: { registerObserver: o => { notifier.push(o); return "observer"; }, unregisterObserver() { notifier.length = 0; } },
    PreferencePanes: { register: async o => made.preferences.push(o) }, Item,
    getMainWindow: () => win, getMainWindows: () => [win] };
  const win = { document: doc, MozXULElement: { insertFTLIfNeeded() {} }, ZoteroContextPane: { collapsed: true }, ZoteroPane: { selectItem: async id => opened.push(items.get(id).key), loadURI: u => opened.push(u) } };
  const pipe = stream => { let rest = [], ended = false, wake = null; stream.setEncoding("utf8"); stream.on("data", d => { rest.push(d); if (wake) wake(); }); stream.on("end", () => { ended = true; if (wake) wake(); });
    return { async readString() { if (!rest.length && !ended) await new Promise(r => { wake = r; }); const said = rest.join(""); rest = []; return said; } }; };
  const modules = { "resource://gre/modules/Timer.sys.mjs": { setTimeout, clearTimeout },
    "resource://gre/modules/Subprocess.sys.mjs": { Subprocess: { async call({ command, arguments: args }) {
      if (!args.length) { opened.push(command); return {}; }
      const child = memorive(command, args);
      return { stdin: { write: async t => { child.stdin.write(t); }, close: async () => { child.stdin.end(); } }, stdout: pipe(child.stdout), stderr: pipe(child.stderr), kill: () => child.kill() };
    } } } };
  const sandbox = { Zotero, console, ChromeUtils: { importESModule: name => modules[name] }, PathUtils: { join: path.win32.join }, Ci: { nsIWindowsRegKey: {} },
    Cc: { "@mozilla.org/windows-registry-key;1": { createInstance: () => ({ open() {}, close() {}, readStringValue: () => request.installed }) } } };
  vm.createContext(sandbox);
  const read = name => fs.readFileSync([path.join(request.plugin, name), path.join(request.shared, name)].find(p => fs.existsSync(p)), "utf8");
  sandbox.Services = { scriptloader: { loadSubScript: url => vm.runInContext(read(url.replace("plugin://", "")), sandbox, { filename: url }) } };
  vm.runInContext(read("bootstrap.js"), sandbox, { filename: "bootstrap.js" });
  await sandbox.startup({ id: "memorive@example", version: "2.0.0", rootURI: "plugin://" });
  const plugin = sandbox.Memorive;
  return { Zotero, plugin, sandbox, win, doc, items, byKey, opened, notices, made, prefs, listeners, request, started, until, wait, Item, El,
    changed: async (event, ...which) => { for (const o of notifier) await o.notify(event, "item", which.map(i => i.id)); },
    open: async item => {
      const pane = made.panes[0], body = new El(doc, "div");
      let enabled = null;
      pane.onItemChange({ item, setEnabled: v => { enabled = v; } });
      if (!enabled) return null;
      pane.onRender({ body, item, doc });
      const shown_ = plugin.panels.get(body);
      shown.panel = shown_.panel;
      await until(() => !shown_.panel.ui.body.hidden && shown_.panel.state.connection, "the panel");
      return Object.assign(shown_.panel, { root: shown_.panel.ui.head.parentNode, body });
    },
    end: () => sandbox.shutdown() };
}

(async () => {
  let host;
  try {
    host = await ({ obsidian, zotero })[request.host]();
    const run = new (Object.getPrototypeOf(async function () {}).constructor)("h", request.scenario);
    const out = await run(host);
    host.end();
    console.log("\n" + JSON.stringify({ out: out === undefined ? null : out, started, notices: host.notices }));
    process.exit(0);
  } catch (e) { console.log("\n" + JSON.stringify({ error: String((e && e.stack) || e) })); process.exit(1); }
})();
