"""Separate monitoring admin panel with its own port and root token."""
from __future__ import annotations

import os
from typing import Optional

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse
from pydantic import BaseModel
from sqlalchemy import func, select

from . import (admin_token, api_tokens, approvals, audit, auth, config as config_mod,
               dashboard, db, groupmap, mfa, metrics, namespaces, openapi_page,
               permissions, presets, roles, search as search_mod, teamquota,
               templates as templates_mod, versions, workspaces)
from .models import (ApiToken, ApplyVersion, AuditLog, ChangeRequest,
                     ManifestNote, NamespaceRequest, TeamQuota, Template,
                     UserConfig)

app = FastAPI(title="crdforge admin panel", docs_url=None, redoc_url=None)
COOKIE = "crdforge_admin"


@app.middleware("http")
async def _count_request(request: Request, call_next):
    response = await call_next(request)
    try:
        metrics.inc_http("admin", request.method, response.status_code)
    except Exception:
        pass
    return response


def _request_token(request):
    if request is None:
        return ""
    headers = getattr(request, "headers", {}) or {}
    token = (headers.get("x-root-key") or headers.get("X-Root-Key") or "").strip()
    if not token:
        auth_header = str(headers.get("authorization") or "").strip()
        if auth_header.lower().startswith("bearer "):
            token = auth_header[7:].strip()
    if not token:
        token = str((getattr(request, "query_params", {}) or {}).get("token") or "").strip()
    if not token and hasattr(request, "cookies"):
        token = str(request.cookies.get(COOKIE) or "").strip()
    return token


def _authorized(request):
    token = _request_token(request)
    if not token:
        return False
    if admin_token.verify_token(token):
        return True
    if admin_token.session_valid(token):
        return True
    if token.startswith("crdforge-api-"):
        info = api_tokens.verify_token(token, scope="admin")
        if info is not None:
            return True
    return False


def _deny():
    return JSONResponse({"error": "admin root token required"}, status_code=401)


def _count_for(session, model, *filters):
    query = select(func.count()).select_from(model)
    for condition in filters:
        query = query.where(condition)
    return int(session.scalar(query) or 0)


def _user_items():
    rows = auth.list_users()
    out = []
    with db.session_scope() as session:
        for user in rows:
            username = user["username"]
            notes = _count_for(session, ManifestNote, ManifestNote.author == username)
            templates = _count_for(session, Template, Template.created_by == username)
            approvals_count = _count_for(
                session, ChangeRequest, ChangeRequest.requester == username)
            tokens = _count_for(
                session, ApiToken, ApiToken.username == username,
                ApiToken.revoked_at == 0)
            config_row = session.get(UserConfig, username)
            groups = [g["name"] for g in workspaces.user_groups(username)]
            home = str(user.get("home") or "")
            files = 0
            if home and os.path.isdir(home):
                try:
                    files = sum(1 for name in os.listdir(home)
                                if os.path.isfile(os.path.join(home, name)))
                except OSError:
                    files = 0
            out.append({
                "username": username, "role": user["role"], "address": user["address"],
                "disabled": bool(user.get("disabled")), "home": home,
                "groups": groups, "group_count": len(groups),
                "notes": notes, "templates": templates, "approvals": approvals_count,
                "tokens": tokens, "files": files, "has_config": config_row is not None,
                "items": notes + templates + approvals_count + files,
                "created_at": user["created_at"], "updated_at": user["updated_at"],
            })
    return out


def overview_data():
    try:
        presets.load_into_roles()
    except Exception:
        pass
    users = _user_items()
    groups = workspaces.group_item_counts()
    with db.session_scope() as session:
        templates = _count_for(session, Template)
        approvals_count = _count_for(session, ChangeRequest)
        pending = _count_for(session, ChangeRequest, ChangeRequest.status == "pending")
        notes = _count_for(session, ManifestNote)
        configs = _count_for(session, UserConfig)
        audit_count = _count_for(session, AuditLog)
        tokens_count = _count_for(session, ApiToken, ApiToken.revoked_at == 0)
        quotas_count = _count_for(session, TeamQuota)
        versions_count = _count_for(session, ApplyVersion)
        namespace_requests = _count_for(session, NamespaceRequest)
        namespace_pending = _count_for(
            session, NamespaceRequest, NamespaceRequest.status == "pending")
    backups = []
    backup_dir = str(config_mod.load_safe().get("backup_dir") or "")
    if backup_dir and os.path.isdir(backup_dir):
        backups = sorted(os.listdir(backup_dir))[-10:]
    return {
        "totals": {
            "users": len(users),
            "users_disabled": sum(1 for u in users if u.get("disabled")),
            "groups": len(groups), "templates": templates,
            "approvals": approvals_count, "approvals_pending": pending, "notes": notes,
            "user_configs": configs, "audit_entries": audit_count,
            "role_presets": len(presets.list_presets()),
            "api_tokens": tokens_count, "team_quotas": quotas_count,
            "apply_versions": versions_count, "backups": len(backups),
            "namespace_requests": namespace_requests,
            "namespace_pending": namespace_pending,
        },
        "users": users, "groups": groups,
        "roles": [{"key": key, "label": label} for key, label, _desc in roles.options()],
        "recent_audit": audit.list_entries(limit=30),
        "backups": backups,
    }


class TokenBody(BaseModel):
    token: str = ""


@app.get("/healthz")
def healthz():
    payload = metrics.health("admin")
    if not payload.get("ok"):
        return JSONResponse(payload, status_code=503)
    return payload


@app.get("/metrics")
def prom_metrics(request: Request = None):
    return PlainTextResponse(metrics.render("admin"),
                             media_type="text/plain; version=0.0.4; charset=utf-8")


