# `copyformats.py`

Build copyable text for a manifest in formats other than plain YAML.

## Formats

`FORMATS` lists the picker rows in this order:

- `yaml` — clean YAML.
- `redacted` — YAML with Secret values masked by `redact.py`.
- `kubectl` — `kubectl apply -f -` heredoc. It adds `--context` when a context
  is given.
- `kustomize` — a `kustomization.yaml` that points to the manifest file. It
  adds `namespace` when all documents share one namespace.
- `argocd` — an Argo CD `Application` with a placeholder `repoURL`.

## Functions

- `build(fmt, docs, path=None, context=None, name=None, namespace=None)` —
  return the text or raise `ValueError` for an unknown format.
- `kubectl_commands(docs, context=None)` — heredoc text.
- `kustomization(docs, path=None)` — kustomization YAML.
- `argocd_application(docs, path=None, name=None, namespace=None)` — Argo CD
  Application YAML.

## Related

Press `Y` in the browser or on Generate in `app.py`. The picker is an
`EnumModal` with the `copy_format` flag.
