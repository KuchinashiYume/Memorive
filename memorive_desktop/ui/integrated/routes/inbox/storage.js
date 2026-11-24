/* The storage locations on the inbox page: which one the next imports go to, where each item goes once it is processed
   (a card's second line and the details), and another choice for the open item or for several. Nothing of it shows
   while there is only the built-in location. bridge.js draws the cards and tells when it did
   (desktop:inbox-rendered); what the locations are is in shared/storage/locations.js. Publishes Memorive.inboxStorage
   (params, for importing). */
(() => {
  'use strict';
  const root = document.getElementById('desktop-inbox-preview');
  if (!root) return;
  const { i18n } = Memorive;
  const storage = Memorive.storage;
  const q = (selector) => root.querySelector(selector);
  const cards = () => [...root.querySelectorAll('.desktop-inbox-card[data-item-id]')];
  // A file whose place can be chosen: it is in the inbox, not just being copied into it.
  const isFile = (card) => card?.dataset.itemKind === 'FILE' && Boolean(card.dataset.storageLocation) && card.dataset.state !== '导入中';
  const openCard = () => root.querySelector('.desktop-inbox-card[data-item-id][aria-selected="true"]');
  const selected = () => cards().filter((card) => card.querySelector('.desktop-inbox-check')?.checked && isFile(card)).map((card) => card.dataset.itemId);
  let chosen = null;    // where the next imports go; null: the default location

  const say = (copy) => Memorive.inboxBridge.showToast(copy);
  const failed = (error) => say(i18n.text('storage.said.failed', { reason: storage.problem(error) }));
  const target = () => (storage.usable().some((location) => location.id === chosen) ? chosen : storage.preferred());

  const mark = (card) => {
    card.querySelector('.desktop-inbox-place')?.remove();
    if (!storage.several() || !isFile(card)) return;
    const line = document.createElement('span');
    line.className = 'desktop-inbox-place';
    line.append(' · ');
    const words = document.createElement('span');
    words.dataset.desktopNoTranslate = 'true';
    i18n.set(words, 'storage.goes-to', { name: storage.nameOf(storage.byId(card.dataset.storageLocation)) });
    line.append(words);
    card.querySelector('small')?.append(line);
  };
  const detail = () => {
    const card = openCard();
    const shown = storage.several() && isFile(card);
    q('#inbox-storage-term').hidden = !shown;
    q('#inbox-storage-place').hidden = !shown;
    if (shown) storage.showName(q('#inbox-storage-button span'), storage.byId(card.dataset.storageLocation));
  };
  const send = async (ids, locationId) => {
    if (!ids.length) return;
    await storage.move({ item_ids: ids }, locationId);
    say(i18n.text('storage.said.goes-to', { name: storage.nameOf(storage.byId(locationId)) }));
    await Memorive.inboxBridge.refresh();
  };

  storage.menu({
    button: q('#inbox-import-to'),
    current: target,
    choose: (id) => {
      chosen = id;
      refresh();
    },
  });
  storage.menu({
    button: q('#inbox-storage-button'),
    current: () => openCard()?.dataset.storageLocation || null,
    choose: (id) => void send([openCard().dataset.itemId], id).catch(failed),
  });
  storage.menu({ button: q('#inbox-move-selected'), choose: (id) => void send(selected(), id).catch(failed) });

  const refresh = () => {
    const several = storage.several();
    q('#inbox-import-to-wrap').hidden = !several;
    q('#inbox-move-selected-wrap').hidden = !several;
    i18n.set(q('#inbox-import-to span'), 'storage.import-to', { name: storage.nameOf(storage.byId(target())) });
    cards().forEach(mark);
    detail();
  };
  const count = () => { q('#inbox-move-selected').disabled = selected().length === 0; };
  q('#inbox-list').addEventListener('change', count);
  q('#inbox-batchbar').addEventListener('click', () => requestAnimationFrame(count));
  root.addEventListener('desktop:inbox-rendered', () => {
    refresh();
    count();
  });
  // The details follow the selected card.
  new MutationObserver(detail).observe(q('#inbox-list'), { subtree: true, attributes: true, attributeFilter: ['aria-selected', 'data-storage-location'] });
  window.addEventListener('desktop:storage-changed', refresh);
  window.addEventListener('desktop:storage-moved', () => void Memorive.inboxBridge.refresh().catch(() => {}));
  refresh();

  Memorive.inboxStorage = Object.freeze({ params: () => (storage.several() ? { storage_location: target() } : {}) });
})();