@app.post("/api/login")
async def api_login(request: Request):
    token = ""
    try:
        data = await request.json()
        if isinstance(data, dict):
            token = str(data.get("token") or "").strip()
    except Exception:
        body = (await request.body()).decode("utf-8", "replace")
        token = body.strip()
    if not admin_token.verify_token(token):
        return JSONResponse({"error": "invalid root token"}, status_code=401)
    session = admin_token.create_session()
    response = JSONResponse({"ok": True})
    response.set_cookie(COOKIE, session, httponly=True, samesite="lax")
    return response


@app.post("/api/logout")
def api_logout(request: Request):
    token = str(request.cookies.get(COOKIE) or "") if hasattr(request, "cookies") else ""
    admin_token.delete_session(token)
    response = JSONResponse({"ok": True})
    response.delete_cookie(COOKIE)
    return response


@app.get("/api/overview")
def api_overview(request: Request):
    if not _authorized(request):
        return _deny()
    return JSONResponse(overview_data())


class AdminUserBody(BaseModel):
    username: str
    password: str = ""
    role: str = "developer"
    address: str = ""
    groups: list[str] = []
    disabled: bool = False


@app.get("/api/users")
def api_users(request: Request):
    if not _authorized(request):
        return _deny()
    return JSONResponse({"users": _user_items()})


@app.post("/api/users")
def api_create_user(body: AdminUserBody, request: Request):
    if not _authorized(request):
        return _deny()
    username = str(body.username or "").strip()
    if not username:
        return JSONResponse({"error": "username is empty"}, status_code=400)
    if not body.password:
        return JSONResponse({"error": "password is empty"}, status_code=400)
    groups = [str(g or "").strip() for g in (body.groups or []) if str(g or "").strip()]
    for group in groups:
        if workspaces.get_group(group) is None:
            return JSONResponse({"error": f"group not found: {group}"}, status_code=400)
    try:
        user = auth.add_user(username, body.password, role=body.role,
                             address=body.address)
        if body.disabled:
            auth.set_disabled(username, True, actor="admin-panel")
        for group in groups:
            workspaces.add_member(group, username)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    try:
        audit.log("admin.user.create", username, f"role={user['role']}", actor="admin-panel")
    except Exception:
        pass
    return JSONResponse({"ok": True, "user": auth.get_user(username)})


@app.put("/api/users/{username}")
def api_update_user(username: str, body: dict, request: Request):
    if not _authorized(request):
        return _deny()
    if auth.get_user(username) is None:
        return JSONResponse({"error": "user not found"}, status_code=404)
    data = body if isinstance(body, dict) else {}
    group_keys = None
    if "groups" in data:
        group_keys = []
        for raw in data.get("groups") or []:
            try:
                info = workspaces.get_group(str(raw or "").strip())
            except ValueError as exc:
                return JSONResponse({"error": str(exc)}, status_code=400)
            if info is None:
                return JSONResponse({"error": f"group not found: {raw}"}, status_code=400)
            group_keys.append(info["name"])
    try:
        if data.get("password"):
            auth.set_password(username, str(data.get("password")), actor="admin-panel")
        if data.get("role"):
            auth.set_role(username, str(data.get("role")), actor="admin-panel")
        if "address" in data:
            auth.set_address(username, str(data.get("address") or ""), actor="admin-panel")
        if "disabled" in data:
            auth.set_disabled(username, bool(data.get("disabled")), actor="admin-panel")
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    if group_keys is not None:
        current = {g["name"] for g in workspaces.user_groups(username)}
        for old in current - set(group_keys):
            workspaces.remove_member(old, username)
        for key in group_keys:
            if key not in current:
                workspaces.add_member(key, username)
    try:
        audit.log("admin.user.update", username, f"role={data.get('role', '')}", actor="admin-panel")
    except Exception:
        pass
    return JSONResponse({"ok": True, "user": auth.get_user(username)})


@app.post("/api/users/{username}/password")
def api_set_user_password(username: str, body: dict, request: Request):
    if not _authorized(request):
        return _deny()
    password = str((body or {}).get("password") or "")
    if not password:
        return JSONResponse({"error": "password is empty"}, status_code=400)
    if not auth.set_password(username, password, actor="admin-panel"):
        return JSONResponse({"error": "user not found"}, status_code=404)
    return JSONResponse({"ok": True})


@app.post("/api/users/{username}/role")
def api_set_user_role(username: str, body: dict, request: Request):
    if not _authorized(request):
        return _deny()
    role = str((body or {}).get("role") or "")
    try:
        ok = auth.set_role(username, role, actor="admin-panel")
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    if not ok:
        return JSONResponse({"error": "user not found"}, status_code=404)
    return JSONResponse({"ok": True})


@app.post("/api/users/{username}/disable")
def api_disable_user(username: str, request: Request):
    if not _authorized(request):
        return _deny()
    if not auth.set_disabled(username, True, actor="admin-panel"):
        return JSONResponse({"error": "user not found"}, status_code=404)
    return JSONResponse({"ok": True})


@app.post("/api/users/{username}/enable")
def api_enable_user(username: str, request: Request):
    if not _authorized(request):
        return _deny()
    if not auth.set_disabled(username, False, actor="admin-panel"):
        return JSONResponse({"error": "user not found"}, status_code=404)
    return JSONResponse({"ok": True})


@app.post("/api/users/{username}/workspace")
def api_user_workspace(username: str, body: dict, request: Request):
    if not _authorized(request):
        return _deny()
    path = str((body or {}).get("path") or (body or {}).get("workspace") or "").strip()
    try:
        target = auth.reassign_workspace(username, path, actor="admin-panel")
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    return JSONResponse({"ok": True, "username": username, "home": target})


class BulkBody(BaseModel):
    action: str
    usernames: list[str] = []
    groups: list[str] = []
    from_group: str = ""
    to_group: str = ""
    workspace: str = ""


