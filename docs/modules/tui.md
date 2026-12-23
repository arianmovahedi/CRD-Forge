# `tui.py`

Terminal event loop, screen setup, and shell handoff.

## Functions

### `_make_shell(screen, reader)`

Returns a `run_shell(cmd)` callback for `App.run_shell`. It:

1. Suspends the TUI (`screen.suspend()`) and restores normal terminal mode.
2. Runs `sh -c cmd` with `subprocess.run`.
3. Prints a prompt and waits for Enter.
4. Clears pending input bytes in `reader.buf`.
5. Resumes the TUI (`screen.resume()`).

Used by the kubectl builder's `r` action.

### `run_inner(edit_file)`

Main loop:

1. Creates `Screen`, `KeyReader`, calls `render.init_colors()`.
2. Creates `App` and attaches the shell callback.
3. If `edit_file` is given, calls `app.edit_file`; on error shows the message in
   the menu and returns to the menu screen.
4. Enters raw mode and the alternate screen.
5. Loops until `app.quit`:
   - Expire timed messages.
   - Draw the screen with `render.draw`.
   - Refresh the terminal.
   - Poll input with a 0.1 second timeout.
   - Translate one-byte input with `translate_char`; pass other decoded values
     directly.
   - Send the key to `app.on_key`.
   - Clear the screen if `app.needs_clear` is set (after running a shell
     command).
6. Restores the terminal in `finally`.

Returns the `App` object (useful for scripted tests).

### `run()` and `run_with_file(path)`

Wrappers used by the CLI: `run()` opens the TUI, `run_with_file(path)` opens it
with an imported file.

## Notes

- The loop redraws at least every 0.1 seconds when there is no input, so
  messages expire on time.
- If the terminal is too small for a view, drawing helpers clip text safely.
- There is no mouse support.
- Keyboard input needs a TTY. In non-interactive shells the TUI will fail when
  it reads or sets terminal modes.
