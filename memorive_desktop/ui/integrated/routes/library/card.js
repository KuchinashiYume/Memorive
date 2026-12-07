/* The card of the open paper as a person reads it (library.card_view, memorive/documents/library/card_reading.py),
   first in the right panel of a paper that has a card (its own, or one a person made its current card: an Agent's
   card adopted, card_versions.js), folded to one line (its research question) so the paper's
   files stay near: opened, its research question, main findings, key numbers with what and under which conditions
   they were measured, and its limitations, each with the places in the paper it comes from. Long text, the
   candidate places and the conditions are shortened until asked for. A place opens its passage beneath it (a table with the captions next to it, the card's quote in
   bold) and, for a PDF, the page itself (library.card_source, drawn by the bundled PDF engine). The other fields
   are folded under "more", the card's own bookkeeping under the technical details. An Agent's card text is made
   from the same view (memorive/research/workspace/connected_notes.py) and names the same version and places.
   Beside each entry the person keeps notes of their own, per project (memo.entry_notes, research/workspace/
   entry_notes.py): written under the entry, followed into the cards made again of the paper; one whose entry the
   newer card no longer has waits at the card's end with the entry it was written beside, its passage of the older
   card can be opened, and the person links it to a row of this card. Notes go into no card and no Agent reads them.
   Keyed text is in messages.js; the card's own words are shown as written. */
