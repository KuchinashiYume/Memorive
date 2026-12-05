# How the window's pages are laid out

The pages share one way of laying things out, settled by the project's author in the page review of 2026-11-28 and kept since.
A new part of a page takes it from the parts that already exist; it adds no styles of its own beyond the layout of
its own elements. This file names those parts and where they are defined. The style sheets are the source; where
this file and a style sheet differ, the style sheet is right and this file is corrected.

## Type, sizes, corners, spacing

- **Type** (`integrated/shared/typography.css`): three faces (interface, reading, code), three sizes (title 26, body 16,
  small 14, times the font size setting) and two weights (400, and 700 for page and section titles and emphasis).
  Other style sheets name a face, size or weight only through its variables; `tests/test_page_type_rule.py` refuses
  any other.
- **Control heights** (`integrated/shared/control-sizes.css`): text buttons, fields and selects are 38
  (`--desktop-control`); icon buttons 38 on a page, 30 in a panel's head or inside a field.
- **Corners** (`integrated/shared/tokens.css`): `--radius-control` 10 for controls, list cards and pop-ups;
  `--radius-panel` 14 for a block; `--radius-inset` 6 for something close inside another. Round things (switches,
  avatars, count marks, status dots) stay round. Corners are given by these variables, not by numbers. Kept on purpose
  after the re-measure of 2026-11-29: segmented buttons 12 and the buttons inside them 8, chat bubbles 16, round 999.
- **Spacing** (`integrated/shared/layout-system.css`): page gutter 16, page inset 12, gap between list items 8.
- **Fields**: text fields, text boxes and selects have the light border (`--border-default`, as the settings'
  steppers) and the control corner. A text box has a fixed size: it is not resized by dragging (`resize:none`), so it
  never reaches out of its panel.

## Frames and colour

- **One frame per block.** A block has at most one frame, made of one thing only: a thin border, or a shadow (for
  what floats over the page), or a background. Inside it, groups are told apart by spacing, a small heading and a
  1px divider, never by another box. A notice bar, a preview box or a status block inside a block is a box too: there
  it is a status dot with its words, without a ground.
- The settings' blocks follow `integrated/shared/one-frame.css`: a 1px line of `--border-subtle`, corner 14, no shadow,
  no ground, rows divided by lines. Still cards: storage locations, saved memories and the memory folder, the
  developer lists, and the list cards of each page.
- **Colour means state.** Red, yellow, green and blue (`--red-text`, `--red-bg`, `--red-indicator` and the like in
  `integrated/shared/route-base.css`) say how something stands: failed, waiting, done, running. They are never decoration, and
  there are no coloured side bars on cards. A quotation of the source has a 2px neutral line on its left.
- **Every colour and its role**: `COLOURS.md`.

## Text beside controls

- A control has its name and nothing under it. What it does, when it applies and what it does not do are left out;
  the few things a person needs before choosing go behind the help button after the name:
  `Memorive.settingsControls.help(host, name, text)` (`integrated/routes/settings/controls.js`), whose text is worded by its
  Chinese through `integrated/shared/words.js`.
- Kept as text: empty states, format limits ("PNG / JPEG / WebP · 5 MB at most"), status words, errors and their
  reasons, and what the author chose to keep: one line under each of the four answer styles (2026-11-29) and the short
  lines kept and shortened in the review of 2026-11-28.
- Words that repeat the page's title or the group's name are left out; so are internal words (field and file names,
  versions, hashes, internal numbers), which go into the folded technical details if a person needs them, and the
  scope of a setting (where it applies, whom a change reaches), which goes behind the help button if anywhere.
- The help button is the one `Memorive.settingsControls.help` makes (`button.desktop-setting-help`); older markup
  draws the same mark as `span.desktop-settings-help-trigger` with its tooltip.
- More explanation belongs in the user guide and the design document.

## Motion