def bulk_action(action, usernames=None, groups=None, from_group="", to_group="",
                workspace="", actor="admin-panel"):
    """Run one bulk user action. Return a list of result rows."""
    action = str(action or "").strip().lower()
    names = [str(u or "").strip() for u in (usernames or []) if str(u or "").strip()]
    group_names = [str(g or "").strip() for g in (groups or []) if str(g or "").strip()]
    if action in ("disable", "enable"):
        if not names:
            raise ValueError("no usernames given")
        return auth.set_disabled_many(names, disabled=(action == "disable"), actor=actor)
    if action in ("add_groups", "remove_groups", "set_groups", "move_group",
                  "reassign_workspace"):
        for group in group_names:
            if workspaces.get_group(group) is None:
                raise ValueError(f"group not found: {group}")
    if action in ("add_groups", "remove_groups", "set_groups"):
        if not names:
            raise ValueError("no usernames given")
        if not group_names:
            raise ValueError("no groups given")
        results = []
        for username in names:
            if auth.get_user(username) is None:
                results.append({"username": username, "ok": False, "error": "user not found"})
                continue
            try:
                if action == "set_groups":
                    for old in workspaces.user_groups(username):
                        workspaces.remove_member(old["name"], username)
                    for group in group_names:
                        workspaces.add_member(group, username)
                elif action == "add_groups":
                    for group in group_names:
                        workspaces.add_member(group, username)
                else:
                    for group in group_names:
                        workspaces.remove_member(group, username)
                results.append({"username": username, "ok": True, "error": ""})
            except ValueError as exc:
                results.append({"username": username, "ok": False, "error": str(exc)})
        audit.log(f"admin.users.bulk.{action}", ",".join(names), ",".join(group_names),
                  actor=actor)
        return results
    if action == "move_group":
        if not from_group or not to_group:
            raise ValueError("from_group and to_group are required")
        if workspaces.get_group(from_group) is None:
            raise ValueError(f"group not found: {from_group}")
        if workspaces.get_group(to_group) is None:
            raise ValueError(f"group not found: {to_group}")
        results = workspaces.move_users(from_group, to_group, names or None)
        audit.log("admin.users.bulk.move_group", f"{from_group}->{to_group}",
                  ",".join(r["username"] for r in results if r.get("ok")), actor=actor)
        return results
    if action == "reassign_workspace":
        if not names:
            raise ValueError("no usernames given")
        base = str(workspace or "").strip()
        if not base:
            raise ValueError("workspace path is empty")
        results = []
        for username in names:
            try:
                target = auth.reassign_workspace(username, os.path.join(base, username),
                                                 actor=actor)
                results.append({"username": username, "ok": True, "error": "",
                                "workspace": target})
            except ValueError as exc:
                results.append({"username": username, "ok": False, "error": str(exc)})
        audit.log("admin.users.bulk.reassign_workspace", "%d users" % len(results),
                  base, actor=actor)
        return results
    raise ValueError(f"unknown bulk action: {action}")


@app.post("/api/users/bulk")
def api_bulk_users(body: BulkBody, request: Request):
    if not _authorized(request):
        return _deny()
    try:
        results = bulk_action(body.action, usernames=body.usernames, groups=body.groups,
                              from_group=body.from_group, to_group=body.to_group,
                              workspace=body.workspace)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    ok_count = sum(1 for r in results if r.get("ok"))
    return JSONResponse({"ok": True, "action": body.action, "results": results,
                         "done": ok_count, "failed": len(results) - ok_count})


@app.delete("/api/users/{username}")
def api_delete_user(username: str, request: Request):
    if not _authorized(request):
        return _deny()
    if not auth.remove_user(username):
        return JSONResponse({"error": "user not found"}, status_code=404)
    try:
        audit.log("admin.user.delete", username, "", actor="admin-panel")
    except Exception:
        pass
    return JSONResponse({"ok": True})


@app.get("/api/groups")
def api_groups(request: Request):
    if not _authorized(request):
        return _deny()
    return JSONResponse({"groups": workspaces.group_item_counts(),
                         "all": workspaces.list_groups()})


class GroupBody(BaseModel):
    name: str
    description: Optional[str] = None
    sections: Optional[list[str]] = None
    tools: Optional[list[str]] = None
    workspace: Optional[str] = None
    update: bool = False


@app.post("/api/groups")
def api_save_group(body: GroupBody, request: Request):
    if not _authorized(request):
        return _deny()
    key = str(body.name or "").strip()
    existing = workspaces.get_group(key) if key else None
    if existing is not None and not body.update:
        return JSONResponse({"error": f"group already exists: {key}"}, status_code=400)
    description = body.description if body.description is not None else (
        existing["description"] if existing else "")
    sections = body.sections if body.sections is not None else (
        existing["sections"] if existing else [])
    tools = body.tools if body.tools is not None else (
        existing["tools"] if existing else [])
    workspace = body.workspace if body.workspace is not None else ""
    try:
        info = workspaces.add_group(key, description=description, sections=sections,
                                    tools=tools, workspace=workspace,
                                    update=body.update)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    return JSONResponse({"ok": True, "group": info})


@app.delete("/api/groups/{name}")
def api_delete_group(name: str, request: Request, files: bool = False):
    if not _authorized(request):
        return _deny()
    if not workspaces.delete_group(name, delete_files=files):
        return JSONResponse({"error": "group not found"}, status_code=404)
    return JSONResponse({"ok": True})


@app.post("/api/groups/{name}/members")
def api_group_add_member(name: str, body: dict, request: Request):
    if not _authorized(request):
        return _deny()
    username = str((body or {}).get("username") or "").strip()
    try:
        workspaces.add_member(name, username)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    return JSONResponse({"ok": True})


@app.delete("/api/groups/{name}/members/{username}")
def api_group_remove_member(name: str, username: str, request: Request):
    if not _authorized(request):
        return _deny()
    if not workspaces.remove_member(name, username):
        return JSONResponse({"error": "membership not found"}, status_code=404)
    return JSONResponse({"ok": True})


@app.post("/api/groups/{name}/workspace")
def api_group_workspace(name: str, body: dict, request: Request):
    if not _authorized(request):
        return _deny()
    path = str((body or {}).get("path") or (body or {}).get("workspace") or "").strip()
    try:
        target = workspaces.reassign_workspace(name, path)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    return JSONResponse({"ok": True, "group": name, "workspace": target})


