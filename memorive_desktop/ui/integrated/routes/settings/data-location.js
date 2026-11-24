/* Settings › Documents and external viewing › storage locations: where the program's own data is and changing that
   (data_location.*, product/desktop/data_location.py). The built-in location's row gets the path, the size and a
   button; below the row opens the rest: the folder to move to, what stands in the way, the start, and how far the move
   is (product/desktop/data_move/run.py). Meanwhile nothing else on the page can be used: the service is stopped, and the
   window opens anew when the move is over. Under the list: a move that did not end, the folders that were the data
   before, and for a portable copy how it is moved. Publishes Memorive.dataLocation.show, which storage-locations.js
   calls with its own helpers. */
(() => {
  'use strict';
  const { i18n } = Memorive;
  const storage = Memorive.storage;
  const { nativeAction } = Memorive.settingsBridge;
  const call = (name, params = {}) => Memorive.service.call(`data_location.${name}`, params);

  // Why not, as a message: a refusal of the check, or what a move ended with (the codes of product/desktop/data_move).
  const reason = (code, detail = '') => {
    const problem = `storage.data.problem.${code}`;
    const key = [...(detail ? [] : [`${problem}.plain`]), problem, `storage.error.${code}`].find((name) => i18n.text(name) !== name);
    return key ? { key, values: { detail } } : { key: 'storage.error.other', values: { code } };
  };
  const reasonOf = (error) => {
    const message = String(error?.message || error);
    return reason(message.match(/(?:DATA|STORAGE)_[A-Z_]+/)?.[0] || message);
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

    // ── below the row ──
    const block = make('div', 'desktop-data-change');
    const body = make('div', 'desktop-data-change-body');
    block.append(body);
    let folder = null;   // the one that was chosen
    let found = null;    // what the check said of it
    const isOpen = () => block.dataset.open === 'true';
    const open = (wanted) => {
      block.dataset.open = String(wanted);
      body.inert = !wanted;
      block.parentElement?.querySelector('.desktop-data-change-button')?.setAttribute('aria-expanded', String(wanted));
    };
    const fact = (key, value, ...more) => {
      const name = make('dt');
      i18n.set(name, key);
      const said = make('dd');
      if (typeof value === 'string') said.append(Object.assign(make('span'), { textContent: value }));
      else said.append(value);
      said.append(...more);
      return [name, said];
    };
    const words = (key, values = null, cls = '') => {
      const element = make('span', cls);
      i18n.set(element, key, values);
      return element;
    };
    const status = make('div', 'desktop-storage-status');
    status.setAttribute('role', 'status');
    const tell = (key, values = null, error = false) => {
      i18n.set(status, key, values);
      status.dataset.error = String(error);
      status.hidden = !key;
    };
    const trouble = (error) => tell('storage.said.failed', { reason: reasonOf(error) }, true);
    const ask = async (path) => {
      folder = path;
      found = null;
      draw();
      tell('storage.data.checking');
      const answer = await call('check', { folder: path });
      if (folder !== path) return;
      found = answer;
      tell(null);
      draw();
    };
    const choose = async () => {
      const path = await pick();
      if (path) await ask(path);
    };
    const begin = async () => {
      if (Memorive.settingsBridge.getEditState().dirty || Memorive.chat?.hasUnsavedEdits?.()) {
        tell('storage.data.unsaved', null, true);
        return;
      }
      const answer = await call('move', { folder: found.target });
      if (answer.status === 'REFUSED') {
        found = answer;
        draw();
      } else follow();
    };
    // The move, asked for again and again; everything else on the page rests.
    const follow = () => {
      Memorive.service.hold('data_location.');
      for (let node = block; !node.matches('.desktop-workspace'); node = node.parentElement) {
        for (const other of node.parentElement.children) if (other !== node) {
          other.inert = true;
          other.dataset.held = 'true';
        }
      }
      const facts = make('dl');
      facts.dataset.desktopNoTranslate = 'true';
      facts.append(...fact('storage.data.to', found.target));
      const bar = make('progress');
      const choices = make('div', 'desktop-data-choices');
      const doing = make('div', 'desktop-data-doing');
      doing.setAttribute('role', 'status');
      const choice = { cancel: ['storage.data.cancel', 'soft-button'], go_back: ['storage.data.go-back', 'soft-button'], reopen: ['storage.data.reopen', 'primary-button'] };
      body.replaceChildren(facts, bar, doing, choices, status);
      tell(null);
      let offered = null;
      const write = (now) => {
        const key = now.phase === 'WAITING' && now.users.length ? 'USERS' : now.phase;
        const done = Math.min(now.copied, now.total);
        const percent = now.total ? Math.floor(done / now.total * 100) : 0;
        i18n.set(doing, `storage.data.move.${key}`, {
          users: now.users.join(Memorive.i18n.language() === 'en-US' ? ', ' : '、'), copied: storage.size(done), total: storage.size(now.total), percent,
          reason: reason(now.error, now.detail || ''),
        });
        bar.hidden = now.phase !== 'COPYING';
        bar.max = now.total || 1;
        bar.value = done;
        const wanted = { WAITING: 'cancel', COPYING: 'cancel', NOT_SEEN: 'go_back', FAILED: 'reopen' }[now.phase] || null;
        if (wanted !== offered) {
          offered = wanted;
          choices.replaceChildren(...(wanted ? [button(...choice[wanted], () => call(wanted))] : []));
        }
      };
      let failing = false;
      const look = async () => {
        try {
          write(await call('progress'));
          if (failing) tell(null);
          failing = false;
        } catch (error) {
          trouble(error);
          failing = true;
        }
        setTimeout(look, 400);
      };
      void look();
    };
    const button = (key, cls, action) => {
      const element = make('button', cls);
      element.type = 'button';
      i18n.set(element, key);
      element.addEventListener('click', () => Memorive.controls.busy(element, async () => action()).catch(trouble));
      return element;
    };
    const small = (key, name, action) => {
      const element = icon(key, name, action);
      element.classList.add('desktop-data-change-pick');
      return element;
    };
    const draw = () => {
      const facts = make('dl');
      facts.dataset.desktopNoTranslate = 'true';
      const to = found?.target || folder;
      const size = found?.bytes || state.bytes;
      facts.append(...fact('storage.data.to', to || words('storage.data.none', null, 'desktop-data-none'),
        small(to ? 'storage.data.other' : 'storage.data.pick', 'folder-open', () => choose().catch(trouble))),
      ...fact('storage.data.bytes', size == null ? '—' : storage.size(size)), ...fact('storage.data.free', found?.free_bytes ? storage.size(found.free_bytes) : '—'));
      const refusals = make('div', 'desktop-data-refusals');
      refusals.append(...(found?.refusals || []).map((refusal) => {
        const line = make('div');
        line.dataset.desktopNoTranslate = 'true';
        const why = reason(refusal.code, refusal.detail);
        line.append(make('span', 'status-dot red'), words(why.key, why.values));
        return line;
      }));
      const how = make('small');
      i18n.set(how, 'storage.data.how');
      const choices = make('div', 'desktop-data-choices');
      if (refusals.children.length) choices.append(button('storage.data.check-again', 'soft-button', () => ask(folder)));
      else {
        const again = found && state.unfinished?.target === found.target;
        const go = button(again ? 'storage.data.resume' : 'storage.data.start', 'primary-button', begin);
        go.disabled = !found;
        choices.append(go);
      }
      body.replaceChildren(facts, ...(refusals.children.length ? [refusals] : [how]), choices, status);
    };
    const changeButton = () => {
      const element = icon('storage.data.change', 'library-switch', () => {
        if (!isOpen()) draw();
        open(!isOpen());
      });
      element.classList.add('desktop-data-change-button');
      element.setAttribute('aria-expanded', String(isOpen()));
      return element;
    };
    tell(null);
    open(false);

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
    const said = (action) => async () => {
      try {
        await action();
      } catch (error) {
        say('storage.said.failed', { reason: reasonOf(error) }, true);
      }
    };
    const unfinished = ({ target, error }) => {
      const go = icon('storage.data.resume', 'redo', () => {
        open(true);
        block.scrollIntoView({ block: 'nearest' });
        return ask(target).catch(trouble);
      });
      const drop = icon('storage.data.discard', 'trash desktop-storage-remove', said(async () => {
        took(await call('discard'));
        say('storage.data.said.discarded');
      }), sure('storage.data.discard.confirm', 'data-discard'));
      return line(error ? 'storage.data.unfinished.because' : 'storage.data.unfinished', { path: target, reason: reason(error) }, go, drop);
    };
    const former = ({ path, bytes }) => line(bytes == null ? 'storage.data.former' : 'storage.data.former.size', { path, size: storage.size(bytes) },
      icon('storage.data.former.open', 'folder-open', said(() => nativeAction('open_former_data', path))),
      icon('storage.data.former.remove', 'trash desktop-storage-remove', said(async () => {
        const answer = await call('remove_former', { folder: path });
        took(answer);
        const size = storage.size(answer.removed_bytes);
        if (answer.left.length) say('storage.data.said.removed-left', { size, count: answer.left.length });
        else say('storage.data.said.removed', { size });
      }), sure('storage.data.former.confirm', `data-former-${path}`)));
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
      load, changeButton, block, changeable: () => Boolean(state?.changeable),
      path: () => (state?.changeable || state?.why_not === 'DATA_LOCATION_PORTABLE' ? state.path : null), bytes: () => state?.bytes ?? null,
    });
  };

  Memorive.dataLocation = Object.freeze({ show });
})();
