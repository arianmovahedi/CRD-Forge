"""Namespace requests and provisioning for team workspaces.

A request is reviewed, then provisioned by writing a Namespace and a linked
ResourceQuota manifest into the team workspace. If the caller asks, the
manifest is also applied with kubectl. The ResourceQuota uses the team quota
values (or explicit request values) and carries the team label.
"""
from __future__ import annotations

import re
import time

import yaml
from sqlalchemy import select

from . import (approvals, audit, cluster, db, permissions, teamquota,
               workspaces)
from .models import NamespaceRequest

_NAME_RE = re.compile(r"^[a-z0-9]([-a-z0-9]*[a-z0-9])?$")
STATUSES = ("pending", "approved", "rejected", "provisioned")


def _row(row):
    if row is None:
        return None
    return {
        "id": row.id, "group": row.group_name, "namespace": row.namespace,
        "cluster": row.cluster, "cpu": row.cpu, "memory": row.memory,
        "storage": row.storage, "reason": row.reason, "status": row.status,
        "requester": row.requester, "reviewer": row.reviewer, "note": row.note,
        "manifest": row.manifest, "manifest_path": row.manifest_path,
        "created_at": row.created_at, "updated_at": row.updated_at,
    }


def _group_key(name, path=None, config=None):
    info = workspaces.get_group(name, path=path, config=config)
    if info is None:
        raise ValueError(f"group not found: {name}")
    return info


def _validate_namespace(namespace):
    name = str(namespace or "").strip().lower()
    if not name or len(name) > 63 or not _NAME_RE.match(name):
        raise ValueError(
            "namespace must be a DNS label: lowercase letters, digits, and hyphens")
    return name


def build_manifest(group, namespace, cluster_name="", requester="",
                   cpu="", memory="", storage="", path=None, config=None):
    """Return YAML for one Namespace and its linked ResourceQuota."""
    info = _group_key(group, path=path, config=config)
    key = info["name"]
    namespace = _validate_namespace(namespace)
    namespace_doc = {
        "apiVersion": "v1",
        "kind": "Namespace",
        "metadata": {
            "name": namespace,
            "labels": {"crdforge.io/team": key,
                       "app.kubernetes.io/managed-by": "crdforge"},
            "annotations": {
                "crdforge.io/requester": str(requester or ""),
                "crdforge.io/cluster": str(cluster_name or ""),
            },
        },
    }
    quota_doc = teamquota.resource_quota_doc(
        key, namespace, cpu=cpu, memory=memory, storage=storage,
        path=path, config=config)
    return yaml.safe_dump_all([namespace_doc, quota_doc], sort_keys=False)


def _active_namespace_count(group_key, path=None, config=None, exclude_id=None):
    with db.session_scope(path=path, config=config) as session:
        rows = session.scalars(select(NamespaceRequest)).all()
        names = set()
        for row in rows:
            if row.group_name != group_key or row.id == exclude_id:
                continue
            if row.status in ("pending", "approved", "provisioned"):
                names.add((row.cluster or "", row.namespace))
        return len(names)


def request_namespace(group, namespace, cluster_name="", requester="",
                      reason="", cpu="", memory="", storage="",
                      path=None, config=None, actor="cli", check_permission=True):
    """Submit a namespace request for one team group."""
    info = _group_key(group, path=path, config=config)
    key = info["name"]
    namespace = _validate_namespace(namespace)
    cluster_text = str(cluster_name or "").strip()
    requester_name = str(requester or actor or "").strip()
    if check_permission and requester_name and requester_name != "cli":
        try:
            permissions.require(requester_name, cluster=cluster_text or None,
                                namespace=namespace, access="write",
                                path=path, config=config)
        except PermissionError as exc:
            raise ValueError(str(exc))
    with db.session_scope(path=path, config=config) as session:
        existing_rows = session.scalars(select(NamespaceRequest)).all()
        for row in existing_rows:
            if (row.group_name == key and row.namespace == namespace
                    and (row.cluster or "") == cluster_text
                    and row.status in ("pending", "approved", "provisioned")):
                raise ValueError(
                    f"namespace request already active: {namespace}")
    limits = teamquota.get_quota(key, path=path, config=config) or {}
    ns_limit = int(limits.get("namespaces") or 0)
    if ns_limit > 0 and _active_namespace_count(key, path=path, config=config) >= ns_limit:
        raise ValueError(f"team {key} namespace quota is full ({ns_limit})")
    for label, value in (("cpu", cpu), ("memory", memory), ("storage", storage)):
        if str(value or "").strip():
            from . import quota as quotamod
            if quotamod.parse_quantity(value) is None:
                raise ValueError(f"invalid {label} quantity: {value}")
    req_id = db.new_id("nsreq")
    now = time.time()
    with db.session_scope(path=path, config=config) as session:
        session.add(NamespaceRequest(
            id=req_id, group_name=key, namespace=namespace,
            cluster=cluster_text, cpu=str(cpu or "").strip(),
            memory=str(memory or "").strip(), storage=str(storage or "").strip(),
            reason=str(reason or ""), status="pending",
            requester=requester_name, reviewer="", note="",
            manifest="", manifest_path="", created_at=now, updated_at=now))
    audit.log("namespace.request", f"{key}/{namespace}",
              f"cluster={cluster_text} {reason}".strip(), actor=actor,
              path=path, config=config)
    return get_request(req_id, path=path, config=config)


