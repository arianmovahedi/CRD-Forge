# Configuration

`crdforge` reads a TOML file per user:

```text
~/.config/crdforge/config.toml
```

Every user on a machine has their own file. The folder is created by
`crdforge config edit` if it does not exist. You can point the tool at another
file for testing with the `CRDFORGE_CONFIG` environment variable.

## Commands

```sh
crdforge config        # print the config path and effective TOML
crdforge config edit   # create and open the file in an editor, then validate
```

`crdforge config` prints defaults for keys that are missing from the file. It
does not create the file. `crdforge config edit` creates the file with comments
and defaults, opens it, then loads it again and reports TOML errors.

## Keys

| Key | Type | Default | Meaning |
| --- | --- | --- | --- |
| `indent` | integer, 1–16 | `2` | Spaces per indentation level. Used by the YAML emitter, multi-line editor Tab, and auto-indent. |
| `save_dir` | string | `"."` | Directory used for generated manifest paths. `"."` means write the file name in the current directory. |
| `helm_dir` | string | `"helm-chart"` | Folder and name used for the Helm chart. |
| `comments` | boolean | `true` | Include CRD documentation comments in generated YAML. |
| `wrap` | integer, 20–500 | `78` | Width for wrapping description and comment text. |
| `refresh_dir` | string | `"src/bundled"` | Default output folder for `crdforge refresh` when `--out` is not given. |
| `web_port` | integer, 1024–65535 | `8999` | Port for the local docs website (`crdforge doc --web`). |
| `kube_context` | string | `""` | Default kubeconfig context for the context selector, dashboard, logs, import, apply, diff, and command runners. `""` follows the current kubeconfig context. |
| `helm_namespace` | string | `"default"` | Namespace used by Helm apply when the release has none. |
| `log_tail` | integer, 10–5000 | `200` | Number of log lines fetched per pod by the log reader. |

## Default file

```toml
# crdforge configuration file

# spaces per indentation level (YAML output and editor Tab)
# range: 1..16
indent = 2

# directory for generated manifests ('.' = current directory)
save_dir = "."

# directory/name of the generated Helm chart
helm_dir = "helm-chart"

# include CRD documentation comments in generated manifests
comments = true

# wrap width for comment and description text
# range: 20..500
wrap = 78

# default output directory for 'crdforge refresh'
refresh_dir = "src/bundled"

# port for 'crdforge doc --web' (the local docs web page)
# range: 1024..65535
web_port = 8999

# kubeconfig context to use by default ('' = current context)
kube_context = ""

# namespace for helm apply when the release has none
helm_namespace = "default"

# number of log lines the log reader fetches per pod
# range: 10..5000
log_tail = 200
```

## Behavior notes

- Values are checked on load. Wrong types and empty strings fall back to the
  default. Numbers outside the allowed range are clamped.
- Unknown keys are ignored.
- `save_dir` is joined with the file name using `os.path.normpath`. For example
  `save_dir = "."` and name `db` gives `db.yaml`; `save_dir = "out"` gives
  `out/db.yaml`.
- When a file is opened with `crdforge edit`, the same path is used and
  `save_dir` does not change it.
- `comments` sets the starting comment state in the TUI. You can still toggle
  it with `c` in the browser. The Generate screen keeps its preview as is.
- `helm_dir` is read when the app starts. It can be a bare name or a path.
- The parser uses `tomllib` on Python 3.11 and newer. On older Python it uses a
  small built-in parser for flat scalar TOML values.
- If the file has invalid TOML, the app still starts with defaults. The
  `config` command prints the error and the defaults. `config edit` reports the
  error after the editor closes.
- `kube_context` selects the starting context. You can change it at any time
  from the menu with `x`; an empty value follows `kubectl config
  current-context`.
- `helm_namespace` is the fallback namespace for Helm apply. The release
  `Namespace` value in the Helm screen takes priority when set.
- `log_tail` controls how many lines the log reader asks for (`kubectl logs
  --tail`).
- `web_port` is read by `crdforge doc --web`. The `--port` flag overrides it
  for one run. In Docker, `CRDFORGE_WEB_PORT` sets the docs port.
- The docs web server binds to `127.0.0.1` unless `--host` says otherwise.
  Use `--host 0.0.0.0` in a container so the published port can reach it.
