# `manifestlib.py`

Saved manifest library helpers.

## Functions

- `list_manifests(directory)` — list `.yaml`, `.yml`, and `.json` files in a
  directory, newest first, with `name`, `path`, `size`, and `mtime`.
- `delete_manifest(path)` — delete one file and return `(ok, error)`.

## Related

Used by the Saved manifest library screen in `app.py`, which reads `save_dir`
and lets you edit, diff, apply, or delete a file.
