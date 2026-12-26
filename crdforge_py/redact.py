"""Mask Secret values in manifests before copy, export, or report."""
from __future__ import annotations

import copy

import yaml

MASK = "******"


def redact_document(doc):
    """Return a copy of one manifest with Secret values masked.

    The Secret ``type`` and the key names stay visible.  Values in
    ``data`` and ``stringData`` become ``******``.
    """
    if not isinstance(doc, dict):
        return copy.deepcopy(doc)
    out = copy.deepcopy(doc)
    if str(out.get("kind") or "") != "Secret":
        return out
    for field in ("data", "stringData"):
        values = out.get(field)
        if isinstance(values, dict):
            out[field] = {
                str(k): (MASK if v not in (None, "") else v)
                for k, v in values.items()
            }
    return out


def redact_documents(docs):
    return [redact_document(doc) for doc in (docs or [])]


def dump_documents(docs):
    docs = [d for d in (docs or []) if d is not None]
    if not docs:
        return ""
    return yaml.safe_dump_all(docs, sort_keys=False, default_flow_style=False)


def redact_text(text):
    """Redact every Secret document in multi-document YAML text.

    Raises ``ValueError`` when the text is not valid YAML.
    """
    try:
        docs = list(yaml.safe_load_all(text or ""))
    except yaml.YAMLError as exc:
        raise ValueError(f"could not parse YAML: {exc}") from exc
    return dump_documents(redact_documents(docs))


def redact_file(path):
    """Read a manifest file and return its redacted YAML text."""
    try:
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
    except OSError as exc:
        raise ValueError(str(exc)) from exc
    return redact_text(text)