Only what shows that something is in progress moves: spinners, the running dot, a progress bar. Panels, toasts and
bars appear and go at once (no sliding, fading or keyframes). Short transitions of 160 ms or less stay: a colour on
hover, a disclosure arrow turning (the settings' arrow 160 ms, the research Q&A rows on hover 140 ms). Easter eggs
marked `EASTER EGG (彩蛋), intentional` stay.

## Settings

- A **switch** is `<button class="switch" role="switch" aria-checked>`; its row is `.switch-row`, with the name
  alone in `.switch-copy > strong` and the switch at the end. Rows follow each other with dividers.
- A **number** is a `.desktop-settings-control-row` with the name on the left and a `.desktop-settings-stepper`
  (−, field, +) on the right.
- A **group heading** inside a panel is a `strong` like `.desktop-settings-model-heading`, with its help button
  after it when it needs one.
- **Folded content** is for technical details only (ids, hashes, raw records): a `details.desktop-copy-technical`.
  Fixed limits, versions and lists of what each rule needs are not on the page; they are in the design document, and
  the page keeps what can be changed (the author's decision of 2026-12-05).
- What a switched-off step means for new tasks is a yellow status dot with a few words under its switch, without a
  ground; a notice bar with a ground is only at the top of a page or a side panel.
- A change marks the page as changed and is saved with the page's save button, as every other setting is.

## The side panel

The panel to the right of a list (library, tasks, messages, inbox) is a column of `section.inspector-section`
(`integrated/shared/route-base.css`): each section has a small `h4` heading, sections are divided by a thin line at their top,
facts are a `dl.key-value` (name, value), and technical parts (ids, hashes, raw records) are folded in a
`details.desktop-copy-technical`. A form in the panel is a section of its own, its fields one under the other at the
panel's width and its button below them.

## Results and checks

A result says its verdict first and nothing else until it is opened:

- **Passed**: the one word, in the green status colour.
- **Failed**: each item that failed, one line each, in the red status colour: what was checked, the verdict, where
  (line, value).
- **To clarify** (a finding of a logic review that needs a person's answer): one line each in the yellow status
  colour. Minor findings, which leave the result passed, stay in the details.
- **Neither** (limited, nothing could be checked): the status sentence.
- A result of an earlier input or task version says so first, and is not called passed.

Everything else (scope, settings used, each check, the records) is folded below under "details", laid out as the
side panel's sections are.

## Buttons

- **Graphic wherever it can be.** What a picture can say is not written: an action is an icon with its name on hover,
  a state is a status dot, a badge or a progress bar, a share or a composition is a strip (as the presets of the
  retrieval weights), a number of things is a count mark, a flow is its diagram of nodes. Words stay for what a
  picture cannot say: names, the reasons of errors, format limits.
- **An icon wherever one says the action.** A button is `icon-button desktop-toolbar-icon` with its kind and the
  icon of its action (`desktop-action-*` in `integrated/shared/toolbar-icons.css` and `route-base.css`); its name is
  the tip and the label for screen readers (`data-desktop-tip`, `aria-label`). Kinds: `desktop-toolbar-primary` for
  the one main action of a part, `desktop-toolbar-soft` for the others, `desktop-toolbar-ghost` inside lists, rows
  and headings. Words stay only where no icon says the action, or where the button is a name with a count.
- **The same kind of button is the same button** on every page: class, icon, size and place. A new part first looks for
  the button that already does its action and uses it as it is. The code box's format and see-changes buttons sit in
  its `desktop-settings-code-actions` bar at the right inside the box.
- **One action, one icon**, everywhere: add an item or a setting `plus`, add a file `file-plus`, remove `trash`, save
  `save`, confirm `confirm`, close a panel or a part `close`, stop what is running `cancel`, back to the defaults
  `restore`, refresh `refresh`, open outside the window `external`, open a folder `folder-open`, edit `edit`, more
  `more`, open a task `current-task`. An icon is not used for a second meaning. Icon lines are 1.7 wide. Characters
  (☆ × ↗ ▾) are not used as icons in new parts; the back mark ‹, the settings' disclosure arrow › and the steppers'
  － ＋ stay as they are (measured centred on 2026-11-29). PDF / Markdown / HTML stay words.
- **Where they go.** A group's buttons are at the right end of its heading row, the heading on the left; adding one
  more item is the soft plus there. A form's save is at the end, below its fields. A row's own remove button is at the
  right end of that row's heading. Closing a panel, a part of it, a search box or a draft is the one close icon
  (`icon-button desktop-toolbar-icon desktop-toolbar-ghost desktop-action-close`, 30, its name as the tip) at the right
  end of the heading or field, on every page; no × character (the author's choice of 2026-12-05). A side panel's close
  keeps `desktop-detail-close` for its place. Taking one item out of a list or a set of tags (a keyword, a paper, an
  attachment, a material, a citation) is the trash icon (`icon-button desktop-toolbar-icon desktop-toolbar-ghost
  desktop-action-trash`, 30, its name as the tip) at the item's right end, no × either (the author's choice of
  2026-12-06). Icons at the right end line up with the switches and fields below them.
- One `primary-button` (or primary icon) per block, the others soft; `text-button` for actions that read as words;
  `danger-button` for deleting.
- A row that opens more below it has its name on the left and the arrow `›` at the right end, turned down while
  open, as the settings' disclosures.
- No new dialogs: what a dialog would show opens in place, below the button that opens it.

## Status

A state is a `status-dot` with its word, or a `badge` with its tone.

## Words in three languages

New text gets a key with its three wordings in the part's `messages.js` (`Memorive.i18n.define`, see
`integrated/shared/i18n.js`) and is named in markup by `data-i18n`. Text worded by its Chinese (help texts, older texts) has its
row in `integrated/shared/words.js`.

## Before a page change is reviewed

Run `python memorive_desktop/tools/build_pages.py`, the page tests (`tests/test_page_*.py` and the tests of the
part changed) through the sandbox runner, and show the page to the author in an isolated demo window before it goes to
review.