(() => {
  'use strict';
  const root = document.getElementById('desktop-library-preview');
  if (!root) return;
  const i18n = Memorive.i18n;
  const FIRST_NUMBERS = 4;
  const LONG_TEXT = 280;  // characters a part's text shows in full; longer text shows its first lines
  const FEW_CANDIDATES = 2;  // candidate places listed as they are; more are behind a count
  const NOTE_LENGTH = 20000;  // the longest note the workspace keeps (ENTRY_NOTE_TEXT_TOO_LONG)
  const MORE_NAMES = { research_object:'library.card.object', method:'library.card.method', author_conclusion:'library.card.conclusion' };
  // notes: {projects, project, status} while the card's notes can be read and written; feet: the notes list of each
  // entry by its field_path; writers: what the pencil shows and hides (each plus, or its line when it is alone there);
  // waiting: the part at the card's end for notes whose entry this card does not have.
  let shown = null;  // {id, receipt, pdf, notes, unread, feet, writers, waiting}
  let sequence = 0;
  let chosenProject = null;  // the project whose notes the card shows, kept from paper to paper
  let writing = false;  // whether the pencil beside the project shows the pluses that write notes, kept like it
  const call = (method, params) => Memorive.service.call(method, params);
  const toast = (key) => Memorive.libraryView?.showToast(i18n.text(key));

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
  // An icon button of the page (toolbar-icons.css): its name, keyed, as its tip and for screen readers.
  const iconButton = (key, icon) => {
    const button = make('button', `icon-button desktop-toolbar-icon desktop-toolbar-ghost desktop-action-${icon}`);
    button.type = 'button';
    named(button, key);
    return button;
  };
  const named = (element, key) => {
    i18n.set(element, key, null, 'aria-label');
    i18n.set(element, key, null, 'tip');
  };
  // The paper's own words: never translated by the page.
  const own = (tag, text, className = '') => {
    const element = make(tag, className, text);
    element.dataset.desktopNoTranslate = 'true';
    return element;
  };
  const joined = (parts) => {
    const line = make('span');
    parts.forEach((part, index) => {
      if (index) line.append(document.createTextNode(' · '));
      line.append(part);
    });
    return line;
  };

  // The card's head: its name, as the panel's other sections are headed, and one line under it (the research
  // question, or what keeps the card from showing).
  const head = (line) => {
    const words = make('span', 'library-card-summary');
    words.append(keyed('h4', 'library.card'), line);
    return words;
  };
  const said = (key) => head(keyed('small', key));

  const section = () => {
    let element = root.querySelector('#library-card-view');
    if (!element) {
      element = make('section', 'inspector-section paper-review-panel');
      element.id = 'library-card-view';
      element.hidden = true;
      root.querySelector('.desktop-library-inspector-head').after(element);
    }
    return element;
  };

  // Where a part comes from, in the order the Agent's card text has it (connected_notes.where): page, section or
  // the card's own words for the place, passage, "table", and the candidate mark. compact (the lines of places): page
  // and passage only when the page is known; the whole place is the button's tip and heads its opened passage.
  const where = (place, { compact = false, marked = true } = {}) => {
    if (place.state === 'unlocated' && !place.label) return keyed('span', 'library.card.unlocated');
    const parts = [];
    if (place.page_start !== null && place.page_start !== undefined) {
      const pages = place.page_end === null || place.page_end === undefined || place.page_end === place.page_start
        ? String(place.page_start) : `${place.page_start}–${place.page_end}`;
      parts.push(keyed('span', 'library.card.page', { pages }));
    }
    for (const text of [compact && parts.length ? null : place.section, place.label, place.chunk]) {
      if (text) parts.push(own('span', text));
    }
    if (place.kind === 'table') parts.push(keyed('span', 'library.card.table'));
    const line = joined(parts);
    if (marked && place.state === 'candidate') line.append(keyed('span', 'library.card.candidate-mark'));
    return line;
  };

  // How a part was checked: a status dot with its word as the tip and, where the check found something, what it
  // found (the review's own words), as an Agent's card text says it (connected_notes._checked).
  const checked = ({ checked: state, check_note: note }) => {
    const tone = { verified: 'green', anchor_uncertain: 'yellow', flagged: 'red' }[state] || 'neutral';
    const line = make('span', 'desktop-research-muted');
    const dot = make('span', `status-dot desktop-library-status-dot ${tone}`);
    dot.setAttribute('role', 'img');
    named(dot, `library.card.check.${['verified', 'anchor_uncertain', 'flagged'].includes(state) ? state : 'unknown'}`);
    line.append(dot);
    if (note) line.append(document.createTextNode(' '), own('span', String(note).replace(/\s+/g, ' ').trim()));
    return line;
  };

  // The passage of a place, opened under its line; one at a time per line, the same place again closes it. passages:
  // those of the card shown, or of the older card a waiting note was written on.
  const openPassage = (holder, button, place, passages = shown?.receipt?.view?.passages) => {
    const open = holder.querySelector(':scope > .library-card-passage');
    const same = open?.dataset.chunk === String(place.chunk_id) && open.dataset.button === button.dataset.place;
    open?.remove();
    holder.querySelectorAll('.desktop-library-inline-link[aria-expanded="true"]').forEach((item) => item.setAttribute('aria-expanded', 'false'));
    if (same) return;
    button.setAttribute('aria-expanded', 'true');
    const passage = make('blockquote', 'library-card-passage');
    passage.dataset.chunk = String(place.chunk_id);
    passage.dataset.button = button.dataset.place;
    const head = make('p', 'desktop-research-muted');
    head.append(where(place));
    passage.append(head);
    (place.captions || []).forEach((caption) => {
      const line = make('p', 'desktop-research-muted');
      line.append(keyed('span', `library.card.caption.${caption.side === 'before' ? 'before' : 'after'}`), own('span', caption.text));
      passage.append(line);
    });
    const text = passages?.[place.chunk_id];
    if (text) passage.append(quoted(text, place.quote));
    // A passage the card names that was not kept, or a place the card gave in its own words only.
    else passage.append(keyed('p', place.chunk_id ? 'library.card.passage.missing' : 'library.card.passage.none'));
    if (shown?.receipt?.pages && place.page_start !== null && place.page_start !== undefined && place.state !== 'unlocated') {
      const show = iconButton('library.card.page.show', 'preview');
      show.setAttribute('aria-expanded', 'false');
      show.addEventListener('click', () => void showPage(passage, show, Number(place.page_start)));
      passage.append(show);
    }
    holder.append(passage);
  };

  // The passage as written, the card's quote in bold where the passage has it word for word (spaces aside).
  const quoted = (text, quote) => {
    const body = make('p', 'paper-review-source');
    body.dataset.desktopNoTranslate = 'true';
    const words = String(quote || '').split(/\s+/).filter(Boolean).map((word) => word.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'));
    const found = words.length ? new RegExp(words.join('\\s+')).exec(text) : null;
    if (!found) {
      body.textContent = text;
      return body;
    }
    body.append(document.createTextNode(text.slice(0, found.index)), make('strong', '', found[0]),
      document.createTextNode(text.slice(found.index + found[0].length)));
    return body;
  };

  const sourceButton = (holder, place, index, options) => {
    const button = make('button', 'text-button desktop-library-inline-link');
    button.type = 'button';
    button.dataset.place = String(index);
    button.setAttribute('aria-expanded', 'false');
    button.append(where(place, options));
    if (options?.compact) button.title = where(place).textContent;
    button.addEventListener('click', () => openPassage(holder, button, place, options?.passages));
    return button;
  };

  // The places a field comes from: a line of those it quotes in full, then one of the passages it was only drawn
  // from, each place set apart from the next. More than a few candidates are behind their count.
  const sourceLines = (holder, sources, passages) => {
    const exact = sources.filter((place) => place.state === 'exact');
    const rest = sources.filter((place) => place.state !== 'exact');
    [[exact, 'library.card.sources', 0, { compact:true, passages }], [rest, 'library.card.candidates', exact.length, { compact:true, marked:false, passages }]]
      .forEach(([places, key, start, options]) => {
        if (!places.length) return;
        const line = make('p', 'library-card-sources');
        const list = make('span');
        places.forEach((place, index) => {
          if (index) list.append(keyed('span', 'library.card.separator', null, 'desktop-research-muted'));
          list.append(sourceButton(holder, place, start + index, options));
        });
        if (key === 'library.card.candidates' && places.length > FEW_CANDIDATES) {
          // The word and the number of candidates in a count badge; they open on it.
          const count = make('button', 'text-button desktop-research-muted');
          count.type = 'button';
          count.append(keyed('span', 'library.card.candidates'), document.createTextNode(' '),
            make('span', 'count-badge', String(places.length)));
          count.setAttribute('aria-expanded', 'false');
          list.hidden = true;
          count.addEventListener('click', () => {
            list.hidden = !list.hidden;
            count.setAttribute('aria-expanded', String(!list.hidden));
          });
          line.append(count, document.createTextNode(' '), list);
        } else line.append(keyed('span', key, null, 'desktop-research-muted'), document.createTextNode(' '), list);
        holder.append(line);
      });
  };

  // A part's own text; a long one shows its first lines until asked for in full.
  const partText = (tag, words) => {
    const element = own(tag, words);
    if (String(words).length <= LONG_TEXT) return [element];
    element.classList.add('library-card-clamp');
    const all = keyed('button', 'library.card.text.all', null, 'text-button');
    all.type = 'button';
    all.addEventListener('click', () => {
      const whole = element.classList.toggle('library-card-clamp') === false;
      i18n.set(all, whole ? 'library.card.text.less' : 'library.card.text.all');
    });
    return [element, all];
  };

  const field = (part, key) => {
    if (!part?.items?.length) return null;
    const block = make('div', 'library-card-part');
    block.append(keyed('h4', key));
    if (part.list) {
      const list = make('ul');
      part.items.forEach((item, index) => {
        const row = own('li', item);
        foot(row, part.field_paths?.[index]);
        list.append(row);
      });
      block.append(list);
    } else part.items.forEach((item) => block.append(...partText('p', item)));
    block.append(checked(part));
    sourceLines(block, part.sources || []);
    if (!part.list) foot(block, part.field_paths?.[0], [...block.querySelectorAll(':scope > .library-card-sources')].pop());
    return block;
  };

  const number = (holder, entry, index) => {
    const value = make('dt');
    value.append(own('strong', [entry.value, entry.unit].filter(Boolean).join(' ')));
    const about = make('dd');
    about.dataset.place = String(index);
    if (entry.metric) about.append(own('p', entry.metric));
    const sample = entry.sample || {};
    const stat = entry.stat || {};
    const context = [sample.group, sample.phase_time, sample.subprocess, sample.text].filter(Boolean).map((text) => own('span', text));
    if (sample.comparator) context.push(keyed('span', 'library.card.compared', { name:sample.comparator }));
    context.push(...[stat.stat_type, stat.n, stat.significance, stat.text].filter(Boolean).map((text) => own('span', text)));
    if (context.length) {
      const line = make('p', 'desktop-research-muted');
      line.append(joined(context));
      about.append(line);
    }
    const line = make('p', 'library-card-sources');
    line.append(sourceButton(about, entry.source, 0, { compact:true }), document.createTextNode(' '), checked(entry));
    about.append(line);
    foot(about, entry.field_path, line);
    holder.append(value, about);
  };

  const numbers = (view) => {
    if (!view.numbers?.length) return null;
    const block = make('div', 'library-card-part');
    block.append(keyed('h4', 'library.card.numbers'));
    const list = make('dl', 'paper-review-facts');
    view.numbers.forEach((entry, index) => {
      number(list, entry, index);
      if (index >= FIRST_NUMBERS) list.lastElementChild.hidden = list.lastElementChild.previousElementSibling.hidden = true;
    });
    block.append(list);
    if (view.numbers.length > FIRST_NUMBERS) {
      const all = make('button', 'text-button');
      all.type = 'button';
      all.append(keyed('span', 'library.card.numbers.all'), document.createTextNode(' '),
        make('span', 'count-badge', String(view.numbers.length)));
      all.addEventListener('click', () => {
        list.querySelectorAll('dt[hidden],dd[hidden]').forEach((item) => { item.hidden = false; });
        all.remove();
      });
      block.append(all);
    }
    return block;
  };

  // Shown also when the authors wrote none, as in an Agent's card text: the reader then knows nothing was cut.
  const limitations = (view) => {
    const block = make('div', 'library-card-part');
    block.append(keyed('h4', 'library.card.limits'));
    if (view.limitations?.length) {
      const list = make('ul');
      view.limitations.forEach((item, index) => {
        const row = own('li', item.text);
        const line = make('p', 'library-card-sources');
        line.append(sourceButton(row, item.source, index, { compact:true }));
        row.append(line);
        foot(row, item.field_path, line);
        list.append(row);
      });
      block.append(list);
    } else block.append(keyed('p', 'library.card.limits.none', null, 'desktop-research-muted'));
    // The conditions are often many, so they are folded under their count.
    const conditions = field(view.conditions, 'library.card.conditions');
    if (conditions) {
      const folded = make('details', 'library-card-conditions');
      folded.append(keyed('summary', 'library.card.conditions.count', { count:view.conditions.items.length }));
      conditions.querySelector('h4').remove();
      folded.append(...conditions.childNodes);
      block.append(folded);
    }
    return block;
  };

  const more = (view) => {
    const folded = make('details');
    folded.append(keyed('summary', 'library.card.more'));
    (view.more || []).forEach((part) => {
      const block = field(part, MORE_NAMES[part.field] || 'library.card.more');
      if (block) folded.append(block);
    });
    if (view.comparisons?.length) {
      const block = make('div', 'library-card-part');
      block.append(keyed('h4', 'library.card.comparisons'));
      const list = make('ul');
      // Each with how the card review checked it and the places it comes from, as a field has them.
      view.comparisons.forEach((row) => {
        const item = own('li', [row.object, row.condition, (row.groups || []).join(', '), row.scale].filter(Boolean).join(' — '));
        const state = make('p', 'library-card-sources');
        state.append(checked(row));
        item.append(state);
        sourceLines(item, row.sources || []);
        foot(item, row.field_path, state);
        list.append(item);
      });
      block.append(list);
      folded.append(block);
    }
    if (view.outlook?.length) {
      const block = make('div', 'library-card-part');
      block.append(keyed('h4', 'library.card.outlook'));
      const list = make('ul');
      view.outlook.forEach((item, index) => {
        const row = own('li', item.text);
        const line = make('p', 'library-card-sources');
        line.append(sourceButton(row, item.source, index, { compact:true }));
        row.append(line);
        foot(row, item.field_path, line);
        list.append(row);
      });
      block.append(list);
      folded.append(block);
    }
    return folded.childElementCount > 1 ? folded : null;
  };

  // The card's version (file hash, when and by which model it was made) and its machine fields, folded.
  const machine = (view) => {
    const folded = make('details', 'desktop-copy-technical');
    folded.append(keyed('summary', 'library.card.machine'));
    const version = make('p', 'desktop-research-muted');
    version.append(keyed('span', 'library.card.version', { hash:String(view.version.sha256 || '').slice(0, 12) }));
    for (const words of [view.version.made_at ? i18n.dateTime(view.version.made_at) : null, view.version.model]) {
      if (words) version.append(document.createTextNode(' · '), own('span', words));
    }
    version.title = view.version.sha256 || '';
    folded.append(version);
    const text = own('pre', JSON.stringify(view.machine || {}, null, 2), 'paper-review-source');
    folded.append(text);
    return folded;
  };

  // -- The person's notes beside the entries (memo.entry_notes and the like, research/workspace/entry_notes.py) --

  // The plus that writes a note beside one entry, at the end of the entry's line (a line of its own when it has
  // none), shown while the pencil beside the project is pressed; under it the list the entry's notes are put in,
  // shown always.
  const foot = (holder, path, line = null) => {
    if (!path || !shown?.notes) return;
    const alone = !line;
    if (alone) {
      line = make('p', 'library-card-sources');
      holder.append(line);
    }
    const list = make('ul');
    list.hidden = true;
    const write = iconButton('library.note.add', 'plus');
    write.addEventListener('click', () => editor({ list, path }));
    const writer = make('span');  // the icon button's own display would keep it on screen when hidden itself
    writer.append(document.createTextNode(' '), write);
    line.append(writer);
    holder.append(list);
    shown.feet.set(path, list);
    shown.writers.push(alone ? line : writer);
    shown.writers.at(-1).hidden = !writing;
  };

  // The project whose notes the card shows and keeps; each project keeps its own notes.
  const projectPart = () => {
    const block = make('div', 'library-card-part');
    const label = make('label', 'field-label');
    const select = make('select', 'select');
    Object.entries(shown.notes.projects).forEach(([id, name]) => {
      const option = own('option', name || id);
      option.value = id;
      select.append(option);
    });
    select.value = shown.notes.project;
    select.addEventListener('change', () => {
      chosenProject = shown.notes.project = select.value;
      void loadNotes();
    });
    const pencil = iconButton('library.note.writing', 'edit');
    pencil.setAttribute('aria-pressed', String(writing));
    pencil.addEventListener('click', () => {
      writing = !writing;
      pencil.setAttribute('aria-pressed', String(writing));
      shown.writers.forEach((writer) => { writer.hidden = !writing; });
    });
    const row = make('div', 'paper-review-actions');
    row.append(select, pencil);
    label.append(keyed('span', 'library.note.project'), row);
    const status = keyed('p', 'library.note.unreadable', null, 'desktop-research-muted');
    status.hidden = true;
    shown.notes.status = status;
    block.append(label, status);
    return block;
  };

  // The notes whose entry this card does not have, after the card's fields.
  const waitingPart = () => {
    const block = make('div', 'library-card-part');
    block.hidden = true;
    block.append(keyed('h4', 'library.note'), make('ul'));
    shown.waiting = block;
    return block;
  };

  const loadNotes = async () => {
    const current = shown;
    if (!current?.notes) return;
    const { project } = current.notes;
    let listed;
    try {
      listed = await call('memo.entry_notes', { source_sha256:current.receipt.source_sha256,
        card_version_id:current.receipt.card_version_id, project });
    } catch (_error) {
      if (shown === current) current.notes.status.hidden = false;
      return;
    }
    if (shown !== current || current.notes.project !== project) return;
    current.notes.status.hidden = true;
    paint(listed?.notes || []);
  };

  // Each note under its entry, oldest first; a note under a number shown only on "show all", or in a folded part,
  // shows it.
  const paint = (notes) => {
    shown.feet.forEach((list) => {
      list.replaceChildren();
      list.hidden = true;
    });
    const waiting = shown.waiting.querySelector('ul');
    waiting.replaceChildren();
    notes.forEach((note) => {
      const list = note.shown?.state === 'attached' ? shown.feet.get(note.shown.field_path) : null;
      (list || waiting).append(noteRow(note, !list));
      if (!list) return;
      list.hidden = false;
      const number = list.closest('dd[hidden]');
      if (number) number.hidden = number.previousElementSibling.hidden = false;
      for (let folded = list.parentElement.closest('details'); folded && !folded.classList.contains('library-card-fold');
        folded = folded.parentElement.closest('details')) folded.open = true;
    });
    shown.waiting.hidden = !waiting.childElementCount;
  };

  const shortened = (text, length = 80) => {
    const words = String(text ?? '').replace(/\s+/g, ' ').trim();
    return words.length > length ? `${words.slice(0, length - 1)}…` : words;
  };
  // An entry as a card wrote it (written_on.raw_value): a number's quote, an item's text, else its value and name.
  const rawText = (raw) => {
    if (raw === null || raw === undefined) return '';
    if (typeof raw !== 'object') return String(raw);
    return raw.quote || raw.text || [[raw.value, raw.unit].filter(Boolean).join(' '), raw.metric, raw.object, raw.condition]
      .filter(Boolean).join(' · ');
  };

  // A note: the person's words, then when it was written, its project, the entry of the older card it was written
  // on (when that is not this card) and the place that entry stood on. A waiting note has its dot and can open that
  // older passage and be linked to a row of this card.
  const noteRow = (note, waiting) => {
    const row = make('li');
    row.dataset.note = note.id;
    const about = make('p', 'desktop-research-muted');
    const parts = [];
    if (waiting) {
      const dot = make('span', 'status-dot desktop-library-status-dot yellow');
      dot.setAttribute('role', 'img');
      named(dot, 'library.note.waiting');
      about.append(dot, document.createTextNode(' '));
    } else parts.push(keyed('span', 'library.note'));
    const edited = note.edited_at && note.edited_at !== note.written_at;  // a new note's edited_at is its written_at
    parts.push(keyed('span', edited ? 'library.note.edited' : 'library.note.written',
      { time:i18n.dateTime(edited ? note.edited_at : note.written_at) }));
    parts.push(own('span', shown.notes.projects[note.project] || note.project));
    const on = note.written_on || {};
    if (waiting || on.card_version_id !== shown.receipt.card_version_id) {
      const old = make('span');
      old.append(keyed('span', 'library.note.on', { revision:on.revision ?? '' }), own('span', shortened(rawText(on.raw_value), 120)));
      parts.push(old);
    }
    const place = (on.evidence || []).find((item) => item && ((item.page !== null && item.page !== undefined) || item.table));
    if (place) {
      const words = [];
      if (place.page !== null && place.page !== undefined) words.push(keyed('span', 'library.card.page', { pages:String(place.page) }));
      for (const text of [place.table, place.row_name, place.col_name]) if (text) words.push(own('span', text));
      const based = make('span');
      based.append(keyed('span', 'library.note.evidence'), joined(words));
      parts.push(based);
    }
    about.append(joined(parts));
    if (waiting) about.append(document.createTextNode(' '), oldButton(row, note));
    const edit = iconButton('library.note.edit', 'edit');
    edit.addEventListener('click', () => editor({ note, row }));
    const remove = iconButton('library.note.delete', 'trash');
    remove.addEventListener('click', () => {
      if (!Memorive.controls.confirmAction(remove, `entry-note-${note.id}`, i18n.text('library.note.delete.confirm'))) return;
      void Memorive.controls.busy(remove, async () => {
        try {
          await call('memo.entry_note_delete', { note_id:note.id, revision:note.revision });
        } catch (error) {
          refused(error);
          return;
        }
        await loadNotes();
      });
    });
    about.append(document.createTextNode(' '), edit, document.createTextNode(' '), remove);
    row.append(own('p', note.text, 'paper-review-source'), about);
    if (waiting) row.append(relink(note));
    return row;
  };

  // The passage of the entry a waiting note was last beside, in the older card that has it (library.card_version_entry),
  // opened under the note; again closes it.
  const oldButton = (row, note) => {
    const button = iconButton('library.note.old', 'history');
    button.setAttribute('aria-expanded', 'false');
    button.addEventListener('click', () => {
      const open = row.querySelector(':scope > div[data-old]');
      if (open) {
        open.remove();
        button.setAttribute('aria-expanded', 'false');
        return;
      }
      void Memorive.controls.busy(button, async () => {
        let entry;
        try {
          entry = await call('library.card_version_entry', { artifact_id:shown.id,
            card_version_id:note.link.card_version_id, entry_id:note.link.entry_id });
        } catch (_error) {
          toast('library.note.old.failed');
          return;
        }
        if (!row.isConnected) return;
        const holder = make('div');
        holder.dataset.old = 'true';
        if (entry?.sources?.length) sourceLines(holder, entry.sources, entry.passages || {});
        else holder.append(keyed('p', 'library.card.passage.none', null, 'desktop-research-muted'));
        const form = row.querySelector(':scope > form:not([data-note-editor])');
        if (form) form.before(holder);
        else row.append(holder);
        button.setAttribute('aria-expanded', 'true');
        holder.querySelector('.desktop-library-inline-link')?.click();
      });
    });
    return button;
  };

  // The rows of this card a waiting note can be linked to, by part, in the card's order.
  const cardRows = (view) => {
    const items = (part) => (part?.items || []).map((text, index) => [shortened(text), part.field_paths?.[index]]);
    return [
      ['library.card.question', items(view.question)],
      ['library.card.findings', items(view.findings)],
      ['library.card.numbers', (view.numbers || []).map((entry) => [shortened([[entry.value, entry.unit].filter(Boolean).join(' '),
        entry.sample?.group || entry.metric].filter(Boolean).join(' · ')), entry.field_path])],
      ['library.card.limits', (view.limitations || []).map((item) => [shortened(item.text), item.field_path])],
      ['library.card.conditions', items(view.conditions)],
      ...(view.more || []).map((part) => [MORE_NAMES[part.field] || 'library.card.more', items(part)]),
      ['library.card.comparisons', (view.comparisons || []).map((row) => [shortened([row.object, row.condition].filter(Boolean)
        .join(' — ')), row.field_path])],
      ['library.card.outlook', (view.outlook || []).map((item) => [shortened(item.text), item.field_path])],
    ].map(([key, rows]) => [key, rows.filter(([, path]) => path)]).filter(([, rows]) => rows.length);
  };

  // Linking a waiting note to a row of this card by hand (memo.entry_note_relink).
  const relink = (note) => {
    const form = make('form');
    const select = make('select', 'select');
    i18n.set(select, 'library.note.relink', null, 'aria-label');
    const none = keyed('option', 'library.note.relink');
    none.value = '';
    select.append(none);
    cardRows(shown.receipt.view).forEach(([key, rows]) => {
      const group = make('optgroup');
      i18n.set(group, key, null, 'label');
      rows.forEach(([text, path]) => {
        const option = own('option', text);
        option.value = path;
        group.append(option);
      });
      select.append(group);
    });
    const go = iconButton('library.note.relink.go', 'confirm');
    go.type = 'submit';
    go.classList.replace('desktop-toolbar-ghost', 'desktop-toolbar-soft');
    go.disabled = true;
    select.addEventListener('change', () => { go.disabled = !select.value; });
    const actions = make('div', 'paper-review-actions');
    actions.append(go);
    form.append(select, actions);
    form.addEventListener('submit', (event) => {
      event.preventDefault();
      if (!select.value) return;
      void Memorive.controls.busy(go, async () => {
        try {
          await call('memo.entry_note_relink', { note_id:note.id, revision:note.revision,
            card_version_id:shown.receipt.card_version_id, field_path:select.value });
        } catch (error) {
          refused(error);
          return;
        }
        await loadNotes();
      });
    });
    return form;
  };

  // The box a note is written in: above the entry's notes for a new one, in place of the note to change it.
  const editor = ({ list = null, path = null, note = null, row = null }) => {
    const open = row ? row.querySelector(':scope > form[data-note-editor]')
      : (list.previousElementSibling?.dataset.noteEditor ? list.previousElementSibling : null);
    if (open) {
      open.querySelector('textarea').focus();
      return;
    }
    const form = make('form');
    form.dataset.noteEditor = 'true';
    const area = make('textarea');
    area.rows = 3;
    area.maxLength = NOTE_LENGTH;
    i18n.set(area, 'library.note.field', null, 'placeholder');
    i18n.set(area, 'library.note.field', null, 'aria-label');
    const before = note?.text || '';
    area.value = before;
    const cancel = iconButton('library.note.cancel', 'cancel');
    const save = iconButton('library.note.save', 'save');
    save.type = 'submit';
    save.classList.replace('desktop-toolbar-ghost', 'desktop-toolbar-soft');
    const ready = () => { save.disabled = !area.value.trim() || area.value === before; };
    const covered = row ? [...row.children].filter((child) => !child.hidden) : [];
    const close = () => {
      form.remove();
      covered.forEach((child) => { child.hidden = false; });
    };
    cancel.addEventListener('click', close);
    area.addEventListener('input', ready);
    area.addEventListener('keydown', (event) => {
      if (event.key === 'Enter' && (event.ctrlKey || event.metaKey)) {
        event.preventDefault();
        form.requestSubmit();
      } else if (event.key === 'Escape' && area.value === before) {
        event.preventDefault();
        event.stopPropagation();
        close();
      }
    });
    form.addEventListener('submit', (event) => {
      event.preventDefault();
      if (save.disabled) return;
      void Memorive.controls.busy(save, async () => {
        try {
          if (note) await call('memo.entry_note_edit', { note_id:note.id, revision:note.revision, text:area.value });
          else await call('memo.entry_note_add', { project:shown.notes.project, source_sha256:shown.receipt.source_sha256,
            card_version_id:shown.receipt.card_version_id, field_path:path, text:area.value });
        } catch (error) {
          refused(error);
          return;
        }
        close();
        await loadNotes();
      });
    });
    ready();
    const actions = make('div', 'paper-review-actions');
    actions.append(cancel, save);
    form.append(area, actions);
    if (row) {
      covered.forEach((child) => { child.hidden = true; });
      row.prepend(form);
    } else list.before(form);
    area.focus();
  };

  // A note changed or removed elsewhere since it was shown is read again; the rest says it was not kept.
  const refused = (error) => {
    const code = String(error?.message || error);
    if (/REVISION_CONFLICT|ENTRY_NOTE_NOT_FOUND/.test(code)) {
      toast('library.note.conflict');
      void loadNotes();
    } else toast(/ENTRY_NOTE_TEXT_TOO_LONG/.test(code) ? 'library.note.too-long' : 'library.note.failed');
  };

  // Folded each time a paper is opened: one line, the card and its research question.
  const render = (element, receipt) => {
    const view = receipt.view;
    const folded = make('details', 'library-card-fold');
    const summary = make('summary');
    const icon = make('span', 'desktop-settings-disclosure-icon', '›');
    icon.setAttribute('aria-hidden', 'true');
    const question = view.question?.items?.[0];
    summary.append(head(question ? own('small', question) : keyed('small', 'library.card.open')), icon);
    folded.append(summary);
    if (!view.chunks_known) folded.append(keyed('p', 'library.card.no-chunks', null, 'desktop-research-muted'));
    shown.feet = new Map();
    shown.writers = [];
    if (shown.notes) folded.append(projectPart());
    else if (shown.unread) folded.append(keyed('p', 'library.note.unreadable', null, 'desktop-research-muted'));
    for (const block of [field(view.question, 'library.card.question'), field(view.findings, 'library.card.findings'),
      numbers(view), limitations(view), more(view), shown.notes ? waitingPart() : null, machine(view)]) {
      if (block) folded.append(block);
    }
    element.replaceChildren(folded);
  };

  const forget = () => {
    if (shown?.pdf) void shown.pdf.then((pdf) => pdf?.destroy?.()).catch(() => undefined);
    shown = null;
  };

  const show = async (card) => {
    const element = section();
    const current = ++sequence;
    let files = [];
    try { files = JSON.parse(card?.dataset.libraryFiles || '[]'); } catch (_error) { files = []; }
    // A paper without a card of its own is asked too (an Agent's card adopted is its card then), and shown only
    // once there is one.
    const ownCard = Array.isArray(files) && files.some((file) => file?.display_name === 'Card.md');
    if (shown?.id !== card?.dataset.id) forget();
    if (card?.dataset.productKind !== 'Core_ARTIFACT' || !window.pywebview?.api?.call) {
      element.hidden = true;
      element.replaceChildren();
      return;
    }
    element.hidden = !ownCard;
    element.replaceChildren(...(ownCard ? [said('library.card.reading')] : []));
    let receipt;
    try {
      receipt = await Memorive.service.call('library.card_view', { artifact_id:card.dataset.id });
    } catch (error) {
      if (current !== sequence || !ownCard) return;
      let storage = null;
      try { storage = JSON.parse(card.dataset.storage || 'null'); } catch (_error) { storage = null; }
      element.replaceChildren(/STORAGE_/.test(String(error?.message || '')) && Memorive.storage
        ? head(own('small', Memorive.storage.problem(error, storage))) : said('library.card.failed'));
      return;
    }
    if (current !== sequence) return;
    if (receipt?.status === 'NO_CARD') {
      element.hidden = true;
      element.replaceChildren();
      return;
    }
    element.hidden = false;
    if (receipt?.status !== 'PASS') {
      element.replaceChildren(said('library.card.unreadable'));
      return;
    }
    shown = { id:card.dataset.id, receipt, pdf:null, notes:null, unread:false, feet:new Map(), writers:[], waiting:null };
    // Notes are kept beside the entries of a card that is a version of its paper (card_version_id), per project.
    if (receipt.card_version_id && receipt.source_sha256) {
      try {
        const settings = await call('memo.research_settings');
        if (current !== sequence) return;
        const projects = settings?.names?.projects || {};
        const project = [chosenProject, settings?.config?.conversation?.default_project, Object.keys(projects)[0]]
          .find((id) => id && Object.hasOwn(projects, id));
        if (project) shown.notes = { projects, project, status:null };
      } catch (_error) {
        if (current !== sequence) return;
        shown.unread = true;  // the card shows; a line says its notes cannot be read now
      }
    }
    render(element, receipt);
    void loadNotes();
  };

  // A page of the paper's PDF under its passage; its document is read once for the open paper.
  const pdfEngine = async () => {
    const engine = await (Memorive.loadPdfjs ? Memorive.loadPdfjs() : window.__Desktop_PDFJS_READY__);
    if (!engine || typeof engine.getDocument !== 'function' || !globalThis.pdfjsWorker?.WorkerMessageHandler) {
      throw new Error('PDF_RENDERER_NOT_READY');
    }
    return engine;
  };
  const paperPdf = () => {
    if (!shown.pdf) {
      const id = shown.id;
      shown.pdf = (async () => {
        const receipt = await Memorive.service.call('library.card_source', { artifact_id:id });
        const engine = await pdfEngine();
        const binary = window.atob(receipt.data_base64);
        const bytes = new Uint8Array(binary.length);
        for (let index = 0; index < binary.length; index += 1) bytes[index] = binary.charCodeAt(index);
        return engine.getDocument({ data:bytes, isEvalSupported:false, useWorkerFetch:false, isImageDecoderSupported:false }).promise;
      })();
      shown.pdf.catch(() => { if (shown?.id === id) shown.pdf = null; });
    }
    return shown.pdf;
  };

  const showPage = async (passage, button, first) => {
    const open = passage.querySelector('.desktop-inbox-pdf-shell');
    if (open) {
      open.remove();
      named(button, 'library.card.page.show');
      button.setAttribute('aria-expanded', 'false');
      return;
    }
    const shell = make('div', 'desktop-inbox-pdf-shell');
    const toolbar = make('div', 'desktop-inbox-pdf-toolbar');
    const previous = iconButton('library.card.page.previous', 'previous');
    const status = make('span', 'desktop-inbox-pdf-page-status');
    status.setAttribute('aria-live', 'polite');
    const next = iconButton('library.card.page.next', 'next');
    toolbar.append(previous, status, next);
    const wrap = make('div', 'desktop-inbox-pdf-canvas-wrap');
    const canvas = make('canvas', 'desktop-inbox-pdf-canvas');
    wrap.append(canvas);
    shell.append(toolbar, wrap);
    i18n.set(status, 'library.card.reading-page');
    passage.append(shell);
    named(button, 'library.card.page.hide');
    button.setAttribute('aria-expanded', 'true');
    let pdf;
    try {
      pdf = await paperPdf();
    } catch (_error) {
      i18n.set(status, 'library.card.page.failed');
      return;
    }
    const draw = async (number) => {
      const page = await pdf.getPage(number);
      const base = page.getViewport({ scale:1 });
      const scale = Math.min(2, Math.max(0.65, Math.max(260, wrap.clientWidth - 20) / base.width));
      const viewport = page.getViewport({ scale });
      const output = Math.min(2, Math.max(1, window.devicePixelRatio || 1));
      canvas.width = Math.max(1, Math.floor(viewport.width * output));
      canvas.height = Math.max(1, Math.floor(viewport.height * output));
      canvas.style.width = `${Math.floor(viewport.width)}px`;
      canvas.style.height = `${Math.floor(viewport.height)}px`;
      await page.render({ canvasContext:canvas.getContext('2d', { alpha:false }), viewport,
        transform:output === 1 ? null : [output, 0, 0, output, 0, 0], background:'#FFFFFF' }).promise;
      shell.dataset.page = String(number);
      i18n.set(status, 'library.card.page.status', { page:number, pages:pdf.numPages });
      previous.disabled = number <= 1;
      next.disabled = number >= pdf.numPages;
    };
    previous.addEventListener('click', () => void draw(Number(shell.dataset.page) - 1));
    next.addEventListener('click', () => void draw(Number(shell.dataset.page) + 1));
    try {
      await draw(Math.min(Math.max(1, first), pdf.numPages));
    } catch (_error) {
      i18n.set(status, 'library.card.page.failed');
    }
  };

  // Another version of the open paper's card in the card's place (card_versions.js: an Agent's card being reviewed),
  // with mark beside its name; back() shows the paper's current card again with its notes, as does showing the paper
  // anew. Notes are kept beside the current card's entries: the version in its place shows none and takes none.
  Memorive.libraryCard = Object.freeze({
    show:(receipt, mark, paperId) => {
      const element = section();
      sequence += 1;
      if (!shown) shown = { id:paperId, receipt:null, pdf:null, notes:null, unread:false, feet:new Map(), writers:[], waiting:null };
      const { notes, unread } = shown;
      Object.assign(shown, { notes:null, unread:false });
      render(element, receipt);
      Object.assign(shown, { notes, unread });
      element.querySelector('.library-card-summary')?.append(mark);
      element.querySelector('.library-card-fold')?.setAttribute('open', '');
      element.hidden = false;
      element.scrollIntoView({ block:'nearest' });
    },
    back:() => {
      const element = section();
      sequence += 1;
      if (!shown?.receipt) element.hidden = true;
      else {
        render(element, shown.receipt);
        void loadNotes();
      }
    },
  });

  root.addEventListener('desktop:library-detail', (event) => void show(event.detail?.card));
  root.addEventListener('desktop:inspector-closed', () => {
    sequence += 1;
    forget();
  });
})();
