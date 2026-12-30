# `render.py`

Draws every screen and modal into the `term.Screen` buffer. It does not change
application state.

## Imports

It imports `term as curses`, so the code looks like curses code. `term.py`
implements the small curses-like interface used here.

## Colors and attributes

- `_BASE` maps color names to terminal colors.
- `_SECTION_COLORS` maps menu sections to colors.
- `init_colors()` initializes color pairs.
- `A(color=None, bold=False, rev=False, dim=False, italic=False)` builds an
  attribute value and caches it.

## Drawing helpers

- `_safe_addstr(stdscr, y, x, text, attr)` — clipped write that ignores curses
  errors.
- `draw_spans(stdscr, y, x, spans, max_x)` — draws styled text segments.
- `draw_text` — draws plain text.
- `fill_rect` — fills an area with spaces.
- `draw_box` — draws a rounded box with an optional title.
- `centered_abs` / `centered_pct` — centered geometry.
- `shell(wide, aw, ah, pct_w, pct_h)` — returns full-screen geometry in wide
  mode, or a centered percentage box.
- `_wrap_line` — wraps a line to a width.
- `_multiline_input_lines` — shows up to 10 lines of a multi-line input with a
  cursor cell.
- `_split_cursor_spans` — splits a single-line input around the cursor.
- `_tree_line`, `_child_option_line` — build tree row spans.
- `doc_tooltip(app)` — gathers help/description text for the selected item.

## Screen entry

`draw(stdscr, app)` picks the screen from `app.screen` and calls the matching
drawer. It also draws the document picker when `app.docs_sel` is set.

### `draw_menu`

Draws the header, search box when active, and the entry list from
`app.menu_entries()`. The header reflects `app.menu_page`: root title
`crdforge — CRDs · Helm · CLI Tools`, `CRDs — choose an ecosystem`, the
selected ecosystem name, or `CLI Tools`. Entry types are `area` (CRDs / CLI
Tools cards), `helm`, `section`, `kind`, and `tool`. It shows section colors,
selection highlight, per-page footer hints (including Esc/search behavior), and
the message when present. Kind rows show their ecosystem tag when searched
outside a section. In Helm mode the browser header appends ` · HELM` and the
footer uses `HINT_HELM`, whose `o`/`Esc` actions add the current document as a
template and return to the chart.

Area cards show counts (381 kinds · 34 ecosystems), the CLI tool list, Helm
summary, and tool titles/commands/blurbs.

### `draw_browser`

Draws the header with kind and path, the field tree on the left, and the right
pane according to `app.doc_mode`:

- `HELP` — documentation for the selected row.
- `RENDER` — live YAML render or Helm-expanded render, scrollable.
- `HOVER` — help floating next to the selected option.
- `HIDDEN` — no right pane.

It includes search input, required markers, row previews, the doc scroll, and
footer hints for the mode. In Helm mode the header shows Helm state.

### `draw_hover`

Draws the hover docs beside the selected row.

### `draw_generate`

Shows the path input with cursor, warnings, and the YAML preview with scroll.
Footer shows hints including `c` toggle comments.

### `draw_done`

Shows the written path and exit options.

### CLI builder screens

- `kubectl_progress(k)` — builds the step progress text from the pipeline.
- `draw_kubectl` — picks the stage drawer and shows `k.tool_title()` in the
  header.
- `draw_k_action`, `draw_k_kind`, `draw_k_text`, `draw_k_flags`,
  `draw_k_enum`, `draw_k_jsonpath`, `draw_k_review` — each wizard stage,
  generalized through `actions()`, `flags_for_action()`, `kinds_for_action()`,
  `action_word()`, and `binary_for()`.
- `_block_scroll` — scroll helper for block lists.
- `draw_k_review` shows the command and warnings and a binary-aware context
  line: `kubectl` shows the current kubeconfig context, kubectl-based rollouts
  and cnpg commands use the kubectl context, and other tools show that they
  run the local CLI. Missing-binary warnings use the action's binary.

### `draw_helm`

- Left box: chart files from `app.helm_entries()`.
- Right box: preview of the selected item. For a document, it uses the saved
  raw template if present, otherwise emitted YAML, and expands templates with
  `app._expand`. It wraps preview lines to the pane width.
- Footer: selection/edit/add/delete/generate hints. `g` opens the directory
  prompt before writing.
- Message line when `app.message` is set.

### `draw_modal`

Draws `TextModal`, `EnumModal`, or `ListModal`:

- `TextModal`: title changes for CEL and multi-line modes. Shows description,
  info, input with cursor, wrapped multi-line view, error, CEL variable help,
  autocomplete candidate list with selection and scroll, and up to three lines
  of live Helm render preview for template modals.
- `EnumModal`: value list with selection.
- `ListModal`: key/value or item list, stage prompt, and input line.

Footer hints change for Helm modals (`Ctrl+S: save`, `Tab: indent N spaces`,
`Enter: new line (auto-indent)`), CEL modals (snippet hint), and normal modals.
Multi-line modal inputs show a line-number gutter when `app.line_numbers` is
true (from config key `line_numbers`, toggled with `F2`). `_multiline_view`
returns the visible line window and `_multiline_input_lines` adds the
`N │ ` gutter. When `TextModal.end_prompt` is active, the footer shows the
current end line and the `↑↓ move · type line · Enter: place · Esc: keep`
hints. The indent number comes from config.
