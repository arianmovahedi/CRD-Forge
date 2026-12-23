# `import.py`

Imports existing Kubernetes manifests into editor values.

## API

### `Imported`

Dataclass with `crd_key` (registry key) and `values` (dict of fields to edit).

### `import_file(path)`

Reads UTF-8 text and calls `import_str`.

### `import_str(text)`

- Parses all YAML documents with `yaml.safe_load_all`.
- Skips empty documents.
- Requires each non-empty document to be a mapping.
- Requires string `apiVersion` and `kind`.
- Finds a matching registry entry by both API version and kind label.
- Builds `values` from all keys except `apiVersion`, `kind`, and `status`.
- Returns a list of `Imported`, one per document.

Error messages include the document number when there is more than one
document. Unsupported kinds list all supported kinds and API versions.

## Integration

`App.edit_file(path)` puts the imported documents into the editor: earlier
documents are queued in `App.staged`, and the last document becomes the current
document. `App.source_path` is set so the Generate screen writes back to the
same file.

The schema regenerates `apiVersion` and `kind` on output, so those values are
not stored. `status` is dropped because it belongs to the cluster.
