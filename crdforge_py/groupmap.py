"""SSO group mapping rules and automatic local group creation.

Rules map identity-provider group claims to local crdforge groups. A rule can
map one claim or a prefix wildcard such as ``team-*``. The ``sso_group_map``
config value can also add rules as ``claim=group`` pairs.
"""
from __future__ import annotations

import time

from sqlalchemy import select

from . import audit, auth, config as config_mod, db, workspaces
from .models import SsoGroupRule


def _row(row):
    if row is None:
        return None
    return {
        "id": row.id, "claim": row.claim, "group": row.group_name,
        "auto_create": bool(row.auto_create), "enabled": bool(row.enabled),
        "created_at": row.created_at, "updated_at": row.updated_at,
    }


def add_rule(claim, group_name, auto_create=False, enabled=True,
             path=None, config=None, actor="cli"):
    """Create or update one SSO group mapping rule."""
    claim_text = str(claim or "").strip()
    if not claim_text:
        raise ValueError("claim is empty")
    group_key = workspaces._key(group_name, "group")
    now = time.time()
    with db.session_scope(path=path, config=config) as session:
        rows = session.scalars(select(SsoGroupRule)).all()
        row = next((r for r in rows if r.claim == claim_text), None)
        if row is None:
            row = SsoGroupRule(
                id=db.new_id("sgm"), claim=claim_text, group_name=group_key,
                auto_create=1 if auto_create else 0,
                enabled=1 if enabled else 0, created_at=now, updated_at=now)
            session.add(row)
        else:
            row.group_name = group_key
            row.auto_create = 1 if auto_create else 0
            row.enabled = 1 if enabled else 0
            row.updated_at = now
        row_id = row.id
    audit.log("sso.group_rule.set", claim_text, group_key,
              actor=actor, path=path, config=config)
    return get_rule(row_id, path=path, config=config)


def get_rule(rule_id, path=None, config=None):
    with db.session_scope(path=path, config=config) as session:
        return _row(session.get(SsoGroupRule, str(rule_id)))


def list_rules(path=None, config=None):
    with db.session_scope(path=path, config=config) as session:
        rows = session.scalars(
            select(SsoGroupRule).order_by(SsoGroupRule.claim)).all()
        return [_row(r) for r in rows]


def remove_rule(rule_id, path=None, config=None, actor="cli"):
    with db.session_scope(path=path, config=config) as session:
        row = session.get(SsoGroupRule, str(rule_id))
        if row is None:
            return False
        claim = row.claim
        session.delete(row)
    audit.log("sso.group_rule.remove", claim, "", actor=actor,
              path=path, config=config)
    return True


def parse_config_map(text):
    """Parse ``claim=group`` lines or comma-separated pairs."""
    out = []
    for chunk in str(text or "").replace("\n", ",").split(","):
        item = chunk.strip()
        if not item:
            continue
        if "=" in item:
            claim, group = item.split("=", 1)
        elif ":" in item:
            claim, group = item.split(":", 1)
        else:
            continue
        claim = claim.strip()
        group = group.strip()
        if claim and group:
            out.append({"claim": claim, "group": group, "auto_create": False,
                        "source": "config"})
    return out


def _match_claim(claim, rule_claim):
    claim_text = str(claim or "").strip()
    pattern = str(rule_claim or "").strip()
    if not claim_text or not pattern:
        return None
    if pattern.endswith("*") and "*" not in pattern[:-1]:
        prefix = pattern[:-1]
        if claim_text.startswith(prefix):
            return claim_text[len(prefix):]
        return None
    if claim_text == pattern:
        return ""
    return None


def map_groups(claims, path=None, config=None):
    """Return the list of ``(local_group, auto_create)`` matches for claims."""
    cfg = config if isinstance(config, dict) else config_mod.load_safe()
    rules = [r for r in list_rules(path=path, config=config) if r["enabled"]]
    rules.extend(parse_config_map(cfg.get("sso_group_map")))
    out = []
    seen = set()
    for raw in claims or []:
        claim = str(raw or "").strip()
        if not claim:
            continue
        matched = False
        for rule in rules:
            suffix = _match_claim(claim, rule["claim"])
            if suffix is None:
                continue
            target = str(rule["group"])
            if "*" in target:
                target = target.replace("*", suffix)
            try:
                key = workspaces._key(target, "group")
            except ValueError:
                continue
            matched = True
            auto = bool(rule.get("auto_create")) or bool(
                cfg.get("sso_group_auto_create"))
            if key not in seen:
                seen.add(key)
                out.append((key, auto))
        if not matched:
            try:
                key = workspaces._key(claim, "group")
            except ValueError:
                continue
            auto = bool(cfg.get("sso_group_auto_create"))
            if key not in seen:
                seen.add(key)
                out.append((key, auto))
    return out


def sync_user_groups(username, claims, path=None, config=None, actor="sso"):
    """Map SSO claims, create groups when allowed, and add the user."""
    name = str(username or "").strip()
    if not name:
        return []
    added = []
    for group_key, auto_create in map_groups(claims, path=path, config=config):
        try:
            if workspaces.get_group(group_key, path=path, config=config) is None:
                if not auto_create:
                    continue
                workspaces.add_group(group_key, description="Created from SSO group claim",
                                     path=path, config=config, update=False)
                audit.log("sso.group_create", group_key, "from SSO claim",
                          actor=actor, path=path, config=config)
            workspaces.add_member(group_key, name, path=path, config=config)
            if group_key not in added:
                added.append(group_key)
        except ValueError:
            continue
    return added
