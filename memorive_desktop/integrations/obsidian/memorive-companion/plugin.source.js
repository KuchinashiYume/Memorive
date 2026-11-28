'use strict';
/* The Obsidian side of the Memorive companion: the panel (shared/panel.js) in the right sidebar, commands and menus, and what
   the vault does followed in Memorive. main.js is made of the files of shared/ and this one
   (tools/package_companions.py). It starts Memorive.exe on this computer and sends nothing anywhere itself. */
const { Plugin, PluginSettingTab, Setting, Notice, MarkdownView, MarkdownRenderer, ItemView, TFile, TFolder, Component, getLanguage, normalizePath } = require('obsidian');
const { spawn, execFile } = require('child_process');
const fs = require('fs'), path = require('path'), { createHash, randomUUID } = require('crypto');
const VIEW = 'memorive-research-sidebar', FORMATS = ['md', 'txt', 'pdf'];
const textHash = text => createHash('sha256').update(JSON.stringify(text), 'utf8').digest('hex');

/* A process of Memorive (MemoBridge). */
function begin(program, workspace, heard, ended) {
  if (!program || !path.isAbsolute(program) || !fs.existsSync(program)) throw Error('PROGRAM_NOT_FOUND');
  const child = spawn(program, ['--memo-agent', ...(workspace ? ['--workspace', workspace] : []), '--connector-serve'], { windowsHide: true, shell: false, stdio: ['pipe', 'pipe', 'pipe'] });
  let errors = '';
  child.stdout.setEncoding('utf8');
  child.stderr.setEncoding('utf8');
  child.stdout.on('data', heard);
  child.stderr.on('data', text => { errors = (errors + text).slice(-400); });
  child.on('error', e => ended(String(e)));
  child.on('close', () => ended(errors));
  child.stdin.on('error', () => {});
  return { write: text => child.stdin.write(text), kill: () => child.kill(), close: () => child.stdin.end() };
}

/* Where Setup put Memorive, as Windows knows it. */
function installed() {
  return new Promise(resolve => execFile('reg', ['query', 'HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\Memorive', '/v', 'InstallLocation'], { windowsHide: true, timeout: 8000 }, (error, out) => {
    const found = !error && /InstallLocation\s+REG_SZ\s+(.+)/.exec(out), file = found && path.join(found[1].trim(), 'Memorive.exe');
    resolve(file && fs.existsSync(file) ? file : '');
  }));
}

class MemoView extends ItemView {
  constructor(leaf, plugin) { super(leaf); this.plugin = plugin; }
  getViewType() { return VIEW; }
  getDisplayText() { return this.plugin.t('view.title'); }
  getIcon() { return 'book-open-check'; }
  async onOpen() {
    this.contentEl.empty();
    this.panel = MemoPanel(this.contentEl.createDiv(), this.plugin.host(this));
    this.panel.refresh().catch(e => this.panel.say(e));
  }
  async onClose() { if (this.panel) this.panel.close(); this.panel = null; }
}

class MemoSettings extends PluginSettingTab {
  constructor(app, plugin) { super(app, plugin); this.plugin = plugin; }
  display() {
    const { containerEl, plugin } = this, t = plugin.t, s = plugin.settings;
    containerEl.empty();
    const program = new Setting(containerEl).setName(t('settings.program')).setDesc(t('settings.programHelp'));
    program.addText(x => x.setPlaceholder(plugin.found || '').setValue(s.helper).onChange(async v => { s.helper = v.trim(); plugin.bridge.stop(); await plugin.saveData(s); }));
    program.addButton(b => b.setButtonText(t('settings.check')).onClick(async () => {
      try {
        plugin.found = await installed();
        const list = await plugin.connections();
        new Notice(t('settings.ok', { n: list.length }));
        this.display();
      } catch (e) { new Notice(plugin.explain(e)); }
    }));
    program.setDesc(t('settings.programHelp') + ' ' + (s.helper ? '' : plugin.found ? t('settings.found', { path: plugin.found }) : t('settings.notFound')));
    const connection = new Setting(containerEl).setName(t('settings.connection')).setDesc(t('settings.connectionHelp'));
    connection.addDropdown(d => {
      d.addOption(s.connection || '', s.connectionName || t('settings.none'));
      plugin.connections().then(list => { for (const c of list) if (c.id !== s.connection) d.addOption(c.id, c.name + ' · ' + c.project_name); }).catch(() => {});
      d.setValue(s.connection || '').onChange(async id => { const c = (await plugin.connections()).find(x => x.id === id); if (c) { await plugin.choose(c); plugin.eachPanel(p => p.refresh()); } });
    });
    new Setting(containerEl).setName(t('settings.folder')).addText(x => x.setValue(s.outputFolder).onChange(async v => { s.outputFolder = v; await plugin.saveData(s); }));
    new Setting(containerEl).setName(t('settings.workspace')).setDesc(t('settings.workspaceHelp')).addText(x => x.setValue(s.workspace).onChange(async v => { s.workspace = v.trim(); plugin.bridge.stop(); await plugin.saveData(s); }));
  }
}

