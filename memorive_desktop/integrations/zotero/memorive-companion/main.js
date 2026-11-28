"use strict";
/* The Zotero side of the Memorive companion: the panel (shared/panel.js) as a section of Zotero's own item pane, in the library
   and beside an open paper, entries in the menus and in the reader's text popup, a column that says what is in the project, and
   what changes in the library followed in Memorive. It starts Memorive.exe on this computer and sends nothing anywhere itself.
   The files of shared/ are loaded before this one (bootstrap.js). */
var Memorive = {
  panels: new Map(), windows: new Set(), byItem: new Map(), documents: [], menus: [],
  TAG: "Memorive",

  pref(key, value) { const name = "extensions.memorive." + key; if (value !== undefined) Zotero.Prefs.set(name, value, true); return Zotero.Prefs.get(name, true); },
  explain(error) { return memoExplain(this.t, error); },
  async init({ id, version, rootURI }) {
    Object.assign(this, { id, version, rootURI, t: memoTexts(Zotero.locale || "en-US") });
    Zotero.MemoriveCompanion = this;
    this.bridge = new MemoBridge((heard, ended) => this.begin(heard, ended), { setTimeout: (act, ms) => this.timeout(act, ms), clearTimeout: timer => this.clear(timer) });
    this.pane = Zotero.ItemPaneManager.registerSection({
      paneID: "memorive-panel", pluginID: id,
      header: { l10nID: "memorive-pane-header", icon: rootURI + "icon.svg" },
      sidenav: { l10nID: "memorive-pane-sidenav", icon: rootURI + "icon.svg" },
      onItemChange: ({ item, setEnabled }) => { setEnabled(!!this.paperOf(item)); return true; },
      onRender: ({ body, item }) => this.render(body, item),
      onToggle: ({ body, item }) => this.render(body, item),
      onDestroy: ({ body }) => this.forget(body),
    });
    const add = { menuType: "menuitem", l10nID: "memorive-menu-add", icon: rootURI + "icon.svg" };
    for (const [target, gather] of [["main/library/item", c => c.items || []], ["main/library/collection", c => this.ofCollections(c)]])
      this.menus.push(Zotero.MenuManager.registerMenu({ menuID: "memorive-" + target.replaceAll("/", "-"), pluginID: id, target,
        menus: [{ ...add, onCommand: (event, context) => this.add(gather(context)).catch(e => this.notice(this.explain(e))) }] }));
    Zotero.Reader.registerEventListener("renderTextSelectionPopup", event => this.popup(event), id);
    this.column = await Zotero.ItemTreeManager.registerColumn({ dataKey: "memorive", label: this.t("column.title"), pluginID: id,
      dataProvider: item => this.stateOf(item), zoteroPersist: ["width", "hidden", "sortDirection"] });
    this.observer = Zotero.Notifier.registerObserver({ notify: (event, type, ids) => { if (type === "item") this.noticed(event, ids); } }, ["item"], "memorive");
    this.later = this.timeout(() => this.catchUp().catch(e => Zotero.debug("Memorive: " + e.message)), 8000);
  },
  shutdown() {
    for (const body of [...this.panels.keys()]) this.forget(body);
    for (const w of [...this.windows]) this.removeFromWindow(w);
    if (this.observer) Zotero.Notifier.unregisterObserver(this.observer);
    this.clear(this.later);
    this.clear(this.soon);
    this.bridge.stop();
    delete Zotero.MemoriveCompanion;
  },
  timeout(act, ms) { const { setTimeout } = ChromeUtils.importESModule("resource://gre/modules/Timer.sys.mjs"); return setTimeout(act, ms); },
  clear(timer) { if (timer) ChromeUtils.importESModule("resource://gre/modules/Timer.sys.mjs").clearTimeout(timer); },
  addToWindow(win) {
    if (!win.ZoteroPane || win.document.getElementById("memorive-style")) return;
    this.windows.add(win);
    if (win.MozXULElement) win.MozXULElement.insertFTLIfNeeded("memorive.ftl");
    for (const [id, file] of [["memorive-style", "style.css"], ["memorive-panel-style", "panel.css"]]) {
      const link = win.document.createElementNS("http://www.w3.org/1999/xhtml", "link");
      Object.assign(link, { id, rel: "stylesheet", href: this.rootURI + file });
      win.document.documentElement.append(link);
    }
  },
  removeFromWindow(win) {
    this.windows.delete(win);
    for (const body of [...this.panels.keys()]) if (body.ownerDocument === win.document) this.forget(body);
    for (const id of ["memorive-style", "memorive-panel-style"]) win.document.getElementById(id)?.remove();
    win.document.querySelector('[href="memorive.ftl"]')?.remove();
  },

  // ---- the panel in the item pane
  render(body, item) {
    let shown = this.panels.get(body);
    if (!shown) {
      const root = body.ownerDocument.createElementNS("http://www.w3.org/1999/xhtml", "div");
      body.replaceChildren(root);
      shown = { body, item };
      this.panels.set(body, shown);
      shown.panel = MemoPanel(root, this.host(shown));
    }
    shown.item = item;
    shown.panel.changed();
    // Going through the list asks Memorive nothing: what the project holds is the same for every paper.
    if (!body.getClientRects().length || Date.now() - (shown.asked || 0) < 15000) return;
    shown.asked = Date.now();
    shown.panel.refresh().catch(e => { shown.asked = 0; shown.panel.say(e); });
  },
  forget(body) { const shown = this.panels.get(body); if (shown) { shown.panel.close(); this.panels.delete(body); } },
  eachPanel(act) { for (const s of this.panels.values()) Promise.resolve(act(s.panel)).catch(e => s.panel.say(e)); },
  /* Whether a panel belongs to the tab a window shows. Every tab has an item pane of its own; those of the others keep their size. */
  inTab(shown) {
    const details = shown.body.closest("item-details"), tabs = shown.body.ownerDocument.defaultView.Zotero_Tabs;
    return shown.body.isConnected && (!details || !tabs || details.id === (tabs.selectedID === "zotero-pane" ? "zotero-item-details" : tabs.selectedID + "-context"));
  },
  /* The panel in view in a window, its section opened. */
  panelIn(win) {
    const shown = [...this.panels.values()].find(s => s.body.ownerDocument === win.document && this.inTab(s));
    if (!shown) return null;
    const section = shown.body.closest("collapsible-section"), details = shown.body.closest("item-details");
    if (section) section.open = true;
    if (details && details.scrollToPane) details.scrollToPane(this.pane, "instant");
    return shown.panel;
  },
  host(shown) {
    const t = this.t;
    return {
      t, explain: e => this.explain(e), format: "html", titled: true, paperLabel: t("scope.paper"), saveLabel: t("answer.child"), keepLabel: t("outputs.keepChild"), quoteLabel: t("quote.copy"),
      call: (method, params) => this.call(method, params),
      random: () => Zotero.Utilities.randomString(24),
      connected: () => !!this.pref("connection"),
      look: () => this.look(),
      choose: c => this.choose(c),
      known: documents => this.know(documents),
      current: () => this.currentOf(shown.item),
      offer: async () => ({ items: await this.records([shown.item]) }),
      open: found => this.openFound(found),
      reveal: document => this.reveal(document),
      insert: async found => { this.copy(this.quotation(found)); return t("done.copied"); },
      saveAnswer: note => this.saveAnswer(shown.item, note),
      keepOutputs: (document, ids) => this.keepOutputs(document, ids),
      settle: () => this.settle(),
      catchUp: () => this.catchUp(),
      markdown: (element, text) => this.markdown(element, text),
      copy: text => this.copy(text),
      openMemo: () => this.openMemo(),
      settings: () => Zotero.Utilities.Internal.openPreferences("memorive-connection-pane"),
      visible: () => this.inTab(shown) && shown.body.getClientRects().length > 0,
    };
  },
  /* Headings, lists, emphasis and paragraphs, built as elements. */
  markdown(root, text) {
    const doc = root.ownerDocument, make = (parent, tag, said) => {
      const e = doc.createElementNS("http://www.w3.org/1999/xhtml", tag);
      for (const part of String(said || "").split(/(\*\*[^*]+\*\*|\[[^[\]]+\]\((?:https?|zotero):\/\/[^()\s]+\))/)) {
        const strong = /^\*\*([^*]+)\*\*$/.exec(part), link = /^\[([^[\]]+)\]\(([^()\s]+)\)$/.exec(part);
        if (strong) make(e, "strong", strong[1]);
        else if (link) { const a = make(e, "a", link[1]); a.setAttribute("href", link[2]); a.addEventListener("click", event => { event.preventDefault(); this.openLink(link[2]); }); }
        else if (part) e.append(part);
      }
      parent.append(e);
      return e;
    };
    let list = null;
    for (const block of text.split(/\n{2,}/)) {
      list = null;
      let paragraph = [];
      const flush = () => { if (paragraph.length) make(root, "p", paragraph.join("\n")).style.whiteSpace = "pre-wrap"; paragraph = []; };
      for (const line of block.split("\n")) {
        const point = /^\s*(?:[-*+]|\d+[.)])\s+(.*)/.exec(line), head = /^#{1,6}\s+(.*)/.exec(line);
        if (point) { flush(); list = list || make(root, "ul"); make(list, "li", point[1]); }
        else if (head) { flush(); list = null; make(root, "p", "**" + head[1].replaceAll("*", "") + "**"); }
        else if (line.trim()) { list = null; paragraph.push(line); }
      }
      flush();
    }
  },

  // ---- Memorive
  async program() {
    const own = this.pref("helper");
    if (own) return own;
    if (this.foundProgram === undefined) this.foundProgram = this.installed();
    if (!this.foundProgram) throw Error("PROGRAM_NOT_FOUND");
    return this.foundProgram;
  },
  /* Where Setup put Memorive, as Windows knows it. */
  installed() {
    try {
      const key = Cc["@mozilla.org/windows-registry-key;1"].createInstance(Ci.nsIWindowsRegKey);
      key.open(key.ROOT_KEY_CURRENT_USER, "Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\Memorive", key.ACCESS_READ);
      try { return PathUtils.join(key.readStringValue("InstallLocation"), "Memorive.exe"); } finally { key.close(); }
    } catch (e) { return ""; }
  },
  /* A process of Memorive (MemoBridge). */
  async begin(heard, ended) {
    const { Subprocess } = ChromeUtils.importESModule("resource://gre/modules/Subprocess.sys.mjs"), workspace = this.pref("workspace");
    const child = await Subprocess.call({ command: await this.program(), arguments: ["--memo-agent", ...(workspace ? ["--workspace", workspace] : []), "--connector-serve"], stderr: "pipe" })
      .catch(() => { throw Error("PROGRAM_NOT_FOUND"); });
    let errors = "";
    const read = async (pipe, take) => { for (let text; (text = await pipe.readString());) take(text); };
    Promise.allSettled([read(child.stdout, heard), read(child.stderr, text => { errors = (errors + text).slice(-400); })]).then(() => ended(errors));
    return { write: text => { child.stdin.write(text).catch(() => {}); }, kill: () => { child.kill(); }, close: () => { child.stdin.close().catch(() => {}); } };
  },
  call(method, params) {
    const connection_id = this.pref("connection");
    if (!connection_id) return Promise.reject(Error("CONNECTION_NOT_FOUND"));
    return this.bridge.call(method, { connection_id, ...(params || {}) });
  },
  async connections() { return (await this.bridge.call("connections")).connections.filter(c => c.provider === "zotero" && c.enabled); },
  async look() {
    try {
      const here = Zotero.DataDirectory.dir.toLowerCase(), all = await this.connections(), same = all.filter(c => [c.root, c.root_as_chosen].some(r => r && r.toLowerCase() === here));
      if (same.length === 1 || all.length === 1) { this.choose(same[0] || all[0]); return { chosen: true }; }
      return { connections: same.length ? same : all };
    } catch (error) { return { error }; }
  },
  choose(c) { this.pref("connection", c ? c.id : ""); this.pref("connectionName", c ? c.name + " · " + c.project_name : ""); },
  /* As if it had been opened by hand: what Subprocess starts ends with Zotero. */
  async openMemo() { Zotero.launchFile(await this.program()); },
  copy(text) { Zotero.Utilities.Internal.copyTextToClipboard(text); },
  notice(text) {
    const w = new Zotero.ProgressWindow({ closeOnClick: true });
    w.changeHeadline("Memo");
    w.addDescription(text);
    w.show();
    w.startCloseTimer(6000);
  },

  // ---- papers
  paperOf(item) {
    if (!item || item.isFeedItem) return null;
    if (item.isRegularItem()) return item;
    return item.isAttachment() ? item.parentItem || item : item.isNote() && item.parentItem ? item.parentItem : null;
  },
  group(item) { const library = Zotero.Libraries.get(item.libraryID); return library && library.isGroup ? String(library.groupID) : ""; },
  key(item, child) { const g = this.group(item); return (g ? g + ":" : "") + item.key + (child ? (child.isNote() ? ":note:" : ":") + child.key : ""); },
  children(item) {
    if (!item.isRegularItem()) return { files: [item], notes: [] };
    return { files: Zotero.Items.get(item.getAttachments()).filter(a => a.isPDFAttachment()),
      notes: Zotero.Items.get(item.getNotes()).filter(n => !n.hasTag(this.TAG)) };
  },
  currentOf(item) {
    const paper = this.paperOf(item);
    if (!paper) return null;
    const { files, notes } = this.children(paper);
    return { title: paper.getField("title") || paper.getDisplayTitle(), can_import: true,
      keys: [this.key(paper), ...[...files, ...notes].map(c => this.key(paper, c === paper ? null : c))] };
  },
  /* What is chosen, as Memorive is told of it: a paper with its PDFs and reading notes, or the one chosen of them. */
  async records(items) {
    const wanted = new Map();
    for (const item of items) {
      const paper = this.paperOf(item);
      if (!paper) continue;
      const only = item !== paper ? item : null, before = wanted.get(paper.id);
      wanted.set(paper.id, { paper, only: before && !before.only ? null : only ? [...((before && before.only) || []), only] : null });
    }
    if (!wanted.size) throw Error("CONNECTOR_SELECTION_REQUIRED");
    const rows = [];
    for (const { paper, only } of wanted.values()) rows.push(...await this.recordsOf(paper, only));
    return rows;
  },
  async recordsOf(paper, only) {
    const field = name => { try { return paper.getField(name) || ""; } catch (e) { return ""; } };
    const about = { item_key: paper.key, library_id: String(paper.libraryID), version: String(paper.version || 0), title: field("title") || paper.getDisplayTitle() || "?",
      ...(this.group(paper) ? { group_id: this.group(paper) } : {}) };
    // creators as Zotero holds them, for the paper's short name (the first author's family name); authors as before.
    const creator = c => ({ creatorType: Zotero.CreatorTypes.getName(c.creatorTypeID) || "author",
      ...(c.fieldMode === 1 ? { name: c.lastName || "" } : { lastName: c.lastName || "", firstName: c.firstName || "" }) });
    const bibliography = paper.isRegularItem() ? { authors: paper.getCreators().map(a => a.name || [a.firstName, a.lastName].filter(Boolean).join(" ")).filter(Boolean),
      creators: paper.getCreators().map(creator).slice(0, 100), short_title: field("shortTitle"), date: field("date"),
      year: String(Zotero.Date.strToDate(field("date")).year || field("date") || ""), doi: field("DOI"), abstract: field("abstractNote"), citation_key: field("citationKey"),
      tags: paper.getTags().map(x => x.tag).slice(0, 60) } : {};
    const { files, notes } = this.children(paper), mine = c => !only || only.includes(c);
    const rows = [];
    for (const a of files.filter(mine)) {
      const row = { ...about, ...bibliography, source_key: this.key(paper, a === paper ? null : a), attachment_key: a.key }, path = await a.getFilePathAsync();
      if (files.length > 1) row.title = about.title + " · " + (a.getField("title") || a.attachmentFilename || "");
      rows.push(path ? { ...row, path, annotations: this.annotations(a) } : { title: row.title, source_key: row.source_key, problem: "ATTACHMENT_MISSING" });
    }
    if (!files.length && !only && paper.isRegularItem()) rows.push({ ...about, ...bibliography, source_key: this.key(paper), annotations: [] });
    for (const n of notes.filter(mine)) {
      const text = Zotero.Utilities.unescapeHTML(n.getNote().replace(/<\/(p|h\d|li|div|blockquote|tr)>|<br\s*\/?>/gi, "\n")).replace(/\n{3,}/g, "\n\n").trim();
      if (text) rows.push({ ...about, source_key: this.key(paper, n), note_key: n.key, title: about.title + " · " + (n.getNoteTitle() || this.t("material.note")).slice(0, 120), note: text });
    }
    return rows;
  },
  annotations(attachment) {
    return attachment.getAnnotations().map(n => {
      let page = null;
      try { page = JSON.parse(n.annotationPosition).pageIndex + 1; } catch (e) { /* not of a page */ }
      return { id: n.key, text: n.annotationText || "", comment: n.annotationComment || "", page: Number.isInteger(page) && page > 0 ? page : null };
    });
  },
  ofCollections(context) {
    const found = new Map();
    for (const row of context.collectionTreeRows || []) if (row.isCollection && row.isCollection()) {
      for (const item of [...row.ref.getChildItems(), ...Zotero.Items.get(row.ref.getDescendents(false, "item").map(d => d.id))]) found.set(item.id, item);
    }
    return [...found.values()];
  },
  async add(items) {
    const papers = [...new Map(items.map(i => this.paperOf(i)).filter(Boolean).map(p => [p.id, p])).values()];
    if (!papers.length) throw Error("CONNECTOR_SELECTION_REQUIRED");
    if (!this.pref("connection")) { const found = await this.look(); if (!found.chosen) throw found.error || Error("CONNECTION_NOT_FOUND"); }
    const panel = papers.length === 1 && this.panelIn(Zotero.getMainWindow());
    if (panel) { await panel.offer(async () => ({ items: await this.records(items) })); return; }
    // Several papers: they are looked through in Memorive's window, which has the room for it.
    this.notice(this.t("offer.looking"));
    const rows = await this.records(items);
    let n = 0;
    for (const items of memoParts(rows)) {
      const { counts } = await this.call("preview", { items, confirm_in_app: true });
      n += counts.new + counts.updated;
    }
    this.notice(this.t(n ? "offer.inApp" : "offer.unchanged", { n }));
    if (n) await this.openMemo();
  },

  // ---- what is in the project, and what changes
  know(documents) {
    this.documents = documents;
    this.byItem = new Map();
    for (const d of documents) if (d.item_key) { const k = (/^\d+:/.test(d.source_key) ? d.source_key.split(":")[0] : "") + "/" + d.item_key; this.byItem.set(k, [...(this.byItem.get(k) || []), d]); }
    const said = JSON.stringify([...this.byItem].map(([k, docs]) => [k, this.saidOf(docs)]));
    if (said !== this.said) Zotero.ItemTreeManager.refreshColumns();
    this.said = said;
  },
  documentsOf(item) { const paper = this.paperOf(item); return (paper && this.byItem.get(this.group(paper) + "/" + paper.key)) || []; },
  stateOf(item) { return this.saidOf(this.documentsOf(item)); },
  saidOf(docs) {
    if (!docs.length) return "";
    if (docs.some(d => d.processing && d.processing.control_state === "SUCCEEDED")) return this.t("state.processed");
    return this.t(docs.some(d => d.state === "active") ? "state.active" : "state.changed");
  },
  noticed(event, ids) {
    if (!["add", "modify", "delete", "trash"].includes(event) || !this.byItem.size) return;
    this.touched = this.touched || new Map();
    if (event === "delete") this.lost = true; // what is erased (an annotation, a note) is not there any more to be asked whose it was
    for (const id of ids) {
      let item = Zotero.Items.get(id);
      if (item && item.isAnnotation && item.isAnnotation()) item = item.parentItem;
      if (item && item.isNote && item.isNote() && item.hasTag(this.TAG)) continue; // what Memorive wrote itself
      const paper = item && this.paperOf(item);
      if (paper && this.documentsOf(paper).length) this.touched.set(paper.id, paper);
    }
    if (!this.touched.size && !this.lost) return;
    this.clear(this.soon);
    this.soon = this.timeout(() => this.settle().catch(e => Zotero.debug("Memorive: " + e.message)), 2000);
  },
  /* Tell Memorive at once of the papers that changed. */
  async settle() {
    this.clear(this.soon);
    if (this.lost) {
      this.lost = false;
      await this.catchUp().catch(e => { this.lost = true; throw e; });
    }
    if (!this.touched || !this.touched.size) return;
    const papers = [...this.touched.values()];
    this.touched.clear();
    await this.follow(papers);
  },
  /* Tell Memorive of papers that changed, as they are now, and of documents whose paper is not there any more. */
  async follow(papers, gone = []) {
    const items = gone.map(d => ({ title: d.title, source_key: d.source_key, problem: "ATTACHMENT_MISSING" }));
    for (const paper of papers) {
      const now = paper.deleted ? [] : await this.recordsOf(paper, null), known = this.documentsOf(paper);
      items.push(...now.filter(r => known.some(d => d.source_key === r.source_key)));
      for (const d of known) if (d.state === "active" && !now.some(r => r.source_key === d.source_key)) items.push({ title: d.title, source_key: d.source_key, problem: "ATTACHMENT_MISSING" });
    }
    if (!items.length) return 0;
    const done = [];
    for (const part of memoParts(items)) done.push(...(await this.call("update", { items: part })).items);
    this.know((await this.call("view", { parts: ["documents"] })).documents.items);
    this.eachPanel(p => p.refresh(["documents"]));
    return done.filter(i => i.change !== "unchanged").length;
  },
  libraryOf(document) { return /^\d+:/.test(document.source_key) ? Zotero.Groups.getLibraryIDFromGroupID(Number(document.source_key.split(":")[0])) : Zotero.Libraries.userLibraryID; },
  /* What changed while Zotero was closed, and what was erased: papers touched since the last time, and those of which Memorive has
     something that is not there any more. */
  async catchUp() {
    if (!this.pref("connection")) return 0;
    this.know((await this.call("view", { parts: ["documents"] })).documents.items);
    const kept = await this.call("annotations"), since = this.pref("lastLook") || "", papers = [], gone = [];
    let latest = since;
    for (const docs of this.byItem.values()) {
      const library = Zotero.Libraries.get(this.libraryOf(docs[0]));
      if (!library) continue; // a group that was left
      await library.waitForDataLoad("item");
      const paper = Zotero.Items.getByLibraryAndKey(library.libraryID, docs[0].item_key);
      if (!paper) { gone.push(...docs.filter(d => d.state === "active")); continue; }
      const { files, notes } = this.children(paper), marks = new Map(files.map(a => [a.key, a.getAnnotations()]));
      const when = [paper, ...files, ...notes, ...[...marks.values()].flat()].map(i => i.dateModified || "").sort().pop();
      if (when > latest) latest = when;
      const keys = paper.deleted ? [] : [...(files.length ? files : [paper]), ...notes].map(c => this.key(paper, c === paper ? null : c));
      const same = d => keys.includes(d.source_key) === (d.state === "active")
        && (!marks.has(d.attachment_key) || marks.get(d.attachment_key).map(n => n.key).sort().join() === [...(kept[d.id] || [])].sort().join());
      if (when > since || !docs.every(same)) papers.push(paper);
    }
    const changed = papers.length || gone.length ? await this.follow(papers, gone) : 0;
    this.pref("lastLook", latest);
    return changed;
  },

  // ---- the reader's text popup
  popup({ reader, doc, params, append }) {
    const text = (params.annotation && params.annotation.text || "").trim();
    if (!text) return;
    const box = doc.createElement("div");
    box.style.cssText = "display:flex;gap:4px;padding:4px";
    for (const [key, now] of [["menu.search", true], ["menu.ask", false]]) {
      const b = doc.createElement("button");
      b.textContent = this.t(key);
      b.style.cssText = "flex:1;padding:3px 6px;border-radius:5px;border:1px solid #8886;background:transparent;color:inherit;font:inherit";
      b.addEventListener("click", () => this.fromReader(text, now).catch(e => this.notice(this.explain(e))));
      box.append(b);
    }
    append(box);
  },
  async fromReader(text, now) {
    const win = Zotero.getMainWindow(), pane = win.ZoteroContextPane;
    if (pane && pane.collapsed) pane.collapsed = false;
    let panel = this.panelIn(win);
    for (let n = 0; !panel && n < 10; n++) { await new Promise(r => this.timeout(r, 200)); panel = this.panelIn(win); }  // the pane was folded away
    if (!panel) throw Error("PANEL_NOT_OPEN");
    await panel.ask(text, now);
  },

  // ---- showing and writing
  openFound(found) {
    if (found.uri) this.openLink(found.uri);
    else Zotero.launchFile(found.file);
  },
  /* Zotero's own links are opened by its window, others by the system. */
  openLink(uri) { if (uri.startsWith("zotero:")) Zotero.getMainWindow().ZoteroPane.loadURI(uri); else Zotero.launchURL(uri); },
  reveal(document) {
    const library = this.libraryOf(document);
    const item = document.item_key && Zotero.Items.getByLibraryAndKey(library, document.item_key);
    if (!item) throw Error("ATTACHMENT_MISSING");
    return Zotero.getMainWindow().ZoteroPane.selectItem(item.id);
  },
  quotation(found) {
    const said = found.annotation ? found.annotation.highlight || found.annotation.comment : found.text;
    return said.trim() + "\n— " + found.title + (found.page ? ", " + this.t("place.page", { page: found.page }) : "") + (found.uri ? "\n" + found.uri : "");
  },
  async newNote(parent, text) {
    const note = new Zotero.Item("note");
    note.libraryID = parent.libraryID;
    if (parent.isRegularItem()) note.parentID = parent.id;
    note.setNote(text);
    note.addTag(this.TAG, 1);
    await note.saveTx();
    return note;
  },
  async saveAnswer(item, note) {
    await this.newNote(this.paperOf(item) || item, note.text);
    return this.t("answer.saved");
  },
  async keepOutputs(document, output_ids, fresh) {
    const library = this.libraryOf(document);
    const parent = Zotero.Items.getByLibraryAndKey(library, document.item_key);
    if (!parent) throw Error("ATTACHMENT_MISSING");
    const pref = "note." + this.pref("connection") + "." + document.id, stored = this.pref(pref);
    let note = !fresh && stored ? Zotero.Items.getByLibraryAndKey(library, stored) : null;
    if (note && (note.deleted || !note.isNote() || note.parentID !== parent.id)) note = null;
    const before = note ? note.getNote() : "", external = note ? note.key : parent.key + ":new:" + Zotero.Utilities.randomString(24);
    const plan = await this.call("writeback_prepare", { source_id: document.id, external_note_id: external, existing_text: before, output_ids, format: "html" });
    if (plan.status === "CONFLICT") { await this.keepOutputs(document, output_ids, true); return this.t("outputs.conflict"); }
    if (note) {
      if (note.getNote() !== before) throw Error("NOTE_CHANGED");
      note.setNote(plan.text);
      if (!note.hasTag(this.TAG)) note.addTag(this.TAG, 1);
      await note.saveTx();
    } else note = await this.newNote(parent, plan.text);
    await this.call("writeback_ack", { plan_id: plan.id, text_hash: plan.text_hash, host_text: note.getNote(), host_note_id: note.key });
    this.pref(pref, note.key);
    return this.t("outputs.kept");
  },
};