@app.get("/api/tokens")
def api_tokens_list(request: Request, include_revoked: bool = False):
    if not _authorized(request):
        return _deny()
    return JSONResponse({"tokens": api_tokens.list_tokens(include_revoked=include_revoked)})


class ApiTokenBody(BaseModel):
    name: str
    username: str
    scopes: list[str] = ["read"]
    expires_days: int = 90


@app.post("/api/tokens")
def api_create_token(body: ApiTokenBody, request: Request):
    if not _authorized(request):
        return _deny()
    try:
        row = api_tokens.create_token(body.name, body.username, scopes=body.scopes,
                                      expires_days=body.expires_days, actor="admin-panel")
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    return JSONResponse({"ok": True, "token": row})


@app.delete("/api/tokens/{token_id}")
def api_revoke_token(token_id: str, request: Request):
    if not _authorized(request):
        return _deny()
    if not api_tokens.revoke_token(token_id, actor="admin-panel"):
        return JSONResponse({"error": "token not found"}, status_code=404)
    return JSONResponse({"ok": True})


@app.get("/api/quotas")
def api_quotas(request: Request):
    if not _authorized(request):
        return _deny()
    return JSONResponse({"quotas": teamquota.list_quotas()})


class QuotaBody(BaseModel):
    group: str
    cpu: str = ""
    memory: str = ""
    storage: str = ""
    namespaces: int = 0


@app.post("/api/quotas")
def api_set_quota(body: QuotaBody, request: Request):
    if not _authorized(request):
        return _deny()
    try:
        row = teamquota.set_quota(body.group, cpu=body.cpu, memory=body.memory,
                                  storage=body.storage, namespaces=body.namespaces,
                                  actor="admin-panel")
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    return JSONResponse({"ok": True, "quota": row})


@app.delete("/api/quotas/{group}")
def api_delete_quota(group: str, request: Request):
    if not _authorized(request):
        return _deny()
    if not teamquota.delete_quota(group, actor="admin-panel"):
        return JSONResponse({"error": "quota not found"}, status_code=404)
    return JSONResponse({"ok": True})


@app.get("/api/quotas/{group}/check")
def api_check_quota(group: str, request: Request):
    if not _authorized(request):
        return _deny()
    try:
        result = teamquota.check_quota(group)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=404)
    return JSONResponse({"ok": result["ok"], "result": result})


@app.get("/api/approvals")
def api_approvals(request: Request):
    if not _authorized(request):
        return _deny()
    return JSONResponse({"requests": approvals.list_requests()})


@app.post("/api/approvals/{req_id}/approve")
def api_approve(req_id: str, body: Optional[dict] = None, request: Request = None):
    if not _authorized(request):
        return _deny()
    data = body if isinstance(body, dict) else {}
    try:
        req = approvals.decide(req_id, True, reviewer=str(data.get("reviewer") or "admin-panel"),
                               note=str(data.get("note") or ""), actor="admin-panel")
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    return JSONResponse({"ok": True, "request": req})


@app.post("/api/approvals/{req_id}/reject")
def api_reject(req_id: str, body: Optional[dict] = None, request: Request = None):
    if not _authorized(request):
        return _deny()
    data = body if isinstance(body, dict) else {}
    try:
        req = approvals.decide(req_id, False, reviewer=str(data.get("reviewer") or "admin-panel"),
                               note=str(data.get("note") or ""), actor="admin-panel")
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    return JSONResponse({"ok": True, "request": req})


@app.get("/api/audit")
def api_audit(request: Request, limit: int = 100):
    if not _authorized(request):
        return _deny()
    return JSONResponse({"entries": audit.list_entries(limit=limit)})


@app.get("/api/templates")
def api_templates(request: Request):
    if not _authorized(request):
        return _deny()
    rows = [{k: v for k, v in t.items() if k != "body"}
            for t in templates_mod.list_templates()]
    return JSONResponse({"templates": rows})


@app.get("/api/search")
def api_search(request: Request, q: str = "", types: str = "", group: str = "",
               limit: int = 50):
    if not _authorized(request):
        return _deny()
    rows = search_mod.search(q, types=types or None, group=group or None, limit=limit)
    return JSONResponse({"query": q, "count": len(rows), "results": rows})


@app.get("/api/versions")
def api_versions(request: Request, path: str = "", limit: int = 50):
    if not _authorized(request):
        return _deny()
    rows = versions.list_versions(manifest_path=path or None, limit=limit)
    for row in rows:
        row.pop("manifest", None)
    return JSONResponse({"versions": rows})


@app.get("/api/versions/diff")
def api_versions_diff(request: Request, old: str = "", new: str = ""):
    if not _authorized(request):
        return _deny()
    try:
        result = versions.diff_versions(old, new)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    return JSONResponse({"ok": True, "old": result["old"]["id"],
                         "new": result["new"]["id"],
                         "changed_lines": result["changed_lines"],
                         "diff": result["diff"], "text": result["text"]})


@app.get("/openapi")
def openapi_page_route(request: Request = None):
    if not _authorized(request):
        return RedirectResponse("/login", status_code=302)
    return HTMLResponse(openapi_page.openapi_html(app, "crdforge admin API"))


@app.get("/api/dashboard")
def api_dashboard(request: Request, scan: bool = False, context: str = ""):
    if not _authorized(request):
        return _deny()
    if scan:
        for group in workspaces.list_groups():
            try:
                dashboard.scan_team_drift(group["name"], context=context or None)
            except ValueError:
                pass
    return JSONResponse(dashboard.team_dashboard())


class PermissionBody(BaseModel):
    subject: str
    subject_type: str = "user"
    cluster: str = "*"
    namespace: str = "*"
    access: str = "read"


