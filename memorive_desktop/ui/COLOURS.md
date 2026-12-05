# The window's colours

Every colour of the window is defined once, in `integrated/shared/tokens.css` (the `--desktop-*` values) and in the short names
the routes use (`--surface`, `--text-secondary`, `--red-text`, ... in `integrated/shared/route-base.css`). Each one has a
fixed role, settled by the project's author in the page reviews of November 2026 and kept since. A new part of a page
takes the colour of its role from the table below and never writes a colour value of its own. When a role seems to
need a colour that is not here, the part is shaped like one that exists, or the author decides. Layout: `LAYOUT.md`.

These rules are for new code. Older code keeps, until it is next changed, the older names `--surface-primary`,
`--surface-secondary`, `--link-hover` and `--status-error`, fallbacks written as `var(--x,#…)`, and the `color-mix` on
the border of `warning-banner`. New code uses the names in these tables (`--link-hover` is `--action-primary-hover`)
and writes no fallback colour.

## Surfaces: one step at a time

| Role | Name | Value | Where it is used now |
|---|---|---|---|
| The page behind panels | `--canvas` | #F5F2EC | the window's ground |
| A panel, a card, a field | `--surface`, `--surface-raised` | #FFFDF9 | lists, side panel, settings blocks, inputs |
| The slightly darker level | `--surface-subtle` | #F0EDE6 | left navigation, segmented switches, a notice bar at the top of a page (inside a block a state is a dot with its words: `LAYOUT.md`) |
| Under the pointer | `--surface-hover` | #F0EDE6 | rows, cards and buttons on hover |
| Pressed | `--surface-pressed` | #E8E3DA | a button held down |
| Chosen | `--surface-selected` with `--selection-border` | #EFEAE0, #D9D1C2 | the selected row, card, option or tab |

"A little darker" is the next step of this ladder for that role (the level the page already uses for it), never
another value. The steps are counted from what the page uses: before choosing, count the existing uses of the role.

## Text

| Role | Name | Value |
|---|---|---|
| Text | `--text-primary` | #2A2723 |
| Labels, notes, the name side of a key and value, counts, times | `--text-secondary` | #6E675E |
| Placeholders, what cannot be used now | `--text-disabled` | #8E877E |
| Text on a dark or brand ground | `--text-inverse` | #FFFDF9 |

## Lines

| Role | Name | Value |
|---|---|---|
| Dividers between rows and sections; the one frame of a settings block (`one-frame.css`) | `--border-subtle` | #E8E3DA |
| A list card; the border of fields, selects and steppers | `--border-default` | #DFD9CF |
| A frame or card under the pointer; the lines of the workflow diagrams | `--border-strong` | #B6AEA3 |
| A chosen item | `--selection-border` | #D9D1C2 |
| Focus of the keyboard | `--focus-ring` | #A9573A |

Fields take the light `--border-default`, as the settings' steppers do; the darker `--border-control` (#8E877E) that
older fields still carry is not used for new ones. A quotation of the source has a 2px line in a neutral grey on
its left and a light ground, as in `integrated/shared/paper-review.css`; no other side lines.

## The one accent

The page has one accent and no second one.

| Role | Name | Value |
|---|---|---|
| A switch that is on, a progress fill, a check, the mark of an option | `--brand` | #A2603F |
| The main button of a part; text actions and links | `--action-primary` (hover `--action-primary-hover`, held `--action-primary-press`) | #8F5334 (#7C4629, #6B3C23) |
| A light brand ground | `--brand-subtle` | #F4EDE4 |

## State

Four colours say how something stands, and only that: never decoration, never to tell two parts apart. Each has three
strengths, used the same way for all four.

| State | Means | Words (`-text`) | Dot, icon, bar (`-indicator`) | Light ground (`-bg`) |
|---|---|---|---|---|
| Red | failed, an error, a problem found | `--red-text` #8E332A | `--red-indicator` #AF4238 | `--red-bg` #FBEFEC |
| Yellow | waiting, a concern to clarify, limited | `--yellow-text` #8A5B12 | `--yellow-indicator` #AC7610 | `--yellow-bg` #FAF1DE |
| Green | done, passed, ready | `--green-text` #2F6344 | `--green-indicator` #3D7A54 | `--green-bg` #EDF3EC |
| Blue | running, in progress | `--blue-text` #2C5C8C | `--blue-indicator` #3E6FA4 | `--blue-bg` #ECF1F7 |

- A state is shown as a `status-dot` (indicator) with its word (text colour), or as a `badge` with its tone (light
  ground and text colour). A banner of a state uses the light ground and the text colour.
- A result's verdict is written in the state's text colour: "passed" in green, each failed item in red (`LAYOUT.md`).
- A delete button (`danger-button`) has red text and a red-tinted border, at rest as well.

## Floating things

Tooltips are dark (`--tooltip-bg` #33302A on `--tooltip-text`); what floats over the page (menus, pop-ups, the
calendar) has `--shadow-float`; `--scrim` dims the page behind something that holds it. A block on the page is framed
by its border, not by a shadow (`LAYOUT.md`).
