/* Cards an Agent handed back for the open paper (memo.card_drafts, memorive/research/workspace/card_drafts.py) and
   the versions of its card (library.card_version_history, memorive/documents/library/card_current.py), in the right
   panel after the analyses, with the rows and ✓ of analyses.js. A draft: its state as a dot whose tip says it
   (waiting for the check here, kept as a lead, sent back to be checked again, admitted unchecked, adopted, not
   checked), which Agent and project, when, and each gap the check found with where it is in the card. An admitted
   card opens in the card's place above (card.js Memorive.libraryCard), which records it as opened
   (library.open_card_version); its ✓ then adopts it (library.confirm_card_version): it becomes the paper's current
   card. The versions, newest first (shared/version-history.js); the one chosen is restored as the current card
   (library.restore_card_version) as an answer's version is (routes/chat/answers.js). Each list shows the newest draft
   and the current version; the earlier ones are in a fold drawn as the card's (card.js), closed when another paper
   is opened or the panel is closed.
   Adopting and restoring name the current version this panel read; when another one is current now the panel is read
   again. No confirmation is asked: the card replaced stays in the versions. Keyed text is in messages.js; Agent and
   project names are shown as written. */
(() => {
  'use strict';
  const root = document.getElementById('desktop-library-preview');
  if (!root) return;
  const i18n = Memorive.i18n;
  const call = (method, params) => Memorive.service.call(method, params);
  let sequence = 0;
  let chosen = null;  // {source, current, id}: the version picked in the open paper's history while `current` is current
  let opened = null;  // the card version shown in the card's place, if any
  let folds = { paper:null, open:new Set() };  // the folds the person opened for the paper shown
  // The control that had the keyboard before the panel was drawn again gets it back (a selector in root), as the
  // research chat's version list does (routes/chat/answers.js).
  let refocus = null;
  const giveBack = () => {
    if (refocus) root.querySelector(refocus)?.focus();
    refocus = null;
  };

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
  const named = (element, key, values = null) => {
    i18n.set(element, key, values, 'aria-label');
    i18n.set(element, key, values, 'tip');
  };
  const iconButton = (key, icon) => {
    const button = make('button', `icon-button desktop-toolbar-icon desktop-toolbar-soft desktop-action-${icon}`);
    button.type = 'button';
    named(button, key);
    return button;
  };
  // A state as a dot, its word on hover.
  const dot = (tone, key, values = null) => {
    const element = make('span', `status-dot ${tone}`);
    element.setAttribute('role', 'img');
    named(element, key, values);
    return element;
  };
  const toast = (key) => Memorive.libraryView?.showToast(i18n.text(key));
  // The earlier ones of a list, as many as count, behind a fold that stays as the person left it while the paper is
  // read again.
  const fold = (name, count, children) => {
    const folded = make('details', 'library-card-fold');
    const summary = make('summary');
    const icon = make('span', 'desktop-settings-disclosure-icon', '›');
    icon.setAttribute('aria-hidden', 'true');
    summary.append(keyed('span', 'library.older', { count }), icon);
    folded.append(summary, ...children);
    folded.open = folds.open.has(name);
    folded.addEventListener('toggle', () => (folded.open ? folds.open.add(name) : folds.open.delete(name)));
    return folded;
  };
  const section = (id, after) => {
    let element = root.querySelector(`#${id}`);
    if (!element) {
      element = make('section', 'inspector-section');
      element.id = id;
      element.hidden = true;
      (after.map((selector) => root.querySelector(selector)).find(Boolean)).after(element);
    }
    return element;
  };

  // A change the person asked for: the library read again after it (bridge.js shows the paper anew); the current card
  // changed meanwhile reads it again too.
  const change = (button, method, params, done, failed, focus) => {
    refocus = focus;
    void Memorive.controls.busy(button, async () => {
      await call(method, params);
      await Memorive.libraryBridge.refresh();
      toast(done);
    }).catch((error) => {
      const message = String(error?.message || error || '');
      refocus = null;
      if (/CARD_VERSION_CONFLICT|VERSION_CHANGED/.test(message)) {
        toast('library.cards.changed');
        void Memorive.libraryBridge.refresh();
      } else toast(failed);
    });
  };

  // Where a gap is in the card, by its place in the draft (card_drafts.py SCHEMAS).
  const FIELDS = { research_question:'library.card.question', key_results:'library.card.findings',
    research_object:'library.card.object', method:'library.card.method', author_conclusion:'library.card.conclusion',
    boundary_conditions:'library.card.conditions' };
  const PARTS = { key_data:'library.card.numbers', comparisons:'library.card.comparisons',
    limitations:'library.card.limits', outlook:'library.card.outlook' };
  const GAPS = new Set(['summary_only', 'material_missing', 'checked_missing', 'not_the_paper_text', 'material_changed',
    'not_located', 'value_not_in_quote', 'no_quote', 'no_source', 'no_entries', 'expected_text', 'items_out_of_range']);
  const gapLine = (gap) => {
    const line = make('small');
    const [top, part, index] = String(gap.at || '').split('/').slice(1);
    const number = /^\d+$/.test(index || '') ? Number(index) + 1 : null;
    if (top === 'card' && part === 'fields' && FIELDS[index]) line.append(keyed('span', FIELDS[index]));
    else if (top === 'card' && PARTS[part] && number) line.append(keyed('span', PARTS[part]), document.createTextNode(` ${number}`));
    else if (top === 'read' && /^\d+$/.test(part || '')) line.append(keyed('span', 'library.drafts.at.read', { n:Number(part) + 1 }));
    if (line.childNodes.length) line.append(document.createTextNode(' · '));
    line.append(keyed('span', `library.drafts.gap.${GAPS.has(gap.code) ? gap.code : 'other'}`));
    return line;
  };

  const TONES = { RECEIVED:'blue running', LEAD:'red', RECHECK:'yellow', ADMITTED:'yellow', ADOPTED:'green', FAILED:'red' };
  // A draft: its state, who and where from, when, its gaps; an admitted card's open and ✓ (review: its
  // library.card_version_view, or null when it cannot be read now).
  const draftRow = (draft, review, card) => {
    const state = draft.state === 'ADMITTED' && draft.adopted_at ? 'ADOPTED' : draft.state;
    const row = make('li', 'library-analysis-version');
    const words = make('div', 'library-analysis-words');
    const name = make('span', 'library-analysis-question');
    name.append(dot(TONES[state] || 'neutral', `library.drafts.state.${TONES[state] ? state : 'FAILED'}`),
    own('span', [String(draft.made_by || '').replace(/^agent:/, ''), draft.project_name].filter(Boolean).join(' · ')));
    const meta = make('small', '', i18n.dateTime(draft.received_at));
    if (draft.admission) meta.append(` · v${draft.admission.revision}`);
    words.append(name, meta, ...(draft.gaps || []).map(gapLine));
    row.append(words);
    if (draft.state !== 'ADMITTED' || !review) return row;
    const version = review.card_version_id;
    const said = review.review || {};
    row.dataset.cardVersion = version;
    const mine = (icon) => `#library-agent-card-view [data-card-version="${CSS.escape(version)}"] .desktop-action-${icon}`;
    const open = iconButton('library.drafts.open', 'preview');
    const shown = opened === version;
    open.setAttribute('aria-pressed', String(shown));
    if (shown) named(open, 'library.drafts.close');
    open.addEventListener('click', () => {
      refocus = mine('preview');
      if (opened === version) {
        opened = null;
        Memorive.libraryCard?.back();
        void show(card);
        return;
      }
      void Memorive.controls.busy(open, async () => {
        if (!said.review_opened) await call('library.open_card_version', { source_sha256:draft.source_sha256, card_version_id:version });
        const mark = keyed('span', 'library.drafts.shown', null, 'desktop-research-muted');
        Memorive.libraryCard?.show(review, mark, card.dataset.id);
        opened = version;
        await show(card);
      }).catch(() => toast('library.drafts.open-failed'));
    });
    const adopt = iconButton('library.drafts.adopt', 'confirm');
    const ready = said.review_opened === true && said.review_confirmed !== true;
    adopt.setAttribute('aria-disabled', String(!ready));
    adopt.setAttribute('aria-pressed', String(said.review_confirmed === true));
    if (said.review_confirmed) named(adopt, 'library.drafts.adopted', { time:i18n.dateTime(said.review_confirmed_at) });
    else if (!ready) named(adopt, 'library.drafts.open-first');
    adopt.addEventListener('click', () => {
      if (adopt.getAttribute('aria-disabled') === 'true') return;  // its tip says why
      change(adopt, 'library.confirm_card_version', { source_sha256:draft.source_sha256, card_version_id:version,
        expected_card_version_id:review.current_card_version_id ?? null, expected_sha256:said.review_version_sha256 },
      'library.drafts.said.adopted', 'library.drafts.adopt-failed', mine('confirm'));
    });
    const actions = make('div', 'library-analysis-actions');
    actions.append(open, adopt);
    row.append(actions);
    return row;
  };

  // The versions that can be the current card (an Agent's once adopted; before, it is among the drafts above): the
  // current one, then the others newest first in the fold, the newest of them chosen first, with the restore of the
  // one chosen.
  const restorable = (history) => history.versions.filter((v) => v.registered_by !== 'agent_draft' || v.adopted_at);
  const versionList = (element, source, history) => {
    const H = Memorive.versionHistory;
    const current = history.current_card_version_id;
    const versions = restorable(history);
    const ids = versions.map((v) => v.card_version_id);
    if (chosen?.source !== source || chosen.current !== current || !ids.includes(chosen.id)) {
      chosen = { source, current, id:[...ids].reverse().find((id) => id !== current) || current };
    }
    const top = versions.find((v) => v.card_version_id === current) || versions.at(-1);
    // Each version's name and whether it was adopted as keyed text, so they follow the language (H.list writes text).
    const list = (shown) => {
      const ol = H.list(shown, { chosen:chosen.id, id:(v) => v.card_version_id, name:() => '',
        details:(v) => [H.when(v.published_at)],
        onPick:(v) => {
          chosen = { source, current, id:v.card_version_id };
          refocus = '#library-card-versions-view .memo-history-version[aria-pressed="true"]';
          versionList(element, source, history);
          giveBack();
        } });
      const newest = [...shown].reverse();
      ol.querySelectorAll('.memo-history-version').forEach((button, index) => {
        const v = newest[index];
        i18n.set(button.querySelector('.memo-history-version-name'),
          v.card_version_id === current ? 'library.cards.version.current' : 'library.cards.version',
          { revision:v.revision, by:{ key:v.registered_by === 'agent_draft' ? 'library.cards.by.agent' : 'library.cards.by.task' } });
        if (v.adopted_at) i18n.set(button.querySelector('small'), 'library.cards.when.adopted', { time:H.when(v.published_at) });
      });
      return ol;
    };
    const others = versions.filter((v) => v !== top);
    const older = [list(others)];
    if (chosen.id !== current) {
      const restore = iconButton('library.cards.restore', 'restore');
      restore.addEventListener('click', () => change(restore, 'library.restore_card_version',
        { source_sha256:source, card_version_id:chosen.id, expected_card_version_id:current ?? null },
        'library.cards.said.restored', 'library.cards.restore-failed',
        '#library-card-versions-view .memo-history-version[aria-pressed="true"]'));
      const actions = make('div', 'library-analysis-actions');
      actions.append(restore);
      older.push(actions);
    }
    element.replaceChildren(keyed('h4', 'library.cards'), list([top]), fold('versions', others.length, older));
    element.hidden = false;
  };

  const show = async (card) => {
    const mine = ++sequence;
    const drafts = section('library-agent-card-view', ['#library-analysis-view', '#library-card-view', '.desktop-library-inspector-head']);
    const versions = section('library-card-versions-view', ['#library-agent-card-view']);
    const paper = card?.dataset.productKind === 'Core_ARTIFACT' ? card.dataset.id : null;
    const source = (/sha256:([0-9A-Fa-f]{64})/.exec(card?.dataset.source || '') || [])[1];
    if (!paper || !source || !window.pywebview?.api?.call) {
      drafts.hidden = versions.hidden = true;
      return;
    }
    const [listed, history] = await Promise.all([
      call('memo.card_drafts', { paper_id:paper }).catch(() => ({ drafts:[] })),
      call('library.card_version_history', { source_sha256:source }).catch(() => null)]);
    const reviews = await Promise.all((listed?.drafts || []).map((draft) => (draft.state === 'ADMITTED' && draft.admission
      ? call('library.card_version_view', { source_sha256:draft.source_sha256, card_version_id:draft.admission.card_version_id })
        .catch(() => null) : null)));
    if (mine !== sequence) return;
    if (folds.paper !== paper) folds = { paper, open:new Set() };
    // Newest first (card_drafts.py): the newest shown, the earlier ones in the fold.
    const rows = (listed?.drafts || []).map((draft, index) => draftRow(draft, reviews[index], card));
    const rowList = (shown) => {
      const list = make('ul', 'library-analysis-versions');
      list.append(...shown);
      return list;
    };
    if (rows.length) {
      drafts.replaceChildren(keyed('h4', 'library.drafts'), rowList(rows.slice(0, 1)),
        ...(rows.length > 1 ? [fold('drafts', rows.length - 1, [rowList(rows.slice(1))])] : []));
    }
    drafts.hidden = !rows.length;
    if (history && restorable(history).length > 1) versionList(versions, source, history);
    else versions.hidden = true;
    giveBack();
  };

  // The paper shown anew: the card's place shows its current card again (card.js).
  root.addEventListener('desktop:library-detail', (event) => {
    opened = null;
    void show(event.detail?.card);
  });
  root.addEventListener('desktop:inspector-closed', () => {
    sequence += 1;
    opened = null;
    folds = { paper:null, open:new Set() };
  });
})();
