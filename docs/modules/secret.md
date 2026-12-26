# `secret.py`

Secret type guidance, base64 data helper, type-specific keys, and the decoded
Secret view.

## Data and functions

- `SECRET_TYPES` — known Secret types with description, required and optional
  keys, per-key help, and an extra tip. `TYPE_ORDER` lists them in picker
  order.
- `TYPE_KEYS` — required keys per Secret type, for example
  `.dockerconfigjson` for `kubernetes.io/dockerconfigjson` and `tls.crt` /
  `tls.key` for `kubernetes.io/tls`.
- `type_options()`, `type_info(secret_type)`, `type_description(secret_type)`,
  `type_hint(secret_type)`, `type_keys(secret_type)` — read type details.
- `key_suggestions(secret_type)`, `key_help(secret_type, key)` — list keys to
  suggest and describe each key.
- `field_hint(path)` — for a CRD field that references a Secret, name the type
  to create (TLS, image pull, SSH, basic auth, or `Opaque`).
- `ensure_type_keys(values, secret_type=None, previous=None)` — add missing
  required keys to both `data` and `stringData` without overwriting existing
  entries. With `previous`, empty keys of the old type are removed.
- `encode_entries(text)` — parse `key=value` / `key=@file` lines into base64.
- `merge_into_secret(values, entries)` — merge into `.data`.
- `decode_secret(values)` — list decoded entries from `data` and `stringData`,
  add missing required type keys as `missing` entries, and include the type
  description, optional keys, and per-entry help.

## Related

The Secret browser header shows the current type and required keys. The
`type` field opens a picker with type details; `.data` and `.stringData`
suggest the type keys. The base64 helper opens with `k`; the decoded view
opens with `V`.
