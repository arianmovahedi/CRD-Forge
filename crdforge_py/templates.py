"""Reusable manifest templates with simple variable rendering."""
from __future__ import annotations

import re
import time

from sqlalchemy import select

from . import db
from .models import Template

_VAR = re.compile(r"\{\{\s*\.?Values\.([A-Za-z0-9_.-]+)\s*\}\}"
                  r"|\{\{\s*\.?([A-Za-z0-9_.-]+)\s*\}\}"
                  r"|\$\{([A-Za-z0-9_.-]+)\}")


def _key(value):
    text = str(value or "").strip().lower().replace(" ", "-").replace("_", "-")
    if not text or "/" in text or "\\" in text or text in (".", ".."):
        raise ValueError("invalid template name")
    return text


def _row(tpl):
    if tpl is None:
        return None
    return {
        "name": tpl.name, "description": tpl.description, "body": tpl.body,
        "group": tpl.group_name, "created_by": tpl.created_by,
        "created_at": tpl.created_at, "updated_at": tpl.updated_at,
    }


def save_template(name, body, description="", group="", username="",
                  path=None, config=None, update=False):
    key = _key(name)
    text = str(body or "")
    if not text.strip():
        raise ValueError("template body is empty")
    now = time.time()
    with db.session_scope(path=path, config=config) as session:
        tpl = session.get(Template, key)
        if tpl is not None and not update:
            raise ValueError(f"template already exists: {key}")
        if tpl is None:
            tpl = Template(name=key, created_at=now)
            session.add(tpl)
        tpl.description = str(description or "")
        tpl.body = text
        tpl.group_name = str(group or "").strip().lower().replace(" ", "_")
        tpl.created_by = str(username or "")
        tpl.updated_at = now
    return get_template(key, path=path, config=config)


def get_template(name, path=None, config=None):
    with db.session_scope(path=path, config=config) as session:
        tpl = session.get(Template, _key(name))
        return _row(tpl)


def list_templates(group=None, path=None, config=None):
    with db.session_scope(path=path, config=config) as session:
        rows = session.scalars(select(Template).order_by(Template.name)).all()
        out = [_row(r) for r in rows]
    if group is not None:
        key = str(group or "").strip().lower().replace(" ", "_")
        out = [t for t in out if not t["group"] or t["group"] == key]
    return out


def delete_template(name, path=None, config=None):
    with db.session_scope(path=path, config=config) as session:
        tpl = session.get(Template, _key(name))
        if tpl is None:
            return False
        session.delete(tpl)
        return True


def _lookup(values, key):
    if key in values:
        return values[key]
    cur = values
    for part in key.split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            return None
    return cur


def render_text(text, variables=None, strict=False):
    values = variables if isinstance(variables, dict) else {}

    def repl(match):
        key = match.group(1) or match.group(2) or match.group(3)
        found = _lookup(values, key)
        if found is None:
            if strict:
                raise ValueError(f"missing template variable: {key}")
            return match.group(0)
        return str(found)

    return _VAR.sub(repl, str(text))


def render_template(name, variables=None, path=None, config=None, strict=False):
    tpl = get_template(name, path=path, config=config)
    if tpl is None:
        raise ValueError(f"template not found: {name}")
    return render_text(tpl["body"], variables or {}, strict=strict)


def render_file(name, variables=None, out=None, path=None, config=None, strict=False):
    text = render_template(name, variables, path=path, config=config, strict=strict)
    if out:
        with open(out, "w", encoding="utf-8") as fh:
            fh.write(text)
    return text
