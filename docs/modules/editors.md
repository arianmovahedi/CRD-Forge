# `editors.py`

Modal editors for editing one field value. The app renders these modals with
`render.draw_modal`.

## Data classes

### `EditKind`

- `ty`: `text`, `int`, `number`, `quantity`, or `freeform`.
- `pattern`: optional regex for text fields.

### `TextModal`

Fields: `title`, `desc` (list of lines), `info`, `input`, `cursor`, `edit`,
`path`, `error`, `cel`, `snippet`, `multiline`, `autocomplete`, `ac_sel`,
`helm_values`, `indent_tab`.

`helm_values` marks a Helm file modal so `app._handle_modal_key` handles Ctrl+S
and Tab. `indent_tab` enables auto-indent on Enter and the Tab hint. In
multi-line modals, `app` can attach an `end_prompt` dict to show and move an
auto-added `{{ end }}` line; see `app.py`. Pressing `F2` toggles line numbers
(no editor-model change).

### `EnumModal`

Picker: `title`, `desc`, `info`, `values`, `selected`, `bool_mode`, `path`.

### `ListModal`

List/map editor: `title`, `desc`, `info`, `kv` (true for maps), `items`
(list of `(key, value)`), `selected`, `path`, `input`, `cursor`, `stage`,
`item` (`EditKind`), and `multiline`.

`stage` is a tuple: `("idle",)`, `("add_key",)`, `("add_value",)`, or
`("edit_value", index)`. `stage_label` returns a short prompt for the footer.

## CEL support

`CEL_SNIPPETS` lists common admission policy expressions. `app.build_modal`
sets `cel=True` for `expression` and `messageExpression` in
`ValidatingAdmissionPolicy` and `MutatingAdmissionPolicy`. In CEL modals, Tab
inserts the next snippet, and `render.py` shows the CEL variable help.

## Input flow

`modal_key(app, key)` reads `app.modal`, clears it, calls the right key handler,
sets `app.modal` to the returned modal, and calls `app.rebuild_rows()` if the
handler reports a change.

### Text key handling

`text_key(app, m, key)`:

- `Esc` cancels.
- `Enter` in a multi-line modal inserts a newline. With `indent_tab`, the new
  line copies the current line's leading whitespace and adds `indent` spaces
  after a line ending in `:`.
- `Enter` in a single-line modal calls `commit_text`.
- `Tab` in a non-CEL multi-line modal calls `commit_text` (used by Helm modals
  to save). In CEL modals Tab inserts a snippet.
- Arrow keys, Home, End, Backspace, Delete edit text. In multi-line modals Up
  and Down move between lines with `move_cursor_line`.
- `|` in an empty single-line field of a text-like kind switches to multi-line
  mode.
- Printable characters insert.

### Commit and validation

`validate_input(edit, s)`:

- `int`: must parse as an integer.
- `number`: must parse as float/int.
- `text`: checks `pattern` with `re.fullmatch` when present.
- `quantity`: accepts int or non-empty string.
- Empty input clears the value.

`commit_text(app, m)` validates, parses JSON/YAML for `freeform`, writes the
value with `app.set_value`, prunes, and returns true to close the modal. On
error it stores the message in `m.error` and keeps the modal open.

### Enum key handling

`enum_key` moves with Up/Down and commits the selected value on Enter. In
Helm mode, `t` or `T` opens a `TextModal` so the value can be a template or
custom text instead of a fixed enum. Booleans parse `true`/`false`.

### List key handling

`list_key` handles the stages:

- Idle: Up/Down select, `d` removes an item, Enter edits the selected item or
  starts adding when on the input row / empty list. For maps, adding asks for
  a key then a value. `Esc` saves and closes.
- Add key / add value / edit value: text editing; Enter confirms (empty removes
  or skips where applicable), Esc cancels the stage.

`commit_list` is also exposed as `App.commit_list`.
