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
  avatars, count marks, status dots) stay round. Corners are given by these variables, not by numbers.
- **Spacing** (`integrated/shared/layout-system.css`): page gutter 16, page inset 12, gap between list items 8.
- **Fields**: text fields, text boxes and selects have the light border (`--border-default`, as the settings'
  steppers) and the control corner. A text box has a fixed size: it is not resized by dragging (`resize:none`), so it
  never reaches out of its panel.

## Frames and colour

- **One frame per block.** A block has at most one frame, made of one thing only: a thin border, or a shadow (for
  what floats over the page), or a background. Inside it, groups are told apart by spacing, a small heading and a
  1px divider, never by another box.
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
  reasons.
- More explanation belongs in the user guide and the design document.

## Motion

Only what shows that something is in progress moves: spinners, the running dot, a progress bar. Panels, toasts and
bars appear and go at once. Easter eggs marked `EASTER EGG (彩蛋), intentional` stay.

## Settings

- A **switch** is `<button class="switch" role="switch" aria-checked>`; its row is `.switch-row`, with the name
  alone in `.switch-copy > strong` and the switch at the end. Rows follow each other with dividers.
- A **number** is a `.desktop-settings-control-row` with the name on the left and a `.desktop-settings-stepper`
  (−, field, +) on the right.
- A **group heading** inside a panel is a `strong` like `.desktop-settings-model-heading`, with its help button
  after it when it needs one.
- **Folded content** that is reference only (fixed limits, versions, lists to look things up in) is a
  `details.desktop-copy-technical`; a list of terms and their meanings inside it is a `dl.key-value`.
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
- **Neither** (limited, nothing could be checked): the status sentence.

Everything else (scope, settings used, each check, the records) is folded below under "details", laid out as the
side panel's sections are.

## Buttons

- **An icon wherever one says the action.** A button is `icon-button desktop-toolbar-icon` with its kind and the
  icon of its action (`desktop-action-*` in `integrated/shared/toolbar-icons.css` and `route-base.css`); its name is
  the tip and the label for screen readers (`data-desktop-tip`, `aria-label`). Kinds: `desktop-toolbar-primary` for
  the one main action of a part, `desktop-toolbar-soft` for the others, `desktop-toolbar-ghost` inside lists, rows
  and headings. Words stay only where no icon says the action, or where the button is a name with a count.
- **One action, one icon**, everywhere: add an item or a setting `plus`, add a file `file-plus`, remove `trash`, save
  `save`, confirm `confirm`, close a panel or a part `close`, stop what is running `cancel`, back to the defaults
  `restore`, refresh `refresh`, open outside the window `external`, open a folder `folder-open`, edit `edit`, more
  `more`. An icon is not used for a second meaning.
- **Where they go.** A group's buttons are at the right end of its heading row, the heading on the left. A form's
  buttons are in one row at the end, below its fields: add, then save. A row's own remove button is at the right end
  of that row's heading. Icons at the right end line up with the switches and fields below them.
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
