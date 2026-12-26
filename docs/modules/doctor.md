# `doctor.py`

Setup checks for `crdforge doctor`.

## Checks

- Python 3.9 or newer.
- `config.toml` parses and the config folder is writable.
- `kubectl` is on `PATH`; a missing `helm` is a warning.
- A kubeconfig context is selected.
- The cluster answers `kubectl get --raw=/version`.
- `kubectl auth can-i list pods` for the selected context.
- `save_dir` exists and is writable (a missing folder is a warning).

## Functions

- `run_checks(context=None)` — run every check. Return
  `{"ok": bool, "context": str, "checks": [...]}`. Each check has `name`,
  `status` (`ok`, `warn`, `fail`), `detail`, and `hint`.
- `format_report(result)` — return plain text lines with `[OK]`, `[WARN]`, and
  `[FAIL]`.

## Related

`cli.py` exposes `crdforge doctor [--context NAME]`. Exit code is 1 when any
check has status `fail`.
