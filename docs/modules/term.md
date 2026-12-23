# `term.py`

Raw terminal screen and key reader. It replaces the curses module with a small
VT100/ANSI implementation.

## Compatibility layer

The module exposes curses-like names so `render.py` can use them:

- Color constants `COLOR_BLACK` through `COLOR_WHITE`.
- Attributes `A_BOLD`, `A_REVERSE`, `A_DIM`, `A_ITALIC`.
- `has_colors`, `start_color`, `use_default_colors` — simple stubs.
- `init_pair(idx, fg, bg)` stores the foreground color per pair.
- `color_pair(idx)` returns `idx << 8`.
- `error` exception class.

## `Screen`

Created from `sys.stdin` and `sys.stdout`. Reads terminal size with
`TIOCGWINSZ`. Keeps two character grids (`grid` and `prev`) of `(char, attr)`
cells.

Methods:

- `getmaxyx()` — re-reads terminal size; reallocates grids if size changed.
- `addstr(y, x, text, attr)` — clipped write into the grid. Replaces newlines
  and carriage returns with spaces. Reserves the last cell of the last row.
- `refresh()` — compares each row with the previous frame, sends only changed
  rows with cursor positioning and SGR attribute codes, then flushes.
- `erase()` / `clear()` — reset the grid; `clear` also sends clear-screen and
  forces a full redraw.
- `enter()` — saves terminal attributes, enables raw mode with `tty.setraw`,
  switches to the alternate screen, hides the cursor, clears the screen.
- `leave()` — shows the cursor, leaves the alternate screen, restores terminal
  attributes.
- `suspend()` / `resume()` — leave and re-enter the TUI around a shell command.

Attribute encoding: bits 0–3 are bold, reverse, dim, italic; color pair index
is shifted by 8 bits. Foreground colors 0–7 become ANSI codes 30–37.

## `KeyReader`

Reads raw bytes from the terminal file descriptor.

- `poll(timeout)` — uses `select` when the buffer is empty, then `os.read`.
  - A lone `\x1b` waits for 40 ms to tell Escape from an escape sequence.
  - CSI/SS3 sequences are parsed until a final byte in `@`..`~` and mapped
    by `_map_escape` to `<UP>`, `<DOWN>`, `<RIGHT>`, `<LEFT>`, `<HOME>`,
    `<END>`, `<PGUP>`, `<PGDN>`, or `<DEL>`.
  - Other two-byte Alt+key sequences are dropped.
  - UTF-8 multi-byte characters are decoded to Python strings.
  - ASCII bytes decode to one-character strings.
- `_map_escape(raw)` — mapping table for arrow and navigation sequences.

## `translate_char(ch)`

Maps control characters to key names:

| Input | Key |
| --- | --- |
| `\x1b` | `<ESC>` |
| `\r`, `\n` | `<ENTER>` |
| `\t` | `<TAB>` |
| `\x7f`, `\x08` | `<BS>` |
| `\x03` | `<CTRL_C>` |
| `\x13` | `<CTRL_S>` |
| other control chars | `None` (ignored) |

All other characters pass through unchanged.

## Platform support

Uses `termios`, `tty`, `fcntl`, `select`, and `TIOCGWINSZ`. Works on Linux and
macOS. Does not support native Windows terminals.