@app.get("/api/permissions")
def api_permissions(request: Request, subject: str = "", subject_type: str = ""):
    if not _authorized(request):
        return _deny()
    return JSONResponse({"permissions": permissions.list_permissions(
        subject=subject or None, subject_type=subject_type or None)})


@app.post("/api/permissions")
def api_set_permission(body: PermissionBody, request: Request):
    if not _authorized(request):
        return _deny()
    try:
        row = permissions.set_permission(
            body.subject, cluster=body.cluster, namespace=body.namespace,
            access=body.access, subject_type=body.subject_type,
            actor="admin-panel")
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    return JSONResponse({"ok": True, "permission": row})


@app.delete("/api/permissions/{permission_id}")
def api_delete_permission(permission_id: str, request: Request):
    if not _authorized(request):
        return _deny()
    if not permissions.remove_permission(permission_id, actor="admin-panel"):
        return JSONResponse({"error": "permission not found"}, status_code=404)
    return JSONResponse({"ok": True})


class AdminNamespaceBody(BaseModel):
    group: str
    namespace: str
    cluster: str = ""
    reason: str = ""
    requester: str = "admin-panel"
    cpu: str = ""
    memory: str = ""
    storage: str = ""


@app.get("/api/namespaces")
def api_namespaces(request: Request, status: str = "", group: str = ""):
    if not _authorized(request):
        return _deny()
    return JSONResponse({"requests": namespaces.list_requests(
        status=status or None, group=group or None)})


@app.post("/api/namespaces")
def api_request_namespace(body: AdminNamespaceBody, request: Request):
    if not _authorized(request):
        return _deny()
    try:
        row = namespaces.request_namespace(
            body.group, body.namespace, cluster_name=body.cluster,
            requester=body.requester or "admin-panel", reason=body.reason,
            cpu=body.cpu, memory=body.memory, storage=body.storage,
            actor="admin-panel", check_permission=False)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    return JSONResponse({"ok": True, "request": row})


@app.post("/api/namespaces/{req_id}/approve")
def api_approve_namespace(req_id: str, body: Optional[dict] = None,
                           request: Request = None):
    if not _authorized(request):
        return _deny()
    data = body if isinstance(body, dict) else {}
    try:
        row = namespaces.approve_request(
            req_id, reviewer=str(data.get("reviewer") or "admin-panel"),
            note=str(data.get("note") or ""), actor="admin-panel")
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    return JSONResponse({"ok": True, "request": row})


@app.post("/api/namespaces/{req_id}/reject")
def api_reject_namespace(req_id: str, body: Optional[dict] = None,
                          request: Request = None):
    if not _authorized(request):
        return _deny()
    data = body if isinstance(body, dict) else {}
    try:
        row = namespaces.reject_request(
            req_id, reviewer=str(data.get("reviewer") or "admin-panel"),
            note=str(data.get("note") or ""), actor="admin-panel")
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    return JSONResponse({"ok": True, "request": row})


@app.post("/api/namespaces/{req_id}/provision")
def api_provision_namespace(req_id: str, body: Optional[dict] = None,
                            request: Request = None):
    if not _authorized(request):
        return _deny()
    data = body if isinstance(body, dict) else {}
    try:
        row = namespaces.provision_request(
            req_id, context=str(data.get("context") or "") or None,
            apply=bool(data.get("apply")), actor="admin-panel")
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    return JSONResponse({"ok": True, "request": row})


@app.get("/api/quotas/{group}/manifest")
def api_quota_manifest(group: str, request: Request, namespace: str = "default",
                       name: str = "crdforge-team-quota"):
    if not _authorized(request):
        return _deny()
    try:
        text = teamquota.resource_quota_manifest(group, namespace, name=name)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=404)
    return JSONResponse({"ok": True, "group": group, "namespace": namespace,
                         "name": name, "yaml": text})


@app.get("/api/quotas/{group}/cluster")
def api_quota_cluster(group: str, request: Request, context: str = ""):
    if not _authorized(request):
        return _deny()
    try:
        result = teamquota.cluster_usage(group, context=context or None)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=404)
    return JSONResponse({"ok": not result.get("error"), "result": result})


class SsoGroupRuleBody(BaseModel):
    claim: str
    group: str
    auto_create: bool = False
    enabled: bool = True


@app.get("/api/sso/groups")
def api_sso_group_rules(request: Request):
    if not _authorized(request):
        return _deny()
    return JSONResponse({"rules": groupmap.list_rules()})


@app.post("/api/sso/groups")
def api_add_sso_group_rule(body: SsoGroupRuleBody, request: Request):
    if not _authorized(request):
        return _deny()
    try:
        row = groupmap.add_rule(body.claim, body.group,
                                auto_create=body.auto_create,
                                enabled=body.enabled, actor="admin-panel")
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    return JSONResponse({"ok": True, "rule": row})


@app.delete("/api/sso/groups/{rule_id}")
def api_delete_sso_group_rule(rule_id: str, request: Request):
    if not _authorized(request):
        return _deny()
    if not groupmap.remove_rule(rule_id, actor="admin-panel"):
        return JSONResponse({"error": "rule not found"}, status_code=404)
    return JSONResponse({"ok": True})


@app.get("/api/users/{username}/mfa")
def api_user_mfa(username: str, request: Request):
    if not _authorized(request):
        return _deny()
    return JSONResponse(mfa.status(username))


@app.delete("/api/users/{username}/mfa")
def api_reset_user_mfa(username: str, request: Request):
    if not _authorized(request):
        return _deny()
    ok = mfa.reset_mfa(username, actor="admin-panel")
    if not ok:
        return JSONResponse({"error": "MFA is not configured for this user"},
                            status_code=404)
    return JSONResponse({"ok": True})


