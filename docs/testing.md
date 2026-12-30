# Testing

The repository has a tracked test suite under `tests/`. The tests use only the
Python standard library `unittest` module and the package runtime dependencies
(`click`, `PyYAML`, `fastapi`, `uvicorn`). There is no extra test dependency to
install.

Run the full suite from the repository root after every change:

```sh
python3 -m unittest discover -s tests -t . -v
```

If the package is not installed, set `PYTHONPATH`:

```sh
PYTHONPATH=. python3 -m unittest discover -s tests -t . -v
```

The suite runs in a few seconds. It fails with a non-zero exit code if any test
fails, so it works in scripts and CI.

## Test layers

The suite has unit tests for each module and end-to-end tests for the public
commands and workflows.

| File | Layer | Covers |
| --- | --- | --- |
| `tests/base.py` | helper | Temp config, temp files, App key helpers |
| `tests/test_schema.py` | unit | Registry (381 kinds/34 sections), archive match, new ecosystem and Kubeadm schemas, parsing, `FieldKind` |
| `tests/test_emit.py` | unit | YAML emitter, quoting, wrapping, validation |
| `tests/test_config.py` | unit | `config.toml` load, clamp, dump, errors |
| `tests/test_import.py` | unit | Manifest import, multi-document, errors |
| `tests/test_helm.py` | unit | Chart scaffold/read/write, template renderer, raw merge |
| `tests/test_editors.py` | unit | Text, enum, list/map modal editors and validation |
| `tests/test_kubectl.py` | unit | Kubectl state machine, flags, command text, warnings |
| `tests/test_clitools.py` | unit | cilium/vault/cnpg/argo/longhorn/velero/ctr/crictl/etcdctl/helm specs, commands, required-flag warnings, custom flows |
| `tests/test_app.py` | unit | Root CRDs/CLI navigation, Kubeadm editing, browser keys, modals, docs, Generate, Helm, autocomplete |
| `tests/test_features.py` | unit | Contexts, dashboard, logs, apply/diff, import, Secret helper, node export, undo/copy/paste, new config keys |
| `tests/test_new_features.py` | unit | Roles, operator CRDs, storage and Git upload, user CLI, web auth, deployment chart, Docker image |
| `tests/test_team_features.py` | unit | Team workspaces and groups, templates, policy checks, approvals, notes, audit, role presets, chart registry, multi-cluster, Jira/Confluence, admin panel user creation and root token, PostgreSQL chart options, single-container Docker run script |
| `tests/test_company_features.py` | unit | OIDC and SAML login, separation of duties, applied version diffs, scoped API tokens, Prometheus metrics and health, team quotas, global search, admin bulk actions, CLI/admin panel parity, and single-section terminal/web docs |
| `tests/test_extended.py` | unit | Manifest library, resource actions, events, port-forward, dry-run, offline schema check, Secret view, backups, history, diagrams, crictl |
| `tests/test_docdata.py` | unit | Docs page data, Markdown renderer, search |
| `tests/test_web.py` | unit | Web endpoint functions |
| `tests/test_refresh.py` | unit | Offline refresh helpers: bundle split and native extraction |
| `tests/test_render_term.py` | unit | Screen rendering with a stub screen, key decoding |
| `tests/test_cli.py` | unit | Click commands with `CliRunner` |
| `tests/test_e2e_cli.py` | e2e | Real subprocess CLI: help, version, helm init, config, doc |
| `tests/test_e2e_web.py` | e2e | Real docs server on a free local port and its JSON API |
| `tests/test_e2e_workflows.py` | e2e | Full key-driven manifest, multi-doc, and chart workflows to real files |

Notable regression tests in `tests/test_app.py`:

- Adding an array item when the parent object is missing or empty (for example
  `spec` empty, then adding an Ingress `rules` item).
- Saving a raw `t` template, then adding CRD fields, and checking that the new
  fields show in the render and in the written chart while `{{ }}` edits stay.
