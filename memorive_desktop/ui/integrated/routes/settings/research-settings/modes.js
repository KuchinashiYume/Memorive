/* Settings › Research Chat (#memo-settings-page) in its three modes, which the icons of the settings page switch:
     normal     three things on one page, with presets: the chat model, sources, memory
     advanced   everything, in the tabs of research-navigation.js; the parts in them are those of routes/chat/workspace.js,
                research-connections.js and memory-folder.js
     developer  the settings as one JSON document (memo.research_settings, memo.research_settings_save)
   What normal and advanced both show is one element (data-memo-part) that moves to the mode's place for it (data-memo-slot).
   Text changed in the developer mode and changes of the other modes are not kept beside each other: while one waits to be
   saved, the other can only be read. The agents have their own section, Settings › Agent 接入 (developer-clients.js): open()
   takes the tabs they had here, 'agent' and 'access', there. Publishes Memorive.researchSettings (open, openPane, inspect). */
(() => {
  'use strict';
  const page = document.getElementById('memo-settings-page');
  if (!page || Memorive.researchSettings) return;
  const i18n = Memorive.i18n;
  const q = (selector) => page.querySelector(selector);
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
  const CODES = ['REVISION_CONFLICT', 'RESEARCH_SETTINGS_INVALID', 'CLIENT_SETTINGS_INVALID', 'CLIENT_SCOPE_INVALID', 'CLIENT_CONNECTION_SCOPE_INVALID',
    'CLIENT_NOT_FOUND', 'PROJECT_NOT_FOUND', 'AGENT_INVALID', 'AGENT_CONFIG_INVALID', 'AUTOMATION_SETTINGS_INVALID', 'CONTEXT_BUDGET_INVALID',
    'RECENT_MESSAGES_INVALID', 'CHAT_MODEL_UNAVAILABLE', 'AGENT_MODEL_UNAVAILABLE', 'SETTINGS_INVALID'];
  const problem = (error) => 'rs.error.' + (CODES.find((code) => String(error?.message || error).includes(code)) || 'other');
  const status = (element, key = '', error = false) => {
    element.hidden = !key;
    element.dataset.error = String(error);
    if (key) i18n.set(element, key);
  };
  const sync = () => Memorive.settingsBridge?.syncSaveState();

  let mode = 'normal';
  let facts = null;  // memo.research_settings
  let sources = [];  // the connections of the project in use
  let papers = null;  // memo.search_preferences of the project in use
  const project = () => Memorive.chat?.inspect().project || 'default';
  const othersWait = () => Boolean(Memorive.chat?.hasSettingsDraft() || Memorive.developerClients?.inspect().dirty);

  // ── normal mode: cards ──

  const tile = ({ icon = null, name, about, pressed = null, choose }) => {
    const button = make('button', 'memo-rs-tile');
    button.type = 'button';
    if (pressed !== null) button.setAttribute('aria-pressed', String(pressed));
    if (icon) button.append(icon);
    button.append(name);
    if (about) button.append(about);
    button.addEventListener('click', choose);
    return button;
  };
  const glyph = (name) => {
    const icon = make('span', 'memo-rs-icon desktop-action-' + name);
    icon.setAttribute('aria-hidden', 'true');
    return icon;
  };

  // How much an answer looks at. The numbers are those of the advanced mode's fields and are saved with them.
  const LEVELS = { saving: 1, balanced: 2, thorough: 3 };
  const drawAnswers = () => {
    const chars = q('#memo-context'), messages = q('#memo-recent');
    const chosen = facts?.presets.answers.find((preset) => preset.context_chars === Number(chars.value) && preset.recent_messages === Number(messages.value));
    q('#memo-rs-answers').replaceChildren(...(facts?.presets.answers || []).map((preset) => {
      const level = make('span', 'memo-rs-level');
      level.dataset.level = LEVELS[preset.id];
      level.setAttribute('aria-hidden', 'true');
      level.append(make('i'), make('i'), make('i'));
      const about = null;
      const card = tile({
        icon: level, name: make('strong', '', 'rs.answers.' + preset.id), about, pressed: preset === chosen,
        choose: () => {
          for (const [field, value] of [[chars, preset.context_chars], [messages, preset.recent_messages]]) {
            if (Number(field.value) === value) continue;
            field.value = value;
            field.dispatchEvent(new Event('input', { bubbles: true }));
          }
          drawAnswers();
          q(`#memo-rs-answers [data-preset="${preset.id}"]`).focus();
        },
      });
      card.dataset.preset = preset.id;
      i18n.set(card, 'rs.answers.numbers', { chars: preset.context_chars, messages: preset.recent_messages }, 'tip');
      return card;
    }));
    q('#memo-rs-answers-custom').hidden = !facts || Boolean(chosen);
  };

  const SOURCES = [['obsidian', 'knowledge'], ['zotero', 'third-party'], ['folder', 'folder-open']];
  const sourceName = (provider) => provider === 'folder' ? make('strong', '', 'rs.source.folder') : plain(make('strong'), { obsidian: 'Obsidian', zotero: 'Zotero' }[provider]);
  const drawSources = () => {
    const count = sources.filter((connection) => connection.enabled).length;
    i18n.set(q('#memo-rs-sources-state'), count ? 'rs.sources.count' : 'rs.sources.none', { count });
    q('#memo-rs-sources').replaceChildren(...SOURCES.map(([provider, icon]) => {
      const all = sources.filter((connection) => connection.provider === provider), on = all.filter((connection) => connection.enabled);
      const card = tile({
        icon: glyph(icon), name: sourceName(provider),
        about: all.length ? make('small', '', on.length ? 'rs.source.count' : 'rs.source.paused', { count: on.length }) : null,
        choose: () => pane?.name === provider ? closePane() : Memorive.researchConnections.openKind(provider, card),
      });
      card.dataset.provider = provider;
      card.dataset.on = String(on.length > 0);
      return card;
    }));
    showOpened();
  };
  // The card whose pane is open.
  function showOpened() {
    for (const card of q('#memo-rs-sources').children) card.setAttribute('aria-expanded', String(pane?.name === card.dataset.provider));
  }

  // The project's paper search, as Settings › 检索与权重 sets it (research-weights.js): three cards to read, not to choose.
  const drawPapers = () => {
    if (!papers) return;
    const card = (icon, name, about) => {
      const shown = make('div', 'memo-rs-tile');
      shown.append(glyph(icon), name);
      if (about) shown.append(about);
      return shown;
    };
    const { paper_limit: limit, excerpts_per_paper: excerpts, preset, use_recent_interests: interests } = papers;
    q('#memo-rs-papers').replaceChildren(
      card('material', plain(make('strong'), String(limit.value)), make('small', '', 'rs.papers.limit')),
      card('citation', plain(make('strong'), String(excerpts.value)), make('small', '', 'rs.papers.excerpts')),
      card('sliders', make('strong', '', 'rs.papers.preset.' + (preset.value || 'custom')), interests.value ? make('small', '', 'rs.papers.interests') : null));
  };

  const drawMemory = () => {
    const count = q('#memo-memory-list').childElementCount;
    i18n.set(q('#memo-rs-memory-state'), count ? 'rs.memory.count' : 'rs.memory.none', { count });
  };

  // ── developer mode: the document ──

  // text: what was typed; null: as saved. revision: that of the document the typing began with, which is what a save is checked by;
  // facts is read anew when the page or the mode is changed.
  const code = { text: null, revision: null, error: '' };
  const input = q('#memo-rs-code');
  const saved = () => {
    const config = structuredClone(facts.config);
    delete config.conversation.use_recent_interests;
    return JSON.stringify({ schema_version: facts.schema_version, config }, null, 2);
  };
  const colour = () => Memorive.settingsBridge?.renderCodeEditor({ input, highlight: q('#memo-rs-code-highlight'), lines: q('#memo-rs-code-lines') });
  const drawCode = () => {
    if (!facts) return;
    const text = code.text ?? saved();
    if (input.value !== text) input.value = text;
    colour();
    status(q('#memo-rs-code-status'), code.error, true);
    drawDiff();
    q('#memo-rs-names').replaceChildren(...['projects', 'connections'].flatMap((kind) => Object.entries(facts.names[kind])).map(([id, name]) => {
      const row = make('div'), key = make('code');
      key.textContent = id;
      row.append(key, ' · ' + name);
      row.dataset.desktopNoTranslate = 'true';
      return row;
    }));
  };
  const drawDiff = () => {
    const host = q('#memo-rs-code-diff');
    if (host.hidden) return;
    host.replaceChildren(...Memorive.settingsBridge.codeDiff(saved(), input.value).map((row) => {
      const line = make('div', 'desktop-settings-diff-row desktop-settings-diff-' + row.kind), words = make('code');
      words.textContent = row.text || ' ';
      line.append(plain(make('span'), row.marker), words);
      line.dataset.desktopNoTranslate = 'true';
      return line;
    }));
  };
  const read = () => {
    let document_;
    try {
      document_ = JSON.parse(input.value);
    } catch {
      return { error: 'rs.code.invalid' };
    }
    const whole = document_ && typeof document_ === 'object' && Object.keys(document_).sort().join() === 'config,schema_version' && document_.schema_version === facts.schema_version;
    if (!whole || !document_.config?.conversation || typeof document_.config.conversation !== 'object') return { error: 'rs.code.shape' };
    document_.config.conversation.use_recent_interests = (code.revision || facts.revision).interests;
    return { config: document_.config };
  };
  const forget = () => Object.assign(code, { text: null, revision: null, error: '' });
  input.addEventListener('input', () => {
    if (input.value === saved()) forget();
    else {
      if (code.text === null) code.revision = facts.revision;
      code.text = input.value;
    }
    code.error = read().error || '';
    sync();
    drawCode();
  });
  input.addEventListener('scroll', colour);
  q('#memo-rs-code-format').addEventListener('click', () => {
    if (input.readOnly || read().error) return;
    input.value = JSON.stringify(JSON.parse(input.value), null, 2);
    input.dispatchEvent(new Event('input'));
  });
  q('#memo-rs-code-diff-toggle').addEventListener('click', () => {
    const host = q('#memo-rs-code-diff');
    host.hidden = !host.hidden;
    q('#memo-rs-code-diff-toggle').setAttribute('aria-expanded', String(!host.hidden));
    drawDiff();
  });
  Memorive.settingsBridge?.registerSaveParticipant('research-settings', {
    isDirty: () => code.text !== null,
    validate: () => !code.error,
    save: async () => {
      const { config, error } = read();
      if (error) throw Error(error);
      try {
        facts = await call('memo.research_settings_save', { config, revision: code.revision });
      } catch (failed) {
        code.error = problem(failed);
        drawCode();
        throw failed;
      }
      forget();
      await Promise.all([Memorive.chat.refresh(), Memorive.developerClients.load()]);
      view();
      return { status: 'PASS' };
    },
    discard: async () => {
      forget();
      await load();
      return { status: 'PASS' };
    },
    // The other participants' values are saved by now.
    afterUnlock: () => { if (page.getClientRects().length) void load().catch(() => {}); },
  });

  // ── the three modes ──

  function view() {
    const waiting = mode === 'developer' ? othersWait() : code.text !== null;
    const notice = q('#memo-rs-notice');
    notice.hidden = !waiting;
    if (waiting) i18n.set(notice.querySelector('span'), mode === 'developer' ? 'rs.code.wait' : 'rs.code.pending');
    notice.querySelector('button').hidden = mode === 'developer';
    for (const part of page.querySelectorAll('[data-memo-mode]')) {
      part.hidden = part.dataset.memoMode !== mode;
      part.inert = part.dataset.memoMode !== 'developer' && code.text !== null;
    }
    for (const block of page.querySelectorAll('[data-memo-part]')) {
      const slot = page.querySelector(`[data-memo-mode="${mode}"] [data-memo-slot="${block.dataset.memoPart}"]`);
      if (slot && block.parentElement !== slot) slot.append(block);
    }
    input.readOnly = mode === 'developer' && waiting;
    if (mode === 'normal') {
      drawAnswers();
      drawSources();
      drawMemory();
      drawPapers();
    } else if (mode === 'developer') drawCode();
  }
  let loading = 0;
  async function load() {
    const own = ++loading;
    const [settings, connections, search] = await Promise.all([call('memo.research_settings'), call('memo.connections_state', { project: project() }),
      call('memo.search_preferences', { project: project() })]);
    if (own !== loading) return;
    facts = settings;
    sources = connections.connections;
    papers = search.values;
    view();
  }
  let pane = null;  // { element, name, own }
  // A side pane of this page. It closes when the page or its mode is left and when another control of the page is used;
  // own: the controls that do not close it. again: how the right panel button opens it anew.
  function openPane(title, origin, { name = '', own = '', again = null } = {}) {
    const opened = Memorive.research.openPane(title, origin, again);
    opened.pane.classList.add('memo-rs-pane');
    // Its fields belong to the parts of this page, not to the settings page's own draft.
    for (const event of ['input', 'change']) opened.pane.addEventListener(event, (fired) => fired.stopPropagation());
    const here = pane = { element: opened.pane, name, own };
    opened.pane.addEventListener('desktop:pane-closed', () => {
      if (pane !== here) return;
      pane = null;
      showOpened();
    });
    showOpened();
    return opened;
  }
  const closePane = (focus = true) => {
    if (pane) Memorive.research.close(focus);
  };
  // Leaving the page, the mode or the tab: the right panel button has nothing to open anew there.
  const leavePane = () => {
    closePane(false);
    Memorive.research.forget();
  };
  window.addEventListener('desktop:research-settings-tab', leavePane);
  // On the window: the settings page takes the clicks on its own buttons on the document (settings.js).
  window.addEventListener('click', (event) => {
    const control = pane && !pane.element.contains(event.target)
      && event.target.closest('#desktop-settings-preview :is(button:not([role=separator]),a,input,select,textarea,summary,label)');
    if (control && !(pane.own && control.closest(pane.own))) closePane(false);
  }, true);
  function open(next, tab = null) {
    if (tab === 'agent' || tab === 'access') return Memorive.agentAccess.open();
    mode = next;
    Memorive.app.activate('settings');
    document.getElementById('memo-settings-category').click();
    Memorive.settingsView.applySettingsMode(mode);
    view();
    if (tab) Memorive.researchNavigation.show(tab);
  }
  q('#memo-rs-memory-manage').addEventListener('click', () => open('advanced', 'memory'));
  q('#memo-rs-notice button').addEventListener('click', () => open('developer'));
  for (const id of ['memo-context', 'memo-recent']) q('#' + id).addEventListener('input', () => { if (mode === 'normal') drawAnswers(); });
  // routes/chat/workspace.js has put the saved values into the fields.
  window.addEventListener('desktop:research-settings-shown', () => { if (mode === 'normal' && page.getClientRects().length) drawAnswers(); });
  window.addEventListener('desktop:research-connections-changed', () => { if (page.getClientRects().length) void load().catch(() => {}); });
  new MutationObserver(drawMemory).observe(q('#memo-memory-list'), { childList: true });
  window.addEventListener('desktop:settings-mode-changed', (event) => {
    if (event.detail.scope !== 'research-workspace' || event.detail.mode === mode) return;
    mode = event.detail.mode;
    leavePane();
    view();
    document.getElementById('settings-primary').scrollTop = 0;
    if (mode === 'advanced') Memorive.researchNavigation.show(Memorive.researchNavigation.inspect().category);  // its tab loads what it shows
    if (facts) void load().catch(() => {});
  });
  window.addEventListener('desktop:settings-category-changed', (event) => {
    if (event.detail.category !== 'research-workspace') return leavePane();
    Memorive.settingsView?.applySettingsMode(mode);
    view();
    load().catch(() => {});
  });
  view();

  Memorive.researchSettings = Object.freeze({
    open, openPane,
    inspect: () => ({ mode, dirty: code.text !== null, error: code.error, loaded: Boolean(facts) }),
  });
})();