def get_request(req_id, path=None, config=None):
    with db.session_scope(path=path, config=config) as session:
        return _row(session.get(NamespaceRequest, str(req_id)))


def list_requests(status=None, group=None, path=None, config=None):
    with db.session_scope(path=path, config=config) as session:
        query = select(NamespaceRequest).order_by(
            NamespaceRequest.created_at.desc())
        if status:
            query = query.where(NamespaceRequest.status == str(status))
        if group:
            query = query.where(NamespaceRequest.group_name ==
                                workspaces._key(group, "group"))
        return [_row(r) for r in session.scalars(query).all()]


def approve_request(req_id, reviewer="", note="", path=None, config=None,
                    actor="cli"):
    """Approve a pending namespace request."""
    reviewer_name = str(reviewer or actor or "cli").strip()
    with db.session_scope(path=path, config=config) as session:
        row = session.get(NamespaceRequest, str(req_id))
        if row is None:
            raise ValueError(f"namespace request not found: {req_id}")
        if row.status != "pending":
            raise ValueError(f"namespace request is {row.status}")
        if (approvals.separation_of_duties(config)
                and row.requester.lower() == reviewer_name.lower()
                and row.requester.lower() not in ("", "cli", "admin-panel")
                and reviewer_name.lower() != "admin-panel"):
            raise ValueError(
                "separation of duties: the requester cannot approve their own request")
        row.status = "approved"
        row.reviewer = reviewer_name
        row.note = str(note or "")
        row.updated_at = time.time()
        target = f"{row.group_name}/{row.namespace}"
    audit.log("namespace.approve", target, str(note or ""),
              actor=actor, path=path, config=config)
    return get_request(req_id, path=path, config=config)


def reject_request(req_id, reviewer="", note="", path=None, config=None,
                   actor="cli"):
    reviewer_name = str(reviewer or actor or "cli").strip()
    with db.session_scope(path=path, config=config) as session:
        row = session.get(NamespaceRequest, str(req_id))
        if row is None:
            raise ValueError(f"namespace request not found: {req_id}")
        if row.status != "pending":
            raise ValueError(f"namespace request is {row.status}")
        row.status = "rejected"
        row.reviewer = reviewer_name
        row.note = str(note or "")
        row.updated_at = time.time()
        target = f"{row.group_name}/{row.namespace}"
    audit.log("namespace.reject", target, str(note or ""),
              actor=actor, path=path, config=config)
    return get_request(req_id, path=path, config=config)


def provision_request(req_id, context=None, apply=False, path=None,
                      config=None, actor="cli"):
    """Write the namespace and ResourceQuota manifest. Optionally apply it."""
    with db.session_scope(path=path, config=config) as session:
        row = session.get(NamespaceRequest, str(req_id))
        if row is None:
            raise ValueError(f"namespace request not found: {req_id}")
        if row.status not in ("approved", "provisioned"):
            raise ValueError("namespace request must be approved before provisioning")
        req = _row(row)
    manifest = build_manifest(
        req["group"], req["namespace"],
        cluster_name=req["cluster"], requester=req["requester"],
        cpu=req["cpu"], memory=req["memory"], storage=req["storage"],
        path=path, config=config)
    filename = f"namespace-{req['namespace']}.yaml"
    saved = workspaces.save_group_file(req["group"], filename, manifest,
                                       path=path, config=config)
    applied = None
    apply_error = None
    if apply:
        use_context = context if context is not None else (req["cluster"] or None)
        result = cluster.apply_manifest(use_context, saved)
        applied = bool(getattr(result, "ok", False))
        apply_error = getattr(result, "err", "") or None
        if not applied:
            raise ValueError("kubectl apply failed: " + (apply_error or "unknown error"))
    now = time.time()
    with db.session_scope(path=path, config=config) as session:
        row = session.get(NamespaceRequest, str(req_id))
        row.status = "provisioned"
        row.manifest = manifest
        row.manifest_path = saved
        row.updated_at = now
    audit.log("namespace.provision", f"{req['group']}/{req['namespace']}",
              saved, actor=actor, path=path, config=config)
    result = get_request(req_id, path=path, config=config)
    result["applied"] = applied
    return result


def format_request(row):
    return (f"{row['id']}  {row['status']:<12} {row['group']}/{row['namespace']}"
            f"  cluster={row['cluster'] or '-'}  requester={row['requester'] or '-'}")
