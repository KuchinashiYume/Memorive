/* Settings › Research Chat & Connections › advanced › memory › the memory folder (#memo-memory-folder): where the
   projects' memory folders are, opening one in Explorer, and rebuilding memo's index from the files, or only checking
   them. The calls are memo.memory_folder, memo.memory_folder_open and memo.rebuild_index (research/workspace/
   data_folder.py). A rebuild runs in the background: while it runs only its two buttons wait, and the state is read
   again each second until it is done or refused. Read when the memory tab is shown. */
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
    const actions = make('span', 'desktop-settings-inline');
    if (path) {
      const button = make('button', 'icon-button desktop-toolbar-icon desktop-toolbar-soft desktop-action-folder-open');
      button.type = 'button';
      i18n.set(button, 'rs.folder.open', null, 'aria-label');
      i18n.set(button, 'rs.folder.open', null, 'tip');
      button.addEventListener('click', () => Memorive.controls.busy(button, () => open(project)).catch(failed));
      actions.append(button);
    }
    line.append(words, actions);
    return line;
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
    list.replaceChildren(row('rs.folder.all', state.path), ...state.projects.map((project) => row(project.name, project.path, project.id)));
    follow(state.rebuild);
  };
  const start = (check) => call('memo.rebuild_index', check ? { check: true } : {}).then(follow).catch(failed);
  rebuildButton.addEventListener('click', () => start(false));
  checkButton.addEventListener('click', () => start(true));
  window.addEventListener('desktop:research-settings-tab', (event) => {
    if (event.detail.tab === 'memory') void load().catch(failed);
  });
})();
