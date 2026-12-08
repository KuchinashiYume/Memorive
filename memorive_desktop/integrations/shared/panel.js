'use strict';
/* The panel of the Memorive companions, the same in Obsidian and in Zotero: the paper at hand, questions about it or about
   the whole project, what was found and answered with links back, and what the project holds. It asks Memorive when it is
   opened, when the reader does something or the app says something changed, and again and again only while it waits for an
   answer. What did not change is not drawn again, so a choice being made, a text being written and the place scrolled to stay.

   MemoPanel(root, host). The host is the app's side of it:
     call(method, params)      a connector.* call (bridge)
     t(key, values)            a text of strings.js
     current()                 the paper at hand: {title, keys: [source keys it can be known by], item_key?, can_import} or null
     offer()                   what bringing it in would send: {items: [...]} for connector.preview
     open(found)               show an excerpt in its place (the answer of connector.open)
     insert(quote) / quoteLabel     put a quotation into the reader's text; null when there is no place for one
     saveAnswer(note)          keep an answer as a note of the app; its format is host.format
     keepOutputs(document, output_ids)   write results into the note Memorive keeps for a paper
     markdown(element, text)   show markdown
     settle()                  tell Memorive at once of changes it waited with: an answer rests on the files as they are
     titled                    the app shows the title of the paper itself
     copy(text), openMemo(), settings(), visible() */
