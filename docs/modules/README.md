# Module reference

Each file in `crdforge_py/` has a page here.

| Module | One-line role |
| --- | --- |
| [`__init__.py`](__init__.md) | Package docstring and `__version__`. |
| [`__main__.py`](__main__.md) | Runs the CLI for `python -m crdforge_py`. |
| [`cli.py`](cli.md) | Click command group: TUI, edit, refresh, helm init, config, doc. |
| [`config.py`](config.md) | Reads, validates, dumps, and edits `config.toml`. |
| [`app.py`](app.md) | Holds app state and handles all screen logic and keys. |
| [`schema.py`](schema.md) | Parses CRD schemas into `Directive` trees and loads bundled ones. |
| [`emit.py`](emit.md) | Writes YAML manifests and validates values. |
| [`editors.py`](editors.md) | Text, enum, and list/map modal editors. |
| [`helm.py`](helm.md) | Helm chart builder helpers and Go-template renderer. |
| [`kubectl.py`](kubectl.md) | Shared CLI command wizard engine and kubectl action definitions. |
| [`clitools.py`](clitools.md) | Tool specs and actions for cilium, vault, cnpg, argo, longhornctl, velero, ctr, crictl, etcdctl, and helm builders. |
| [`cluster.py`](cluster.md) | Live cluster helpers: contexts, dashboard, logs, resources, actions, events, port-forward, dry-run, apply, diff, helm apply, auth can-i, finalizers, readiness polling. |
| [`applyops.py`](applyops.md) | Resource refs, apply failure explanations, and Ready condition parsing. |
| [`changelog.py`](changelog.md) | Local change log of applies (`.changelog.json` next to `config.toml`). |
| [`stacks.py`](stacks.md) | Saved stacks and bundles (`.stacks.json`): ordered manifest lists applied together. |
| [`copyformats.py`](copyformats.md) | Build copy text as kubectl commands, Kustomize, Argo CD, or masked YAML. |
| [`redact.py`](redact.md) | Mask Secret `data` and `stringData` values for copy and export. |
| [`drift.py`](drift.md) | Folder drift scan: compare saved manifests with the live cluster. |
| [`quota.py`](quota.md) | ResourceQuota quantity parsing and usage rows. |
| [`impact.py`](impact.md) | Delete impact checks and dependency matchers. |
| [`doctor.py`](doctor.md) | Setup checks for `crdforge doctor`. |
| [`nodeconfig.py`](nodeconfig.md) | Native exports for node configuration builders. |
| [`security.py`](security.md) | Manifest security scan and live cluster security report. |
| [`lint.py`](lint.md) | Offline YAML lint helper (schema, style, deprecated APIs). |
| [`annotations.py`](annotations.md) | Known annotations/labels and suggestion catalog for bundled CRDs. |
| [`plan.py`](plan.md) | Apply plan preview and object diff helpers. |
| [`netpol.py`](netpol.md) | NetworkPolicy builder and YAML preview. |
| [`plugins.py`](plugins.md) | Local YAML/JSON/Python plugin action loader. |
| [`roles.py`](roles.md) | Role definitions and access checks for screens, sections, and tools. |
| [`auth.py`](auth.md) | SQLAlchemy ORM users, SHA-512 passwords, sessions, private homes, and per-user configs. |
| [`portforward.py`](portforward.md) | Tracks background port-forward processes and stops them. |
| [`services.py`](services.md) | GitOps export, git push, object uploads, secret import, registry checks, and webhook notices. |
| [`profiles.py`](profiles.md) | Shareable config profiles. |
| [`report.py`](report.md) | Cluster report export (Markdown/HTML). |
| [`secret.py`](secret.md) | Secret types and key help, field Secret hints, base64 helper, and decoded Secret view. |
| [`manifestlib.py`](manifestlib.md) | Saved manifest listing and delete. |
| [`validate.py`](validate.md) | Offline manifest schema check. |
| [`backup.py`](backup.md) | Backup archives and safe restore. |
| [`history.py`](history.md) | Persistent CLI command history. |
| [`diagram.py`](diagram.md) | Deployment model, coloured Mermaid text, and PNG writer. |
| [`imagepull.py`](imagepull.md) | Image puller plans, mirror candidates, `ctr` pull/tag commands, and script. |
| [`keyhelp.py`](keyhelp.md) | Contextual key-binding catalogue for the key help screen. |
| [`import.py`](import.md) | Imports existing YAML manifests into editor values. |
| [`refresh.py`](refresh.md) | Downloads CRD schemas for maintainers. |
| [`render.py`](render.md) | Draws every screen, modal, and preview. |
| [`tui.py`](tui.md) | Terminal event loop and shell handoff. |
| [`term.py`](term.md) | Screen buffer, ANSI output, raw key reader. |
| [`keys.py`](keys.md) | Key name constants. |
| [`docdata.py`](docdata.md) | Docs page model, Markdown-to-terminal renderer, page search. |
| [`docpages.py`](docpages.md) | All documentation page content (terminal and web). |
| [`doc.py`](doc.md) | Terminal documentation browser. |
| [`web.py`](web.md) | FastAPI docs server, JSON API, and `web/` UI assets. |
| [`registry.json` + `bundled.tar.gz`](registry.md) | Bundled type index and schema archive. |