LOGIN_HTML = """<!doctype html><meta charset="utf-8">
<title>crdforge admin login</title>
<style>body{background:#080b10;color:#9df;font:14px monospace;padding:40px}
input,button{font:14px monospace;background:#111;color:#9df;border:1px solid #2a4;
padding:8px;margin:4px}pre{color:#f88}</style>
<h2>crdforge admin panel</h2>
<p>Enter the root token from <code>crdforge admin token</code> or container startup.</p>
<p><input id="k" size="60" placeholder="crdforge-root-..."><button onclick="go()">Unlock</button></p>
<pre id="e"></pre>
<script>
async function go(){const r=await fetch('/api/login',{method:'POST',headers:{'Content-Type':'application/json'},
body:JSON.stringify({token:document.getElementById('k').value})});
if(r.ok){location.href='/';}else{document.getElementById('e').textContent='Invalid root token';}}
document.getElementById('k').addEventListener('keydown',e=>{if(e.key==='Enter')go();});
</script>"""


PANEL_HTML = """<!doctype html><meta charset="utf-8">
<title>crdforge admin panel</title>
<style>
body{background:#080b10;color:#c8e6ff;font:13px/1.45 monospace;padding:18px}
h1,h2{color:#5fe3a1;margin:14px 0 6px} .bar{color:#667}
table{border-collapse:collapse;width:100%;margin-bottom:18px}
th,td{border:1px solid #17324a;padding:4px 7px;text-align:left;vertical-align:top}
th{color:#7fd6ff;background:#0d1824} .k{color:#5fe3a1} .warn{color:#ffcc66}
input,select{font:13px monospace;background:#0d1824;color:#c8e6ff;border:1px solid #285;
padding:4px 6px;margin:2px}
button{font:13px monospace;background:#11202c;color:#9df;border:1px solid #285;
padding:5px 9px;cursor:pointer} a{color:#7fd6ff}
.row{display:flex;flex-wrap:wrap;gap:4px;align-items:center;margin:4px 0}
</style>
<h1>crdforge admin panel</h1>
<div class="bar">root token session · <a href="/openapi">OpenAPI</a> · <button onclick="load()">refresh</button>
<button onclick="logout()">logout</button> · <span id="ts"></span></div>

<h2>create user</h2>
<div class="row" id="create">
<input id="nu" placeholder="username" size="16">
<input id="np" placeholder="password" type="password" size="16">
<select id="nr"></select>
<input id="na" placeholder="address / email" size="22">
<input id="ng" placeholder="groups comma-separated" size="22">
<button onclick="createUser()">create user</button>
<span id="nmsg"></span>
</div>

<h2>edit user</h2>
<div class="row" id="edit-user">
<input id="eu-username" placeholder="click edit on a user" readonly size="16">
<select id="eu-role"></select>
<input id="eu-address" placeholder="address / email" size="22">
<input id="eu-password" placeholder="new password (optional)" type="password" size="18">
<input id="eu-groups" placeholder="groups comma-separated" size="24">
<label><input id="eu-disabled" type="checkbox"> disabled</label>
<button onclick="saveUser()">save user</button>
<span id="eumsg"></span>
</div>

<h2>bulk actions</h2>
<div class="row">
<select id="bulk-action">
<option value="disable">disable users</option>
<option value="enable">enable users</option>
<option value="add_groups">add users to groups</option>
<option value="remove_groups">remove users from groups</option>
<option value="set_groups">move users to groups (replace)</option>
<option value="move_group">move users between groups</option>
<option value="reassign_workspace">reassign workspaces</option>
</select>
<input id="bulk-users" placeholder="usernames comma-separated" size="30">
<input id="bulk-groups" placeholder="groups comma-separated" size="24">
<input id="bulk-from" placeholder="from group" size="14">
<input id="bulk-to" placeholder="to group" size="14">
<input id="bulk-workspace" placeholder="new workspace base path" size="24">
<button onclick="runBulk()">run bulk action</button>
<span id="bulkmsg"></span>
</div>

<h2>search</h2>
<div class="row">
<input id="search-q" placeholder="search templates, manifests, notes, audit" size="42">
<select id="search-type">
<option value="">all</option><option value="manifest">manifests</option>
<option value="template">templates</option><option value="note">notes</option>
<option value="audit">audit</option>
</select>
<button onclick="doSearch()">search</button>
</div>
<div id="search-out"></div>

<div id="out">loading...</div>

<h2>API tokens</h2>
<div class="row">
<input id="tok-name" placeholder="token name" size="18">
<input id="tok-user" placeholder="username" size="14">
<input id="tok-scopes" placeholder="scopes: read,write,apply,approve,admin" value="read,apply" size="34">
<input id="tok-days" placeholder="expires days" value="90" size="6">
<button onclick="createToken()">create token</button>
<span id="tokmsg"></span>
</div>
<div id="tokens-out"></div>

<h2>team dashboard</h2><div id="dashboard-out"></div>

<h2>team quotas</h2>
<div class="row">
<input id="q-group" placeholder="group" size="14">
<input id="q-cpu" placeholder="cpu e.g. 8" size="10">
<input id="q-memory" placeholder="memory e.g. 32Gi" size="12">
<input id="q-storage" placeholder="storage e.g. 1Ti" size="12">
<input id="q-ns" placeholder="namespaces" size="8">
<button onclick="saveQuota()">save quota</button>
<span id="qmsg"></span>
</div>
<div id="quotas-out"></div>

<h2>approvals</h2><div id="approvals-out"></div>
<h2>create group</h2>
<div class="row">
<input id="cg-name" placeholder="group name" size="16">
<input id="cg-desc" placeholder="description" size="22">
<input id="cg-sections" placeholder="sections comma-separated (empty = all)" size="28">
<input id="cg-tools" placeholder="tools comma-separated (empty = all)" size="24">
<input id="cg-workspace" placeholder="workspace folder (optional)" size="26">
<button onclick="createGroup()">create group</button>
<span id="cgmsg"></span>
</div>
<h2>groups</h2><div id="groups-out"></div>
<h2>applied versions</h2><div id="versions-out"></div>

<script>
function esc(s){return String(s??'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));}
function table(cols,rows){if(!rows||!rows.length)return '<p class="bar">none</p>';
let h='<table><tr>'+cols.map(c=>'<th>'+esc(typeof c==='string'?c:c[0])+'</th>').join('')+'</tr>';
for(const r of rows){h+='<tr>'+cols.map(c=>{const k=typeof c==='string'?c:c[0];const fn=typeof c==='string'?null:c[1];
return '<td>'+(fn?fn(r):esc(r[k]))+'</td>';}).join('')+'</tr>';}
return h+'</table>';}
function val(id){return (document.getElementById(id)||{}).value||'';}
function list(id){return val(id).split(',').map(x=>x.trim()).filter(Boolean);}
async function api(path,opts){const r=await fetch(path,opts);const d=await r.json().catch(()=>({}));
if(!r.ok)throw new Error(d.error||d.detail||('HTTP '+r.status));return d;}
function post(path,body){return api(path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body||{})});}
async function load(){
let d;try{d=await api('/api/overview');}catch(e){location.href='/login';return;}
const t=d.totals;
let h='<h2>counts</h2><p>'+Object.keys(t).map(k=>'<span class="k">'+esc(k)+'</span>='+esc(t[k])).join(' &nbsp; ')+'</p>';
h+='<h2>users and item counts</h2>'+table(['username','role','address','disabled','groups','tokens','items','notes','templates','approvals','files','has_config',
 (['actions', u=>'<button onclick="editUser(\\''+esc(u.username)+'\\')">edit</button> <button onclick="disableUser(\\''+esc(u.username)+'\\',true)">disable</button> <button onclick="disableUser(\\''+esc(u.username)+'\\',false)">enable</button> <button onclick="deleteUser(\\''+esc(u.username)+'\\')">delete</button>'])],
 d.users.map(u=>({...u,groups:(u.groups||[]).join(', '),disabled:u.disabled?'yes':'no'})));
const rolesHtml=(d.roles||[]).map(r=>'<option value="'+esc(r.key)+'">'+esc(r.label)+' ('+esc(r.key)+')</option>').join('');
const sel=document.getElementById('nr');const keep=sel.value;
sel.innerHTML=rolesHtml;
if(keep)sel.value=keep; if(!sel.value)sel.value='developer';
const er=document.getElementById('eu-role');const ekeep=er.value;
er.innerHTML=rolesHtml;if(ekeep)er.value=ekeep;
document.getElementById('out').innerHTML=h;
document.getElementById('groups-out').innerHTML=table(['name','description','members','templates','approvals','files','sections','tools','workspace',
 (['actions', g=>'<button onclick="deleteGroup(\\''+esc(g.name)+'\\')">delete</button>'])],
 d.groups.map(g=>({...g,sections:(g.sections||[]).join(', '),tools:(g.tools||[]).join(', ')})));
document.getElementById('ts').textContent=new Date().toLocaleTimeString();
await Promise.all([loadApprovals(),loadTokens(),loadQuotas(),loadVersions(),loadDashboard()]);
}
async function loadDashboard(){const d=await api('/api/dashboard');
const rows=(d.teams||[]).map(t=>({group:t.group,pending_approvals:t.pending_approvals,quota_ok:t.quota_ok?'yes':'over',quota_worst_percent:t.quota_worst_percent,checks:(t.quota.checks||[]).map(c=>c.message).join('; '),drift:t.drift?('changed='+t.drift.changed+' missing='+t.drift.missing+' error='+t.drift.error):'not scanned'}));
document.getElementById('dashboard-out').innerHTML=table(['group','pending_approvals','quota_ok','quota_worst_percent','checks','drift'],rows);
}
async function loadApprovals(){const d=await api('/api/approvals');
document.getElementById('approvals-out').innerHTML=table(['id','status','requester','group','path','message',
 (['actions', a=>a.status!=='pending'?'':('<button onclick="decide(\\''+esc(a.id)+'\\',true)">approve</button> <button onclick="decide(\\''+esc(a.id)+'\\',false)">reject</button>')])],d.requests||[]);}
async function loadTokens(){const d=await api('/api/tokens');
document.getElementById('tokens-out').innerHTML=table(['id','name','username','scopes','created_at','expires_at','last_used_at','active',
 (['actions', t=>t.active?'<button onclick="revokeToken(\\''+esc(t.id)+'\\')">revoke</button>':''])]
 ,(d.tokens||[]).map(t=>({...t,scopes:(t.scopes||[]).join(','),active:t.active?'yes':'no'})));}
async function loadQuotas(){const d=await api('/api/quotas');
document.getElementById('quotas-out').innerHTML=table(['group','cpu','memory','storage','namespaces',
 (['actions', q=>'<button onclick="checkQuota(\\''+esc(q.group)+'\\')">check</button> <button onclick="removeQuota(\\''+esc(q.group)+'\\')">remove</button>'])],d.quotas||[]);}
async function loadVersions(){const d=await api('/api/versions?limit=25');
document.getElementById('versions-out').innerHTML=table(['id','path','actor','context','created_at',
 (['actions', v=>'<button onclick="diffVersion(\\''+esc(v.id)+'\\')">diff with next</button>'])],(d.versions||[]).map(v=>({...v,created_at:new Date(v.created_at*1000).toLocaleString()})));}
async function createUser(){const msg=document.getElementById('nmsg');
try{await post('/api/users',{username:val('nu'),password:val('np'),role:val('nr'),address:val('na'),groups:list('ng')});
msg.textContent='created '+val('nu');document.getElementById('np').value='';load();}catch(e){msg.textContent=e.message;}}
async function disableUser(u,off){try{await post('/api/users/'+encodeURIComponent(u)+'/'+(off?'disable':'enable'));load();}catch(e){alert(e.message);}}
async function editUser(u){const msg=document.getElementById('eumsg');
try{const d=await api('/api/users');const row=(d.users||[]).find(x=>x.username===u);if(!row)throw new Error('user not found');
document.getElementById('eu-username').value=row.username;
document.getElementById('eu-role').value=row.role;
document.getElementById('eu-address').value=row.address||'';
document.getElementById('eu-password').value='';
document.getElementById('eu-groups').value=(row.groups||[]).join(',');
document.getElementById('eu-disabled').checked=!!row.disabled;
msg.textContent='editing '+row.username;}catch(e){msg.textContent=e.message;}}
async function saveUser(){const msg=document.getElementById('eumsg');const u=val('eu-username');
if(!u){msg.textContent='select a user first';return;}
try{const body={role:val('eu-role'),address:val('eu-address'),groups:list('eu-groups'),disabled:document.getElementById('eu-disabled').checked};
if(val('eu-password'))body.password=val('eu-password');
await api('/api/users/'+encodeURIComponent(u),{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
msg.textContent='saved '+u;document.getElementById('eu-password').value='';load();}catch(e){msg.textContent=e.message;}}
async function deleteUser(u){if(!confirm('Delete user '+u+'?'))return;try{await api('/api/users/'+encodeURIComponent(u),{method:'DELETE'});load();}catch(e){alert(e.message);}}
async function deleteGroup(g){if(!confirm('Delete group '+g+'?'))return;try{await api('/api/groups/'+encodeURIComponent(g),{method:'DELETE'});load();}catch(e){alert(e.message);}}
async function createGroup(){const msg=document.getElementById('cgmsg');
try{const d=await post('/api/groups',{name:val('cg-name'),description:val('cg-desc'),sections:list('cg-sections'),tools:list('cg-tools'),workspace:val('cg-workspace')});
msg.textContent='created '+d.group.name;document.getElementById('cg-name').value='';load();}catch(e){msg.textContent=e.message;}}
async function runBulk(){const msg=document.getElementById('bulkmsg');
try{const d=await post('/api/users/bulk',{action:val('bulk-action'),usernames:list('bulk-users'),groups:list('bulk-groups'),from_group:val('bulk-from'),to_group:val('bulk-to'),workspace:val('bulk-workspace')});
msg.textContent='done '+d.done+' failed '+d.failed;load();}catch(e){msg.textContent=e.message;}}
async function doSearch(){const d=await api('/api/search?q='+encodeURIComponent(val('search-q'))+'&types='+encodeURIComponent(val('search-type')));
document.getElementById('search-out').innerHTML=table(['type','title','path','snippet'],d.results||[]);}
async function createToken(){const msg=document.getElementById('tokmsg');
try{const d=await post('/api/tokens',{name:val('tok-name'),username:val('tok-user'),scopes:list('tok-scopes'),expires_days:parseInt(val('tok-days')||'90',10)});
msg.textContent='token (copy now): '+d.token.token;loadTokens();}catch(e){msg.textContent=e.message;}}
async function revokeToken(id){try{await api('/api/tokens/'+encodeURIComponent(id),{method:'DELETE'});loadTokens();}catch(e){alert(e.message);}}
async function saveQuota(){const msg=document.getElementById('qmsg');
try{await post('/api/quotas',{group:val('q-group'),cpu:val('q-cpu'),memory:val('q-memory'),storage:val('q-storage'),namespaces:parseInt(val('q-ns')||'0',10)});
msg.textContent='saved';loadQuotas();}catch(e){msg.textContent=e.message;}}
async function removeQuota(g){try{await api('/api/quotas/'+encodeURIComponent(g),{method:'DELETE'});loadQuotas();}catch(e){alert(e.message);}}
async function checkQuota(g){try{const d=await api('/api/quotas/'+encodeURIComponent(g)+'/check');alert((d.result.checks||[]).map(c=>c.message).join('\\n'));}catch(e){alert(e.message);}}
async function decide(id,yes){const note=prompt(yes?'Approve note:':'Reject note:','')||'';
try{await post('/api/approvals/'+encodeURIComponent(id)+'/'+(yes?'approve':'reject'),{note});loadApprovals();}catch(e){alert(e.message);}}
async function diffVersion(id){const d=await api('/api/versions?limit=25');const i=(d.versions||[]).findIndex(v=>v.id===id);
if(i<0||i+1>=d.versions.length){alert('no older version');return;}const newer=d.versions[i].id,older=d.versions[i+1].id;
try{const r=await api('/api/versions/diff?old='+encodeURIComponent(older)+'&new='+encodeURIComponent(newer));alert(r.text);}catch(e){alert(e.message);}}
async function logout(){await fetch('/api/logout',{method:'POST'});location.href='/login';}
load();setInterval(load,15000);
</script>"""