module.exports = class MemoriveCompanion extends Plugin {
  async onload() {
    this.settings = Object.assign({ helper: '', workspace: '', connection: '', connectionName: '', outputFolder: 'Memorive' }, await this.loadData());
    const language = typeof getLanguage === 'function' ? getLanguage() : (window.localStorage && window.localStorage.getItem('language')) || 'en';
    this.t = memoTexts(language);
    this.explain = error => memoExplain(this.t, error);
    this.found = await installed();
    this.base = this.app.vault.adapter.getBasePath();
    try { this.real = fs.realpathSync.native(this.base); } catch (e) { this.real = this.base; }  // where a folder link leads, as Memorive knows it
    this.sources = new Map();
    this.bridge = new MemoBridge((heard, ended) => begin(this.settings.helper || this.found, this.settings.workspace, heard, ended), { setTimeout: (act, ms) => setTimeout(act, ms), clearTimeout: timer => clearTimeout(timer) });
    this.register(() => this.bridge.stop());
    this.registerView(VIEW, leaf => new MemoView(leaf, this));
    this.addSettingTab(new MemoSettings(this.app, this));
    this.addRibbonIcon('book-open-check', this.t('view.title'), () => this.openPanel());
    this.commands();
    this.follow();
  }

  // ---- the panel's side of Obsidian
  host(view) {
    const plugin = this, t = this.t;
    const component = new Component();
    component.load();
    view.register(() => component.unload());
    return {
      t, explain: this.explain, format: 'markdown', paperLabel: t('scope.note'), saveLabel: t('answer.insert'), keepLabel: t('outputs.keepNote'),
      get quoteLabel() { return plugin.editor() ? t('quote.insert') : t('quote.copy'); },
      call: (method, params) => plugin.call(method, params),
      random: () => randomUUID(),
      connected: () => !!plugin.settings.connection,
      look: () => plugin.look(),
      choose: c => plugin.choose(c),
      known: documents => plugin.know(documents),
      current() {
        const file = plugin.current();
        return file && { title: file.basename, keys: [plugin.key(file.path)], can_import: true };
      },
      offer: async () => ({ items: [await plugin.item(plugin.current())] }),
      open: found => plugin.openFound(found),
      reveal: document => plugin.reveal(document),
      openMemoryFolder: () => plugin.openMemoryFolder(),
      insert: found => plugin.insertQuote(found),
      saveAnswer: note => plugin.saveAnswer(note),
      keepOutputs: (document, ids) => plugin.keepOutputs(document, ids),
      settle: () => plugin.settle(),
      catchUp: async () => (await plugin.call('refresh')).changed.length,
      // Without the languages of code blocks: for some of them another plugin would run what a model wrote (dataviewjs).
      markdown: (element, text) => { MarkdownRenderer.render(plugin.app, text.replace(/^(\s*(?:`{3,}|~{3,})).*$/gm, '$1'), element, plugin.current() ? plugin.current().path : '', component); },
      copy: text => navigator.clipboard.writeText(text),
      openMemo: () => plugin.openMemo(),
      settings: () => { plugin.app.setting.open(); plugin.app.setting.openTabById(plugin.manifest.id); },
      visible: () => view.contentEl.isShown ? view.contentEl.isShown() : true,
    };
  }
  async openPanel() {
    const { workspace } = this.app;
    let leaf = workspace.getLeavesOfType(VIEW)[0];
    if (!leaf) { leaf = workspace.getRightLeaf(false); await leaf.setViewState({ type: VIEW, active: true }); }
    workspace.revealLeaf(leaf);
    return leaf.view && leaf.view.panel;
  }
  eachPanel(act) { for (const leaf of this.app.workspace.getLeavesOfType(VIEW)) if (leaf.view && leaf.view.panel) Promise.resolve(act(leaf.view.panel)).catch(e => leaf.view.panel.say(e)); }
  /* The note that is being written: the one opened last, not one that is only read. */
  editor() {
    const leaf = this.app.workspace.getMostRecentLeaf(), view = leaf && leaf.view;
    return view instanceof MarkdownView && view.file && view.getMode() === 'source' ? view.editor : null;
  }
  current() { const file = this.app.workspace.getActiveFile(); return file && FORMATS.includes(file.extension) ? file : null; }

  // ---- Memorive
  call(method, params) {
    if (!this.settings.connection) return Promise.reject(Error('CONNECTION_NOT_FOUND'));
    return this.bridge.call(method, { connection_id: this.settings.connection, ...(params || {}) });
  }
  async connections() { return (await this.bridge.call('connections')).connections.filter(c => c.provider === 'obsidian' && c.enabled); }
  async look() {
    try {
      const all = await this.connections(), same = all.filter(c => this.isVault(c.root));
      if (same.length === 1) { await this.choose(same[0]); return { chosen: true }; }
      return { connections: same.length ? same : all };
    } catch (error) { return { error }; }
  }
  isVault(folder) {
    const real = p => { try { return fs.realpathSync.native(p).toLowerCase(); } catch (e) { return path.resolve(p).toLowerCase(); } };
    return real(folder) === real(this.base);
  }
  async choose(c) { Object.assign(this.settings, { connection: c ? c.id : '', connectionName: c ? c.name + ' · ' + c.project_name : '' }); await this.saveData(this.settings); }
  openMemo() {
    const program = this.settings.helper || this.found;
    if (!program) throw Error('PROGRAM_NOT_FOUND');
    spawn(program, [], { detached: true, stdio: 'ignore' }).unref();
  }

  // ---- files
  key(p) { return p.split('/').join('\\'); }
  know(documents) { this.sources = new Map(documents.map(d => [d.source_key, d])); }
  /* A file as it is brought in: a note with what its properties say. */
  async item(file) {
    if (!file) throw Error('CONNECTOR_SELECTION_REQUIRED');
    const item = { title: file.basename, path: path.join(this.real, file.path) };
    const cache = file.extension === 'md' && this.app.metadataCache.getFileCache(file), p = (cache && cache.frontmatter) || {};
    const one = v => (v == null || typeof v === 'object' ? '' : String(v)), many = v => (Array.isArray(v) ? v : v ? String(v).split(/[;,、]/) : []).map(x => one(x).trim()).filter(Boolean);
    const title = one(p.title).trim();
    if (title) item.title = title;
    const authors = many(p.authors || p.author), year = one(p.year || p.date).slice(0, 10), doi = one(p.doi || p.DOI), key = one(p.citekey || p.citationKey || p['citation-key']);
    const tags = many(p.tags || p.tag).map(x => x.replace(/^#/, ''));
    return { ...item, ...(authors.length ? { authors } : {}), ...(year ? { year } : {}), ...(doi ? { doi } : {}), ...(key ? { citation_key: key } : {}), ...(tags.length ? { tags } : {}) };
  }
  files(list) {
    // What Memorive wrote itself is brought in only when its folder or a note of it is chosen: it is no note of the reader's.
    const own = normalizePath(this.settings.outputFolder || 'Memorive');
    const found = new Map(), add = f => {
      if (f instanceof TFile) { if (FORMATS.includes(f.extension)) found.set(f.path, f); }
      else if (f instanceof TFolder) for (const c of f.children) if (!c.name.startsWith('.') && c.path !== own) add(c);
    };
    for (const f of list) add(f);
    return [...found.values()];
  }
  async add(list) {
    const files = this.files(list);
    if (!files.length) throw Error('CONNECTOR_SELECTION_REQUIRED');
    const panel = await this.openPanel();
    if (!this.settings.connection) { await panel.refresh(); if (!this.settings.connection) return; }
    const items = await Promise.all(files.map(f => this.item(f)));
    if (files.length <= 100) { await panel.offer(async () => ({ items })); return; }
    // A large folder is looked through in Memorive's window, which has the room for it.
    panel.say(this.t('offer.looking'));
    let n = 0;
    for (const part of memoParts(items)) {
      const { counts } = await this.call('preview', { items: part, confirm_in_app: true });
      n += counts.new + counts.updated;
    }
    panel.say(this.t(n ? 'offer.inApp' : 'offer.unchanged', { n }));
    if (n) this.openMemo();
  }
  follow() {
    const changed = new Set(), moves = [];
    let timer = null;
    const soon = () => { clearTimeout(timer); timer = setTimeout(() => send().catch(() => {}), 1500); };
    // At once, with what is written in an open note and not saved yet.
    this.settle = async () => {
      clearTimeout(timer);
      for (const { view } of this.app.workspace.getLeavesOfType('markdown')) if (view && view.file && view.save && mine(view.file.path)) { await view.save(); changed.add(view.file.path); }
      await send();
    };
    const send = async () => {
      if (!moves.length && !changed.size) return;
      const moved = moves.splice(0), edited = [...changed];
      changed.clear();
      if (!this.settings.connection) return;
      if (moved.length) await this.call('moved', { moves: moved });
      const files = edited.map(p => this.app.vault.getAbstractFileByPath(p)).filter(f => f instanceof TFile);
      if (files.length) await this.call('update', { items: await Promise.all(files.map(f => this.item(f))) });
      if (edited.length > files.length) await this.call('refresh');
      this.eachPanel(p => p.refresh(['documents']));
    };
    const mine = p => this.sources.has(this.key(p));
    this.registerEvent(this.app.vault.on('modify', f => { if (mine(f.path)) { changed.add(f.path); soon(); } }));
    this.registerEvent(this.app.vault.on('delete', f => { if (mine(f.path)) { changed.add(f.path); soon(); } }));
    this.registerEvent(this.app.vault.on('rename', (f, old) => {
      if (!(f instanceof TFile) || !mine(old)) return;
      const d = this.sources.get(this.key(old));
      this.sources.delete(this.key(old));
      this.sources.set(this.key(f.path), d);
      moves.push({ from: old, to: f.path });
      soon();
    }));
    this.registerEvent(this.app.workspace.on('active-leaf-change', () => this.eachPanel(p => p.changed())));
    this.registerEvent(this.app.workspace.on('file-open', () => this.eachPanel(p => p.changed())));
    this.register(() => clearTimeout(timer));
    // What changed while Obsidian was closed: once, a little after it opened.
    this.app.workspace.onLayoutReady(() => {
      const later = setTimeout(async () => {
        if (!this.settings.connection) return;
        try { await this.call('refresh'); this.know((await this.call('view', { parts: ['documents'] })).documents.items); } catch (e) { /* the panel says it when it is opened */ }
      }, 6000);
      this.register(() => clearTimeout(later));
    });
  }

  // ---- showing and writing
  async openFound(found) {
    if (found.path) { await this.app.workspace.openLinkText(found.path.split('\\').join('/') + (found.page && /\.pdf$/i.test(found.path) ? '#page=' + found.page : ''), '', false); return; }
    if (found.uri) { window.open(found.uri); return; }
    require('electron').shell.openPath(found.file);
  }
  /* The project's memory folder (projects/[P-…] <name>/ in Memorive's data folder), opened in Explorer. */
  async openMemoryFolder() {
    const found = await this.call('memory_folder');
    if (!found.path) throw Error(found.reason || 'PROJECT_FOLDER_NOT_FOUND');
    const failed = await require('electron').shell.openPath(found.path);
    if (failed) throw Error('PROJECT_FOLDER_NOT_FOUND');
    return found.path;
  }
  reveal(document) {
    const file = document.source_key && this.app.vault.getAbstractFileByPath(document.source_key.split('\\').join('/'));
    if (!(file instanceof TFile)) throw Error('ATTACHMENT_MISSING');
    return this.app.workspace.getLeaf(false).openFile(file);
  }
  quotation(found) {
    const name = found.title + (found.page ? ', ' + this.t('place.page', { page: found.page }) : ''), said = found.annotation ? found.annotation.highlight || found.annotation.comment : found.text;
    const link = !found.link ? name : found.link.startsWith('[[') ? found.link + '|' + name.replace(/[|\]]/g, '/') + ']]' : '[' + name.replace(/[[\]]/g, '') + '](' + found.link + ')';
    return '> ' + said.trim().split('\n').join('\n> ') + '\n>\n> — ' + link + '\n';
  }
  async insertQuote(found) {
    const editor = this.editor(), text = this.quotation(found);
    if (!editor) { await navigator.clipboard.writeText(text); return this.t('done.copied'); }
    editor.replaceSelection('\n' + text + '\n');
    return this.t('quote.inserted');
  }
  async saveAnswer(note) {
    const editor = this.editor();
    // Put into the reader's own note, the answer is text of theirs: Memorive gives it no properties there.
    if (editor) { editor.replaceSelection('\n' + note.text.replace(/^# /, '## ') + '\n'); return this.t('answer.inserted'); }
    const file = await this.newNote(note.title, note.text);
    await this.properties(file, note.properties);
    await this.app.workspace.getLeaf(true).openFile(file);
    return this.t('answer.saved');
  }
  folder() {
    const folder = normalizePath(this.settings.outputFolder || 'Memorive');
    if (folder === '/' || folder.split('/').some(p => !p || p === '..' || p.startsWith('.'))) throw Error('NOTE_FOLDER_INVALID');
    return folder;
  }
  async newNote(title, text) {
    const folder = this.folder(), name = title.replace(/[\\/:*?"<>|#^[\]]/g, ' ').replace(/\s+/g, ' ').trim().slice(0, 80) || 'Memo';
    await this.makeFolder(folder);
    let target = folder + '/' + name + '.md';
    for (let n = 2; this.app.vault.getAbstractFileByPath(target); n++) target = folder + '/' + name + ' ' + n + '.md';
    return this.app.vault.create(target, text);
  }
  /* Memorive's own keys (memo_…) in the header of a note it wrote; keys the reader added stay as they are. */
  async properties(file, values) {
    if (!values) return;
    await this.app.fileManager.processFrontMatter(file, header => {
      for (const [key, value] of Object.entries(values)) if (key.startsWith('memo_')) header[key] = value;
    });
  }
  async makeFolder(folder) {
    let at = '';
    for (const part of folder.split('/')) { at = at ? at + '/' + part : part; if (!this.app.vault.getAbstractFileByPath(at)) await this.app.vault.createFolder(at); }
  }
  async keepOutputs(document, output_ids, other) {
    const vault = this.app.vault, folder = this.folder(), name = document.title.replace(/[\\/:*?"<>|#^[\]]/g, ' ').replace(/\s+/g, ' ').trim().slice(0, 80);
    const target = other || folder + '/' + name + ' (Memo).md';
    const file = vault.getAbstractFileByPath(target), existing = file ? await vault.read(file) : '';
    const plan = await this.call('writeback_prepare', { source_id: document.id, external_note_id: target, existing_text: existing, output_ids });
    if (plan.status === 'CONFLICT') {
      if (other) throw Error('NOTE_CHANGED');
      await this.keepOutputs(document, output_ids, folder + '/' + name + ' (Memo ' + Date.now() + ').md');
      return this.t('outputs.conflict');
    }
    if (file) await vault.process(file, text => { if (textHash(text) !== plan.expected_text_hash) throw Error('NOTE_CHANGED'); return plan.text; });
    else { await this.makeFolder(folder); await vault.create(target, plan.text); }
    const written = await vault.read(vault.getAbstractFileByPath(target));
    if (textHash(written) !== plan.text_hash) throw Error('NOTE_CHANGED');
    await this.call('writeback_ack', { plan_id: plan.id, text_hash: plan.text_hash });
    // After the receipt: the next write-back reads the header with the note, outside Memorive's block.
    await this.properties(vault.getAbstractFileByPath(target), plan.properties);
    return this.t('outputs.kept');
  }

  // ---- commands and menus
  commands() {
    const t = this.t, fail = e => new Notice(this.explain(e));
    const selected = async (editor, now) => { const text = editor.getSelection().trim(), panel = await this.openPanel(); if (text && panel) await panel.ask(text, now); };
    this.addCommand({ id: 'open-workbench', name: t('command.open'), callback: () => this.openPanel().catch(fail) });
    this.addCommand({ id: 'open-memory-folder', name: t('command.memoryFolder'), callback: () => this.openMemoryFolder().catch(fail) });
    this.addCommand({ id: 'research-selection', name: t('command.search'), editorCheckCallback: (checking, editor) => { const has = !!editor.getSelection().trim(); if (has && !checking) selected(editor, true).catch(fail); return has; } });
    this.addCommand({ id: 'ask-selection', name: t('command.ask'), editorCheckCallback: (checking, editor) => { const has = !!editor.getSelection().trim(); if (has && !checking) selected(editor, false).catch(fail); return has; } });
    this.addCommand({ id: 'send-current-note', name: t('command.add'), checkCallback: checking => { const file = this.current(); if (file && !checking) this.add([file]).catch(fail); return !!file; } });
    const menu = (m, list) => {
      const n = this.files(list).length;
      if (n) m.addItem(i => i.setTitle(n > 1 ? t('menu.addMany', { n }) : t('menu.add')).setIcon('book-open-check').onClick(() => this.add(list).catch(fail)));
    };
    this.registerEvent(this.app.workspace.on('file-menu', (m, file) => menu(m, [file])));
    this.registerEvent(this.app.workspace.on('files-menu', (m, files) => menu(m, files)));
    this.registerEvent(this.app.workspace.on('editor-menu', (m, editor) => {
      if (!editor.getSelection().trim()) return;
      m.addItem(i => i.setTitle(t('menu.search')).setIcon('search').onClick(() => selected(editor, true).catch(fail)));
      m.addItem(i => i.setTitle(t('menu.ask')).setIcon('message-circle').onClick(() => selected(editor, false).catch(fail)));
    }));
  }
};
