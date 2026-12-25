# `validate.py`

Offline manifest schema check against the bundled CRD schemas. No cluster or
network is used.

## Functions

- `check_text(text)` — parse YAML documents and validate each one against the
  matching bundled `Directive` tree. Returns `ok`, `errors`, `warnings`, `docs`,
  and `unknown_kinds`.
- Type, required-field, enum, and YAML errors are errors. Unknown kinds and
  unknown fields are warnings so manifests for CRDs outside the bundle can still
  be applied.

## Related

Used by `app.py` on the Generate screen (`V`) and before apply. See
[`../features.md`](../features.md).
