# `keyhelp.py`

Contextual key-binding catalogue for the key help screen.

## Functions

- `screen_title(screen)` — human title for a screen constant (for example
  `Deployment diagram`, `Image puller`, `Key bindings`).
- `bindings_for(app)` — grouped `(group_title, [(key, display, description)])`
  rows for the current screen. Everywhere bindings come first (`F1`, `?`,
  layout, quit, back), then screen-specific groups. Rows keep a key that
  `App.keyhelp_key` can replay with `on_key` after restoring the previous
  screen.
- `flat_rows(app)` — one list of headers and selectable bindings with their
  source screen for the scrollable key help overlay (`render.draw_keyhelp`).

## Related

`app.open_keyhelp()`, `App.keyhelp_key()`, `render.draw_keyhelp()`. Press `F1`
anywhere (even while typing or in modals) or `?` when not typing.
