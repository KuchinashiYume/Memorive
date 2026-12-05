/* Research opportunities across the processed papers of the library (opportunities.*, research/opportunities/
   runs.py): divergences, different conditions and gaps, each checked against the papers' card facts. They are the
   research Q&A page's second mode: the switch in its header (the library's mode switch button) or a click on its
   title swaps the whole Q&A page for this one (#memo-opportunities in routes/chat/markup.html). The page starts a
   search (never by itself), follows the run, lists what was found, and keeps, dismisses or restores an opportunity,
   or asks about it: that adds its papers to the open project, starts a conversation there with the question in the
   input box (not sent) and goes back to the Q&A mode. Comparison groups and the paper picker (right panel) choose
   what a search compares; the connected library the picker opens is set in settings (research Q&A and connections,
   Advanced Configuration, Sources), which this script adds. Publishes Memorive.opportunities (open, used by the home view in
   routes/inbox/research-home.js). */
(() => {
  'use strict';
  const call = (method, params = {}) => Memorive.service.call(method, params);
  const q = (selector) => document.querySelector(selector);
  const t = (text) => Memorive.app?.translate?.(text) || text;
  const make = (tag, text, cls) => {
    const e = document.createElement(tag);
    if (text != null) e.textContent = text;
    if (cls) e.className = cls;
    return e;
  };
  // An icon button of the window (toolbar-icons.css): the label is its tooltip and accessible name.
  const icon = (label, fn, iconClass, form = 'desktop-toolbar-soft') => {
    const b = make('button', label, 'icon-button desktop-toolbar-icon ' + form + ' ' + iconClass);
    b.type = 'button';
    b.setAttribute('aria-label', label);
    b.dataset.desktopTip = label;
    b.onclick = async () => {
      acted();
      b.disabled = true;
      try { await fn(); } catch (e) { notify(e); } finally { if (b.isConnected) b.disabled = false; }
    };
    return b;
  };
  const KINDS = { divergence: '分歧', condition_difference: '条件差异', gap: '缺口' };
  const DIMENSIONS = { object: '对象', method: '方法', sample: '样本', metric: '指标', condition: '条件', result: '结果' };
  const COMPARED = { same: '相同', different: '不同', unclear: '不清楚' };
  const FIELDS = { research_question: '研究问题', research_object: '研究对象', method: '方法', comparison_context: '比较条件',
    key_data: '关键数据', key_results: '主要结果', author_conclusion: '作者结论', boundary_conditions: '边界条件',
    limitation: '作者所述局限', outlook: '作者所述展望' };
  const MARKED = { kept: '已星标', asked: '已追问', dismissed: '已忽略' };
  const RUNS = { QUEUED: '等待中', RUNNING: '进行中', SUCCEEDED: '已完成', PARTIAL: '部分完成', FAILED: '未完成', CANCELLED: '已取消', INTERRUPTED: '已中断' };
  const errors = { OPPORTUNITIES_MODEL_REQUIRED: '先在研究问答的设置里选择模型', RESEARCH_ALREADY_RUNNING: '另一项研究任务正在运行，结束后再试',
    OPPORTUNITIES_REVISION_CONFLICT: '列表已更新，请再操作一次', OPPORTUNITY_NOT_FOUND: '这条机会已不存在，列表已刷新',
    OPPORTUNITIES_NO_PAPERS: '资料库里还没有处理完的论文', LIBRARY_SELECTION_STALE: '论文文件已变化，请重新寻找研究机会',
    OPPORTUNITIES_GROUP_TOO_SMALL: '比较组里至少要有两篇卡片已审核通过的论文', OPPORTUNITIES_GROUP_NOT_FOUND: '比较组已不存在，列表已刷新',
    OPPORTUNITIES_GROUP_REVISION_CONFLICT: '比较组已在别处更新，请再操作一次', OPPORTUNITIES_PAPER_NOT_ACTIVE: '有论文的卡片还没通过审核，不能加入',
    NO_CONNECTED_LIBRARY: '先在设置 › 研究问答与连接 › 高级配置 › 资料里选择研究机会的第三方资料库' };
  // keywords: the focus of the next search, at most MAX_KEYWORDS, sent to the model joined (opportunities.find focus).
  const MAX_KEYWORDS = 5;
  let state = null, timer = 0, epoch = 0, keywords = [];
  const page = () => q('#memo-chat-page'), body = () => q('#memo-opportunities-body'), status = () => q('#memo-opportunities-status');
  const shown = () => page()?.dataset.mode === 'opportunities';

  // A notice on the page's status line stays there (update leaves it) until the person acts again (acted()), comes
  // back to this mode or a research run ends: then the line says how things stand again.
  let notice = '';
  const acted = () => {
    notice = '';
    if (picker?.querySelector('#memo-paper-picker-status').dataset.error) pickerSay();
  };
  // The picker's status line: an error (from notify, until the next action or a successful read) or a receipt.
  function pickerSay(text = '', error = false) {
    const s = picker.querySelector('#memo-paper-picker-status');
    s.textContent = text;
    if (error) s.dataset.error = 'true'; else delete s.dataset.error;
  }
  function notify(e) {
    const inPicker = picker && !picker.hidden, s = inPicker ? q('#memo-paper-picker-status') : status();
    if (!s) return;
    // Some codes carry what they are about after a colon (OPPORTUNITIES_PAPER_NOT_ACTIVE:<job_id>).
    const code = String(e?.message || '').split(':')[0];
    s.textContent = errors[code] || e?.message || '操作未完成，请查看任务记录后重试';
    s.dataset.error = 'true';
    s.hidden = false;
    if (!inPicker) notice = s.textContent;
  }
  // The two modes of the research Q&A page. Leaving the Q&A mode closes its right panel (citations and knowledge).
  function setMode(mode) {
    const opportunities = mode === 'opportunities';
    page().dataset.mode = opportunities ? 'opportunities' : 'qa';
    q('#memo-opportunities').hidden = !opportunities;
    q('#memo-mode-title').textContent = opportunities ? '研究机会' : '研究问答';
    const target = opportunities ? '切换到研究问答' : '切换到研究机会';
    for (const b of [q('#memo-mode'), q('#memo-mode-title')]) {
      b.setAttribute('aria-label', target);
      b.dataset.desktopTip = target;
    }
    q('#memo-mode').dataset.mode = page().dataset.mode;
    if (opportunities) {
      Memorive.chat?.closeEvidence();
      acted();
      // Before the first view: the status line in a row (research.css .desktop-research-check), room for a button.
      if (!built) {
        const row = make('div', null, 'desktop-research-check');
        row.append(statusLine());
        body().replaceChildren(row);
      }
      return refresh();
    }
    closePicker();
    clearTimeout(timer);
    return Promise.resolve();
  }
  async function open() {
    if (Memorive.app.inspect().active_route !== 'chat') Memorive.app.activate('chat');
    await enter();
  }
  // Entering the mode (the header switch, the title, the home page). When the first read fails nothing has been
  // shown yet: the status line says so (the reason in its tooltip) and a button next to it reads again.
  function enter() {
    return setMode('opportunities').catch(entryFailed);
  }
  function entryFailed(e) {
    if (built || !shown()) return notify(e);
    const s = status();
    s.textContent = '研究机会没有读出来';
    s.dataset.error = 'true';
    s.dataset.desktopTip = e?.message || '';
    if (!s.nextElementSibling) s.after(icon('重新读取', () => refresh().catch(entryFailed), 'desktop-action-refresh', 'desktop-toolbar-ghost'));
  }
  function statusLine() {
    const s = make('p', null, 'desktop-research-status');
    s.id = 'memo-opportunities-status';
    s.setAttribute('role', 'status');
    return s;
  }
  // The page is built once per view (render) and then kept current in place (update): while a search runs, or files
  // of the chosen group are on their way, the page reads again and only the run's state, the group's files and the
  // list change, so an open detail, a word being typed, the scope menu, a rename or a delete waiting for its second
  // click stay as they are. A full render (after the person changes the group or its scope) keeps the open details and
  // the word being typed too. built holds the parts update changes.
  let built = null, finding = false;
  async function refresh() {
    clearTimeout(timer);
    const mine = ++epoch;
    const [fresh, saved] = await Promise.all([call('opportunities.state'), call('opportunities.groups')]);
    if (mine !== epoch || !shown()) return;
    state = fresh;
    groups = saved;
    if (!currentGroup()) groupId = '';
    if (built?.target.isConnected && (built.group?.group_id || '') === groupId) update(); else render();
    poll();
  }
  // Read again in 1.5 s while a search runs, in 5 s while files of the chosen group are queued or being processed.
  function poll() {
    clearTimeout(timer);
    if (!shown() || !state) return;
    const waiting = currentGroup()?.pending.some((p) => p.status === 'queued' || p.status === 'processing');
    if (state.active_run || waiting) timer = setTimeout(() => refresh().catch(notify), state.active_run ? 1500 : 5000);
  }
  // After a write (a mark, a group saved, files added, a group deleted) the page reads again: a read that started
  // before the write is dropped (it would put back what the write changed), and the new one shows what happened
  // meanwhile, such as a search just started.
  function wrote() {
    void refresh().catch(notify);
  }
  // A mark answers with the whole state; a stale revision or a removed opportunity reloads it.
  async function mark(item, next) {
    try {
      state = await call('opportunities.mark', { fingerprint: item.fingerprint, status: next, expected_revision: state.revision });
    } catch (e) {
      if (!['OPPORTUNITIES_REVISION_CONFLICT', 'OPPORTUNITY_NOT_FOUND'].includes(e.message)) throw e;
      await refresh();
      throw e;
    }
    wrote();
    if (shown()) update();
  }
  // Asking: the papers go into the project open in the Q&A mode first (when their files changed, nothing has been
  // created yet), then a conversation there with the opportunity's title and those papers, the question saved as
  // its draft (so the input box shows it), the opportunity marked as asked, and the Q&A mode with the conversation.
  async function ask(item) {
    const project = Memorive.chat?.inspect().project || 'default';
    const files = [...new Map(item.papers.flatMap(p => p.library_files || []).map(f => [f.id, f])).values()];
    const ids = files.length ? (await call('memo.library_add', { project, artifacts: files })).items.map(row => row.id) : [];
    const thread = await call('memo.thread_create', { project, title: item.title });
    if (ids.length) {
      const fresh = await call('memo.thread_get', { thread_id: thread.id });
      await call('memo.thread_configure', { thread_id: thread.id, expected_revision: fresh.revision, changes: { artifact_ids: ids } });
    }
    const draft = await call('memo.answer_draft_get', { thread_id: thread.id, branch_key: 'root' });
    await call('memo.answer_draft_save', { thread_id: thread.id, branch_key: 'root', text: item.question, expected_revision: draft.revision });
    await mark(item, 'asked');
    await setMode('qa');
    // The conversation, its papers and the question are saved: when it does not open now, the list has it.
    try {
      await Memorive.chat.openThread(thread.id);
    } catch {
      Memorive.chat.notify('追问的对话已建好，暂时打不开，可以在对话列表里打开');
      void Memorive.chat.refresh().catch(() => {});   // so the list shows it now (it reads again later anyway)
      return;
    }
    q('#memo-question')?.focus();
  }
  // The fingerprints of the opportunities whose details are open, and whether the dismissed ones are unfolded.
  function openParts() {
    const list = built?.list;
    return { details: new Set([...(list?.querySelectorAll('.desktop-research-opportunity-more[open]') || [])]
      .map((d) => d.closest('.desktop-research-opportunity').dataset.fingerprint)),
      dismissed: !!list?.querySelector('.desktop-research-opportunity-dismissed')?.open };
  }
  function render() {
    const target = body(), keep = openParts(), field = built?.field;
    const typed = field?.isConnected ? { value: field.value, focused: document.activeElement === field,
      start: field.selectionStart, end: field.selectionEnd } : null;
    closeScopeMenu();
    target.replaceChildren();
    built = { target, group: currentGroup(), listKey: null, papersKey: null, runKey: null };
    // The picker belongs to the group it was opened for; another scope closes it.
    if (pickerOpen() && pickerGroup !== groupId) closePicker();
    const controls = make('section', null, 'desktop-research-opportunity-controls');
    controls.append(searchBox(built.group));
    built.status = statusLine();
    built.fresh = make('p', null, 'desktop-research-muted');
    built.list = make('div', null, 'desktop-research-opportunity-list');
    controls.append(built.status, built.fresh);
    target.append(controls, built.list);
    if (typed && !built.field.disabled) {
      built.field.value = typed.value;
      if (typed.focused) {
        built.field.focus();
        built.field.setSelectionRange(typed.start, typed.end);
      }
    }
    update(keep);
  }
  function update(keep = openParts()) {
    if (!built?.target.isConnected) return render();
    const run = state.active_run || state.runs[0], running = !!state.active_run;
    const unavailable = !state.model ? '先在研究问答的设置里选择模型' : !state.card_count ? '资料库里还没有处理完的论文' : '';
    if (notice) {
      built.status.textContent = notice;
      built.status.dataset.error = 'true';
    } else {
      built.status.textContent = run ? (RUNS[run.status] || run.status) + (run.error_code ? ' · ' + (errors[run.error_code] || '请查看任务记录') : '') : unavailable;
      delete built.status.dataset.error;
    }
    built.status.hidden = !built.status.textContent;
    // Separate text nodes, so the label is translated and the number kept.
    built.fresh.hidden = !(state.papers_since_last_run > 0 && state.runs.length);
    built.fresh.replaceChildren(make('span', '上次寻找之后新增的论文'), ' · ' + state.papers_since_last_run);
    built.find.disabled = finding || running || !state.model || !state.card_count;
    // The run's buttons are rebuilt only when the run changes, so one being pressed or focused stays.
    const runKey = JSON.stringify([run?.run_id, running]);
    if (runKey !== built.runKey) {
      built.runKey = runKey;
      built.runActs.replaceChildren();
      if (run) built.runActs.append(icon('查看任务', () => Memorive.research.openTask(run.run_id), 'desktop-action-current-task', 'desktop-toolbar-ghost'));
      if (running) built.runActs.append(icon('取消', async () => {
        await call('opportunities.cancel', { run_id: run.run_id });
        await refresh();
      }, 'desktop-action-cancel', 'desktop-toolbar-ghost'));
      for (const b of built.runActs.querySelectorAll('[data-desktop-tip]')) b.dataset.desktopPlacement = 'top';
    }
    const group = currentGroup();
    syncPicker(group);
    built.group = group;
    if (built.papers && group) {
      const papersKey = JSON.stringify([group.papers, group.pending]);
      if (papersKey !== built.papersKey) {
        const fresh = groupPapers(group);
        built.papers.replaceWith(fresh);
        built.papers = fresh;
        built.papersKey = papersKey;
      }
    }
    if (built.scopeLabel && group) built.scopeLabel.textContent = group.name + ' · ' + group.papers.length;
    // The list is rebuilt only when it changed, keeping the open details and the dismissed ones' fold.
    const listKey = JSON.stringify([state.items, running]);
    if (listKey === built.listKey) return;
    built.listKey = listKey;
    const open = state.items.filter(item => item.status !== 'dismissed'),
      dismissed = state.items.filter(item => item.status === 'dismissed'), nodes = [];
    if (!state.items.length) nodes.push(make('p', running ? '正在寻找…' : '还没有找到研究机会。', 'desktop-research-muted'));
    nodes.push(...open.map(card));
    if (dismissed.length) {
      const fold = make('details', null, 'desktop-research-opportunity-dismissed'), summary = make('summary');
      summary.append(make('span', '已忽略'), ' · ' + dismissed.length);
      fold.append(summary, ...dismissed.map(card));
      fold.open = keep.dismissed;
      nodes.push(fold);
    }
    built.list.replaceChildren(...nodes);
    for (const d of built.list.querySelectorAll('.desktop-research-opportunity-more'))
      d.open = keep.details.has(d.closest('.desktop-research-opportunity').dataset.fingerprint);
  }
  // The search box, shaped like the research Q&A input box (routes/chat/workspace.css .memo-input-shell): the
  // chosen group's papers on top (as the composer's attachments), the keywords as tags before their field, and a
  // bar with add papers, the comparison scope (rename and delete for a group), the run's task and cancel, and find.
  function searchBox(group) {
    const box = make('div', null, 'memo-input-shell desktop-research-opportunity-box');
    if (group) {
      built.papers = groupPapers(group);
      built.papersKey = JSON.stringify([group.papers, group.pending]);
      box.append(built.papers);
    }
    const words = make('div', null, 'desktop-research-opportunity-words'), field = make('input');
    built.field = field;
    field.maxLength = 40;
    field.setAttribute('aria-label', '关注点关键词');
    const add = () => {
      const word = field.value.trim();
      if (word && keywords.length < MAX_KEYWORDS && !keywords.includes(word)) keywords.push(word);
      field.value = '';
      showKeywords();
    };
    const showKeywords = () => {
      words.replaceChildren(...keywords.map((word) => {
        const tag = make('span', null, 'desktop-research-opportunity-word'), x = make('button', null, 'icon-button desktop-toolbar-icon desktop-toolbar-ghost desktop-action-trash');
        x.type = 'button';
        x.setAttribute('aria-label', t('移除关键词') + ' ' + word);
        x.dataset.desktopTip = t('移除关键词');
        x.onclick = () => {
          keywords = keywords.filter((w) => w !== word);
          showKeywords();
          field.focus();
        };
        tag.append(make('span', word), x);
        return tag;
      }), field);
      const full = keywords.length >= MAX_KEYWORDS;
      field.disabled = full;
      field.placeholder = full ? '最多 5 个关键词' : keywords.length ? '再加一个关键词' : '关注点关键词，回车添加（最多 5 个）';
    };
    field.onkeydown = (e) => {
      if (e.key === 'Enter' && !e.isComposing) { e.preventDefault(); add(); }
      else if (e.key === 'Backspace' && !field.value && keywords.length) { keywords.pop(); showKeywords(); field.focus(); }
    };
    showKeywords();
    const bar = make('div', null, 'memo-composer-bar'), tools = make('div', null, 'memo-composer-tools'), acts = make('div', null, 'memo-actions');
    const addPapers = make('button', '', 'icon-button memo-add-file desktop-toolbar-icon desktop-toolbar-ghost desktop-action-file-plus');
    addPapers.type = 'button';
    addPapers.setAttribute('aria-label', '添加论文');
    addPapers.dataset.desktopTip = '添加论文';
    addPapers.onclick = () => void openPicker().catch(notify);
    tools.append(addPapers, ...scopeControls(group));
    // The run's task and cancel (filled by update), then find: the composer's send button, with the run icon.
    built.runActs = make('span', null, 'desktop-research-opportunity-run');
    const find = make('button', null, 'primary-button memo-send-button');
    built.find = find;
    find.type = 'button';
    find.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="m9 6 8 6-8 6Z"/></svg>';
    find.setAttribute('aria-label', '寻找研究机会');
    find.dataset.desktopTip = '寻找研究机会';
    find.onclick = async () => {
      acted();
      finding = true;
      find.disabled = true;
      try {
        add();   // a word typed but not yet added counts too
        await call('opportunities.find', { request_id: 'opportunities-' + crypto.randomUUID(), ...(keywords.length ? { focus: keywords.join('；') } : {}),
          ...(groupId ? { group_id: groupId } : {}) });
        finding = false;
        await refresh();
      } catch (e) { notify(e); } finally {
        finding = false;
        if (state && built?.find.isConnected) built.find.disabled = !!state.active_run || !state.model || !state.card_count;
      }
    };
    acts.append(built.runActs, find);
    bar.append(tools, acts);
    for (const b of bar.querySelectorAll('[data-desktop-tip]')) b.dataset.desktopPlacement = 'top';
    box.append(words, bar);
    return box;
  }
  // Comparison groups: papers chosen to be compared with each other, kept for later searches (opportunities.groups).
  // groupId '' is the whole library. The paper picker in the right panel searches the library's papers by name (all
  // of them; the last 30 days when nothing is typed), opens a connected library's folder or the file explorer (the
  // files go to the current task and join the group once their card passes review), and ticks papers whose card is
  // active; confirming saves the group and closes the panel.
  const CARD = { pending: '卡片待审核', quarantined: '卡片已停用', missing: '没有卡片', offline: '存储位置没接上' };
  // Where a file added to a group stands (opportunities.groups pending[].status); the last four end its way.
  const PENDING = { queued: '排队中', processing: '处理中', card_pending: '卡片待审核', failed: '处理未完成',
    no_card: '没有生成卡片', card_quarantined: '卡片已停用', card_offline: '存储位置没接上', removed: '已从收件箱删除' };
  const PENDING_ENDED = new Set(['failed', 'no_card', 'card_quarantined', 'removed']);
  const PROVIDERS = { obsidian: 'Obsidian', zotero: 'Zotero', folder: '文件夹', bibliography: '文献目录' };
  // picked: the papers ticked in the picker; ticked: those that were ticked when it opened (or joined since).
  let groups = { revision: 0, groups: [] }, groupId = '', picker = null, picked = new Set(), ticked = new Set(), pickerQuery = '',
    pickerGroup = '', searchTimer = 0, pickerTicket = 0;
  const currentGroup = () => groups.groups.find((g) => g.group_id === groupId) || null;
  const pickerOpen = () => !!picker && !picker.hidden && Memorive.frames.chat.root.dataset.right === 'true';
  // Save a change to the chosen group (or a new one), computed from one view of it: its papers with add and remove
  // applied, and its files still on their way less dropPending. Papers and files come from the same read, so a file
  // the backend has merged into the papers (its card passed review) is kept either as a paper or as a file.
  async function saveGroup({ add = [], remove = [], dropPending = [], name } = {}) {
    const before = new Set(groups.groups.map((g) => g.group_id)), group = currentGroup();
    const now = group ? group.papers.map((p) => p.job_id) : [];
    const jobIds = [...now.filter((id) => !remove.includes(id)), ...add.filter((id) => !now.includes(id))];
    groups = await call('opportunities.group_save', { job_ids: jobIds, ...(name ? { name } : {}), expected_revision: groups.revision,
      ...(group ? { group_id: group.group_id, pending_item_ids: group.pending.map((p) => p.item_id).filter((id) => !dropPending.includes(id)) } : {}) });
    if (!group) groupId = groups.groups.find((g) => !before.has(g.group_id))?.group_id || '';
    wrote();
  }
  // While the picker is open: a paper that left the group shows unticked, one that joined (a file whose card passed
  // review) shows ticked; what the person ticked or unticked stays as it is.
  function syncPicker(group) {
    if (!pickerOpen() || pickerGroup !== groupId || !group) return;
    const now = new Set(group.papers.map((p) => p.job_id)), left = [...ticked].filter((id) => !now.has(id)),
      joined = [...now].filter((id) => !ticked.has(id));
    for (const id of left) { ticked.delete(id); picked.delete(id); }
    for (const id of joined) { ticked.add(id); picked.add(id); }
    // The list is read again, so the rows show the papers' cards as they are now (and can be ticked or unticked).
    if (left.length || joined.length) void loadPapers(pickerQuery).catch(notify);
  }
  function pickerPanel() {
    if (picker) return picker;
    picker = make('aside', null, 'memo-evidence memo-paper-picker');
    picker.id = 'memo-paper-picker';
    picker.setAttribute('aria-label', '选择论文');
    picker.hidden = true;
    const head = make('div', null, 'memo-evidence-heading memo-paper-picker-head'), search = make('input', null, 'field');
    search.type = 'search';
    search.placeholder = '按名称搜索资料库论文';
    search.setAttribute('aria-label', '按名称搜索资料库论文');
    search.oninput = () => {
      clearTimeout(searchTimer);
      searchTimer = setTimeout(() => void loadPapers(pickerQuery = search.value.trim()).catch(notify), 250);
    };
    head.append(search,
      icon('打开第三方资料库', () => openLibrary(), 'desktop-action-third-party', 'desktop-toolbar-ghost'),
      icon('打开文件资源管理器', () => addFiles(null), 'desktop-action-folder-open', 'desktop-toolbar-ghost'),
      icon('确认', () => confirmPicker(), 'desktop-action-confirm', 'desktop-toolbar-primary'));
    const scroll = make('div', null, 'memo-evidence-scroll'), s = make('p', null, 'memo-status');
    scroll.append(make('p', null, 'desktop-research-muted memo-paper-picker-note'), make('div', null, 'memo-library-selection'));
    s.id = 'memo-paper-picker-status';
    s.setAttribute('role', 'status');
    picker.append(head, scroll, s);
    q('#memo-evidence-panel').after(picker);
    return picker;
  }
  async function openPicker() {
    const panel = pickerPanel(), group = currentGroup();
    picked = new Set(group ? group.papers.map((p) => p.job_id) : []);
    ticked = new Set(picked);
    pickerQuery = '';
    pickerGroup = groupId;
    q('#memo-evidence-panel').hidden = true;
    panel.hidden = false;
    pickerSay();
    const search = panel.querySelector('input[type="search"]');
    search.value = '';
    Memorive.frames.chat.setInspector(true, { targetRatio: 0.32 });
    search.focus();
    await loadPapers('');
  }
  function closePicker() {
    if (!picker || picker.hidden) return;
    picker.hidden = true;
    q('#memo-evidence-panel').hidden = false;
    Memorive.frames.chat.setInspector(false);
  }
  async function loadPapers(query) {
    const mine = ++pickerTicket, result = await call('opportunities.papers', query ? { query } : {});
    if (mine !== pickerTicket || !picker || picker.hidden) return;
    if (picker.querySelector('#memo-paper-picker-status').dataset.error) pickerSay();
    const list = picker.querySelector('.memo-library-selection');
    picker.querySelector('.memo-paper-picker-note').textContent = query ? '搜索结果（全部时间）' : '最近 30 天处理的论文；更早的可按名称搜索';
    list.replaceChildren(...result.items.map(paperRow));
    if (!result.items.length) list.append(make('p', query ? '没有找到这个名称的论文' : '最近 30 天没有处理完的论文', 'desktop-research-muted'));
  }
  // A row of the materials panel's library list (routes/chat/workspace.css .memo-library-row). Only a paper whose
  // card passed review can be ticked; the others say why.
  function paperRow(paper) {
    const row = make('label', null, 'memo-library-row'), check = make('input', null, 'desktop-batch-check'),
      copy = make('span', null, 'memo-library-copy'), title = make('span', paper.title), meta = make('small');
    check.type = 'checkbox';
    check.setAttribute('aria-label', paper.title);
    check.disabled = paper.card_status !== 'active';
    check.checked = picked.has(paper.job_id);
    row.dataset.selected = String(check.checked);
    row.dataset.jobId = paper.job_id;
    title.setAttribute('data-desktop-no-translate', '');
    meta.append(new Date(paper.processed_at).toLocaleDateString());
    if (paper.name && paper.name !== paper.title) meta.append(' · ' + paper.name);
    if (check.disabled) meta.append(' · ', make('span', CARD[paper.card_status] || paper.card_status));
    copy.append(title, meta);
    check.onchange = () => {
      if (check.checked) picked.add(paper.job_id); else picked.delete(paper.job_id);
      row.dataset.selected = String(check.checked);
    };
    row.append(check, copy);
    return row;
  }
  // Confirming applies what the person ticked and unticked to the group as it stands now.
  async function confirmPicker() {
    acted();
    const add = [...picked].filter((id) => !ticked.has(id)), remove = [...ticked].filter((id) => !picked.has(id));
    if (add.length || remove.length) await saveGroup({ add, remove });
    closePicker();
    render();
  }
  // The files go to the current task (opportunities.group_add_files imports and starts them); the group shows them as
  // being processed until their card passes review. A new group is saved first when none is chosen.
  // A file processed before, whose card passed review, joins the group at once: it shows ticked in the picker.
  async function addFiles(directory) {
    const scope = groupId;
    const chosen = await window.pywebview.api.pick_opportunity_files(directory ? { directory } : {});
    // Another scope chosen while the files were copied closed the picker: they are not added.
    if (!chosen?.paths?.length || groupId !== scope) return;
    if (!groupId) {
      await saveGroup({ add: [...picked] });
      ticked = new Set(picked);
      pickerGroup = groupId;
    }
    const target = groupId, before = new Set(currentGroup().papers.map((p) => p.job_id));
    groups = await call('opportunities.group_add_files', { group_id: target, paths: chosen.paths, request_id: 'opportunity-files-' + crypto.randomUUID() });
    wrote();   // and the page reads the group again while its files are on their way
    // Another scope chosen meanwhile closed the picker; the files are in the group they were added to.
    if (groupId !== target) return;
    for (const paper of currentGroup().papers) if (!before.has(paper.job_id)) { picked.add(paper.job_id); ticked.add(paper.job_id); }
    pickerSay('已送去处理：处理完、卡片审核通过后自动加入比较组');
    render();
    await loadPapers(pickerQuery);
  }
  // In the search box's bar: the comparison scope (the whole library or a group), and for a group rename and delete.
  let renaming = false;
  function scopeControls(group) {
    if (renaming && group) {
      const name = make('input', null, 'field desktop-research-opportunity-rename');
      name.value = group.name;
      name.maxLength = 60;
      name.setAttribute('aria-label', '比较组名称');
      let done = false;
      const finish = async (save) => {
        if (done) return;
        done = true;
        acted();
        renaming = false;
        const value = name.value.trim();
        try {
          if (save && value && value !== group.name)
            await saveGroup({ name: value });
        } catch (e) { notify(e); }
        render();
      };
      name.onkeydown = (e) => {
        if (e.key === 'Enter' && !e.isComposing) { e.preventDefault(); void finish(true); }
        else if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); void finish(false); }
      };
      name.onblur = () => void finish(true);
      requestAnimationFrame(() => { name.focus(); name.select(); });
      return [name];
    }
    const scope = scopeButton(group);
    if (!group) return [scope];
    const rename = icon('重命名比较组', () => { renaming = true; render(); }, 'desktop-action-edit', 'desktop-toolbar-ghost');
    // Deleting asks for a second click (Memorive.controls.confirmAction): the button must stay enabled for it.
    const remove = make('button', '删除比较组', 'icon-button desktop-toolbar-icon desktop-toolbar-ghost desktop-action-trash desktop-research-opportunity-delete');
    remove.type = 'button';
    remove.setAttribute('aria-label', '删除比较组');
    remove.dataset.desktopTip = '删除比较组';
    remove.onclick = async () => {
      if (!Memorive.controls.confirmAction(remove, 'opportunity-group-' + group.group_id, '再次点击确认删除')) return;
      acted();
      try {
        groups = await call('opportunities.group_delete', { group_id: group.group_id, expected_revision: groups.revision });
        wrote();
        groupId = '';
        render();
      } catch (e) { notify(e); }
    };
    return [scope, rename, remove];
  }
  // The comparison scope: the composer's model button, opening a menu like the conversation menu (routes/chat
  // workspace.css .memo-context-menu) with the whole library and each group; the chosen one is ticked.
  let scopeMenu = null;
  function closeScopeMenu(restoreFocus = false) {
    if (!scopeMenu) return;
    const { menu, anchor } = scopeMenu;
    scopeMenu = null;
    menu.remove();
    anchor.setAttribute('aria-expanded', 'false');
    document.removeEventListener('click', outside, true);
    if (restoreFocus && anchor.isConnected) anchor.focus();
  }
  function outside(event) {
    if (scopeMenu && !scopeMenu.menu.contains(event.target) && !scopeMenu.anchor.contains(event.target)) closeScopeMenu();
  }
  function scopeButton(group) {
    const b = make('button', null, 'memo-model-button desktop-research-opportunity-scope');
    b.type = 'button';
    b.setAttribute('aria-haspopup', 'menu');
    b.setAttribute('aria-expanded', 'false');
    b.setAttribute('aria-label', '比较范围');
    b.dataset.desktopTip = '比较范围';
    b.dataset.desktopPlacement = 'top';
    const label = make('span', group ? group.name + ' · ' + group.papers.length : '整个资料库');
    if (group) label.setAttribute('data-desktop-no-translate', '');
    built.scopeLabel = group ? label : null;
    b.append(label, make('span', '⌄', 'memo-model-chevron'));
    b.onclick = () => {
      if (scopeMenu) return closeScopeMenu();
      const menu = make('div', null, 'memo-context-menu desktop-research-opportunity-scope-menu'), host = page();
      menu.setAttribute('role', 'menu');
      const choices = [['', '整个资料库'], ...groups.groups.map((g) => [g.group_id, g.name + ' · ' + g.papers.length])];
      for (const [id, text] of choices) {
        const item = make('button', text, 'memo-menu-item');
        item.type = 'button';
        item.setAttribute('role', 'menuitemcheckbox');
        item.setAttribute('aria-checked', String(id === groupId));
        if (id) item.setAttribute('data-desktop-no-translate', '');
        item.onclick = () => {
          closeScopeMenu();
          acted();
          groupId = id;
          render();
          poll();   // a group with files on their way is read again
        };
        menu.append(item);
      }
      menu.onkeydown = (e) => {
        const items = [...menu.querySelectorAll('button')], i = items.indexOf(document.activeElement);
        if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); closeScopeMenu(true); }
        if (['ArrowDown', 'ArrowUp'].includes(e.key)) {
          e.preventDefault();
          items[(i + (e.key === 'ArrowDown' ? 1 : -1) + items.length) % items.length].focus();
        }
      };
      host.append(menu);
      const rect = b.getBoundingClientRect(), bounds = host.getBoundingClientRect();
      menu.style.left = Math.max(8, rect.left - bounds.left) + 'px';
      menu.style.top = (rect.bottom - bounds.top + 6) + 'px';
      b.setAttribute('aria-expanded', 'true');
      scopeMenu = { menu, anchor: b };
      document.addEventListener('click', outside, true);
      (menu.querySelector('[aria-checked="true"]') || menu.querySelector('button')).focus();
    };
    return b;
  }
  // The chosen group's papers, as the composer's attachment chips; those still being processed say so.
  function groupPapers(group) {
    const chips = make('div', null, 'memo-attachments desktop-research-opportunity-papers');
    const chip = (title, note, ended, remove, error) => {
      const box = make('div', null, 'memo-attachment'), name = make('span', title, 'memo-attachment-name'), x = make('button', null, 'icon-button desktop-toolbar-icon desktop-toolbar-ghost desktop-action-trash');
      name.setAttribute('data-desktop-no-translate', '');
      name.title = error ? title + ' · ' + error : title;
      if (note) box.append(name, make('small', note)); else box.append(name);
      if (note) box.dataset.state = ended ? 'error' : 'preparing';
      x.type = 'button';
      x.setAttribute('aria-label', t('移出比较组') + ' ' + title);
      x.dataset.desktopTip = '移出比较组';
      x.onclick = () => { acted(); void remove().then(render, notify); };
      box.append(x);
      return box;
    };
    // A paper whose card was taken out of use later stays in the group, marked; searches leave it out.
    for (const paper of group.papers)
      chips.append(chip(paper.title, paper.card_status === 'active' ? '' : CARD[paper.card_status] || paper.card_status, true,
        () => saveGroup({ remove: [paper.job_id] })));
    for (const file of group.pending)
      chips.append(chip(file.title, PENDING[file.status] || file.status, PENDING_ENDED.has(file.status),
        () => saveGroup({ dropPending: [file.item_id] }), file.error));
    if (!group.papers.length && !group.pending.length) chips.append(make('small', '比较组里还没有论文，点 ＋ 添加', 'desktop-research-muted'));
    return chips;
  }
  // The connected library the picker's "open a connected library" opens: chosen in settings (research Q&A and
  // connections, Advanced Configuration, Sources), kept by opportunities.preferences.
  async function openLibrary() {
    const { library } = await call('opportunities.preferences');
    if (!library) throw Error('NO_CONNECTED_LIBRARY');
    const { connections } = await call('memo.connections_state', { project: library.project });
    const connection = connections.find((c) => c.id === library.connection_id && c.enabled !== false);
    if (!connection) throw Error('NO_CONNECTED_LIBRARY');
    return addFiles(connection.root);
  }
  // Settings: one select under the research connections, saved with the settings page's save bar.
  let librarySaved = null, libraryDraft = null;
  async function loadLibrarySetting() {
    const host = document.getElementById('memo-opportunity-library');
    if (!host) return;
    const [prefs, memo] = await Promise.all([call('opportunities.preferences'), call('memo.state', { project: 'default' })]);
    const options = [];
    for (const project of memo.projects) {
      const { connections } = await call('memo.connections_state', { project: project.id });
      for (const c of connections.filter((c) => c.enabled !== false))
        options.push({ value: project.id + '\n' + c.id, label: (PROVIDERS[c.provider] || c.provider) + ' · ' + c.name + '（' + project.name + '）' });
    }
    librarySaved = prefs;
    libraryDraft = prefs.library ? prefs.library.project + '\n' + prefs.library.connection_id : '';
    host.replaceChildren(new Option('不使用', ''), ...options.map((o) => new Option(o.label, o.value)));
    host.value = libraryDraft;
    host.disabled = !options.length;
    document.getElementById('memo-opportunity-library-note').hidden = options.length > 0;
  }
  // The select is in routes/settings/markup.html, so the settings page dresses it like its other selects.
  function initLibrarySetting() {
    const select = document.getElementById('memo-opportunity-library');
    if (!select) return;
    const bridge = Memorive.settingsBridge;
    const dirty = () => !!librarySaved && libraryDraft !== (librarySaved.library ? librarySaved.library.project + '\n' + librarySaved.library.connection_id : '');
    select.onchange = () => { libraryDraft = select.value; bridge.syncSaveState(); };
    bridge.registerSaveParticipant('opportunity-library', { isDirty: dirty, validate: () => true, save: async () => {
      const [project, connection_id] = libraryDraft ? libraryDraft.split('\n') : [];
      librarySaved = await call('opportunities.preferences_save', { library: libraryDraft ? { project, connection_id } : null, expected_revision: librarySaved.revision });
      bridge.syncSaveState();
    }, discard: () => loadLibrarySetting() });
    window.addEventListener('desktop:settings-category-changed', (e) => {
      if (e.detail?.category === 'research-workspace') void loadLibrarySetting().catch(() => {});
    });
  }
  function section(title, text) {
    const box = make('div', null, 'desktop-research-opportunity-part');
    box.append(make('small', title, 'desktop-research-muted'), make('p', text));
    return box;
  }
  function card(item) {
    const row = make('article', null, 'desktop-research-opportunity');
    row.dataset.status = item.status;
    row.dataset.fingerprint = item.fingerprint;
    const head = make('header', null, 'desktop-research-opportunity-head'), tags = make('p', null, 'desktop-research-opportunity-tags');
    tags.append(make('span', KINDS[item.kind] || item.kind, 'desktop-research-opportunity-kind'));
    if (MARKED[item.status]) tags.append(make('span', MARKED[item.status], 'desktop-research-muted'));
    const actions = make('div', null, 'desktop-research-actions');
    if (item.status === 'dismissed') actions.append(icon('恢复', () => mark(item, 'new'), 'desktop-action-restore'));
    else {
      // The star of the window's other lists (the leaderboard's): outlined, filled once starred.
      const keep = icon(item.status === 'kept' ? '取消星标' : '星标', () => mark(item, item.status === 'kept' ? 'new' : 'kept'), 'desktop-research-opportunity-star', 'desktop-toolbar-ghost');
      keep.setAttribute('aria-pressed', String(item.status === 'kept'));
      actions.append(icon(item.status === 'asked' ? '再次追问' : '在研究问答里追问', () => ask(item), 'desktop-action-message', 'desktop-toolbar-soft'),
        keep, icon('忽略', () => mark(item, 'dismissed'), 'desktop-action-archive', 'desktop-toolbar-ghost'));
    }
    head.append(tags, actions);
    row.append(head, make('h4', item.title));
    if (item.outdated) row.append(make('p', '这条依据的论文卡片已经改动，建议重新寻找', 'desktop-research-status'));
    const question = make('div', null, 'desktop-research-opportunity-part');
    question.append(make('p', item.question));
    row.append(question);
    // The rest is folded, in the same disclosure as an answer's context: why, the comparison, how to resolve it,
    // the limitations and the card facts.
    const more = make('details', null, 'memo-saved-memory memo-context-details desktop-research-opportunity-more');
    more.append(make('summary', '详情', 'desktop-settings-disclosure'), section('判断依据', item.reasoning));
    if (item.dimensions.length) {
      const box = make('div', null, 'desktop-research-opportunity-part'), list = make('ul', null, 'desktop-research-opportunity-dimensions');
      for (const d of item.dimensions) {
        const li = make('li');
        li.append(make('span', DIMENSIONS[d.dimension] || d.dimension), make('span', COMPARED[d.status] || d.status, 'desktop-research-opportunity-compared'), make('span', d.note));
        li.dataset.compared = d.status;
        list.append(li);
      }
      box.append(make('small', '逐项比较', 'desktop-research-muted'), list);
      more.append(box);
    }
    more.append(section('建议怎么解决', item.suggestion), section('局限', item.limitations));
    if (item.evidence.length) {
      const box = make('div', null, 'desktop-research-opportunity-part'), label = make('small', null, 'desktop-research-muted');
      label.append(make('span', '证据'), ' · ' + item.evidence.length);
      box.append(label);
      for (const fact of item.evidence) {
        const factBox = make('div', null, 'desktop-research-opportunity-fact'), where = make('small', null, 'desktop-research-muted');
        where.append('《' + fact.paper_title + '》 · ', make('span', FIELDS[fact.field] || fact.field));
        if (fact.page) where.append(' · p. ' + fact.page);
        if (fact.section) where.append(' · ' + fact.section);
        factBox.append(where, make('p', fact.text));
        if (fact.quote && !fact.text.includes(fact.quote)) factBox.append(make('blockquote', fact.quote));
        box.append(factBox);
      }
      more.append(box);
    }
    row.append(more);
    return row;
  }
  window.addEventListener('desktop:research-published', () => {
    if (!shown()) return;
    acted();
    refresh().catch(notify);
  });
  Memorive.opportunities = Object.freeze({ open, setMode });
  const init = () => {
    if (!page()) return;
    page().dataset.mode = 'qa';
    // In this mode the window's right panel button opens and closes the paper picker.
    Memorive.frames.chat.root.addEventListener('desktop:right-button', (event) => {
      if (!shown()) return;
      event.preventDefault();
      if (pickerOpen()) closePicker(); else void openPicker().catch(notify);
    });
    const toggle = () => shown() ? setMode('qa') : enter();
    q('#memo-mode').addEventListener('click', toggle);
    q('#memo-mode-title').addEventListener('click', toggle);
    initLibrarySetting();
  };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init, { once: true }); else init();
})();
