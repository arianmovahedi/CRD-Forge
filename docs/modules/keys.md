# `keys.py`

Key name constants shared by the app, editors, kubectl builder, renderer, and
terminal reader. This avoids string typos across modules.

## Constants

| Constant | Value |
| --- | --- |
| `ESC` | `<ESC>` |
| `ENTER` | `<ENTER>` |
| `TAB` | `<TAB>` |
| `BACKSPACE` | `<BS>` |
| `DELETE` | `<DEL>` |
| `UP` | `<UP>` |
| `DOWN` | `<DOWN>` |
| `LEFT` | `<LEFT>` |
| `RIGHT` | `<RIGHT>` |
| `HOME` | `<HOME>` |
| `END` | `<END>` |
| `PAGEUP` | `<PGUP>` |
| `PAGEDOWN` | `<PGDN>` |
| `CTRL_C` | `<CTRL_C>` |
| `CTRL_S` | `<CTRL_S>` |

Printable characters arrive as one-character strings, for example `"q"`,
`"g"`, `/`, `[`, `]`, or `|`.

## Who uses it

- `term.py` produces the escape sequences and control-key names.
- `tui.py` translates raw characters into these names.
- `app.py`, `editors.py`, and `kubectl.py` compare `key == ENTER` and similar.
- `render.py` imports keys to show context-aware hints.
