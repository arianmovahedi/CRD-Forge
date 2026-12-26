# `drift.py`

Compare saved manifests in a folder with the live cluster.

## Functions

- `classify(result)` — turn one `kubectl diff` result into `(status, detail)`.
  Status is `in-sync`, `changed`, `missing`, or `error`.
- `scan(context, directory)` — list manifests in `directory`, run
  `cluster.diff_manifest` for each file, and return rows plus counts. Each row
  has `name`, `path`, `status`, `detail`, and `output`.

The scan is read-only. It does not apply or change anything.

## Related

Open **Tools → Folder drift** (shortcut `g`) for the screen, or run
`crdforge drift [DIR]`.
