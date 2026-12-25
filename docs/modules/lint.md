# `lint.py`

Offline YAML lint for one manifest text or file.

## Functions

- `lint_text(text)` — runs `validate.check_text`, plus checks for tab
  indentation, trailing spaces, CRLF line endings, lines over 140 characters,
  empty files, and deprecated `apiVersion` values.
- `lint_file(path)` — reads the file and returns the same result with `path`.

## CLI

`crdforge lint FILE...` prints errors, warnings, and notes and exits with code
1 when errors are found. `crdforge lint --strict FILE` also fails on warnings.
