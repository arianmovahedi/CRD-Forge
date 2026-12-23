# `doc.py`

Terminal documentation browser for `crdforge doc`.

## Terminal UI

`_run_ui(start_page)` creates `term.Screen` and `KeyReader` directly (the same
layer the TUI uses) and draws a two-pane screen:

- **Header** (reverse cyan): `crdforge docs` plus the current category/page,
  or the search line while searching.
- **Left list**: categories with colored headings and page rows. The selected
  page is shown in reverse cyan when the list has focus.
- **Right pane**: title, summary, Markdown body (wrapped with
  `docdata.render_markdown`), the last demo frame, and a hint that an
  interactive demo is available on the web page.
- **Scrollbar marker** on the right edge when the page is longer than the pane.
- **Footer**: key hints.

Colors come from `render.init_colors()` and `render.A()`, so the docs browser
uses the same palette as the main TUI.

## Keys

| Key | Action |
| --- | --- |
| `↑` / `↓` | Move the page selection (or scroll text when text has focus) |
| `Enter` / `Tab` / `→` | Focus the page text |
| `←` | Focus the page list |
| `PgUp` / `PgDn` | Scroll text (or move 10 rows in the list) |
| `Home` / `End` | First/last page in list, or top/bottom of text |
| `/` | Open search; type to filter pages, `Enter` opens, `Esc` cancels |
| `w` | Leave the screen and start `crdforge doc --web` (port from config) |
| `q` | Quit |

While searching, `↑`/`↓` move through results, `Backspace` edits the query,
and `Enter` accepts the results and focuses the text.

## Plain fallback

When stdin or stdout is not a terminal (for example `crdforge doc | less`), or
when `--page ID` is used outside a terminal, `_plain(page_id)` prints the page
title, summary, Markdown, the last demo frame, the page id list, and a hint to
use `--web`.

`run(page_id=None, list_pages=False)` handles `--list` by printing the id,
category, and title of every page.

## Related

- `docdata.py` — page data and renderers.
- `docpages.py` — page content.
- `web.py` — started by `w` or by `crdforge doc --web`.
- `cli.py` — `doc` command options.
