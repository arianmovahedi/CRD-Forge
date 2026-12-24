# `docdata.py`

Shared documentation data model for `crdforge doc` and `crdforge doc --web`.

## Page shape

`page(pid, category, title, summary, body, demo=None, widget=None)` builds one
page dictionary:

| Field | Meaning |
| --- | --- |
| `id` | Unique URL/hash id and `--page` value |
| `category` | Left-menu group |
| `title` | Page title |
| `summary` | One-line subtitle shown under the title |
| `body` | Markdown text |
| `demo` | `{title, frames}` from `demo()` |
| `widget` | Optional interactive widget config |

`PAGES` is built from `RAW_PAGES` in `docpages.py` at import time, and
`CATEGORIES` keeps the first-seen order of categories.

## Helpers

- `demo(title, *frames)` / `demo(title, [(key, lines), ...])` — builds animated
  terminal frames. The accepted list form is flattened. Line prefixes used by
  the renderers: `▸` selected row, `$ ` shell command, `# ` dim comment.
- `tui(kind="cluster", screen="browser", highlight=None, preset=None,
  start_expanded=None)` — live mini TUI widget config.
- `config_widget(focus=None)` — config editor widget, optionally highlighting
  one key.
- `kubectl_widget(focus=None, preset=None)` — interactive kubectl command
  builder widget (docs pages for other CLI tools describe the shared wizard
  without a widget).
- `helm_widget(template=None, values=None, focus=None)` — template playground.
- `search_widget(query="")` — kind search widget.

## Markdown rendering

`render_markdown(md, width)` converts Markdown to `(text, style)` lines for the
terminal browser. Supported input: `#`/`##`/`###` headings, paragraphs,
fenced code blocks, `-`/`*` bullet lists, tables, `>` notes, inline code, bold,
and links. Styles: `h1`, `h2`, `text`, `bullet`, `code`, `note`, `table`.

`_inline()` strips inline markers. Tables render as padded cell text.

## Lookup and search

- `by_id(pid)` — page or `None`.
- `in_category(category)` — pages in one category.
- `search(query)` — case-insensitive match over title, summary, body, and
  category. Used by both the terminal sidebar search and the web page search.

## Related

- `docpages.py` defines the actual pages.
- `doc.py` renders pages in the terminal.
- `web.py` sends `PAGES` to the browser as `/api/pages`.
