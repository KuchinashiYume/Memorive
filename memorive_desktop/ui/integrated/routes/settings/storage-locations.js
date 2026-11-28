/* Settings › Documents and external viewing › storage locations: the list of the locations with their space and
   papers, adding and removing one, its name, the default for new imports, its folder, and where it is now when a
   drive letter changed; and merging the copies of the papers' originals into one file per drive. What the locations are and do is in shared/storage/locations.js (Memorive.storage); changing
   the place of the built-in one, which is the program's own data, is in data-location.js; the window methods are
   pick_storage_folder and open_storage_location. */
(() => {
  'use strict';
  const root = document.getElementById('desktop-settings-preview');
  if (!root) return;
  const { i18n } = Memorive;
  const storage = Memorive.storage;
  const { nativeAction } = Memorive.settingsBridge;
  const q = (selector) => root.querySelector(selector);
  let renaming = null;   // the id of the location whose name is being written
  let drawn = null;      // what the rows show now; they are drawn again only when that changed, so a button keeps its state

  const say = (key, values = null, error = false) => {
    const status = q('#settings-storage-status');
    status.hidden = !key;
    if (!key) return;
    i18n.set(status, key, values);
    status.dataset.error = String(error);
  };
  const failed = (error) => say('storage.said.failed', { reason: storage.problem(error) }, true);

  const make = (tag, cls) => {
    const element = document.createElement(tag);
    if (cls) element.className = cls;
    return element;
  };
  // sure(button): asked before the action; false keeps it from happening.
  const icon = (key, name, action, sure = null) => {
    const button = make('button', `icon-button desktop-toolbar-icon desktop-toolbar-soft desktop-action-${name}`);
    button.type = 'button';
    i18n.set(button, key, null, 'aria-label');
    i18n.set(button, key, null, 'tip');
    button.addEventListener('click', () => {
      if (sure && !sure(button)) return;
      Memorive.controls.busy(button, async () => action()).catch(failed);
    });
    return button;
  };
  const badge = (key) => {
    const mark = make('span', 'badge');
    i18n.set(mark, key);
    return mark;
  };

  const pick = async () => (await nativeAction('pick_storage_folder')).path;
  const data = Memorive.dataLocation.show({ lines: q('#settings-data-location'), make, icon, say, failed, pick, changed: () => draw() });
  const add = async (path) => {
    const answer = await storage.change('add', { path });
    say('storage.said.added', { name: storage.nameOf(storage.byId(answer.location_id)) });
  };

  const nameEditor = (location) => {
    const line = make('span', 'desktop-settings-inline desktop-storage-name');
    const input = make('input', 'field');
    input.value = location.name;
    input.maxLength = 60;
    i18n.set(input, 'storage.rename.field', null, 'placeholder');
    i18n.set(input, 'storage.rename.field', null, 'aria-label');
    const end = () => {
      renaming = null;
      draw(true);
    };
    const save = async () => {
      await storage.change('rename', { location_id: location.id, name: input.value.trim() });
      renaming = null;
      draw(true);
      say('storage.said.renamed');
    };
    input.addEventListener('keydown', (event) => {
      if (event.key === 'Enter') void save().catch(failed);
      else if (event.key === 'Escape') {
        event.stopPropagation();
        end();
      }
    });
    line.append(input, icon('storage.rename.save', 'confirm', save), icon('storage.cancel', 'cancel', end));
    requestAnimationFrame(() => input.focus());
    return line;
  };

  const actions = (location) => {
    const buttons = [];
    if (renaming === location.id) return buttons;
    if (location.removed) return [icon('storage.add-back', 'import', () => add(location.path))];
    if (!location.default) buttons.push(icon('storage.set-default', 'star', async () => {
      await storage.change('set_default', { location_id: location.id });
      say('storage.said.default', { name: storage.nameOf(location) });
    }));
    if (!location.built_in) buttons.push(icon('storage.rename', 'edit', () => {
      renaming = location.id;
      draw(true);
    }));
    if (location.online) buttons.push(icon('storage.open', 'folder-open', () => nativeAction('open_storage_location', location.id)));
    else buttons.push(icon('storage.point-to', 'search', async () => {
      const path = await pick();
      if (!path) return;
      await storage.change('point_to', { location_id: location.id, path });
      say('storage.said.pointed', { name: storage.nameOf(storage.byId(location.id)) });
    }));
    if (location.built_in && data.changeable()) buttons.push(data.changeButton());
    if (!location.built_in) buttons.push(icon('storage.remove', 'trash desktop-storage-remove', async () => {
      await storage.change('remove', { location_id: location.id });
      say(location.papers ? 'storage.said.removed-papers' : 'storage.said.removed');
    }, location.papers ? (button) => Memorive.controls.confirmAction(button, `storage-${location.id}`, i18n.text('storage.remove.confirm')) : null));
    return buttons;
  };

  const row = (location) => {
    const line = make('div', 'desktop-settings-control-row memo-dev-client desktop-storage-location');
    const words = make('span');
    if (renaming === location.id) words.append(nameEditor(location));
    else words.append(storage.showName(make('strong'), location));
    const about = make('small');
    about.dataset.desktopNoTranslate = 'true';
    const parts = [];
    if (location.name || location.built_in && data.path()) parts.push(Object.assign(make('span'), { textContent: location.built_in ? data.path() : location.path }));
    if (location.built_in && data.bytes() != null) {
      const own = make('span');
      i18n.set(own, 'storage.data.size', { size: storage.size(data.bytes()) });
      parts.push(own);
    }
    if (location.free_bytes != null) {
      const space = make('span');
      i18n.set(space, 'storage.space', { free: storage.size(location.free_bytes), total: storage.size(location.total_bytes) });
      parts.push(space);
    }
    if (!location.built_in && location.papers) {
      const papers = make('span');
      i18n.set(papers, 'storage.papers', { count: location.papers, size: storage.size(location.bytes) });
      parts.push(papers);
    }
    if (location.removed) {
      const back = make('span');
      i18n.set(back, 'storage.add-back.help');
      parts.push(back);
    }
    parts.forEach((part, index) => about.append(...(index ? [' · ', part] : [part])));
    words.append(about);
    const dot = make('span', `status-dot ${location.removed ? 'neutral' : location.online ? 'green' : 'yellow'}`);
    const marks = make('span', 'desktop-settings-inline desktop-storage-marks');
    if (location.default) marks.append(badge('storage.default'));
    if (location.removed) marks.append(badge('storage.removed'));
    else if (!location.online) marks.append(badge('storage.offline'));
    const inline = make('span', 'desktop-settings-inline');
    inline.append(...actions(location));
    line.append(dot, words, marks, inline);
    if (location.built_in && data.changeable()) line.append(data.block);
    return line;
  };

  const draw = (again = false) => {
    const list = q('#settings-storage-list');
    const state = storage.list();
    if (!state) {
      const wait = make('p', 'memo-dev-empty');
      i18n.set(wait, 'storage.loading');
      list.replaceChildren(wait);
      return;
    }
    const shown = JSON.stringify([state.locations, data.changeable(), data.path(), data.bytes()]);
    if (again || (shown !== drawn && !renaming)) {
      drawn = shown;
      list.replaceChildren(...state.locations.map(row));
    }
    const line = q('#settings-storage-moving');
    const count = storage.moves().length;
    line.hidden = !count && !state.to_clear;
    if (count) i18n.set(line.querySelector('span'), 'storage.moving', { count });
    else if (state.to_clear) i18n.set(line.querySelector('span'), 'storage.to-clear', { count: state.to_clear });
    line.querySelector('button').hidden = !count;
  };

  q('#settings-storage-add').addEventListener('click', () => Memorive.controls.busy(q('#settings-storage-add'), async () => {
    const path = await pick();
    if (path) await add(path);
  }).catch(failed));
  q('#settings-storage-check').addEventListener('click', () => Memorive.controls.busy(q('#settings-storage-check'), async () => {
    say(null);
    await storage.load();
  }).catch(failed));
  q('#settings-storage-moving button').addEventListener('click', (event) => storage.showMoves(event.currentTarget));

  // Merging the copies of the originals (the icon left of "check again"): the first click says that the PDFs in the
  // paper folders become read-only and asks for a second one, which starts storage.merge_originals in the mover's
  // thread. storage.list says how far it is (merging: state WAITING, COPYING or DONE, papers looked at, names linked,
  // bytes freed, names left as copies, papers skipped because a job of them was at work); it is read every two seconds
  // while it runs and the block is on screen, and the status line shows each new state of a merge asked here or one
  // under way. The button is greyed while it runs.
  const mergeButton = q('#settings-storage-merge');
  let mergeTimer = 0, mergeSeen = null, mergeAsked = false;
  const merging = () => {
    const state = storage.list()?.merging || null;
    const running = Boolean(state && state.state !== 'DONE');
    mergeButton.disabled = running;
    clearTimeout(mergeTimer);
    if (running) mergeTimer = setTimeout(() => {
      if (mergeButton.getClientRects().length) void storage.load().catch(failed);
    }, 2000);
    const seen = JSON.stringify(state);
    if (!state || seen === mergeSeen || !(running || mergeAsked)) return;
    mergeSeen = seen;
    if (!running) mergeAsked = false;
    const done = { papers: state.papers, size: storage.size(state.bytes) };
    const main = state.state === 'WAITING' ? { key: 'storage.merge.waiting' }
      : state.state === 'COPYING' ? { key: 'storage.merge.doing', values: done }
        : { key: state.linked || state.bytes ? 'storage.merge.done' : 'storage.merge.none', values: done };
    const after = (key, count) => (state.state === 'DONE' && count ? { key, values: { count } } : '');
    const left = after('storage.merge.left', state.left), busy = after('storage.merge.busy', state.busy);
    say('storage.merge.result', { main, left, busy }, Boolean(left || busy));
  };
  mergeButton.addEventListener('click', async () => {
    if (!Memorive.controls.confirmAction(mergeButton, 'storage-merge', i18n.text('storage.merge.confirm'))) {
      if (mergeButton.dataset.restartArmed) say('storage.merge.warn');
      return;
    }
    mergeButton.disabled = true;
    mergeAsked = true;
    try {
      await Memorive.service.call('storage.merge_originals');
      await storage.load();
    } catch (error) {
      mergeAsked = false;
      failed(error);
      merging();
    }
  });
  window.addEventListener('desktop:storage-changed', merging);
  window.addEventListener('desktop:storage-changed', () => draw());
  window.addEventListener('desktop:settings-category-changed', (event) => {
    if (event.detail.category !== 'viewer') return;
    renaming = null;
    say(null);
    draw(true);
    void storage.load().catch(failed);
    void storage.loadMoves().catch(() => {});
    void data.load();
  });
  draw();
})();
