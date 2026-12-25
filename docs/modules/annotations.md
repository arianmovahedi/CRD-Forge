# `annotations.py`

Curated annotation and label catalog for bundled CRDs.

- `for_crd(crd)` and `for_api_kind(api_version, kind)` — annotations for a CRD:
  general Argo CD/Helm/Velero/Kubernetes annotations, group annotations, and
  kind annotations.
- `labels_for_crd(crd)` — Kubernetes label suggestions (`app.kubernetes.io/*`,
  Pod Security Admission, topology, RBAC aggregation, environment labels).
- `catalog()` — flat list used by docs and tests.

The Browser annotation and label maps use this catalog for key and value
suggestions. Python plugins and profiles are separate modules.
