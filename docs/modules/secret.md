# `secret.py`

Secret helper for base64 data, type-specific required keys, and the decoded
Secret view.

## Data and functions

- `TYPE_KEYS` — required keys per Secret type, for example
  `.dockerconfigjson` for `kubernetes.io/dockerconfigjson` and `tls.crt` /
  `tls.key` for `kubernetes.io/tls`.
- `type_keys(secret_type)` — list of required keys for a type.
- `ensure_type_keys(values, secret_type=None)` — add missing required keys to
  both `data` and `stringData` without overwriting existing entries.
- `encode_entries(text)` — parse `key=value` / `key=@file` lines into base64.
- `merge_into_secret(values, entries)` — merge into `.data`.
- `decode_secret(values)` — list decoded entries from `data` and `stringData`,
  and add missing required type keys as `missing` entries.

## Related

The base64 helper opens with `k` in the Secret browser; the decoded view opens
with `V`.