function MemoPanel(root, host) {
  const doc = root.ownerDocument, win = doc.defaultView || globalThis, t = host.t;
  const state = { scope: 'paper', have: {}, documents: [], tasks: { jobs: [], actions: [] }, threads: [], thread: null, threadId: null,
    waiting: null, busy: 0, connection: null, online: false, timer: null, closed: false, outputsOf: null, preview: null, shown: 'none' };
  const STATES = { active: 'state.active', changed: 'state.changed', unavailable: 'state.unavailable' };

  function el(parent, tag, text, cls, attrs) {
    const e = doc.createElementNS('http://www.w3.org/1999/xhtml', tag);
    if (text != null) e.textContent = text;
    if (cls) e.className = cls;
    for (const [k, v] of Object.entries(attrs || {})) e.setAttribute(k, v);
    if (parent) parent.append(e);
    return e;
  }
  function button(parent, text, act, cls, tip) {
    const b = el(parent, 'button', text, cls || 'memo-button', { type: 'button', ...(tip ? { title: tip } : {}) });
    b.addEventListener('click', async event => {
      event.preventDefault();
      b.disabled = true;
      try { await act(b); } catch (e) { say(e); } finally { b.disabled = false; }
    });
    return b;
  }
  function clear(e) { while (e.firstChild) e.firstChild.remove(); return e; }
  function say(what, quiet) {
    const text = what instanceof Error || (what && what.message) ? host.explain(what) : what;
    ui.status.textContent = text || '';
    ui.status.className = 'memo-status' + (what && what.message && !quiet ? ' memo-warn' : '');
  }

  // ---- the parts of the panel
  root.classList.add('memo-panel');
  const ui = {};
  ui.head = el(root, 'div', null, 'memo-head');
  ui.project = el(ui.head, 'span', t('panel.connecting'), 'memo-project');
  ui.tools = el(ui.head, 'span', null, 'memo-tools');
  button(ui.tools, t('action.update'), () => update(), 'memo-link', t('tip.update'));
  button(ui.tools, t('action.openMemo'), () => host.openMemo(), 'memo-link');
  // A host that can open a folder on this computer offers the project's memory folder (Obsidian).
  if (host.openMemoryFolder) button(ui.tools, t('action.memoryFolder'), async () => { try { await host.openMemoryFolder(); } catch (e) { say(e); } }, 'memo-link', t('tip.memoryFolder'));
  ui.connect = el(root, 'div', null, 'memo-connect');
  ui.body = el(root, 'div', null, 'memo-body');
  ui.now = el(ui.body, 'div', null, 'memo-now');
  ui.offer = el(ui.body, 'div', null, 'memo-offer');
  ui.scope = el(ui.body, 'div', null, 'memo-scope', { role: 'group' });
  ui.scopes = { paper: button(ui.scope, host.paperLabel, () => scope('paper'), 'memo-choice'), project: button(ui.scope, t('scope.project'), () => scope('project'), 'memo-choice') };
  ui.question = el(ui.body, 'textarea', null, 'memo-question', { rows: '2', placeholder: t('ask.placeholder'), 'aria-label': t('ask.placeholder') });
  ui.question.addEventListener('keydown', event => {
    if (event.key !== 'Enter' || event.shiftKey || event.isComposing) return;
    event.preventDefault();
    (event.ctrlKey || event.metaKey ? ask('ask') : search()).catch(say);
  });
  ui.question.addEventListener('input', () => { ui.question.rows = Math.min(8, Math.max(2, ui.question.value.split('\n').length)); });
  ui.ask = el(ui.body, 'div', null, 'memo-row');
  button(ui.ask, t('ask.search'), () => search(), 'memo-button', t('tip.search'));
  button(ui.ask, t('ask.ask'), () => ask('ask'), 'memo-button memo-main', t('tip.ask'));
  button(ui.ask, t('ask.agent'), () => ask('agent'), 'memo-button', t('tip.agent'));
  ui.status = el(ui.body, 'p', '', 'memo-status', { role: 'status' });
  ui.threads = el(ui.body, 'select', null, 'memo-threads', { 'aria-label': t('thread.choose') });
  ui.threads.addEventListener('change', () => { state.threadId = ui.threads.value || null; state.have.thread = null; state.thread = null; state.back = null; show('thread'); refresh(['thread']).catch(say); });
  ui.found = el(ui.body, 'div', null, 'memo-found');
  ui.thread = el(ui.body, 'div', null, 'memo-thread');
  ui.outputs = section('outputs.title', () => outputs());
  ui.documents = section('documents.title', () => drawDocuments());
  ui.tasks = section('tasks.title', () => drawTasks());

  function section(title, opened) {
    const box = el(ui.body, 'details', null, 'memo-section'), head = el(box, 'summary', t(title));
    const body = el(box, 'div');
    box.addEventListener('toggle', () => { if (box.open) Promise.resolve(opened()).catch(say); });
    return { box, head, body, title };
  }

  // ---- what it shows
  function mine() {
    const now = host.current();
    if (!now) return [];
    return state.documents.filter(d => now.keys.includes(d.source_key) || (now.item_key && d.item_key === now.item_key));
  }
  function usable(documents) { return documents.filter(d => d.state === 'active'); }
  function scope(value) {
    state.scope = value;
    for (const [k, b] of Object.entries(ui.scopes)) { b.classList.toggle('memo-on', k === value); b.setAttribute('aria-pressed', String(k === value)); }
  }
  function show(what) {
    state.shown = what;
    ui.found.hidden = what !== 'found';
    ui.thread.hidden = what !== 'thread';
  }
  function chip(parent, text, kind) { return el(parent, 'span', text, 'memo-chip' + (kind ? ' memo-chip-' + kind : '')); }
  function stage(d) {
    if (d.state !== 'active') return [t(STATES[d.state] || 'state.changed'), 'warn'];
    const p = d.processing;
    if (p && p.control_state === 'SUCCEEDED') return [t('state.processed'), 'good'];
    if (p && (p.state === 'FAILED' || p.control_state === 'FAILED')) return [t('state.failed'), 'warn'];
    if (p) return [t('state.processing'), ''];
    return d.needs_ocr ? [t('state.ocr'), 'warn'] : [t('state.active'), 'good'];
  }
  function drawNow() {
    const now = host.current(), docs = mine(), box = clear(ui.now);
    if (!now) { el(box, 'p', t('now.none'), 'memo-muted'); ui.scopes.paper.hidden = true; scope('project'); return; }
    ui.scopes.paper.hidden = false;
    const line = el(box, 'div', null, host.titled ? 'memo-row' : 'memo-title');
    if (!host.titled) el(line, 'span', now.title, 'memo-name', { title: now.title });
    if (docs.length) chip(line, ...stage(docs.find(d => d.path) || docs[0])); else chip(line, t('state.none'));
    const row = host.titled ? line : el(box, 'div', null, 'memo-row');
    if (now.can_import) button(row, t(docs.length ? 'action.more' : 'action.import'), () => offer(), docs.length ? 'memo-link' : 'memo-button memo-main');
    const paper = docs.find(d => d.path && /\.pdf$/i.test(d.path));
    if (paper && paper.state === 'active' && !paper.processing) button(row, t('action.process'), () => act({ kind: 'process', source_id: paper.id }), 'memo-button', t('tip.process'));
    if (paper && paper.processing && stage(paper)[0] === t('state.failed')) button(row, t('action.retry'), () => act({ kind: 'process_retry', source_id: paper.id }));
    if (!docs.length) scope('project'); else if (state.follow !== now.title) scope('paper');
    state.follow = docs.length ? now.title : null;
    if (docs.length > 1) el(row, 'span', t('now.parts', { n: docs.length }), 'memo-muted');
  }
  function drawHead() {
    const c = state.connection;
    ui.project.textContent = c ? c.project_name || c.name : t(state.chosen === false ? 'panel.notConnected' : 'panel.connecting');
    ui.project.title = c ? t(state.online ? 'panel.online' : 'panel.offline') : '';
    ui.project.className = 'memo-project ' + (state.online ? 'memo-live' : 'memo-off');
  }
  function drawThreads() {
    if (doc.activeElement === ui.threads) return; // a choice is being made
    clear(ui.threads);
    ui.threads.hidden = !state.threads.length && !state.threadId;
    el(ui.threads, 'option', t('thread.new'), null, { value: '' });
    const known = state.threads.some(x => x.id === state.threadId);
    if (state.threadId && !known && state.thread) el(ui.threads, 'option', state.thread.title, null, { value: state.threadId });
    for (const x of state.threads) el(ui.threads, 'option', x.title, null, { value: x.id });
    ui.threads.value = state.threadId || '';
  }
  function drawThread() {
    const th = state.thread, box = clear(ui.thread), led = state.back && state.back.thread_id === th?.id ? state.back : null;
    if (!th) return;
    let ledTo = null;
    for (const m of th.messages) {
      const card = el(box, 'article', null, 'memo-message memo-' + m.role);
      if (m.role === 'user') { el(card, 'p', m.text, 'memo-asked'); continue; }
      const body = el(card, 'div', null, 'memo-answer');
      host.markdown(body, m.text);
      sources(card, m.citations || []);
      if (led && m.id === led.message_id) { ledTo = card; if ((m.answer_version || 1) !== led.answer_version) then(card, led); }
      const row = el(card, 'div', null, 'memo-row');
      button(row, host.saveLabel, async () => { say(await host.saveAnswer(await host.call('answer', { thread_id: th.id, message_id: m.id, format: host.format }))); });
      button(row, t('action.copy'), async () => { host.copy((await host.call('answer', { thread_id: th.id, message_id: m.id, format: 'markdown' })).text); say(t('done.copied')); }, 'memo-link');
      if ((m.citations || []).length) button(row, t('action.draft'), () => draft(card, m, th), 'memo-link', t('tip.draft'));
      button(row, t('action.check'), () => check(card, m, th), 'memo-link', t('tip.check'));
    }
    if (led && !ledTo) then(box, led);
    if (th.busy) el(box, 'p', t('thread.busy'), 'memo-muted memo-wait');
    if (led && led.scroll) { led.scroll = false; (ledTo || box.lastElementChild).scrollIntoView({ block: 'nearest' }); }
    const last = box.lastElementChild;
    if (last && state.jump) { state.jump = false; last.scrollIntoView({ block: 'nearest' }); }
  }
  /* The sentences a draft was taken from, as they were, under an answer that has changed since (or the conversation, when the
     answer is not shown in it now). */
  function then(parent, led) {
    if (!led.sentences.length) return;
    el(parent, 'p', t('thread.then'), 'memo-muted');
    for (const s of led.sentences) el(parent, 'p', s, 'memo-quote');
  }
  function place(r) {
    return r.page ? t('place.page', { page: r.page }) : !r.line_start ? '' : r.line_end > r.line_start ? t('place.lines', { from: r.line_start, to: r.line_end }) : t('place.line', { from: r.line_start });
  }
  function sources(parent, list) {
    if (!list.length) return;
    const box = el(parent, 'ol', null, 'memo-sources');
    list.forEach((c, i) => {
      const li = el(box, 'li');
      button(li, '[' + (i + 1) + '] ' + c.title + (place(c) ? ' · ' + place(c) : ''), () => go(c), 'memo-link', c.text.slice(0, 300));
    });
  }
  async function go(ref) {
    try { await host.open(await host.call('open', { evidence_id: ref.id, expected_hash: ref.content_hash })); } catch (e) { say(e); }
  }
  function drawFound(rows, query) {
    const box = clear(ui.found);
    el(box, 'p', t(rows.length ? 'found.some' : 'found.none', { n: rows.length }), 'memo-muted');
    for (const r of rows) {
      const card = el(box, 'article', null, 'memo-card'), line = el(card, 'div', null, 'memo-title');
      chip(line, t('material.' + (r.material || 'other')), r.material === 'note' || r.material === 'annotation' ? 'own' : '');
      button(line, r.title, () => go(r), 'memo-link memo-name');
      if (place(r)) el(line, 'span', place(r), 'memo-muted');
      if (r.annotation) {
        if (r.annotation.highlight) el(card, 'p', r.annotation.highlight, 'memo-quote');
        if (r.annotation.comment) el(card, 'p', t('annotation.comment') + r.annotation.comment);
      } else el(card, 'p', r.text.length > 420 ? r.text.slice(0, 420) + '…' : r.text, 'memo-text');
      const row = el(card, 'div', null, 'memo-row');
      button(row, host.quoteLabel, async () => { const f = await host.call('open', { evidence_id: r.id, expected_hash: r.content_hash }); say(await host.insert(f)); }, 'memo-link');
      button(row, t('action.askThis'), () => { quote(r.annotation ? r.annotation.highlight || r.annotation.comment : r.text.slice(0, 300)); }, 'memo-link');
    }
    if (!rows.length && query) el(box, 'p', t('found.hint'), 'memo-muted');
    show('found');
  }
  function drawDocuments() {
    const list = state.documents, s = ui.documents;
    s.head.textContent = t(s.title) + ' · ' + list.length;
    if (!s.box.open) return;
    if (!s.filter) {
      s.filter = el(s.body, 'input', null, 'memo-filter', { type: 'search', placeholder: t('documents.filter') });
      s.filter.addEventListener('input', drawDocuments);
      s.list = el(s.body, 'div');
    }
    const words = s.filter.value.toLowerCase(), rows = list.filter(d => d.title.toLowerCase().includes(words));
    clear(s.list);
    for (const d of rows.slice(0, 200)) {
      const row = el(s.list, 'div', null, 'memo-item');
      button(row, d.title, () => host.reveal(d), 'memo-link memo-name', d.path || d.title);
      chip(row, ...stage(d));
      button(row, t('action.remove'), async () => { await host.call('remove', { source_ids: [d.id] }); say(t('done.removed', { title: d.title })); await refresh(['documents']); }, 'memo-link memo-quiet', t('tip.remove'));
    }
    if (rows.length > 200) el(s.list, 'p', t('documents.more', { n: rows.length - 200 }), 'memo-muted');
  }
  function drawTasks() {
    const s = ui.tasks, { jobs, actions } = state.tasks;
    const bad = jobs.filter(j => ['ERROR', 'PARTIAL', 'INTERRUPTED'].includes(j.status)),
      open = actions.filter(a => ['QUEUED', 'RUNNING', 'ERROR', 'INTERRUPTED'].includes(a.status));
    s.box.hidden = !bad.length && !open.length;
    s.head.textContent = t(s.title) + ' · ' + (bad.length + open.length);
    if (!s.box.open) return;
    clear(s.body);
    for (const j of bad) {
      const card = el(s.body, 'article', null, 'memo-card');
      el(card, 'p', t('tasks.import', { done: j.done, total: j.total }));
      for (const e of j.errors.slice(0, 5)) el(card, 'p', (state.documents.find(d => d.id === e.source_id) || {}).title ? state.documents.find(d => d.id === e.source_id).title + '：' + host.explain(Error(e.error)) : host.explain(Error(e.error)), 'memo-muted');
      button(el(card, 'div', null, 'memo-row'), t('action.retry'), async () => { await host.call('retry', { job_id: j.id }); await refresh(); });
    }
    for (const a of open) {
      const card = el(s.body, 'article', null, 'memo-card');
      el(card, 'p', t('tasks.' + a.kind) + (a.question ? '：' + a.question : ''));
      el(card, 'p', a.error ? host.explain(Error(a.error)) : t(state.online ? 'tasks.waiting' : 'tasks.needsMemo'), 'memo-muted');
      const row = el(card, 'div', null, 'memo-row');
      if (['ERROR', 'INTERRUPTED'].includes(a.status)) button(row, t('action.retry'), async () => { await host.call('action_retry', { action_id: a.id }); await refresh(); });
      if (a.status === 'QUEUED' && !state.online) button(row, t('action.openMemo'), () => host.openMemo());
    }
  }

  // ---- what the reader does
  async function offer(what) {
    const box = clear(ui.offer);
    el(box, 'p', t('offer.looking'), 'memo-muted');
    let p;
    try { p = await host.call('preview', await (what || host.offer)()); } catch (e) { clear(box); throw e; }
    state.preview = p;
    clear(box);
    const boxes = [];
    for (const row of p.items) {
      const label = el(box, 'label', null, 'memo-pick'), check = el(label, 'input', null, null, { type: 'checkbox' });
      check.checked = row.change === 'new' || row.change === 'updated';
      check.disabled = row.change === 'blocked';
      const said = el(label, 'span');
      el(said, 'span', row.title);
      const parts = [];
      if (row.change === 'blocked') parts.push(host.explain(Error(row.problem)));
      else {
        if (row.change === 'unchanged') parts.push(t('offer.unchanged'));
        if (row.annotations && row.annotations.length) parts.push(t('offer.annotations', { n: row.annotations.length }));
        if (!row.path && !row.note) parts.push(t('offer.noFile'));
        for (const w of row.warnings || []) if (w === 'FIELD_SHORTENED' || w === 'ANNOTATIONS_SHORTENED') parts.push(t('warn.' + w));
      }
      if (parts.length) el(said, 'small', parts.join(' · '), row.change === 'blocked' ? 'memo-warn' : 'memo-muted');
      boxes.push([check, row.source_id]);
    }
    const line = el(box, 'div', null, 'memo-row');
    button(line, t('offer.confirm'), async () => {
      const chosen = boxes.filter(([c]) => c.checked).map(([, id]) => id);
      if (!chosen.length) throw Error('PREVIEW_SELECTION_INVALID');
      const job = await host.call('commit', { preview_id: p.id, preview_hash: p.preview_hash, selected_ids: chosen });
      clear(box);
      const wrong = job.steps.filter(s => s.error);
      say(wrong.length ? t('offer.partly', { n: wrong.length }) + host.explain(Error(wrong[0].error)) : t('offer.done', { n: job.steps.length }));
      await refresh();
    }, 'memo-button memo-main');
    button(line, t('action.cancel'), () => { clear(box); }, 'memo-link');
  }
  function chosen() {
    if (state.scope !== 'paper') return undefined;
    const ids = usable(mine()).map(d => d.id);
    if (!ids.length) throw Error('PAPER_NOT_IN_PROJECT');
    return ids;
  }
  function words() {
    const text = ui.question.value.trim();
    if (!text) { ui.question.focus(); throw Error('QUESTION_INVALID'); }
    return text;
  }
  async function search() {
    const query = words();
    say(t('ask.searching'));
    await host.settle();
    const r = await host.call('search', { query, limit: 8, ...(chosen() ? { source_ids: chosen() } : {}) });
    say('');
    drawFound(r.results, query);
  }
  async function act(params) {
    const a = await host.call('queue', { ...params, request_id: host.random() });
    say(t(state.online ? 'done.sent' : 'tasks.needsMemo'));
    state.waiting = a.id;
    await refresh(['tasks', 'documents']);
    return a;
  }
  async function ask(kind) {
    const question = words();
    await host.settle();
    const ids = chosen();
    show('thread');
    await act({ kind, question, thread_id: state.threadId, ...(ids ? { source_ids: ids } : {}) });
    ui.question.value = '';
    ui.question.rows = 2;
    say(t(state.online ? kind === 'agent' ? 'ask.agentSent' : 'ask.sent' : 'tasks.needsMemo'));
  }
  /* A text of the reader's: to be found as it is, or quoted above a question still to be written. */
  function quote(text, find) {
    ui.question.value = find ? text : text.split('\n').map(l => '> ' + l).join('\n') + '\n\n';
    ui.question.rows = Math.min(8, ui.question.value.split('\n').length);
    ui.question.focus();
    if (ui.question.setSelectionRange) ui.question.setSelectionRange(ui.question.value.length, ui.question.value.length);
    if (find) return search();
  }
  /* A knowledge draft of an answer, bound to the version shown. A sentence selected in the answer brings only the sources it
     cites (connector.cite); where that is not clear (nothing selected, the words found twice, sentences without sources) none is
     ticked, and the reader ticks what to send or cancels. */
  async function draft(card, m, th) {
    if (card.querySelector('.memo-draft')) return;
    const version = m.answer_version || 1, picked = selected(card.querySelector('.memo-answer'));
    const found = picked ? await host.call('cite', { thread_id: th.id, message_id: m.id, answer_version: version, text: picked })
      : { sources: m.citations, chosen: [], places: 0, sentences: [] };
    const form = el(card, 'div', null, 'memo-draft');
    const field = (key, value, rows) => {
      const area = el(form, 'textarea', null, 'memo-question', { rows: String(rows), placeholder: t(key), 'aria-label': t(key) });
      area.value = value;
      return area;
    };
    const claim = field('draft.claim', (picked || m.text.slice(0, 600)).replace(/\s*\[\d+\]/g, ''), 3), where = field('draft.scope', '', 1), limits = field('draft.limitations', '', 1);
    const why = !picked ? 'draft.unselected' : found.places > 1 ? 'draft.places' : !found.places ? 'draft.unfound'
      : !found.chosen.length ? 'draft.uncited' : found.sentences.length > 1 ? 'draft.sentences' : 'draft.sources';
    el(form, 'p', t(why, { n: found.places > 1 ? found.places : found.sentences.length }), 'memo-muted');
    const boxes = found.sources.map((c, i) => {
      const label = el(form, 'label', null, 'memo-pick', { title: c.text.slice(0, 300) }), check = el(label, 'input', null, null, { type: 'checkbox' });
      check.checked = found.chosen.includes(c.id);
      el(label, 'span', '[' + (i + 1) + '] ' + c.title + (place(c) ? ' · ' + place(c) : ''));
      return [check, c.id];
    });
    const line = el(form, 'div', null, 'memo-row');
    button(line, t('draft.submit'), async () => {
      const ids = boxes.filter(([c]) => c.checked).map(([, id]) => id);
      if (!ids.length) throw Error('DRAFT_EVIDENCE_REQUIRED');
      await host.call('draft', { title: th.title.slice(0, 100), claim: claim.value, scope: where.value || t('draft.unstated'), limitations: limits.value || t('draft.unstated'),
        evidence_ids: ids, answer: { thread_id: th.id, message_id: m.id, answer_version: version, ...(picked ? { text: picked } : {}) } });
      form.remove();
      say(t('draft.done'));
    }, 'memo-button memo-main');
    button(line, t('action.cancel'), () => form.remove(), 'memo-link');
  }
  /* The numbers of a sentence selected in an answer checked against the paper's own text (connector.check_sentence): for
     each number where it stands (table, row, column, page; the original sentence when it is out of a table), whether that
     matches the row, column and table the sentence names, every place it could be when the sentence does not tell them
     apart, and what is missing. Shown under the answer, where a draft is written; checking again shows the new check.
     Each place and cell opens its excerpt. Nothing is written. */
  const CHECKED = { matches: 'good', mismatch: 'warn', not_found: 'warn', not_read: 'warn' };
  async function check(card, m, th) {
    const picked = selected(card.querySelector('.memo-answer'));
    const found = picked && await host.call('check_sentence', { thread_id: th.id, message_id: m.id, answer_version: m.answer_version || 1, text: picked });
    const old = card.querySelector('.memo-check');
    if (old) old.remove();
    const box = el(card, 'div', null, 'memo-check'), head = el(box, 'div', null, 'memo-title');
    el(head, 'span', t('check.title'), 'memo-name');
    button(head, t('action.hide'), () => box.remove(), 'memo-link memo-quiet');
    if (!found) { el(box, 'p', t('check.select'), 'memo-muted'); return; }
    el(box, 'p', found.sentence, 'memo-quote');
    const notes = [...(found.cited_by === 'answer' ? [t('check.byAnswer')] : []), ...(found.current ? [] : [t('check.version', { n: found.answer_version })]),
      ...(found.read_scope.unavailable.length ? [t('check.unavailable', { n: found.read_scope.unavailable.length })] : []),
      ...found.gaps.map(g => t('check.gap.' + g))];
    for (const n of notes) el(box, 'p', n, 'memo-muted');
    for (const v of found.values) checked(box, v);
  }
  function checked(box, v) {
    const part = el(box, 'div', null, 'memo-card'), line = el(part, 'div', null, 'memo-title');
    el(line, 'span', v.value + (v.unit || ''), 'memo-name');
    chip(line, t('check.' + v.status, { n: v.places.length }), CHECKED[v.status]);
    for (const p of v.places) stands(part, p);
    for (const d of v.derived) {
      el(part, 'p', t('check.difference', { a: d.inputs[0].value, b: d.inputs[1].value }), 'memo-muted');
      for (const c of d.inputs) cell(part, c);
    }
    // The cells the sentence names, where its words would lead: beside a number found elsewhere or not at all.
    if (v.status !== 'matches' && v.status !== 'derived' && v.named_cells.length) {
      el(part, 'p', t('check.named'), 'memo-muted');
      for (const c of v.named_cells) cell(part, c);
    }
  }
  const caption = table => table ? table.split(/[.:：]\s/)[0].slice(0, 40) : '';
  const opens = r => () => go({ id: r.evidence_id, content_hash: r.content_hash });
  function stands(part, p) {
    const at = [caption(p.table), p.row, p.column, p.page ? t('place.page', { page: p.page }) : ''].filter(Boolean).join(' · ') || t('check.outside');
    const line = el(part, 'div', null, 'memo-row');
    button(line, at, opens(p), 'memo-link', p.table || '');
    if (!p.cited) el(line, 'span', t('check.uncited'), 'memo-muted');
    const sentence = (p.ranges || []).find(r => r.role === 'sentence');
    if (sentence) el(part, 'p', Array.from(p.text).slice(sentence.start, sentence.end).join(''), 'memo-quote');
    // A row with more cells than its table has headings: those cells have no column name (sentence_check.py).
    if (p.row_cells && p.row_cells.length > 1) el(part, 'p', p.row_cells.map(c => [c.column, c.value].filter(Boolean).join(' ')).join(' · '), 'memo-muted');
    for (const k of p.mismatch || []) el(part, 'p', t('check.mismatch.' + k), 'memo-warn');
    for (const o of p.other_tables || []) el(part, 'p', t('check.otherTable', { terms: o.terms.join(', '), table: caption(o.table) }), 'memo-warn');
    for (const k of p.missing || []) el(part, 'p', t('check.missing.' + k), 'memo-muted');
  }
  function cell(part, c) {
    const at = [caption(c.table), c.row, c.column, c.page ? t('place.page', { page: c.page }) : ''].filter(Boolean).join(' · ');
    button(el(part, 'div', null, 'memo-row'), at + ' = ' + c.value + (c.conditions && c.conditions.length ? ' (' + c.conditions.join(', ') + ')' : ''), opens(c), 'memo-link', c.table || '');
  }
  /* The words the reader selected inside an answer; none when the selection reaches outside it. */
  function selected(body) {
    const s = win.getSelection ? win.getSelection() : null;
    return s && s.rangeCount && body.contains(s.anchorNode) && body.contains(s.focusNode) ? String(s).trim() : '';
  }
  async function outputs() {
    const s = ui.outputs, d = mine().find(x => x.path) || mine()[0], body = clear(s.body);
    if (!d) { el(body, 'p', t('outputs.none'), 'memo-muted'); return; }
    const found = await host.call('outputs', { source_id: d.id }), items = found.items.filter(i => !i.empty);
    clear(body);
    if (!items.length) { el(body, 'p', t('outputs.none'), 'memo-muted'); return; }
    const boxes = [];
    for (const i of items) {
      const part = el(body, 'details', null, 'memo-output'), head = el(part, 'summary'), check = el(head, 'input', null, null, { type: 'checkbox', 'aria-label': i.title });
      check.checked = true;
      check.addEventListener('click', event => event.stopPropagation());
      el(head, 'span', i.title);
      host.markdown(el(part, 'div', null, 'memo-answer'), i.markdown);
      if (i.answer) button(el(part, 'div', null, 'memo-row'), t('outputs.answer'), () => back(i.answer), 'memo-link');
      boxes.push([check, i.id]);
    }
    button(el(body, 'div', null, 'memo-row'), host.keepLabel, async () => {
      const ids = boxes.filter(([c]) => c.checked).map(([, id]) => id);
      if (!ids.length) throw Error('OUTPUT_SELECTION_INVALID');
      say(await host.keepOutputs(d, ids));
    }, 'memo-button memo-main');
  }
  /* Back to the answer a draft was taken from: its conversation, scrolled to it. */
  async function back(answer) {
    Object.assign(state, { back: { ...answer, scroll: true }, threadId: answer.thread_id, thread: null });
    state.have.thread = null;
    show('thread');
    await refresh(['threads', 'thread']);
    if (state.threadId !== answer.thread_id) throw Error('THREAD_NOT_FOUND');
  }
  async function update() {
    say(t('update.reading'));
    const changed = await host.catchUp();
    await refresh();
    say(t('update.done', { n: changed }));
  }

  // ---- what it asks, and when
  async function refresh(parts) {
    if (state.closed) return;
    parts = parts || ['documents', 'tasks', 'threads', 'thread'];
    if (!host.connected()) { await connect(); return; }
    let v;
    try { v = await host.call('view', { parts, have: Object.fromEntries(Object.entries(state.have).filter(([, s]) => s)), ...(state.threadId ? { thread_id: state.threadId } : {}) }); }
    catch (e) {
      if (e.message === 'THREAD_NOT_FOUND') { Object.assign(state, { threadId: null, thread: null }); return refresh(parts); }
      if (e.message !== 'CONNECTION_NOT_FOUND') throw e;
      await host.choose(null);
      return connect();
    }
    if (state.closed) return;
    state.connection = v.connection;
    state.online = v.desktop_online;
    ui.connect.hidden = true;
    ui.body.hidden = false;
    drawHead();
    let documents = false;
    for (const part of parts) {
      if (!v[part]) continue;
      state.have[part] = v[part].stamp;
      if (!('items' in v[part])) continue;
      state[part] = v[part].items;
      if (part === 'documents') documents = true;
      else ({ tasks: drawTasks, threads: drawThreads, thread: drawThread })[part]();
    }
    if (documents) { host.known(state.documents); drawNow(); drawDocuments(); }
    try { await followed(); } finally { plan(); }
  }
  async function followed() {
    const a = state.waiting && state.tasks.actions.find(x => x.id === state.waiting);
    if (!a) return;
    if (a.status === 'ERROR') { state.waiting = null; say(Error(a.error)); return; }
    if (a.kind === 'process' || a.kind === 'process_retry') { if (a.status === 'DISPATCHED') { state.waiting = null; say(t('done.processing')); } return; }
    if (a.thread_id && a.thread_id !== state.threadId) { state.threadId = a.thread_id; state.have.thread = null; state.jump = true; await refresh(['threads', 'thread']); }
    if (a.answer === 'COMPLETE') { state.waiting = null; state.jump = true; say(''); state.have.thread = null; await refresh(['thread', 'threads']); }
    else if (a.answer && !['QUEUED', 'RUNNING'].includes(a.answer)) { state.waiting = null; say(Error(a.answer_error || a.answer)); }
  }
  function plan() {
    if (state.timer) win.clearTimeout(state.timer);
    state.timer = null;
    const following = state.documents.some(d => d.processing && !['SUCCEEDED', 'FAILED', 'CANCELLED'].includes(d.processing.control_state) && d.processing.state !== 'FAILED');
    const pause = state.waiting || (state.thread && state.thread.busy) ? state.online ? 1500 : 6000 : following ? 10000 : 0;
    if (!pause || state.closed) return;
    state.timer = win.setTimeout(() => {
      state.timer = null;
      if (!host.visible()) return plan();
      refresh(following ? ['tasks', 'thread', 'documents'] : ['tasks', 'thread']).catch(e => { say(e); plan(); });
    }, pause);
  }
  async function connect() {
    ui.body.hidden = true;
    ui.connect.hidden = false;
    const box = clear(ui.connect);
    drawHead();
    const found = await host.look();
    state.chosen = !!found.chosen;
    drawHead();
    clear(box);
    if (found.error) {
      el(box, 'p', host.explain(found.error), 'memo-warn');
      button(box, t('connect.settings'), () => host.settings());
      button(box, t('action.again'), () => refresh(), 'memo-link');
      return;
    }
    if (found.chosen) return refresh();
    el(box, 'p', t(found.connections.length ? 'connect.choose' : 'connect.none'));
    for (const c of found.connections) button(el(box, 'div', null, 'memo-item'), c.name + ' · ' + c.project_name, async () => { await host.choose(c); await refresh(); }, 'memo-button', c.root);
    const row = el(box, 'div', null, 'memo-row');
    button(row, t('action.openMemo'), () => host.openMemo());
    button(row, t('action.again'), () => refresh(), 'memo-link');
  }

  show('none');
  scope('paper');
  return {
    state, ui, refresh, search, quote, connect, offer,
    changed() { drawNow(); if (ui.outputs.box.open) outputs().catch(say); },
    ask(text, now) { scope('project'); return quote(text, now); },
    say,
    close() { state.closed = true; if (state.timer) win.clearTimeout(state.timer); clear(root); },
  };
}
/* Many items as the parts several calls take. */
function memoParts(items) {
  const parts = [];
  let size = 0;
  for (const item of items) {
    const n = JSON.stringify(item).length, last = parts[parts.length - 1];
    if (last && last.length < 500 && size + n < 3000000) { last.push(item); size += n; } else { parts.push([item]); size = n; }
  }
  return parts;
}
if (typeof module !== 'undefined') module.exports = { MemoPanel, memoParts };
