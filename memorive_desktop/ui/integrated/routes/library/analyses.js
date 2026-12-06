/* Analyses asked of the open paper's card, in the right panel under the card (card.js): a one-line question box
   and the versions the analyses made. The question goes word for word to inbox.request_card_analysis with the card
   and chunks the paper's row names (row.card_analysis_refs, documents/library/product_controller.py); the task runs
   06 to 09 on that card. The box is there only for a paper whose own task made no Analysis.md, while the analysis
   step is on in the workflow settings; while its steps have no usable model it says which step lacks what
   (inbox.card_analysis_readiness). A question asked in this window waits in the list with its inbox state and a way
   to its task until its version is there. Each delivered version (row.asked_analyses, with its review) is opened
   and confirmed on its own: its Analysis.md opens as the paper's files do (bridge.js), its ✓ sends
   library.confirm_core_review with the version's id and hash. A confirmed version leaves this section and is listed
   with the paper's files (files(), which view.js places after the card's files). Keyed text is in messages.js; the
   questions are shown as written. */
(() => {
  'use strict';
  const root = document.getElementById('desktop-library-preview');
  if (!root) return;
  const i18n = Memorive.i18n;
  const asked = new Map();  // paper id -> [{item_id, question, job_id, state, display_state}], newest first
  let shownId = null;
  let shownCard = null;
  let sequence = 0;

  const make = (tag, className = '', text = null) => {
    const element = document.createElement(tag);
    if (className) element.className = className;
    if (text !== null) element.textContent = text;
    return element;
  };
  const keyed = (tag, key, values = null, className = '') => {
    const element = make(tag, className);
    i18n.set(element, key, values);
    return element;
  };
  const own = (tag, text, className = '') => {
    const element = make(tag, className, text);
    element.dataset.desktopNoTranslate = 'true';
    return element;
  };
  const dot = (tone) => {
    const element = make('span', `status-dot ${tone}`);
    element.setAttribute('aria-hidden', 'true');
    return element;
  };
  const parsed = (text, fallback) => {
    try { return JSON.parse(text || 'null') ?? fallback; } catch (_error) { return fallback; }
  };
  const named = (element, key, values = null) => {
    i18n.set(element, key, values, 'aria-label');
    i18n.set(element, key, values, 'tip');
  };
  // A version confirmed in review whose file is there: it goes to the paper's files (yume 12-06).
  const filed = (entry) => entry.review?.review_confirmed === true && Boolean(entry.artifact_id)
    && !(entry.review.review_missing || []).length;
  // Its Analysis.md, opened as the paper's other files are (bridge.js).
  const analysisFile = (entry) => {
    const open = make('button', 'desktop-library-file-action desktop-link-external desktop-action-external', 'Analysis.md');
    open.type = 'button';
    open.dataset.artifactId = entry.artifact_id;
    open.dataset.fileRole = 'product';
    open.dataset.filename = 'Analysis.md';
    return open;
  };

  const section = () => {
    let element = root.querySelector('#library-analysis-view');
    if (!element) {
      element = make('section', 'inspector-section');
      element.id = 'library-analysis-view';
      element.hidden = true;
      (root.querySelector('#library-card-view') || root.querySelector('.desktop-library-inspector-head')).after(element);
    }
    return element;
  };

  // Why a request was refused, by the code in the service's answer (documents/workflow/card_analysis.py).
  const REFUSALS = [
    [/PRODUCTS_OFFLINE/, 'offline'], [/FILE_MISSING:core-card/, 'card-missing'],
    [/FILE_MISSING:core-chunks|CHUNKS_MISSING/, 'chunks-missing'], [/FILE_CHANGED:core-chunks|CHUNKS_CHANGED/, 'chunks-changed'],
    [/FILE_CHANGED:core-card|CARD_CHANGED|CARD_NOT_DELIVERED|SOURCE_MISMATCH/, 'card-changed'],
    [/CARD_TASK_NOT_FOUND/, 'task'], [/QUESTION_INVALID/, 'question'], [/INBOX_CARD_ANALYSIS_UNAVAILABLE/, 'service'],
  ];
  const refusal = (error) => {
    const message = String(error?.message || error || '');
    if (/STORAGE_/.test(message) && Memorive.storage) return { text:Memorive.storage.problem(error) };
    return { key:`library.analysis.refused.${(REFUSALS.find(([pattern]) => pattern.test(message)) || [null, 'other'])[1]}` };
  };

  // One line per step that has no usable model: which step, and what it lacks.
  const blockers = (holder, list) => {
    holder.replaceChildren(...list.map((blocker) => {
      const line = make('p', 'library-analysis-state');
      line.append(dot('red'), keyed('span', `library.analysis.blocked.${blocker.reason_code}`,
        { step:{ key:`library.analysis.step.${blocker.node_id}` } }));
      return line;
    }));
    holder.hidden = !list.length;
  };
  const said = (holder, tone, words) => {
    const line = make('p', 'library-analysis-state');
    line.append(dot(tone), words.text ? own('span', words.text) : keyed('span', words.key, words.values || null));
    holder.replaceChildren(line);
    holder.hidden = false;
  };

  // A delivered version: its question, when, its review state, its Analysis.md and its ✓.
  const version = (entry) => {
    const review = entry.review || {};
    const row = make('li', 'library-analysis-version');
    const missing = (review.review_missing || []).length > 0 || !entry.artifact_id;
    const tone = missing || review.review_files_valid === false ? 'red' : review.review_confirmed ? 'green' : 'yellow';
    const words = make('div', 'library-analysis-words');
    const question = make('span', 'library-analysis-question');
    question.append(dot(tone), own('span', entry.user_question || ''));
    const meta = make('small');
    meta.append(document.createTextNode(entry.updated_at ? i18n.dateTime(entry.updated_at) : ''));
    if (!entry.based_on_current_card) meta.append(document.createTextNode(' · '), keyed('span', 'library.analysis.earlier-card'));
    if (missing) meta.append(document.createTextNode(' · '), keyed('span', 'library.analysis.file-gone'));
    words.append(question, meta);
    row.append(words);
    if (missing) return row;
    // The open is recorded for this version alone.
    const open = analysisFile(entry);
    const confirm = make('button', 'icon-button desktop-toolbar-icon desktop-toolbar-soft desktop-action-confirm');
    confirm.type = 'button';
    const ready = review.review_opened === true && review.review_confirmed !== true;
    confirm.setAttribute('aria-disabled', String(!ready));
    confirm.setAttribute('aria-pressed', String(review.review_confirmed === true));
    if (review.review_confirmed) named(confirm, 'library.analysis.confirmed', { time:i18n.dateTime(review.review_confirmed_at) });
    else named(confirm, ready ? 'library.analysis.confirm' : 'library.analysis.open-first');
    confirm.addEventListener('click', () => {
      if (confirm.getAttribute('aria-disabled') === 'true') return;  // its tip says why
      void Memorive.controls.busy(confirm, async () => {
        await Memorive.libraryBridge.call('library.confirm_core_review', { artifact_id:entry.artifact_id,
          expected_sha256:review.review_version_sha256 || entry.sha256 });
        await Memorive.libraryBridge.refresh();
      }).catch((error) => Memorive.libraryView?.showToast(i18n.text(
        /VERSION_CHANGED/.test(String(error?.message)) ? 'library.analysis.changed' : 'library.analysis.confirm-failed')));
    });
    const actions = make('div', 'library-analysis-actions');
    actions.append(open, confirm);
    row.append(actions);
    return row;
  };

  // A question asked here whose version is not delivered yet: its inbox state, read again each time it is shown.
  const waiting = (entry) => {
    const row = make('li', 'library-analysis-version');
    const words = make('div', 'library-analysis-words');
    const tone = entry.state === 'ERROR' ? 'red' : entry.state === 'QUEUED' ? 'yellow' : 'blue';
    const question = make('span', 'library-analysis-question');
    question.append(dot(tone), own('span', entry.question));
    const meta = make('small', '', entry.display_state || '');
    words.append(question, meta);
    // Its progress is the task's: the task once the worker has started it, Current tasks until then.
    const go = make('button', 'icon-button desktop-toolbar-icon desktop-toolbar-soft desktop-action-current-task');
    go.type = 'button';
    named(go, 'library.analysis.go-task');
    go.addEventListener('click', () => {
      if (entry.job_id && Memorive.currentTaskBridge) void Memorive.currentTaskBridge.openTask(entry.job_id).catch(() => undefined);
      else Memorive.app.activate('current-task');
    });
    const actions = make('div', 'library-analysis-actions');
    actions.append(go);
    row.append(words, actions);
    return row;
  };

  const render = (element, card) => {
    const id = card.dataset.id;
    // Drawn again for the same paper (the list was read again): a question being typed stays.
    const draft = shownId === id ? element.querySelector('.library-analysis-ask .field')?.value || '' : '';
    const refs = parsed(card.dataset.cardAnalysisRefs, null);
    const every = parsed(card.dataset.askedAnalyses, []);
    const versions = every.filter((entry) => !filed(entry));
    const delivered = new Set(every.map((entry) => entry.job_id));
    const mine = (asked.get(id) || []).filter((entry) => !entry.job_id || !delivered.has(entry.job_id));
    asked.set(id, mine);
    const heading = keyed('h4', 'library.analysis');
    const state = make('div', 'library-analysis-blockers');
    state.hidden = true;
    const children = [heading];
    // A question is offered only for a paper whose own task made no analysis, and only while the analysis step is
    // on in the workflow settings (the author's choice of 2026-12-06); until the settings answer, nothing of it shows.
    const files = parsed(card.dataset.libraryFiles, []);
    const askable = !(Array.isArray(files) && files.some((file) => file?.display_name === 'Analysis.md'));
    const offered = [];
    const offer = (...parts) => {
      parts.forEach((part) => { part.hidden = true; });
      offered.push(...parts);
      children.push(...parts);
    };
    if (askable && refs) {
      const form = make('form', 'library-analysis-ask');
      const field = make('input', 'field');
      field.type = 'text';
      field.maxLength = 4000;
      field.required = true;
      field.value = draft;
      i18n.set(field, 'library.analysis.field', null, 'placeholder');
      i18n.set(field, 'library.analysis.field', null, 'aria-label');
      const send = make('button', 'icon-button desktop-toolbar-icon desktop-toolbar-soft desktop-action-send');
      send.type = 'submit';
      named(send, 'library.analysis.send');
      form.append(field, send);
      form.addEventListener('submit', (event) => {
        event.preventDefault();
        const question = field.value;
        if (!question.trim()) return;
        // The section may be drawn again while the request is out (queuing refreshes the list; the typed question
        // stays): the answer goes to the box and state line shown then, and to none once another paper is open.
        const now = (selector) => shownId === id ? element.querySelector(selector) : null;
        void Memorive.controls.busy(send, async () => {
          said(state, 'blue', { key:'library.analysis.sending' });
          const receipt = await Memorive.service.call('inbox.request_card_analysis', {
            request_id:`library-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`,
            card_ref:refs.card_ref, source_ref:refs.source_ref, user_question:question });
          if (receipt?.status === 'NOT_READY') {
            const holder = now('.library-analysis-blockers');
            if (holder) blockers(holder, receipt.readiness?.blockers || []);
            return;
          }
          const shownField = now('.library-analysis-ask .field');
          if (shownField?.value === question) shownField.value = '';
          asked.set(id, [{ item_id:receipt.item_id, question, job_id:receipt.job_id || null, state:'QUEUED',
            display_state:'已排队' }, ...(asked.get(id) || [])]);
          if (shownId === id) render(element, shownCard);
        }).catch((error) => {
          const holder = now('.library-analysis-blockers');
          if (holder) said(holder, 'red', refusal(error));
        });
      });
      offer(form);
      children.push(state);
    } else if (askable) {
      const line = make('p', 'library-analysis-state');
      line.append(dot('neutral'), keyed('span', 'library.analysis.no-chunks'));
      offer(line);
    }
    if (offered.length) {
      // Whether the analysis step is on, and what keeps a question from being asked now, before one is typed
      // (nothing is kept, no model is called).
      const current = sequence;
      void Memorive.service.call('inbox.card_analysis_readiness', {}).then((readiness) => {
        if (current !== sequence || readiness?.analysis_on !== true) return;
        offered.forEach((part) => { part.hidden = false; });
        element.hidden = false;
        if (refs && readiness.ready === false) blockers(state, readiness.blockers || []);
      }).catch(() => undefined);
    }
    const shown = [...mine.map(waiting), ...[...versions].reverse().map(version)];
    if (shown.length) {
      const list = make('ul', 'library-analysis-versions');
      list.append(...shown);
      children.push(list);
    }
    element.replaceChildren(...children);
    // Shown at once when it lists versions; else once the box is offered.
    element.hidden = !(mine.length || versions.length);
    // Questions still on their way: their state is read again (one inbox read each).
    mine.forEach((entry) => {
      const current = sequence;
      void Memorive.service.call('inbox.item_detail', { item_id:entry.item_id }).then((item) => {
        if (current !== sequence || !item) return;
        const changed = entry.state !== item.state || entry.display_state !== item.display_state
          || entry.job_id !== (item.job_id || null);
        Object.assign(entry, { state:item.state, display_state:item.display_state, job_id:item.job_id || null });
        if (changed && shownId === id) render(element, shownCard);
      }).catch(() => undefined);
    });
  };

  // The confirmed versions as rows of the paper's file list, newest first: Analysis.md, then when it was made; the
  // question is its tip.
  const files = (card) => [...parsed(card?.dataset.askedAnalyses, [])].filter(filed).reverse().map((entry) => {
    const row = make('span', 'library-analysis-file');
    const open = analysisFile(entry);
    open.dataset.desktopTip = entry.user_question || '';
    open.dataset.desktopNoTranslate = 'true';
    open.setAttribute('aria-label', `Analysis.md · ${entry.user_question || ''}`);
    row.append(open);
    if (entry.updated_at) row.append(make('small', '', i18n.dateTime(entry.updated_at)));
    return row;
  });
  Memorive.libraryAnalyses = { files };

  const show = (card) => {
    const element = section();
    sequence += 1;
    const hasCard = card?.dataset.productKind === 'Core_ARTIFACT'
      && (card.dataset.cardAnalysisRefs || parsed(card.dataset.askedAnalyses, []).length);
    if (!hasCard) {
      element.hidden = true;
      shownId = null;
      shownCard = null;
      element.replaceChildren();
      return;
    }
    render(element, card);
    shownId = card.dataset.id;
    shownCard = card;
  };

  // Also after the list is read again (a version opened or confirmed): bridge.js opens the detail anew.
  root.addEventListener('desktop:library-detail', (event) => show(event.detail?.card));
  root.addEventListener('desktop:inspector-closed', () => {
    sequence += 1;
    shownId = null;
    shownCard = null;
  });
})();