- Helm autocomplete in `with`, `range`, `$var`, trim-marker blocks, and field
  inputs, including a variable defined in the raw template when the edited
  field has no line in that template.
- Auto-close of template blocks, end-line prompt placement by line number and arrows, line-number toggle (`F2`), and removal of orphaned auto-added ends.
- Adding a label from `metadata.labels` keeps it inside the raw template labels block and before a later `{{ end }}`. Merge tests also cover annotations, new nested maps, spec scalar updates, list items, and existing raw keys in `tests/test_helm.py`.
- Editing an existing chart with `edit_chart` and writing it back with the
  original template names.
- Root navigation through CRDs → ecosystem → kind, CLI Tools → each builder,
  and `Esc` levels; menu search across kinds, tools, ecosystems, and Helm.
- Helm `a` flow: picking a kind from the CRDs area, staging with `o`, and
  returning with `Esc` or browser `Esc`/`b`.
- Kubeadm schema loading and field editing (`InitConfiguration`,
  `KubeletConfiguration`, and the rest of the Kubeadm section).
- Helm `a` -> CRDs -> Kubeadm -> InitConfiguration -> browser -> `o` end-to-end
  flow, plus per-tool CLI command/warning/custom tests and new render screens.

## Run only part of the suite

Run one module:

```sh
python3 -m unittest tests.test_app -v
python3 -m unittest tests.test_helm -v
```

Run only end-to-end tests:

```sh
python3 -m unittest discover -s tests -t . -p "test_e2e_*.py" -v
```

Run one test class or test method:

```sh
python3 -m unittest tests.test_app.AppAutocompleteTests -v
python3 -m unittest tests.test_app.AppAutocompleteTests.test_with_block_context_first -v
```

## Test isolation

Each test case that uses files or config subclasses `tests.base.BaseCase`. It:

- Creates a temporary directory for the test and removes it afterwards.
- Sets `CRDFORGE_CONFIG` to a temp `config.toml` so the user's real config is
  never read or written.
- Restores the `config` globals and the `emit` format globals after each test.

The end-to-end web test starts the real server with
`python3 -m crdforge_py doc --web --no-open --port <free port>` on a free local
port and stops it when the test class finishes. It needs no network access and
no open browser.

The TUI tests drive `App.on_key()` directly with the key names from
`crdforge_py/keys.py`. They do not need a TTY. The terminal screen layer is
covered with a stub screen in `tests/test_render_term.py`.

No test makes network requests, changes the user's home directory, or writes
to the repository tree.

## Adding tests

- Add a module under `tests/` named `test_<topic>.py`.
- Subclass `BaseCase` from `tests/base.py` when the test needs temp files,
  config isolation, or App helpers (`new_app`, `press`, `row_index`,
  `select_row`, `write`, `read`).
- Test pure functions directly. For behavior, drive `App.on_key()` with the
  real key constants so screen routing and modal logic are also tested.
- Use `unittest.mock` for clipboard access, editors, and subprocess calls that
  must not run.
- Keep end-to-end tests under the `test_e2e_` prefix so the e2e-only command
  stays accurate.
- When you add a file or layer, update the table in this page and the in-app
  "Running the tests" page in `crdforge_py/docpages.py`.

## Manual terminal check

The automated suite cannot check visual layout or real terminal key input.
For changes to drawing or terminal handling, still run the app in a real
terminal and check the affected screen:

```sh
crdforge
crdforge edit <file.yaml>
crdforge edit chart <chart-dir>
```

The legacy manual script pattern is still useful for quick one-off probes:

```sh
PYTHONPATH=. python3 - <<'EOF'
from crdforge_py import app, schema
a = app.App()
a.crd = schema.load_crd("cluster")
a.values = {"metadata": {"name": "db"}}
a.rebuild_rows()
a.on_key("g")
print(a.gen.path_input)
EOF
```
