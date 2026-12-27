# crdforge documentation

This folder documents the Python version of `crdforge`. The repository is
self-contained: the package, docs, and Docker files all live at the root.

## Guides

| Document | What it covers |
| --- | --- |
| [Installation](installation.md) | Requirements, install, run from source, reinstall, verify |
| [Usage](usage.md) | CLI commands, TUI screens, key bindings, docs commands, workflows |
| [Features](features.md) | Every feature and how it works in the UI and docs site |
| [Architecture](architecture.md) | Layers, state, data flow, screen flow, docs server |
| [Configuration](configuration.md) | `config.toml` location, keys, defaults, validation |
| [Docker](docker.md) | Container with the TUI browser terminal, docs website, and admin panel (SQLite single-container run on port 8090) |
| [Development](development.md) | Source layout, how to change things, schema refresh, packaging |
| [Testing](testing.md) | Tracked unit and e2e tests, run commands, coverage, adding tests |

## Module reference

| Module | Role |
| --- | --- |
| [`__init__.py`](modules/__init__.md) | Package version |
| [`__main__.py`](modules/__main__.md) | `python -m crdforge_py` entry point |
| [`cli.py`](modules/cli.md) | Click command group and subcommands |
| [`config.py`](modules/config.md) | TOML configuration read/write/edit |
| [`app.py`](modules/app.md) | Central application state and behavior |
| [`schema.py`](modules/schema.md) | CRD parser and bundled registry |
| [`emit.py`](modules/emit.md) | YAML manifest emitter and validation |
| [`editors.py`](modules/editors.md) | Modal editors for field values |
| [`helm.py`](modules/helm.md) | Helm chart builder and Go-template renderer |
| [`kubectl.py`](modules/kubectl.md) | Shared CLI command-builder engine and kubectl actions |
| [`clitools.py`](modules/clitools.md) | cilium, vault, cnpg, argo, longhornctl, velero, ctr, crictl, etcdctl, and helm builder specs |
| [`cluster.py`](modules/cluster.md) | Live cluster helpers: contexts, dashboard, logs, resources, actions, events, port-forward, apply, diff |
| [`nodeconfig.py`](modules/nodeconfig.md) | Native exports for node configuration builders |
| [`security.py`](modules/security.md) | Manifest and cluster security checks |
| [`lint.py`](modules/lint.md) | Offline YAML lint helper |
| [`annotations.py`](modules/annotations.md) | Known annotations/labels and suggestions |
| [`plan.py`](modules/plan.md) | Apply plan preview and object diff |
| [`netpol.py`](modules/netpol.md) | NetworkPolicy builder |
| [`plugins.py`](modules/plugins.md) | Local plugin actions |
| [`profiles.py`](modules/profiles.md) | Shareable config profiles |
| [`report.py`](modules/report.md) | Cluster report export |
| [`secret.py`](modules/secret.md) | Secret base64 helper, type keys, decoded view |
| [`manifestlib.py`](modules/manifestlib.md) | Saved manifest library helpers |
| [`validate.py`](modules/validate.md) | Offline manifest schema check |
| [`backup.py`](modules/backup.md) | Backup archives and safe restore |
| [`history.py`](modules/history.md) | Persistent CLI command history |
| [`diagram.py`](modules/diagram.md) | Deployment view model, coloured Mermaid text, PNG writer |
| [`imagepull.py`](modules/imagepull.md) | Image puller mirrors, `ctr` pull/tag plan, script |
| [`keyhelp.py`](modules/keyhelp.md) | Contextual key-binding catalogue (F1 key help) |
| [`import.py`](modules/import.md) | Import existing manifests |
| [`refresh.py`](modules/refresh.md) | Re-download CRD schemas (maintainer) |
| [`render.py`](modules/render.md) | Draws every screen and modal |
| [`tui.py`](modules/tui.md) | Event loop and shell handoff |
| [`term.py`](modules/term.md) | Terminal screen buffer and key reader |
| [`keys.py`](modules/keys.md) | Key identifier constants |
| [`docdata.py`](modules/docdata.md) | Docs page model, Markdown rendering, page search |
| [`docpages.py`](modules/docpages.md) | Documentation page content for terminal and web |
| [`doc.py`](modules/doc.md) | Terminal documentation browser |
| [`web.py`](modules/web.md) | FastAPI docs server, JSON API, and web UI assets |
| [`registry.json` + `bundled.tar.gz`](modules/registry.md) | Bundled type index and schema data |

## In-app documentation

- `crdforge doc` opens the same pages in a two-pane terminal browser.
- `crdforge doc --web` starts the interactive web page on port 8999
  (`web_port` in config). Each page has a short animated terminal demo, written
  examples, and an interactive example where it makes sense.
