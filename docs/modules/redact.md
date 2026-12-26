# `redact.py`

Mask Secret values before you share a manifest, copy it, or export it.

## Functions

- `redact_document(doc)` — return a copy of one manifest. For `kind: Secret`,
  every non-empty value in `data` and `stringData` becomes `******`. Key names
  and `type` stay.
- `redact_documents(docs)` — apply `redact_document` to a list.
- `dump_documents(docs)` — write YAML documents with stable key order.
- `redact_text(text)` — parse multi-document YAML, mask Secrets, and return
  the YAML text. Raises `ValueError` on bad YAML.
- `redact_file(path)` — read a file and return masked YAML text.

## Related

The browser and Generate screen use this module through `copyformats.py`.
`crdforge redact FILE [--out FILE]` calls `redact_file`.
