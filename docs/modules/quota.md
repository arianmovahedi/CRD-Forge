# `quota.py`

Parse Kubernetes ResourceQuota usage and build display rows.

## Functions

- `parse_quantity(text)` — parse CPU millicores, memory/storage units (`Ki`,
  `Mi`, `Gi`, and others), and plain counts into a float.
- `percent(used, hard)` — return the used/hard percent as an integer, or
  `None` when the values cannot be compared.
- `level(pct)` — `ok` below 80%, `warn` from 80% to 99%, `full` at 100% or
  more, and `unknown` when there is no percent.
- `row_from_quota(item)` — turn one ResourceQuota JSON object into a row with
  namespace, name, resource entries, worst percent, and level.
- `rows_from_items(items)` — build and sort rows for a list.

## Related

`cluster.quota_overview` reads `resourcequota` objects with one kubectl call.
Open **Cluster → Quotas** (shortcut `Q`).
