"""Imports an existing custom-resource manifest for editing.

Python port of src/import.rs.
"""
from __future__ import annotations

from dataclasses import dataclass

import yaml

from . import nodeconfig
from .schema import BUNDLED


@dataclass
class Imported:
    crd_key: str
    values: dict
    api_version: str = ""
    kind: str = ""


def import_file(path):
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    meta = nodeconfig.extract_metadata(text)
    if meta is not None:
        key = meta.get("key")
        if not any(b.key == key for b in BUNDLED):
            raise ValueError(f"unsupported node configuration kind: {key}")
        values = meta.get("values")
        if not isinstance(values, dict):
            raise ValueError("the crdforge metadata has no values")
        return [Imported(key, dict(values))]
    return import_str(text)


def _supported():
    return "\n  ".join(f"{b.label} ({b.api_version})" for b in BUNDLED)


def import_str(text, allow_unknown=False):
    docs = []
    try:
        loaded = list(yaml.safe_load_all(text))
    except yaml.YAMLError as e:
        raise ValueError(f"the file is not valid YAML: {e}")
    for n, doc in enumerate(loaded):
        if doc is None:
            continue
        if not isinstance(doc, dict):
            if n == 0:
                raise ValueError("the manifest is not a YAML mapping")
            raise ValueError(f"document {n + 1} of the file is not a YAML mapping")

        api_version = doc.get("apiVersion") if isinstance(doc.get("apiVersion"), str) else ""
        kind = doc.get("kind") if isinstance(doc.get("kind"), str) else ""
        if not api_version or not kind:
            if n == 0:
                raise ValueError(
                    "the manifest has no apiVersion/kind; cannot tell which resource it is"
                )
            raise ValueError(
                f"document {n + 1} of the file has no apiVersion/kind; cannot tell which resource it is"
            )

        entry = next(
            (b for b in BUNDLED if b.api_version == api_version and b.label == kind),
            None,
        )
        values = {
            k: v
            for k, v in doc.items()
            if k not in ("apiVersion", "kind", "status")
        }
        if entry is None:
            if allow_unknown:
                docs.append(Imported(
                    f"generic:{api_version}:{kind}", values,
                    api_version=api_version, kind=kind))
                continue
            supported = _supported()
            if n == 0:
                raise ValueError(
                    f"unsupported resource {kind} ({api_version}).\nSupported kinds:\n  {supported}"
                )
            raise ValueError(
                f"document {n + 1} of the file is an unsupported resource {kind} ({api_version}).\n"
                f"Supported kinds:\n  {supported}"
            )

        docs.append(Imported(entry.key, values, api_version=api_version, kind=kind))

    if not docs:
        raise ValueError("the file contains no YAML documents")
    return docs
