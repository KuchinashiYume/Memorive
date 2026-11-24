/* Settings › Documents and external viewing › storage locations: where the program's own data is and changing that
   (data_location.*, product/desktop/data_location.py). The built-in location's row gets the path, the size and the
   button; the side panel says from where to where and what stands in the way, and begins the move, for which the
   program closes (product/desktop/data_move shows the progress). Under the list: a move that did not end, the folders
   that were the data before, and for a portable copy how it is moved. Publishes Memorive.dataLocation.show, which
   storage-locations.js calls with its own helpers. */
(() => {
  'use strict';
  const { i18n } = Memorive;
  const storage = Memorive.storage;
  const { nativeAction } = Memorive.settingsBridge;
  const call = (name, params = {}) => Memorive.service.call(`data_location.${name}`, params);

  // Why not, as a message: a refusal of the check, or what a move ended with (the codes of product/desktop/data_move).
  const reason = (code, detail = '') => {
    const key = [`storage.data.problem.${code}`, `storage.error.${code}`].find((name) => i18n.text(name) !== name);
    return key ? { key, values: { detail } } : { key: 'storage.error.other', values: { code } };
  };

  const show = ({ lines, make, icon, say, failed, pick, changed }) => {
    let state = null;   // the answer of data_location.status; null until it answered, and where there is no such call
    let timer = 0;

    const took = (answer) => {
      state = answer;
      drawLines();
      changed();
      clearTimeout(timer);
      // The sizes are measured beside; they are asked for again while the block is shown.
      if ([state.bytes, ...state.former.map((folder) => folder.bytes)].includes(null)) timer = setTimeout(() => {
        if (lines.closest('[data-panel]')?.hidden === false) void load();
      }, 2500);
    };
    const load = async () => {
      try {
        took(await call('status'));
      } catch (_) {
        state = null;
      }
    };

    // ── the side panel ──
    const fact = (key, value) => {
      const name = make('dt');
      i18n.set(name, key);
      return [name, Object.assign(make('dd'), { textContent: value })];
    };
    const button = (key, cls, action) => {
      const element = make('button', cls);
      element.type = 'button';
      i18n.set(element, key);
      element.addEventListener('click', () => action(element));
      return element;
    };
    const openPanel = (origin, folder) => {
      const { body, pane } = Memorive.research.openPane(i18n.text('storage.data.title'), origin);
      body.classList.add('desktop-data-move');
      const status = make('p', 'desktop-storage-status');
      status.setAttribute('role', 'status');
      const tell = (key, values = null, error = false) => {
        i18n.set(status, key, values);
        status.dataset.error = String(error);
      };
      const ask = async (path) => {
        folder = path;
        tell('storage.data.checking');
        body.replaceChildren(status);
        const found = await call('check', { folder });
        if (pane.isConnected) draw(found);
      };
      const trouble = (error) => tell('storage.said.failed', { reason: reason(String(error?.message || error).match(/DATA_[A-Z_]+/)?.[0] || error) }, true);
      const begin = async (found) => {
        if (Memorive.settingsBridge.getEditState().dirty || Memorive.chat?.hasUnsavedEdits?.()) return tell('storage.data.unsaved', null, true);
        const answer = await call('move', { folder: found.target });
        if (answer.status === 'REFUSED') return draw(answer);
        tell('storage.data.closing');
        body.querySelectorAll('button').forEach((element) => { element.disabled = true; });
        return null;
      };
      const draw = (found) => {
        const facts = make('dl');
        facts.dataset.desktopNoTranslate = 'true';
        facts.append(...fact('storage.data.from', found.from), ...fact('storage.data.to', found.target));
        if (found.bytes) facts.append(...fact('storage.data.bytes', storage.size(found.bytes)), ...fact('storage.data.free', storage.size(found.free_bytes)));
        const how = make('p', 'desktop-research-muted');
        i18n.set(how, 'storage.data.how');
        const refusals = make('div', 'desktop-data-refusals');
        refusals.append(...found.refusals.map((refusal) => {
          const line = make('div');
          const words = make('span');
          const why = reason(refusal.code, refusal.detail);
          i18n.set(words, why.key, why.values);
          line.append(make('span', 'status-dot red'), words);
          line.dataset.desktopNoTranslate = 'true';
          return line;
        }));
        const choices = make('div', 'desktop-data-choices');
        const another = button('storage.data.other', 'soft-button', (element) => Memorive.controls.busy(element, async () => {
          const path = await pick();
          if (path) await ask(path);
        }).catch(trouble));
        const go = found.refusals.length
          ? button('storage.data.check-again', 'soft-button', (element) => Memorive.controls.busy(element, () => ask(folder)).catch(trouble))
          : button(state?.unfinished?.target === found.target ? 'storage.data.resume' : 'storage.data.start', 'primary-button',
            (element) => Memorive.controls.busy(element, () => begin(found)).catch(trouble));
        choices.append(another, go);
        status.textContent = '';
        i18n.set(status, null);
        body.replaceChildren(facts, ...(found.refusals.length ? [refusals] : [how]), choices, status);
      };
      ask(folder).catch(trouble);
    };
    const changeButton = () => {
      const element = icon('storage.data.change', 'library-switch', async () => {
        const path = await pick();
        if (path) openPanel(element, path);
      });
      return element;
    };

    // ── under the list ──
    const line = (key, values, ...buttons) => {
      const row = make('div', 'desktop-storage-moving');
      row.dataset.desktopNoTranslate = 'true';
      const words = make('span');
      i18n.set(words, key, values);
      row.append(words, ...buttons);
      return row;
    };
    const sure = (key, name) => (element) => Memorive.controls.confirmAction(element, name, i18n.text(key));
    const unfinished = ({ target, error }) => {
      const go = icon('storage.data.resume', 'redo', async () => openPanel(go, target));
      const drop = icon('storage.data.discard', 'trash desktop-storage-remove', async () => {
        took(await call('discard'));
        say('storage.data.said.discarded');
      }, sure('storage.data.discard.confirm', 'data-discard'));
      return line(error ? 'storage.data.unfinished.because' : 'storage.data.unfinished', { path: target, reason: reason(error) }, go, drop);
    };
    const former = ({ path, bytes }) => line(bytes == null ? 'storage.data.former' : 'storage.data.former.size', { path, size: storage.size(bytes) },
      icon('storage.data.former.open', 'folder-open', () => nativeAction('open_former_data', path)),
      icon('storage.data.former.remove', 'trash desktop-storage-remove', async () => {
        const answer = await call('remove_former', { folder: path });
        took(answer);
        const size = storage.size(answer.removed_bytes);
        if (answer.left.length) say('storage.data.said.removed-left', { size, count: answer.left.length });
        else say('storage.data.said.removed', { size });
      }, sure('storage.data.former.confirm', `data-former-${path}`)));
    let drawn = '';
    const drawLines = () => {
      const shown = JSON.stringify([state.unfinished, state.former, state.why_not]);
      if (shown === drawn) return;
      drawn = shown;
      lines.replaceChildren(
        ...(['REQUESTED', 'COPYING', 'COPIED'].includes(state.unfinished?.stage) ? [unfinished(state.unfinished)] : []),
        ...state.former.map(former),
        ...(state.why_not === 'DATA_LOCATION_PORTABLE' ? [line('storage.data.portable', null)] : []));
      lines.hidden = !lines.children.length;
    };

    return Object.freeze({
      load, changeButton, changeable: () => Boolean(state?.changeable),
      path: () => (state?.changeable || state?.why_not === 'DATA_LOCATION_PORTABLE' ? state.path : null), bytes: () => state?.bytes ?? null,
    });
  };

  Memorive.dataLocation = Object.freeze({ show });
})();
