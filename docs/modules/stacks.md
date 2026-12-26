# `stacks.py`

Saved stacks (bundles) are ordered lists of manifest files applied together.

## Storage

Stacks are stored as `.stacks.json` next to `config.toml`. Paths are saved as
absolute paths. The data shape is a list of
`{"name": "web", "paths": ["/abs/a.yaml", "/abs/b.yaml"]}`.

## Functions

- `stacks_path()` — path of `.stacks.json`.
- `load()`, `save(stacks)` — read and write the list.
- `get(name)` — one stack or `None`.
- `create(name, paths=None)` — create a new stack. Returns `(ok, error)`.
- `add_path(name, path)` — add one manifest path; creates the stack when it is
  missing. Duplicate paths are rejected.
- `remove_path(name, path)`, `delete(name)` — remove one path or a whole stack.
- `missing(stack)` — paths that no longer exist on disk.

## Related

`app.py` has the Stacks screen (Tools → Stacks, shortcut `a`) and the library
key `s`. Apply runs a dry-run for every file first, then applies in order and
writes each real apply to the local change log.
