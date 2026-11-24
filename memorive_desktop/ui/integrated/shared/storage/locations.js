/* The storage locations: the one built into Memorive and the folders on other drives that the user added, and the
   papers on their way between them (storage.*, memorive/documents/storage/service.py). Keeps the last answers, asks
   for the moves again while there are any, and has what the settings block, the inbox and the library share: the
   name of a location, the words for a move and for an error, the menu of the locations, and the side panel with the
   papers on the move. While there is only the built-in location the inbox and the library show none of this
   (several() is false).
   storage.list looks at every drive, which can take seconds when one sleeps: it is asked at the start, by the
   settings block and after a change, never again and again.
   Sends desktop:storage-changed when the locations or the moves changed, and desktop:storage-moved when papers
   arrived. Publishes Memorive.storage. The texts are in messages.js here. */
(() => {
  'use strict';
  const { i18n } = Memorive;
  const BUILT_IN = 'built-in';
  let list = null;      // the answer of storage.list; null until it answered once
  let moves = [];       // the rows of storage.moves
  let loading = null;
  let timer = 0;

  const call = (method, params = {}) => Memorive.service.call(method, params);
  const changed = () => window.dispatchEvent(new CustomEvent('desktop:storage-changed'));

  const load = () => {
    loading ??= call('storage.list').then((answer) => {
      list = answer;
      changed();
      return answer;
    }).finally(() => { loading = null; });
    return loading;
  };
  // add, rename, set_default, set_import_to, remove, point_to: each answers with the whole list.
  const change = async (method, params) => {
    list = await call(`storage.${method}`, params);
    changed();
    void loadMoves().catch(() => {});
    return list;
  };

  const took = (rows) => {
    const before = new Set(moves.map((move) => move.paper));
    moves = rows;
    for (const move of moves) before.delete(move.paper);
    changed();
    if (before.size) {
      window.dispatchEvent(new CustomEvent('desktop:storage-moved'));
      void load().catch(() => {});
    }
    clearTimeout(timer);
    if (moves.length) timer = setTimeout(again, moves.some((move) => move.state === 'COPYING') ? 1500 : 8000);
  };
  const loadMoves = async () => took((await call('storage.moves')).moves);
  const again = () => {
    if (document.hidden) timer = setTimeout(again, 8000);
    else void loadMoves().catch(() => {});
  };
  // what: {artifact_ids} of the library or {item_ids} of the inbox or {papers}.
  const move = async (what, locationId) => took((await call('storage.move', { ...what, location_id: locationId })).moves);
  const stop = async (what) => took((await call('storage.stop', what)).moves);

  const locations = () => list?.locations || [];
  const usable = () => locations().filter((location) => !location.removed);
  const byId = (id) => locations().find((location) => location.id === id);
  const several = () => locations().some((location) => !location.built_in);
  const preferred = () => locations().find((location) => location.default)?.id || BUILT_IN;
  // Where the next imports of the inbox go: the location chosen there last, else the default one.
  const importTo = () => (usable().some((location) => location.id === list?.import_to) ? list.import_to : preferred());

  // The name of a location (of the list, or {id, name, path} as a library row has it): a message for the built-in
  // one, else what the user called it or its path.
  const nameOf = (location) => {
    if (!location || location.id === BUILT_IN) {
      const path = byId(BUILT_IN)?.path || '';
      return /^[A-Za-z]:/.test(path) ? { key: 'storage.built-in', values: { drive: path.slice(0, 2) } } : { key: 'storage.built-in.plain' };
    }
    return location.name || location.path;
  };
  const nameText = (location) => {
    const name = nameOf(location);
    return typeof name === 'string' ? name : i18n.text(name.key, name.values);
  };
  const showName = (element, location) => {
    const name = nameOf(location);
    if (typeof name === 'string') {
      i18n.set(element, null);
      element.textContent = name;
    } else i18n.set(element, name.key, name.values || null);
    element.dataset.desktopNoTranslate = 'true';
    return element;
  };

  const size = (bytes) => {
    let value = Number(bytes) || 0;
    let unit = 0;
    const units = ['B', 'KB', 'MB', 'GB', 'TB'];
    while (value >= 1024 && unit < units.length - 1) {
      value /= 1024;
      unit += 1;
    }
    return `${value.toLocaleString(Memorive.i18n.language(), { maximumFractionDigits: value < 10 && unit > 1 ? 1 : 0 })} ${units[unit]}`;
  };

  // Why something could not be done, in words; location: where it was to happen.
  const problem = (error, location = null) => {
    const message = String(error?.message || error || '');
    const code = message.match(/STORAGE_[A-Z_]+/)?.[0];
    if (code === 'STORAGE_LOCATION_OFFLINE' && location) return i18n.text('storage.paper-offline', { name: nameOf(location) });
    const key = `storage.error.${code}`;
    const words = i18n.text(key);
    return code && words !== key ? words : i18n.text('storage.error.other', { code: message || '—' });
  };

  // What a move is doing, as a message: {key, values}.
  const moveMessage = (row) => {
    const name = nameOf(byId(row.location_id) || { id: row.location_id, name: row.location_id });
    if (row.state === 'COPYING') return { key: 'storage.move.copying', values: { name, percent: row.total ? Math.floor(row.copied / row.total * 100) : 0 } };
    if (row.state === 'OFFLINE') return { key: 'storage.move.offline', values: { name: nameOf(byId(row.waits_for) || byId(row.location_id)) } };
    if (row.state === 'NO_SPACE') return { key: 'storage.move.no-space', values: { name, size: size(row.total) } };
    if (row.state === 'FAILED') return { key: 'storage.move.failed', values: { name, reason: problem(row.error) } };
    return { key: 'storage.move.waiting', values: { name } };
  };
  const moveTone = (row) => ['NO_SPACE', 'FAILED'].includes(row.state) ? 'red' : row.state === 'COPYING' ? 'green' : 'yellow';

  // The menu of the locations under a button. current(): the id of the one in use; choose(id): what a choice does;
  // all: a first row that stands for every location (choose(null)).
  const menu = ({ button, current, choose, all = null }) => {
    const box = button.closest('.desktop-storage-menu-wrap');
    const panel = document.createElement('div');
    panel.className = 'desktop-storage-menu';
    panel.setAttribute('role', 'menu');
    panel.hidden = true;
    box.append(panel);
    button.setAttribute('aria-haspopup', 'menu');
    button.setAttribute('aria-expanded', 'false');
    const close = (focus = false) => {
      panel.hidden = true;
      button.setAttribute('aria-expanded', 'false');
      if (focus) button.focus();
    };
    const row = (id, name, detail, offline) => {
      const item = document.createElement('button');
      item.type = 'button';
      item.setAttribute('role', 'menuitemradio');
      item.setAttribute('aria-checked', String((current?.() ?? null) === id));
      const label = document.createElement('span');
      const strong = document.createElement('span');
      if (name) showName(strong, name);
      else i18n.set(strong, all);
      label.append(strong);
      if (detail) {
        const small = document.createElement('small');
        small.dataset.desktopNoTranslate = 'true';
        i18n.set(small, offline ? 'storage.offline' : 'storage.space', offline ? null : detail);
        label.append(small);
      }
      item.append(label);
      item.addEventListener('click', (event) => {
        event.stopPropagation();
        close(true);
        choose(id);
      });
      return item;
    };
    const open = () => {
      panel.replaceChildren(...(all ? [row(null, null, null, false)] : []), ...usable().map((location) => row(
        location.id, location, location.free_bytes == null ? {} : { free: size(location.free_bytes), total: size(location.total_bytes) },
        !location.online)));
      panel.hidden = false;
      button.setAttribute('aria-expanded', 'true');
      const at = button.getBoundingClientRect();
      const below = window.innerHeight - at.bottom;
      panel.style.left = `${Math.max(12, Math.min(at.left, window.innerWidth - panel.offsetWidth - 12))}px`;
      panel.style.top = below < panel.offsetHeight + 12 && at.top > below
        ? `${Math.max(12, at.top - panel.offsetHeight - 4)}px` : `${at.bottom + 4}px`;
      (panel.querySelector('[aria-checked="true"]') || panel.firstElementChild)?.focus();
    };
    button.addEventListener('click', (event) => {
      event.stopPropagation();
      if (panel.hidden) open();
      else close();
    });
    box.addEventListener('keydown', (event) => {
      if (panel.hidden) return;
      if (event.key === 'Escape') {
        event.preventDefault();
        event.stopPropagation();
        close(true);
      } else if (['ArrowDown', 'ArrowUp'].includes(event.key)) {
        event.preventDefault();
        const items = [...panel.children];
        const at = items.indexOf(document.activeElement) + (event.key === 'ArrowDown' ? 1 : -1);
        items[(at + items.length) % items.length]?.focus();
      }
    });
    document.addEventListener('click', (event) => { if (!panel.hidden && !box.contains(event.target)) close(); });
    window.addEventListener('resize', () => close());
    document.addEventListener('scroll', (event) => { if (!panel.hidden && !panel.contains(event.target)) close(); }, true);
    return { close };
  };

  // The side panel with the papers to move. A paper keeps its entry while the moves are asked for again, so its button
  // can be clicked; only what changed in it is written.
  const moveEntry = (paper) => {
    const entry = document.createElement('div');
    entry.className = 'desktop-storage-move';
    entry.dataset.paper = paper;
    const words = document.createElement('div');
    const title = document.createElement('strong');
    title.dataset.desktopNoTranslate = 'true';
    const state = document.createElement('small');
    state.append(document.createElement('span'), document.createElement('span'));
    const bar = document.createElement('progress');
    words.append(title, state, bar);
    const end = document.createElement('button');
    end.type = 'button';
    end.className = 'icon-button desktop-toolbar-icon desktop-toolbar-soft desktop-action-cancel';
    i18n.set(end, 'storage.stop', null, 'aria-label');
    i18n.set(end, 'storage.stop', null, 'tip');
    end.addEventListener('click', () => Memorive.controls.busy(end, () => stop({ papers: [paper] })).catch(() => {}));
    entry.append(words, end);
    return entry;
  };
  const writeMove = (entry, row) => {
    entry.querySelector('strong').textContent = row.display_name || '…';
    const [dot, said] = entry.querySelector('small').children;
    dot.className = `status-dot ${moveTone(row)}`;
    const message = moveMessage(row);
    i18n.set(said, message.key, message.values);
    const bar = entry.querySelector('progress');
    bar.hidden = row.state !== 'COPYING';
    bar.max = row.total || 1;
    bar.value = row.copied;
  };
  const showMoves = (origin) => {
    const { body } = Memorive.research.openPane(i18n.text('storage.moves.title'), origin);
    const none = document.createElement('p');
    none.className = 'desktop-research-muted';
    i18n.set(none, 'storage.moves.none');
    const draw = () => {
      if (!body.isConnected) {
        window.removeEventListener('desktop:storage-changed', draw);
        return;
      }
      const entries = new Map([...body.querySelectorAll('.desktop-storage-move')].map((entry) => [entry.dataset.paper, entry]));
      for (const row of moves) {
        const entry = entries.get(row.paper) || moveEntry(row.paper);
        entries.delete(row.paper);
        if (!entry.isConnected) body.append(entry);
        writeMove(entry, row);
      }
      entries.forEach((entry) => entry.remove());
      if (moves.length) none.remove();
      else body.append(none);
    };
    window.addEventListener('desktop:storage-changed', draw);
    draw();
  };

  const start = () => {
    void load().catch(() => {});
    void loadMoves().catch(() => {});
  };
  if (window.pywebview?.api?.call) start();
  else window.addEventListener('pywebviewready', start, { once: true });

  Memorive.storage = Object.freeze({
    BUILT_IN, load, change, move, stop, loadMoves, locations, usable, byId, several, preferred, importTo,
    moves: () => moves, list: () => list, moveOf: (paper) => moves.find((row) => row.paper === paper) || null,
    nameOf, nameText, showName, size, problem, moveMessage, moveTone, menu, showMoves,
  });
})();
