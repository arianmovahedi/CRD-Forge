# `applyops.py`

Pure helpers for apply workflows: parse manifest resources into kubectl
references, explain apply failures, and classify object readiness.

## Functions

- `pluralize(kind)`, `resource_name(kind, api_version="")` — return kubectl
  resource names such as `volumes.longhorn.io` or `configmaps`.
- `resource_from_doc(doc)`, `parse_resources_text(text)`,
  `parse_resources_file(path)` — find `kind`, `name`, `namespace`, and
  `resource` for each named document.
- `ref_label(ref)` — `Kind/name -n namespace` for display and change log rows.
- `explain_failure(text)` — return findings (`id`, `title`, `detail`, `hint`)
  for admission webhook, RBAC, quota, LimitRange, immutable field, unknown
  field, missing CRD, missing namespace, validation, Helm lock/ownership,
  conflict, and connection errors. Unknown errors get one generic finding.
- `explain_text(text, prefix="Why it failed")` and
  `with_explanation(output, prefix=...)` — format findings as a block to add
  below command output.
- `parse_conditions(obj)`, `ready_state(obj)` — read `status.conditions` and
  return `ready`, `pending`, or `deleting` with reason, message, and the full
  condition list.
- `ready_state` treats a missing condition list with no status as ready when
  the object exists. Objects with `deletionTimestamp` are `deleting`.

## Related

`cluster.py` calls these helpers from `object_ready`, `check_ready`,
`wait_ready`, and the apply/dry-run flows in `app.py`.