@app.get("/login")
def login_page():
    return HTMLResponse(LOGIN_HTML)


@app.get("/")
def panel(request: Request):
    if not _authorized(request):
        return RedirectResponse("/login", status_code=302)
    # token in query is accepted for automation; store a session cookie and clean URL
    query_token = str((request.query_params or {}).get("token") or "").strip()
    if query_token and admin_token.verify_token(query_token):
        response = RedirectResponse("/", status_code=302)
        response.set_cookie(COOKIE, admin_token.create_session(), httponly=True, samesite="lax")
        return response
    return HTMLResponse(PANEL_HTML)


@app.get("/panel/openapi-link", include_in_schema=False)
def openapi_link():
    return RedirectResponse("/openapi", status_code=302)


def run(host=None, port=None, print_token=True):
    import uvicorn
    cfg = config_mod.load_safe()
    h = host or str(cfg.get("admin_host") or "0.0.0.0")
    p = int(port if port is not None else cfg.get("admin_port") or 8090)
    token = admin_token.ensure_token()
    if print_token:
        print(f"Admin panel: http://{h}:{p}", flush=True)
        print(f"Admin root token: {token}", flush=True)
        print("Rotate with: crdforge admin token --rotate", flush=True)
    try:
        from . import backupsched
        backupsched.start_scheduler()
    except Exception:
        pass
    uvicorn.run(app, host=h, port=p, log_level="warning")
