"""Offline manifest schema check against the bundled CRD schemas."""
from __future__ import annotations

import yaml

from . import schema


def _entry_for(api_version, kind):
    for b in schema.BUNDLED:
        if b.api_version == api_version and b.label == kind:
            return b
    return None


def _check_children(children, value, path, errors, warnings, seen):
    if not isinstance(value, dict):
        errors.append(f"{path or 'document'}: expected a mapping")
        return
    known = {c.name for c in children}
    for c in children:
        present = c.name in value and value[c.name] is not None
        if c.required and not present:
            errors.append(f"{path or 'document'}: missing required field '{c.name}'")
        if present:
            _check_kind(c.kind, value[c.name],
                        f"{path}.{c.name}" if path else c.name, errors, warnings, seen)
    for key in value:
        if key in known:
            continue
        if key in seen:
            continue
        warnings.append(f"{path}: unknown field '{key}'" if path
                        else f"unknown field '{key}'")


def _quantity_ok(v):
    return isinstance(v, (str, int)) and not isinstance(v, bool)


def _check_kind(kind, value, path, errors, warnings, seen):
    ty = kind.ty
    if value is None:
        return
    if ty == "object":
        children = kind.object_children() or []
        if not isinstance(value, dict):
            errors.append(f"{path}: expected an object")
            return
        known = {c.name for c in children}
        for c in children:
            present = c.name in value and value[c.name] is not None
            if c.required and not present:
                errors.append(f"{path}: missing required field '{c.name}'")
            if present:
                _check_kind(c.kind, value[c.name], f"{path}.{c.name}",
                            errors, warnings, seen)
        for key in value:
            if key not in known:
                warnings.append(f"{path}: unknown field '{key}'")
        return
    if ty == "array":
        if not isinstance(value, list):
            errors.append(f"{path}: expected a list")
            return
        item = kind.item
        if item is None:
            return
        for i, v in enumerate(value):
            _check_kind(item, v, f"{path}[{i}]", errors, warnings, seen)
        return
    if ty == "map":
        if not isinstance(value, dict):
            errors.append(f"{path}: expected a map")
            return
        vk = kind.value
        if vk is not None:
            for k, v in value.items():
                _check_kind(vk, v, f"{path}.{k}", errors, warnings, seen)
        return
    if ty == "freeform":
        return
    if ty == "str":
        if not isinstance(value, str):
            errors.append(f"{path}: expected a string")
        return
    if ty == "int":
        if not isinstance(value, int) or isinstance(value, bool):
            errors.append(f"{path}: expected an integer")
        return
    if ty == "number":
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            errors.append(f"{path}: expected a number")
        return
    if ty == "bool":
        if not isinstance(value, bool):
            errors.append(f"{path}: expected a boolean")
        return
    if ty == "quantity":
        if not _quantity_ok(value):
            errors.append(f"{path}: expected an integer or quantity string")
        return
    if ty == "enum":
        if kind.values and value not in kind.values:
            allowed = ", ".join(str(x) for x in kind.values)
            errors.append(f"{path}: '{value}' is not one of: {allowed}")
        return


def check_text(text):
    """Validate a YAML manifest string offline.

    Returns ``{'ok', 'errors', 'warnings', 'docs', 'unknown_kinds'}``.
    Unknown kinds are warnings so manifests for CRDs outside the bundle can
    still be applied; type, required and enum problems are errors.
    """
    errors = []
    warnings = []
    docs = []
    unknown = []
    try:
        loaded = list(yaml.safe_load_all(text or ""))
    except yaml.YAMLError as exc:
        return {"ok": False, "errors": [f"invalid YAML: {exc}"], "warnings": [],
                "docs": [], "unknown_kinds": []}
    seen = set()
    for n, doc in enumerate(loaded, 1):
        if doc is None:
            continue
        if not isinstance(doc, dict):
            errors.append(f"document {n}: expected a YAML mapping")
            continue
        api = doc.get("apiVersion") if isinstance(doc.get("apiVersion"), str) else ""
        kind = doc.get("kind") if isinstance(doc.get("kind"), str) else ""
        if not api or not kind:
            errors.append(f"document {n}: missing apiVersion or kind")
            continue
        name = ""
        meta = doc.get("metadata")
        if isinstance(meta, dict) and isinstance(meta.get("name"), str):
            name = meta["name"]
        label = f"{kind}/{name}" if name else kind
        docs.append({"apiVersion": api, "kind": kind, "name": name})
        entry = _entry_for(api, kind)
        if entry is None:
            unknown.append(f"{kind} ({api})")
            warnings.append(f"document {n} ({label}): unknown kind — schema not bundled, skipped")
            continue
        try:
            crd = schema.load_crd(entry.key)
        except Exception as exc:
            warnings.append(f"document {n} ({label}): schema could not load: {exc}")
            continue
        values = {k: v for k, v in doc.items()
                  if k not in ("apiVersion", "kind", "status")}
        before = len(errors)
        _check_kind(crd.root.kind, values, label, errors, warnings, seen)
        _ = before
    if not docs and not errors:
        errors.append("the manifest contains no YAML documents")
    return {"ok": not errors, "errors": errors, "warnings": warnings,
            "docs": docs, "unknown_kinds": unknown}
