/* Settings › Research Chat & Connections › advanced › memory › the memory folder (#memo-memory-folder): where the
   projects' memory folders are, opening one in Explorer, and rebuilding memo's index from the files, or only checking
   them. The calls are memo.memory_folder, memo.memory_folder_open and memo.rebuild_index (research/workspace/
   data_folder.py). A rebuild runs in the background: while it runs only its two buttons wait, and the state is read
   again each second until it is done or refused. Read when the memory tab is shown.
   A project's row also opens, below it, the panel of its project folders: folders of the user's own (a code
   repository) the project is connected to (research/workspace/project_folders.py, through the window methods
   memo_project_folder_preview and memo_project_folder_apply). Connecting or disconnecting one first lists each file
   memo would change there; only the button under that list writes them. */
(() => {
  'use strict';
  const block = document.getElementById('memo-memory-folder');
  if (!block) return;
  const i18n = Memorive.i18n;
  const q = (selector) => block.querySelector(selector);
  const call = (method, params = {}) => Memorive.service.call(method, params);
  const make = (tag, cls = '', key = '', values = null) => {
    const element = document.createElement(tag);
    if (cls) element.className = cls;
    if (key) i18n.set(element, key, values);
    return element;
  };
  const plain = (element, text) => {  // a name, a path: not translated
    element.textContent = text;
    element.dataset.desktopNoTranslate = 'true';
    return element;
  };
  const rebuildButton = q('#memo-memory-folder-rebuild'), checkButton = q('#memo-memory-folder-check');
  let timer = null;

  const say = (parts, error = false) => {  // parts: [key, values] pairs shown as one line, joined by ' · '
    const status = q('#memo-memory-folder-status');
    status.hidden = !parts.length;
    status.dataset.error = String(error);
    status.replaceChildren(...parts.flatMap(([key, values], index) => (index ? [' · ', make('span', '', key, values)] : [make('span', '', key, values)])));
  };
  const failed = () => say([['rs.error.other']], true);

  const open = async (project) => {
    const answer = await call('memo.memory_folder_open', project ? { project } : {});
    if (answer.ok) return say([]);
    const key = answer.reason === 'NOT_A_DATA_FOLDER' ? 'rs.folder.not-data' : 'rs.folder.open.' + answer.reason;
    say([[key, { folder: answer.folder || '' }]], true);
  };
  const row = (name, path, project = null) => {
    const line = make('div', 'desktop-settings-control-row memo-dev-client');
    const words = make('span');
    words.append(project ? plain(make('strong'), name) : make('strong', '', name));
    words.append(path ? plain(make('small'), path) : make('small', '', 'rs.folder.none'));
    for (const folder of project?.bound || []) words.append(make('small', '', 'rs.pf.at', { folder }));
    const actions = make('span', 'desktop-settings-inline');
    if (project) actions.append(soft('rs.pf.open', async () => (panel.previousElementSibling === line && !panel.hidden ? shut() : connected(project, line))));
    if (path) {
      const button = make('button', 'icon-button desktop-toolbar-icon desktop-toolbar-soft desktop-action-folder-open');
      button.type = 'button';
      i18n.set(button, 'rs.folder.open', null, 'aria-label');
      i18n.set(button, 'rs.folder.open', null, 'tip');
      button.addEventListener('click', () => Memorive.controls.busy(button, () => open(project?.id)).catch(failed));
      actions.append(button);
    }
    line.append(words, actions);
    return line;
  };

  // The panel of a project's folders, under its row (one at a time). status: its line for what failed or was done.
  const api = () => window.pywebview.api;
  const panel = make('article', 'desktop-settings-api-card desktop-settings-draft memo-inline-editor');
  panel.hidden = true;
  let status = null;
  const tell = (key, values = null, error = false) => {
    if (!status) return say([[key, values]], error);
    i18n.set(status, key, values);
    status.hidden = false;
    status.dataset.error = String(error);
  };
  // What the window methods refused, by the codes of project_folders.py (PROJECT_FOLDER_FILE_NOT_TEXT:<file name>).
  const trouble = (error) => {
    const [, code, name = ''] = String(error?.message || error).match(/(PROJECT_[A-Z_]+)(?::(.+))?/) || [];
    const key = 'rs.pf.error.' + code;
    tell(code && i18n.text(key) !== key ? key : 'rs.error.other', { name }, true);
  };
  const soft = (key, work) => {
    const button = make('button', 'soft-button', key);
    button.type = 'button';
    button.addEventListener('click', () => Memorive.controls.busy(button, work).catch(trouble));
    return button;
  };
  const shut = () => {
    panel.hidden = true;
    panel.replaceChildren();
    status = null;
  };
  // The panel's heading is its title, with a help button after it when the panel has something to explain (help: the
  // key of that sentence), and the close button at the end.
  const fill = (project, body, buttons, help = '') => {
    const head = make('header', 'memo-inline-heading'), stack = make('div', 'desktop-settings-form-stack'), foot = make('footer', 'memo-actions');
    const title = make('span', 'desktop-settings-inline');
    title.append(make('strong', '', 'rs.pf.title', { name: project.name }));
    if (help) Memorive.settingsControls?.help(title, i18n.text('rs.pf.title', { name: project.name }), i18n.text(help));
    head.append(title, soft('rs.pf.close', async () => shut()));
    status = make('p', 'memo-status');
    status.setAttribute('role', 'status');
    status.hidden = true;
    stack.append(...body);
    foot.append(...buttons);
    panel.replaceChildren(head, stack, status, foot);
    panel.hidden = false;
    panel.scrollIntoView({ block: 'nearest' });
  };
  const entry = (words, ...actions) => {
    const line = make('div', 'desktop-settings-control-row memo-dev-client'), side = make('span', 'desktop-settings-inline');
    side.append(...actions);
    line.append(words, side);
    return line;
  };

  // The folders the project is connected to, each with its button to disconnect, and the button to connect one more.
  const connected = (project, line) => {
    line.after(panel);
    const folders = project.bound.map((folder) => {
      const words = make('span');
      words.append(plain(make('strong'), folder), make('small', '', 'rs.pf.connected'));
      return entry(words, soft('rs.pf.unbind', () => preview(project, folder, 'unbind')));
    });
    fill(project, folders.length ? folders : [make('p', 'memo-settings-note', 'rs.pf.none')],
      [soft('rs.pf.pick', async () => {
        const picked = await api().memo_pick_vault();
        if (picked?.path) await preview(project, picked.path, 'bind');
      })], 'rs.pf.help');
  };

  // Each file memo would change in the folder, named from the folder down, with what it is for and memo's part.
  const preview = async (project, folder, action) => {
    const shown = await api().memo_project_folder_preview({ project: project.id, folder, action });
    const top = shown.folder.replace(/[\\/]+$/, '');
    const named = (path) => (path.toLowerCase().startsWith(top.toLowerCase()) ? path.slice(top.length).replace(/^[\\/]+/, '') : path);
    const files = shown.changes.map((change) => {
      const words = make('span'), about = make('small');
      about.append(make('span', '', 'rs.pf.role.' + change.role), ' · ', make('span', '', change.removed ? 'rs.pf.removed' : change.exists ? 'rs.pf.changed' : 'rs.pf.new'));
      words.append(plain(make('strong'), named(change.path)), about);
      if (change.part) {
        const more = make('details', 'memo-settings-details'), head = make('summary', 'desktop-settings-disclosure'), sign = make('span', 'desktop-settings-disclosure-icon');
        sign.textContent = '\u203a';
        sign.setAttribute('aria-hidden', 'true');
        head.append(make('span', '', 'rs.pf.part'), sign);
        more.append(head, plain(make('pre', 'memo-code'), change.part));
        words.append(more);
      }
      return entry(words);
    });
    const same = !files.length && action === 'bind' && shown.bound;
    const lead = same ? 'rs.pf.preview.same' : files.length ? 'rs.pf.preview.' + action : 'rs.pf.preview.empty.' + action;
    fill(project, [make('p', 'memo-settings-note', lead, { folder: shown.folder }), ...files],
      [...(same ? [] : [soft('rs.pf.apply.' + action, () => apply(project, shown))]), soft('rs.pf.back', async () => connected(project, panel.previousElementSibling))]);
  };

  // Write what the list showed. A file changed since then: the list is shown anew, with the reason.
  const apply = async (project, shown) => {
    let done;
    try {
      done = await api().memo_project_folder_apply({ project: project.id, folder: shown.folder, action: shown.action, token: shown.token });
    } catch (error) {
      if (/PROJECT_FOLDER_CHANGED/.test(String(error?.message || error))) await preview(project, shown.folder, shown.action);
      throw error;
    }
    const again = (await load())?.get(project.id);
    if (again) connected(...again);
    tell('rs.pf.done.' + shown.action, { folder: done.folder, count: done.changes });
  };

  const total = (records) => Object.values(records || {}).reduce((sum, count) => sum + count, 0);
  const running = (rebuild) => Boolean(rebuild && (rebuild.state === 'WAITING' || rebuild.state === 'RUNNING'));
  const showRebuild = (rebuild) => {
    const busy = running(rebuild);
    rebuildButton.disabled = checkButton.disabled = busy;
    for (const [button, check] of [[rebuildButton, false], [checkButton, true]]) {
      if (busy && rebuild.check === check) button.setAttribute('aria-busy', 'true');
      else button.removeAttribute('aria-busy');
    }
    if (!rebuild) return say([]);
    if (busy) return say([[rebuild.check ? 'rs.folder.checking' : 'rs.folder.running']]);
    if (rebuild.state === 'REFUSED') {
      const reason = String(rebuild.reason || '').startsWith('REBUILD_FAILED') ? 'REBUILD_FAILED' : rebuild.reason;
      return say([['rs.folder.refused.' + reason]], true);
    }
    const parts = [[rebuild.check ? 'rs.folder.checked' : 'rs.folder.rebuilt', { time: i18n.dateTime(rebuild.finished), count: total(rebuild.records) }]];
    if (rebuild.check && rebuild.files_behind) parts.push(['rs.folder.behind', { count: rebuild.files_behind }]);
    if (rebuild.duplicates) parts.push(['rs.folder.duplicates', { count: rebuild.duplicates }]);
    if (rebuild.problems) parts.push(['rs.folder.problems', { count: rebuild.problems }]);
    say(parts, Boolean(rebuild.problems || rebuild.check && rebuild.files_behind));
  };
  // Read again each second while a rebuild runs and the block is on screen; showing the tab again reads it anew.
  const follow = (rebuild) => {
    clearTimeout(timer);
    showRebuild(rebuild);
    if (!running(rebuild)) return;
    timer = setTimeout(() => {
      if (block.getClientRects().length) void call('memo.memory_folder').then((state) => follow(state.rebuild)).catch(failed);
    }, 1000);
  };

  const load = async () => {
    const list = q('#memo-memory-folder-list');
    if (!list.childElementCount) list.replaceChildren(make('p', 'memo-settings-note', 'rs.folder.loading'));
    const state = await call('memo.memory_folder');
    if (!state.path) {
      list.replaceChildren(make('p', 'memo-settings-note', 'rs.folder.not-data'));
      rebuildButton.disabled = checkButton.disabled = true;
      return;
    }
    // The rows anew close the panel; the project's row is given back with it, where apply opens the panel again.
    shut();
    const rows = new Map(state.projects.map((project) => [project.id, [project, row(project.name, project.path, project)]]));
    list.replaceChildren(row('rs.folder.all', state.path), ...[...rows.values()].map(([, line]) => line));
    follow(state.rebuild);
    return rows;
  };
  const start = (check) => call('memo.rebuild_index', check ? { check: true } : {}).then(follow).catch(failed);
  rebuildButton.addEventListener('click', () => start(false));
  checkButton.addEventListener('click', () => start(true));
  window.addEventListener('desktop:research-settings-tab', (event) => {
    if (event.detail.tab === 'memory') void load().catch(failed);
  });
})();
