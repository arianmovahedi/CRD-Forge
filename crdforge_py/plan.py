"""Apply plan preview and object diff helpers."""
from __future__ import annotations


def _flatten(obj, prefix=""):
    out = {}
    if isinstance(obj, dict):
        for k, v in obj.items():
            key = f"{prefix}.{k}" if prefix else str(k)
            if isinstance(v, dict) and v:
                out.update(_flatten(v, key))
            elif isinstance(v, list):
                out[key] = v
            else:
                out[key] = v
    return out


def diff_objects(old, new):
    """Return added, changed, and removed fields between two dicts."""
    old = old if isinstance(old, dict) else {}
    new = new if isinstance(new, dict) else {}
    a, b = _flatten(old), _flatten(new)
    added, changed, removed = [], [], []
    for key in sorted(set(a) | set(b)):
        if key not in a:
            added.append({"path": key, "new": b[key]})
        elif key not in b:
            removed.append({"path": key, "old": a[key]})
        elif a[key] != b[key]:
            changed.append({"path": key, "old": a[key], "new": b[key]})
    return {"added": added, "changed": changed, "removed": removed}


def _fmt(v):
    text = str(v)
    return text if len(text) <= 80 else text[:77] + "..."


def build_plan(docs, live_lookup):
    """Build an apply plan for ``docs``.

    ``docs`` is ``[(crd, values), ...]`` or a list of dicts. ``live_lookup``
    takes ``(kind, name, namespace)`` and returns ``(live_dict, error)``.
    """
    entries = []
    for idx, pair in enumerate(docs or []):
        if isinstance(pair, tuple) and len(pair) == 2:
            crd, values = pair
            kind = getattr(crd, "kind", "") if crd is not None else ""
            values = values if isinstance(values, dict) else {}
        elif isinstance(pair, dict):
            values = pair
            kind = str(values.get("kind") or "")
        else:
            continue
        if not kind:
            kind = str(values.get("kind") or "Resource")
        meta = values.get("metadata") if isinstance(values.get("metadata"), dict) else {}
        name = str(meta.get("name") or f"doc-{idx + 1}")
        ns = str(meta.get("namespace") or "")
        live, err = live_lookup(kind, name, ns)
        entry = {"kind": kind, "name": name, "namespace": ns,
                 "action": "create", "changes": {"added": [], "changed": [], "removed": []},
                 "error": err}
        if live is not None:
            diff = diff_objects(live, values)
            entry["changes"] = diff
            if not any(diff.values()):
                entry["action"] = "no change"
            else:
                entry["action"] = "update"
        elif err:
            entry["action"] = "unknown"
        entries.append(entry)
    return entries


def plan_lines(entries):
    """Return display lines for an apply plan."""
    lines = []
    for e in entries or []:
        target = f"{e['kind']}/{e['name']}" + (f" ({e['namespace']})" if e.get("namespace") else "")
        action = str(e.get("action") or "").upper()
        if e.get("error"):
            lines.append(f"[?] {target} — could not read live object: {e['error']}")
            continue
        lines.append(f"[{action}] {target}")
        ch = e.get("changes") or {}
        for item in ch.get("added") or []:
            lines.append(f"    + {item['path']}: {_fmt(item['new'])}")
        for item in ch.get("changed") or []:
            lines.append(f"    ~ {item['path']}: {_fmt(item['old'])} → {_fmt(item['new'])}")
        for item in ch.get("removed") or []:
            lines.append(f"    - {item['path']}: {_fmt(item['old'])}")
        if e.get("action") == "no change":
            lines.append("    no field changes")
    return lines
