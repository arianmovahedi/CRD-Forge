# `cli.py`

Click-based command-line entry point.

## Commands

### `crdforge` (group, no subcommand)

```python
@click.group(invoke_without_command=True)
@click.version_option("0.1.0", prog_name="crdforge", ...)
```

- Calls `config_mod.load_safe()` so config applies before any command.
- With no subcommand, starts the TUI with `tui.run()`.
- Help text describes the tool as an interactive TUI that builds Kubernetes
  custom-resource manifests from CRD schemas.

### `crdforge edit FILE` and `crdforge edit chart DIR`

- One argument: calls `tui.run_with_file(file)` to import a manifest.
- Two arguments where the first is `chart`: calls `tui.run_with_chart(dir)`
  to load an existing Helm chart.

The path is not checked by Click; the TUI imports it and shows errors in the
footer.

### `crdforge refresh [--out DIR]`

- `--out` defaults to `None`.
- If not given, uses `refresh_dir` from config.
- Calls `refresh_mod.run(out)`.

The module is imported as `refresh as refresh_mod` to avoid a name clash with
the Click command function.

### `crdforge helm init [OUT] [--name NAME]`

- `OUT` defaults to `.`.
- `--name` defaults to `crdforge-chart`.
- Calls `helmmod.init_chart(out, name)` and prints `created <root>`.

### `crdforge config [edit]`

A Click group with `invoke_without_command=True`.

- `crdforge config` prints the config file path, a note if the file does not
  exist yet, and the effective TOML from `config_mod.dump`.
- On invalid TOML it prints the error to stderr and shows defaults.
- `crdforge config edit` calls `config_mod.edit()`, then prints `saved <path>`.

### `crdforge doc [OPTIONS]`

- `--web` — start the FastAPI docs server (`web.run`) instead of the terminal
  browser. Port comes from `--port`, else `web_port` from config (default
  8999); host comes from `--host` (default `127.0.0.1`). `--no-open` skips the
  browser.
- Without `--web`, calls `docmod.run(page_id=page_id, list_pages=list_pages)`
  and exits with its return code (`raise SystemExit`).
- `--page ID` opens or prints one page; `--list` prints the page index.

## `main()`

Calls `cli()`. Referenced by `pyproject.toml` as the console script.
