/* The storage locations on the library page: where each paper is kept and whether it is on its way (a card's second
   line), the filter by location, moving the open paper or several, stopping a move, and the line about papers on the
   move. Nothing of it shows while there is only the built-in location. view.js draws the cards and the details and
   tells when it did (desktop:library-rendered, desktop:library-detail); what the locations are is in
   shared/storage/locations.js. Publishes Memorive.libraryStorage (query, for view.js). */
(() => {
  'use strict';
  const root = document.getElementById('desktop-library-preview');
  if (!root) return;
  const { i18n } = Memorive;
  const storage = Memorive.storage;
  const q = (selector) => root.querySelector(selector);
  const list = q('#library-list');
  const cards = () => [...list.querySelectorAll('.desktop-library-card')];
  const isPaper = (card) => card.dataset.productKind === 'Core_ARTIFACT';
  const placeOf = (card) => JSON.parse(card.dataset.storage || 'null');
  const toast = (copy) => Memorive.libraryView.showToast(copy);
  const failed = (error) => toast(i18n.text('storage.said.failed', { reason: storage.problem(error) }));
  let filter = null;    // a location's id; null: all of them
  let opened = null;    // the id of the paper whose details are open

  // ── the second line of a card ──
  const mark = (card) => {
    card.querySelector('.desktop-library-place')?.remove();
    if (!storage.several() || !isPaper(card)) return;
    const place = placeOf(card);
    const move = storage.moveOf(card.dataset.paper);
    if (!place && !move) return;
    const line = document.createElement('span');
    line.className = 'desktop-library-place';
    line.append(' · ');
    const words = document.createElement('span');
    if (move) {
      const message = storage.moveMessage(move);
      i18n.set(words, message.key, message.values);
      words.dataset.desktopNoTranslate = 'true';
    } else storage.showName(words, place);
    line.append(words);
    if (!move && place && !place.online) {
      const offline = document.createElement('span');
      i18n.set(offline, 'storage.offline');
      line.append(' · ', offline);
    }
    card.querySelector('.desktop-library-card-copy small').append(line);
  };

  // ── several papers ──
  const bulk = () => list.classList.contains('bulk');
  const checks = () => [...list.querySelectorAll('.desktop-library-check')];
  const chosen = () => checks().filter((check) => check.checked && !check.closest('[hidden]')).map((check) => check.closest('.desktop-library-card').dataset.id);
  const count = () => {
    const number = chosen().length;
    i18n.set(q('#library-selection'), 'storage.batch.count', { count: number });
    q('#library-select-none').disabled = number === 0;
    q('#library-move-selected').disabled = number === 0;
  };
  const addChecks = () => {
    const kept = new Set(chosen());
    checks().forEach((check) => check.remove());
    if (!bulk()) return;
    cards().forEach((card) => {
      const check = document.createElement('input');
      check.type = 'checkbox';
      check.className = 'desktop-library-check';
      check.disabled = !isPaper(card);
      check.checked = kept.has(card.dataset.id);
      i18n.set(check, 'storage.batch.select', { title: card.dataset.title }, 'aria-label');
      card.prepend(check);
    });
    count();
  };
  const setBulk = (on) => {
    if (on) Memorive.libraryView.closeDetail();
    q('#library-bulk').setAttribute('aria-pressed', String(on));
    q('#library-batchbar').hidden = !on;
    list.classList.toggle('bulk', on);
    addChecks();
  };
  q('#library-bulk').addEventListener('click', () => setBulk(!bulk()));
  q('#library-select-all').addEventListener('click', () => {
    checks().forEach((check) => { check.checked = !check.disabled && !check.closest('[hidden]'); });
    count();
  });
  q('#library-select-none').addEventListener('click', () => {
    checks().forEach((check) => { check.checked = false; });
    count();
  });
  list.addEventListener('change', (event) => { if (event.target.matches('.desktop-library-check')) count(); });
  // In batch work a click anywhere on a card chooses it, as Enter and the space bar do.
  const toggle = (event) => {
    if (!bulk() || event.target.matches('.desktop-library-check')) return;
    const check = event.target.closest('.desktop-library-card')?.querySelector('.desktop-library-check');
    if (!check || check.disabled) return;
    check.checked = !check.checked;
    count();
  };
  list.addEventListener('click', toggle);
  list.addEventListener('keydown', (event) => {
    if (!bulk() || !['Enter', ' '].includes(event.key) || event.target.matches('.desktop-library-check')) return;
    event.preventDefault();
    toggle(event);
  });

  // ── moving ──
  const send = async (ids, locationId) => {
    if (!ids.length) return;
    await storage.move({ artifact_ids: ids }, locationId);
    toast(i18n.text('storage.said.moves', { count: ids.length, name: storage.nameOf(storage.byId(locationId)) }));
  };
  storage.menu({
    button: q('#library-move-selected'),
    choose: (id) => void send(chosen(), id).then(() => setBulk(false)).catch(failed),
  });
  const openedCard = () => cards().find((card) => card.dataset.id === opened) || null;
  storage.menu({
    button: q('#library-move'),
    current: () => storage.moveOf(openedCard()?.dataset.paper)?.location_id || placeOf(openedCard() || { dataset: {} })?.id || null,
    choose: (id) => void send([opened], id).catch(failed),
  });
  q('#library-move-stop').addEventListener('click', () => Memorive.controls.busy(q('#library-move-stop'), async () => {
    await storage.stop({ artifact_ids: [opened] });
    toast(i18n.text('storage.said.stopped'));
  }).catch(failed));

  // ── the open paper ──
  const detail = () => {
    const card = openedCard();
    const place = card && isPaper(card) ? placeOf(card) : null;
    const shown = Boolean(place && storage.several());
    for (const id of ['library-detail-storage-term', 'library-detail-storage', 'library-storage-row']) q(`#${id}`).hidden = !shown;
    if (!shown) return;
    const name = document.createElement('span');
    storage.showName(name, place);
    q('#library-detail-storage').replaceChildren(name);
    if (!place.online) {
      const offline = document.createElement('span');
      i18n.set(offline, 'storage.offline');
      q('#library-detail-storage').append(' · ', offline);
    }
    const move = storage.moveOf(card.dataset.paper);
    const state = q('#library-move-state');
    const message = move ? storage.moveMessage(move)
      : place.online ? null : { key: 'storage.paper-offline', values: { name: storage.nameOf(place) } };
    state.hidden = !message;
    if (message) i18n.set(state, message.key, message.values);
    q('#library-move-stop').hidden = !move;
  };
  root.addEventListener('desktop:library-detail', (event) => {
    opened = event.detail.card.dataset.id;
    detail();
  });
  root.addEventListener('desktop:inspector-closed', () => { opened = null; });

  // ── the filter, and what shows at all ──
  const showFilter = () => {
    if (filter) storage.showName(q('#library-location-label'), storage.byId(filter));
    else {
      delete q('#library-location-label').dataset.desktopNoTranslate;
      i18n.set(q('#library-location-label'), 'storage.all');
    }
  };
  storage.menu({
    button: q('#library-location-button'),
    all: 'storage.all',
    current: () => filter,
    choose: (id) => {
      filter = id;
      showFilter();
      Memorive.libraryView.queryChanged();
    },
  });
  q('#library-moving button').addEventListener('click', (event) => storage.showMoves(event.currentTarget));
  const refresh = () => {
    const literature = Memorive.libraryView.mode() === 'literature';
    const several = storage.several();
    q('#library-bulk').hidden = !several || !literature;
    q('#library-location-filter').hidden = !several || !literature;
    // A location that was taken off the list cannot be chosen in the filter any more: it shows all again.
    if (filter && !storage.usable().some((location) => location.id === filter)) {
      filter = null;
      Memorive.libraryView.queryChanged();
    }
    showFilter();
    if (bulk() && (!several || !literature)) setBulk(false);
    const moving = storage.moves().length;
    q('#library-moving').hidden = !moving || !literature;
    if (moving) i18n.set(q('#library-moving span'), 'storage.moving', { count: moving });
    cards().forEach(mark);
    detail();
  };
  root.addEventListener('desktop:library-rendered', () => {
    addChecks();
    refresh();
  });
  window.addEventListener('desktop:storage-changed', refresh);
  window.addEventListener('desktop:storage-moved', () => void Memorive.libraryBridge.refresh().catch(() => {}));

  Memorive.libraryStorage = Object.freeze({ query: () => (filter ? { storage_filter: filter } : {}) });
})();
