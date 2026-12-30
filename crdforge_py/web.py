"""Local documentation web server for `crdforge doc --web`.

Serves the interactive docs page and a small JSON API backed by the real
bundled schemas, the YAML emitter, and the Helm template renderer.
"""
from __future__ import annotations

import importlib
import os
import re
import shlex
import subprocess
import threading
from types import SimpleNamespace
import time
import webbrowser

import yaml
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import (FileResponse, HTMLResponse, JSONResponse,
                               PlainTextResponse, RedirectResponse)
from pydantic import BaseModel

from . import (annotations as ann_mod, api_tokens, approvals, audit, auth,
               backup as backup_mod, changelog as changelog_mod, clitools,
               cluster, dashboard, diagram as diagram_mod, docdata, drift,
               emit, helm, history as history_mod, imagepull, kubectl,
               manifestlib, mfa, metrics, namespaces, netpol, notes,
               openapi_page, permissions, plugins as plugins_mod,
               portforward, profiles, quota as quota_mod, report as report_mod,
               roles, schema, search as search_mod, security, services, sso,
               stacks as stacks_mod, templates as templates_mod, validate,
               versions, workspaces)
from . import config as config_mod

crdimport = importlib.import_module(".import", __package__)

_WEB_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")
_EMIT_LOCK = threading.Lock()


def _kind_json(k, depth=0):
    out = {
        "ty": k.ty,
        "type_name": k.type_name(),
        "pattern": k.pattern,
        "values": k.values,
    }
    if k.ty == "array" and k.item is not None:
        out["item"] = _kind_json(k.item, depth + 1)
        out["item_description"] = k.item_description or ""
    if k.ty == "map" and getattr(k, "value", None) is not None:
        out["item"] = _kind_json(k.value, depth + 1)
    if k.ty == "object" and k.children:
        out["children"] = [_dir_json(c, depth + 1) for c in k.children]
    return out


def _dir_json(d, depth=0):
    desc = d.description or ""
    if len(desc) > 600:
        desc = desc[:597] + "…"
    return {
        "name": d.name,
        "description": desc,
        "kind": _kind_json(d.kind, depth),
        "default": d.default,
        "required": bool(d.required),
    }


def _bundle_json(b):
    return {
        "key": b.key,
        "label": b.label,
        "api_version": b.api_version,
        "blurb": b.blurb,
        "section": schema.section_of(b),
    }


app = FastAPI(title="crdforge docs", docs_url=None, redoc_url=None)
SESSION_COOKIE = "crdforge_session"


@app.middleware("http")
async def _count_request(request: Request, call_next):
    response = await call_next(request)
    try:
        metrics.inc_http("web", request.method, response.status_code)
    except Exception:
        pass
    return response


def auth_required(config=None):
    env = os.environ.get("CRDFORGE_AUTH_REQUIRED")
    if env is not None and env != "":
        return str(env).strip().lower() not in ("0", "false", "no", "off")
    cfg = config if isinstance(config, dict) else config_mod.load_safe()
    return bool(cfg.get("auth_required"))


def _token(request):
    if request is None:
        return None
    token = request.cookies.get(SESSION_COOKIE) if hasattr(request, "cookies") else None
    if not token:
        header = request.headers.get("authorization") or ""
        if header.lower().startswith("bearer "):
            token = header[7:].strip()
    return token


def _api_token_raw(request):
    if request is None:
        return ""
    headers = getattr(request, "headers", {}) or {}
    raw = str(headers.get("x-api-key") or headers.get("X-API-Key") or "").strip()
    if raw:
        return raw
    header = str(headers.get("authorization") or "").strip()
    if header.lower().startswith("bearer "):
        token = header[7:].strip()
        if token.startswith("crdforge-api-"):
            return token
    return ""


def current_user(request):
    if request is None:
        return None
    raw = _api_token_raw(request)
    if raw:
        return api_tokens.token_user(raw)
    token = _token(request)
    if not token:
        return None
    return auth.session_user(token)


def _require_user(request, admin=False):
    raw = _api_token_raw(request)
    user = api_tokens.token_user(raw) if raw else current_user(request)
    if raw and user is None:
        raise HTTPException(status_code=401, detail="invalid API token")
    if user is None and auth_required():
        raise HTTPException(status_code=401, detail="login required")
    if admin:
        if user is None or user.get("role") not in ("all", "cluster_admin"):
            raise HTTPException(status_code=403, detail="admin role required")
        if not api_tokens.has_scope(user, "admin"):
            raise HTTPException(status_code=403, detail="API token needs admin scope")
    return user


def _require_request_access(request, scope=None):
    """Return the current user or raise 401/403 for login or token scope."""
    raw = _api_token_raw(request)
    if raw:
        user = api_tokens.token_user(raw, scope=scope)
        if user is None:
            info = api_tokens.verify_token(raw)
            if info is None:
                raise HTTPException(status_code=401, detail="invalid or expired API token")
            raise HTTPException(status_code=403, detail=f"API token needs scope: {scope}")
        return user
    user = current_user(request)
    if user is None and auth_required():
        raise HTTPException(status_code=401, detail="login required")
    if scope and not api_tokens.has_scope(user, scope):
        raise HTTPException(status_code=403, detail=f"API token needs scope: {scope}")
    return user


def _section_ok(user, section):
    role = (user or {}).get("role")
    username = (user or {}).get("username")
    if username:
        try:
            return workspaces.user_section_allowed(username, role, section)
        except Exception:
            pass
    return roles.section_allowed(role, section)


def _user_config(request):
    user = current_user(request)
    if user is not None:
        cfg = auth.load_user_config(user["username"])
        return user, cfg if cfg is not None else config_mod.load_safe()
    return None, config_mod.load_safe()


def _needs_ui_login(request=None):
    if current_user(request) is not None:
        return False
    if auth_required():
        return True
    if request is None:
        return False
    try:
        return bool(auth.list_users())
    except Exception:
        return False


@app.get("/")
def index(request: Request = None):
    if _needs_ui_login(request):
        return RedirectResponse("/login")
    return FileResponse(os.path.join(_WEB_DIR, "index.html"),
                        media_type="text/html; charset=utf-8")


@app.get("/login")
def login_page():
    return FileResponse(os.path.join(_WEB_DIR, "login.html"),
                        media_type="text/html; charset=utf-8")


@app.get("/api/sso")
def api_sso():
    return JSONResponse(sso.sso_status())


@app.get("/healthz")
def healthz():
    payload = metrics.health("web")
    return JSONResponse(payload, status_code=200 if payload.get("ok") else 503)


@app.get("/metrics")
def prom_metrics():
    return PlainTextResponse(metrics.render("web"),
                             media_type="text/plain; version=0.0.4; charset=utf-8")


def _sso_login_response(identity, provider):
    try:
        user, _groups = sso.provision_user(identity, provider=provider)
        token = auth.create_session(user["username"])
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=403)
    response = RedirectResponse("/", status_code=302)
    response.set_cookie(SESSION_COOKIE, token, httponly=True, samesite="lax")
    return response


@app.get("/auth/oidc/login")
def oidc_login(request: Request = None):
    if not sso.oidc_enabled():
        return JSONResponse({"error": "OIDC is not enabled"}, status_code=404)
    try:
        url, _state = sso.oidc_authorize_url(base_url=str(request.base_url) if request else "")
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    return RedirectResponse(url, status_code=302)


@app.get("/auth/oidc/callback")
def oidc_callback(code: str = "", state: str = "", request: Request = None):
    if not sso.oidc_enabled():
        return JSONResponse({"error": "OIDC is not enabled"}, status_code=404)
    if not code or not state:
        return JSONResponse({"error": "missing OIDC code or state"}, status_code=400)
    try:
        identity = sso.oidc_callback(
            code, state, base_url=str(request.base_url) if request else "")
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    return _sso_login_response(identity, "oidc")


@app.get("/auth/saml/login")
def saml_login(request: Request = None):
    if not sso.saml_enabled():
        return JSONResponse({"error": "SAML is not enabled"}, status_code=404)
    try:
        url, _state = sso.saml_authorize_url(base_url=str(request.base_url) if request else "")
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    return RedirectResponse(url, status_code=302)


@app.post("/auth/saml/acs")
async def saml_acs(request: Request):
    if not sso.saml_enabled():
        return JSONResponse({"error": "SAML is not enabled"}, status_code=404)
    try:
        form = await request.form()
    except Exception:
        form = {}
    saml_response = str(form.get("SAMLResponse") or "")
    relay_state = str(form.get("RelayState") or "")
    if not saml_response:
        return JSONResponse({"error": "missing SAMLResponse"}, status_code=400)
    try:
        identity = sso.saml_callback(saml_response, relay_state)
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    return _sso_login_response(identity, "saml")


@app.get("/openapi")
def openapi_page_route():
    return HTMLResponse(openapi_page.openapi_html(app, "crdforge web API"))


@app.get("/editor")
def editor_page(request: Request = None):
    if _needs_ui_login(request):
        return RedirectResponse("/login")
    return FileResponse(os.path.join(_WEB_DIR, "editor.html"),
                        media_type="text/html; charset=utf-8")


@app.get("/dashboard")
def dashboard_page(request: Request = None):
    if _needs_ui_login(request):
        return RedirectResponse("/login")
    return FileResponse(os.path.join(_WEB_DIR, "dashboard.html"),
                        media_type="text/html; charset=utf-8")


@app.get("/config")
def config_page(request: Request = None):
    if _needs_ui_login(request):
        return RedirectResponse("/login")
    return FileResponse(os.path.join(_WEB_DIR, "config.html"),
                        media_type="text/html; charset=utf-8")


@app.get("/admin")
def admin_page(request: Request = None):
    if _needs_ui_login(request):
        return RedirectResponse("/login")
    user = current_user(request)
    if user is not None and user.get("role") not in ("all", "cluster_admin"):
        return RedirectResponse("/")
    if auth_required() and user is None:
        return RedirectResponse("/login")
    return FileResponse(os.path.join(_WEB_DIR, "admin.html"),
                        media_type="text/html; charset=utf-8")


@app.get("/app.css")
def app_css():
    return FileResponse(os.path.join(_WEB_DIR, "app.css"),
                        media_type="text/css; charset=utf-8")


@app.get("/app.js")
def app_js():
    return FileResponse(os.path.join(_WEB_DIR, "app.js"),
                        media_type="application/javascript; charset=utf-8")


@app.get("/api/pages")
def api_pages(request: Request = None):
    _require_request_access(request)
    _user, cfg = _user_config(request)
    return JSONResponse({
        "categories": docdata.CATEGORIES,
        "pages": docdata.PAGES,
        "defaultConfig": dict(cfg),
        "configDocs": {k: {"type": v[0], "min": v[1], "max": v[2],
                           "description": v[3]}
                       for k, v in config_mod.DOCS.items()},
        "configPath": config_mod.config_path(),
    })


@app.get("/api/config")
def api_config(request: Request = None):
    user, cfg = _user_config(request)
    path = (f"sqlite://user/{user['username']}" if user is not None
            else config_mod.config_path())
    return JSONResponse({
        "path": path,
        "config": cfg,
        "toml": config_mod.dump(cfg),
        "user": user,
    })


class ConfigTextBody(BaseModel):
    toml: str = ""


@app.put("/api/user/config")
def api_save_user_config(body: ConfigTextBody, request: Request = None):
    user = _require_request_access(request)
    if user is not None:
        try:
            cfg = auth.save_user_config(user["username"], body.toml)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        return JSONResponse({"ok": True, "path": f"sqlite://user/{user['username']}",
                             "config": cfg, "toml": config_mod.dump(cfg)})
    try:
        cfg = config_mod.parse_text(body.toml)
    except config_mod.ConfigError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    saved = config_mod.set_values(cfg)
    return JSONResponse({"ok": True, "path": config_mod.config_path(),
                         "config": saved, "toml": config_mod.dump(saved)})


@app.post("/api/login")
def api_login(body: dict):
    username = str(body.get("username") or "").strip()
    password = str(body.get("password") or "")
    user = auth.authenticate(username, password)
    if user is None:
        return JSONResponse({"error": "invalid username or password"}, status_code=401)
    if mfa.is_enabled(username):
        code = str(body.get("mfa_code") or body.get("code") or "").strip()
        if not code:
            return JSONResponse({"error": "MFA code required", "mfa_required": True},
                                status_code=401)
        if not mfa.verify_mfa(username, code, actor=username):
            return JSONResponse({"error": "invalid MFA code", "mfa_required": True},
                                status_code=401)
    token = auth.create_session(username)
    resp = JSONResponse({"ok": True, "user": user})
    resp.set_cookie(SESSION_COOKIE, token, httponly=True, samesite="lax")
    return resp


@app.post("/api/logout")
def api_logout(request: Request = None):
    token = _token(request)
    if token:
        auth.delete_session(token)
    resp = JSONResponse({"ok": True})
    resp.delete_cookie(SESSION_COOKIE)
    return resp


@app.get("/api/me")
def api_me(request: Request = None):
    user = current_user(request)
    return JSONResponse({
        "auth_required": auth_required(),
        "user": user,
        "role": (user or {}).get("role") if user else None,
        "role_label": roles.role_label((user or {}).get("role")) if user else None,
        "home": (user or {}).get("home") if user else None,
        "mfa_enabled": mfa.is_enabled(user["username"]) if user else False,
        "groups": ([g["name"] for g in workspaces.user_groups(user["username"])]
                   if user else []),
    })


@app.post("/api/me/mfa/setup")
def api_mfa_setup(request: Request = None):
    user = _require_request_access(request, scope="write")
    if not user:
        raise HTTPException(status_code=401, detail="login required")
    try:
        row = mfa.setup_mfa(user["username"],
                            config=auth.load_user_config(user["username"]),
                            actor=user["username"])
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return JSONResponse({"ok": True, "mfa": row})


@app.post("/api/me/mfa/confirm")
def api_mfa_confirm(body: dict, request: Request = None):
    user = _require_request_access(request, scope="write")
    if not user:
        raise HTTPException(status_code=401, detail="login required")
    try:
        mfa.confirm_mfa(user["username"], body.get("code") or "",
                        config=auth.load_user_config(user["username"]),
                        actor=user["username"])
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return JSONResponse({"ok": True})


@app.post("/api/me/mfa/disable")
def api_mfa_disable(body: dict, request: Request = None):
    user = _require_request_access(request, scope="write")
    if not user:
        raise HTTPException(status_code=401, detail="login required")
    password = str(body.get("password") or "")
    if not auth.verify_password(user["username"], password):
        raise HTTPException(status_code=403, detail="invalid password")
    ok = mfa.disable_mfa(user["username"], actor=user["username"])
    return JSONResponse({"ok": ok})


@app.get("/api/users")
def api_users(request: Request = None):
    _require_user(request, admin=True)
    return JSONResponse({"users": auth.list_users()})


@app.post("/api/users")
def api_add_user(body: dict, request: Request = None):
    _require_user(request, admin=True)
    try:
        row = auth.add_user(
            body.get("username"), body.get("password"),
            role=body.get("role") or "developer",
            address=body.get("address") or "",
            update=bool(body.get("update")))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return JSONResponse({"ok": True, "user": row})


@app.put("/api/users/{username}")
def api_update_user(username: str, body: dict, request: Request = None):
    _require_user(request, admin=True)
    if auth.get_user(username) is None:
        raise HTTPException(status_code=404, detail="user not found")
    try:
        if body.get("password"):
            auth.set_password(username, str(body.get("password")))
        if body.get("role"):
            auth.set_role(username, body.get("role"))
        if "address" in body:
            auth.set_address(username, body.get("address") or "")
        if body.get("ensure_home"):
            auth.ensure_user_home(username)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return JSONResponse({"ok": True, "user": auth.get_user(username)})


@app.delete("/api/users/{username}")
def api_delete_user(username: str, request: Request = None):
    _require_user(request, admin=True)
    if not auth.remove_user(username):
        raise HTTPException(status_code=404, detail="user not found")
    return JSONResponse({"ok": True})


class GroupBody(BaseModel):
    name: str
    description: str = ""
    sections: list[str] = []
    tools: list[str] = []
    workspace: str = ""
    update: bool = False


class GroupMemberBody(BaseModel):
    username: str = ""


@app.get("/api/groups")
def api_groups(request: Request = None):
    _require_user(request, admin=True)
    return JSONResponse({"groups": workspaces.group_item_counts(),
                         "all": workspaces.list_groups()})


@app.post("/api/groups")
def api_save_group(body: GroupBody, request: Request = None):
    _require_user(request, admin=True)
    try:
        info = workspaces.add_group(
            body.name, description=body.description, sections=body.sections,
            tools=body.tools, workspace=body.workspace, update=body.update)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return JSONResponse({"ok": True, "group": info})


@app.delete("/api/groups/{name}")
def api_delete_group(name: str, request: Request = None, files: bool = False):
    _require_user(request, admin=True)
    if not workspaces.delete_group(name, delete_files=files):
        raise HTTPException(status_code=404, detail="group not found")
    return JSONResponse({"ok": True})


@app.post("/api/groups/{name}/members")
def api_group_add_member(name: str, body: GroupMemberBody, request: Request = None):
    _require_user(request, admin=True)
    try:
        workspaces.add_member(name, body.username)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return JSONResponse({"ok": True})


@app.delete("/api/groups/{name}/members/{username}")
def api_group_remove_member(name: str, username: str, request: Request = None):
    _require_user(request, admin=True)
    workspaces.remove_member(name, username)
    return JSONResponse({"ok": True})


@app.get("/api/users/{username}/config")
def api_user_config(username: str, request: Request = None):
    _require_user(request, admin=True)
    if auth.get_user(username) is None:
        raise HTTPException(status_code=404, detail="user not found")
    cfg = auth.load_user_config(username)
    if cfg is None:
        return JSONResponse({"error": "user not found"}, status_code=404)
    return JSONResponse({"username": username, "config": cfg,
                         "toml": auth.user_config_text(username)})


@app.put("/api/users/{username}/config")
def api_save_user_config_admin(username: str, body: ConfigTextBody,
                               request: Request = None):
    _require_user(request, admin=True)
    if auth.get_user(username) is None:
        raise HTTPException(status_code=404, detail="user not found")
    try:
        cfg = auth.save_user_config(username, body.toml)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return JSONResponse({"ok": True, "username": username, "config": cfg,
                         "toml": auth.user_config_text(username)})


@app.get("/api/kinds")
def api_kinds(q: str = "", request: Request = None, section: str = "",
              full: int = 0):
    _require_request_access(request)
    user = current_user(request)
    needle = q.strip().lower()
    wanted_section = section.strip()
    out = []
    allowed = [b for b in schema.BUNDLED
               if _section_ok(user, schema.section_of(b))]
    total = len(allowed)
    limit = 400 if (wanted_section or full) else 80
    for b in allowed:
        if wanted_section and schema.section_of(b) != wanted_section:
            continue
        if needle:
            hay = " ".join((b.key, b.label, b.api_version, b.blurb,
                            schema.section_of(b))).lower()
            if needle not in hay:
                continue
        out.append(_bundle_json(b))
        if len(out) >= limit:
            break
    sections = [s for s in docdata_sections() if _section_ok(user, s)]
    return JSONResponse({"kinds": out, "total": total,
                         "sections": sections})


@app.get("/api/nav")
def api_nav(request: Request = None):
    """Role-based navigation: sections, editor areas, and tools."""
    user = current_user(request)
    role = (user or {}).get("role") or "all"
    sections = []
    for name, items in schema.sections():
        if not _section_ok(user, name):
            continue
        sections.append({"name": name, "count": len(items),
                         "keys": [schema.BUNDLED[i].key for i in items]})
    def _entry(entry):
        return bool(roles.entry_allowed(role, entry))

    allowed_entries = {
        "crds": _entry(("area", "crds")),
        "cli": _entry(("area", "cli")),
        "helm": _entry(("helm",)),
        "library": _entry(("library",)),
        "import": _entry(("import",)),
        "cluster": _entry(("cluster",)),
        "resources": _entry(("resources",)),
        "events": _entry(("events",)),
        "logs": _entry(("logs",)),
        "security": _entry(("security",)),
        "nodes": _entry(("nodes",)),
        "ingress": _entry(("ingress",)),
        "storage": _entry(("storage",)),
        "rbac": _entry(("rbac",)),
        "netpol": _entry(("netpol",)),
        "finalizers": _entry(("finalizers",)),
        "quota": _entry(("quota",)),
        "contexts": _entry(("contexts",)),
        "portforwards": _entry(("portforwards",)),
        "history": _entry(("history",)),
        "changelog": _entry(("changelog",)),
        "imagepull": _entry(("imagepull",)),
        "stacks": _entry(("stacks",)),
        "drift": _entry(("drift",)),
        "backups": _entry(("backups",)),
        "diagram": _entry(("diagram",)),
        "plugins": _entry(("plugins",)),
        "profiles": _entry(("profiles",)),
        "services": _entry(("services",)),
        "dashboard": _entry(("backups",)) or _entry(("drift",)),
    }
    tools = []
    if user and user.get("username"):
        try:
            tools = workspaces.user_tools(user["username"], role=role)
        except Exception:
            tools = roles.allowed_tools(role)
    else:
        tools = roles.allowed_tools(role)
    return JSONResponse({
        "role": role,
        "role_label": roles.role_label(role),
        "sections": sections,
        "entries": allowed_entries,
        "tools": tools,
        "is_admin": bool(user and role in ("all", "cluster_admin")),
    })


@app.get("/api/annotations")
def api_annotations(request: Request = None):
    """Known annotation and label keys with possible values and descriptions."""
    _require_request_access(request, scope="read")
    return JSONResponse({"annotations": ann_mod.all_annotation_items(),
                         "labels": ann_mod.all_label_items()})


def docdata_sections():
    return [name for name, _items in schema.sections()]


@app.get("/api/schema/resolve")
def api_schema_resolve(api_version: str = "", kind: str = "",
                       request: Request = None):
    """Find the bundled schema key for an apiVersion/kind pair."""
    user = _require_request_access(request, scope="read")
    kind = (kind or "").strip()
    api_version = (api_version or "").strip()
    if not kind:
        return JSONResponse({"error": "kind is required"}, status_code=400)
    matches = [b for b in schema.BUNDLED if b.label == kind]
    exact = [b for b in matches if not api_version or b.api_version == api_version]
    entry = (exact or matches or [None])[0]
    if entry is None or not _section_ok(user, schema.section_of(entry)):
        return JSONResponse({"error": "no bundled schema for this kind"},
                            status_code=404)
    try:
        crd = schema.load_crd(entry.key)
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)
    return JSONResponse({
        "key": entry.key,
        "kind": crd.kind,
        "api_version": crd.api_version,
        "description": crd.description,
        "section": schema.section_of(entry),
        "root": {"name": "", "kind": _kind_json(crd.root.kind)},
    })


@app.get("/api/schema/{key}")
def api_schema(key: str, request: Request = None):
    user = _require_request_access(request)
    role = (user or {}).get("role")
    known = {b.key: b for b in schema.BUNDLED}
    if key not in known:
        return JSONResponse({"error": "unknown kind"}, status_code=404)
    if not _section_ok(user, schema.section_of(known[key])):
        return JSONResponse({"error": "role cannot open this section"}, status_code=403)
    try:
        crd = schema.load_crd(key)
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)
    return JSONResponse({
        "key": key,
        "kind": crd.kind,
        "api_version": crd.api_version,
        "description": crd.description,
        "root": {"name": "", "kind": _kind_json(crd.root.kind)},
    })


class EmitBody(BaseModel):
    key: str
    values: dict = {}
    comments: bool = True
    indent: int = 2
    wrap: int = 78


@app.post("/api/emit")
def api_emit(body: EmitBody, request: Request = None):
    user = _require_request_access(request)
    role = (user or {}).get("role")
    try:
        crd = schema.load_crd(body.key)
        known = next((b for b in schema.BUNDLED if b.key == body.key), None)
        if known is not None and not _section_ok(user, schema.section_of(known)):
            return JSONResponse({"error": "role cannot open this section"}, status_code=403)
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    indent = min(max(int(body.indent), 1), 16)
    wrap = min(max(int(body.wrap), 20), 500)
    with _EMIT_LOCK:
        old_i, old_w = emit.INDENT, emit.WRAP
        emit.set_format(indent=indent, wrap=wrap)
        try:
            text, warns = emit.render_docs([(crd, body.values)], body.comments)
        finally:
            emit.set_format(indent=old_i, wrap=old_w)
    return JSONResponse({"yaml": text, "warnings": warns})


class RenderBody(BaseModel):
    template: str = ""
    values: str = ""
    release: dict = {}
    chart: str = ""
    tpl_files: dict = {}


@app.post("/api/render-template")
def api_render_template(body: RenderBody):
    try:
        text = helm.expand_helm(body.template, body.values, body.release,
                                body.chart or None, body.tpl_files or None)
    except Exception as e:
        return JSONResponse({"error": str(e), "output": ""}, status_code=200)
    return JSONResponse({"output": text})


class HelmAutocompleteBody(BaseModel):
    template: str = ""
    cursor: int = 0
    values: str = ""
    release: dict = {}
    chart: str = ""
    tpl_files: dict = {}


@app.post("/api/helm/autocomplete")
def api_helm_autocomplete(body: HelmAutocompleteBody, request: Request = None):
    _require_request_access(request, scope="read")
    res = helm.helm_autocomplete(
        body.template, body.cursor, body.values, body.release,
        body.chart or None, body.tpl_files or None)
    return JSONResponse(res)


# ---- notes, templates, approvals, audit, workspaces -----------------------

class NoteBody(BaseModel):
    path: str
    note: str
    author: str = ""


class TemplateBody(BaseModel):
    name: str
    body: str
    description: str = ""
    group: str = ""
    update: bool = False


class RenderTemplateBody(BaseModel):
    variables: dict = {}
    strict: bool = False


class ApprovalBody(BaseModel):
    path: str = ""
    manifest: str = ""
    message: str = ""
    group: str = ""
    requester: str = ""


class DecisionBody(BaseModel):
    note: str = ""
    reviewer: str = ""


@app.get("/api/notes")
def api_notes(path: str = "", request: Request = None):
    user = _require_request_access(request, scope="read")
    rows = notes.list_notes(path=path or None, author=(user or {}).get("username") if not path else None)
    return JSONResponse({"notes": rows})


@app.post("/api/notes")
def api_add_note(body: NoteBody, request: Request = None):
    user = _require_request_access(request, scope="write")
    author = body.author or (user or {}).get("username") or "web"
    try:
        row = notes.add_note(body.path, body.note, author=author)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    return JSONResponse({"ok": True, "note": row})


@app.delete("/api/notes/{note_id}")
def api_delete_note(note_id: str, request: Request = None):
    user = _require_request_access(request)
    ok = notes.delete_note(note_id, actor=(user or {}).get("username") or "web")
    return JSONResponse({"ok": ok})


@app.get("/api/templates")
def api_templates(group: str = "", request: Request = None):
    _require_request_access(request, scope="read")
    rows = [{k: v for k, v in t.items() if k != "body"}
            for t in templates_mod.list_templates(group=group or None)]
    return JSONResponse({"templates": rows})


@app.post("/api/templates")
def api_save_template(body: TemplateBody, request: Request = None):
    user = _require_request_access(request, scope="write")
    try:
        tpl = templates_mod.save_template(body.name, body.body, description=body.description,
                                          group=body.group,
                                          username=(user or {}).get("username") or "web",
                                          update=body.update)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    return JSONResponse({"ok": True, "template": tpl})


@app.post("/api/templates/{name}/render")
def api_library_render(name: str, body: RenderTemplateBody, request: Request = None):
    _require_request_access(request)
    try:
        text = templates_mod.render_template(name, body.variables, strict=body.strict)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=404)
    return JSONResponse({"yaml": text, "text": text})


@app.delete("/api/templates/{name}")
def api_delete_template(name: str, request: Request = None):
    _require_request_access(request)
    return JSONResponse({"ok": templates_mod.delete_template(name)})


@app.get("/api/approvals")
def api_approvals(status: str = "", request: Request = None):
    user = _require_request_access(request, scope="read")
    rows = approvals.list_requests(status=status or None,
                                   requester=(user or {}).get("username") if not status else None)
    return JSONResponse({"requests": rows})


@app.post("/api/approvals")
def api_submit_approval(body: ApprovalBody, request: Request = None):
    user = _require_request_access(request, scope="write")
    try:
        req = approvals.submit(path=body.path, manifest=body.manifest, message=body.message,
                               group=body.group, requester=body.requester or (user or {}).get("username") or "web",
                               actor=(user or {}).get("username") or "web")
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    return JSONResponse({"ok": True, "request": req})


@app.post("/api/approvals/{req_id}/approve")
def api_approve(req_id: str, body: DecisionBody = None, request: Request = None):
    user = _require_request_access(request, scope="approve")
    who = (body.reviewer if body else "") or (user or {}).get("username") or "web"
    try:
        req = approvals.decide(req_id, True, reviewer=who,
                               note=(body.note if body else ""))
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    return JSONResponse({"ok": True, "request": req})


@app.post("/api/approvals/{req_id}/reject")
def api_reject(req_id: str, body: DecisionBody = None, request: Request = None):
    user = _require_request_access(request, scope="approve")
    who = (body.reviewer if body else "") or (user or {}).get("username") or "web"
    try:
        req = approvals.decide(req_id, False, reviewer=who,
                               note=(body.note if body else ""))
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    return JSONResponse({"ok": True, "request": req})


@app.get("/api/audit")
def api_audit(limit: int = 100, request: Request = None):
    user = _require_request_access(request, scope="read")
    rows = audit.list_entries(limit=limit, actor=(user or {}).get("username") if user else None)
    return JSONResponse({"entries": rows})


@app.get("/api/search")
def api_search(q: str = "", types: str = "", group: str = "", limit: int = 50,
               request: Request = None):
    _require_request_access(request, scope="read")
    rows = search_mod.search(q, types=types or None, group=group or None,
                             limit=limit)
    return JSONResponse({"query": q, "count": len(rows), "results": rows})


class PathBody(BaseModel):
    save_dir: str = "."
    name: str = "db"


@app.post("/api/path")
def api_path(body: PathBody):
    return JSONResponse({"path": emit_path(body.save_dir, body.name)})


def emit_path(save_dir, name):
    base = (save_dir or ".").strip() or "."
    fn = f"{name or 'KIND'}.yaml"
    if base in (".", ""):
        return os.path.normpath(fn)
    return os.path.normpath(os.path.join(base, fn))


def _manifest_root(group, user):
    if group:
        info = workspaces.get_group(group)
        if info is None:
            raise HTTPException(status_code=404, detail="group not found")
        if user and user.get("role") not in ("all", "cluster_admin"):
            names = [g["name"] for g in workspaces.user_groups(user["username"])]
            if info["name"] not in names:
                raise HTTPException(status_code=403, detail="not a member of this group")
        return info["workspace"], info["name"]
    if user:
        return auth.ensure_user_home(user["username"]), ""
    cfg = config_mod.load_safe()
    raw = str(cfg.get("save_dir") or ".").strip() or "."
    return os.path.abspath(os.path.expanduser(raw)), ""


def _safe_manifest_rel(path):
    text = str(path or "").strip().replace("\\", "/")
    while text.startswith("./"):
        text = text[2:]
    if not text or text.startswith("/") or ".." in text.split("/"):
        raise HTTPException(status_code=400, detail="invalid manifest path")
    return text


def _manifest_target(root, rel):
    target = os.path.abspath(os.path.join(root, rel))
    base = os.path.abspath(root)
    if target != base and not target.startswith(base + os.sep):
        raise HTTPException(status_code=400, detail="invalid manifest path")
    return target


def _parse_manifest_text(text):
    try:
        docs = list(yaml.safe_load_all(str(text or "")))
    except yaml.YAMLError as exc:
        return {"ok": False, "error": f"invalid YAML: {exc}", "documents": [],
                "count": 0}
    docs = [d for d in docs if d is not None]
    if not docs:
        return {"ok": False, "error": "manifest is empty", "documents": [],
                "count": 0}
    items = []
    for index, doc in enumerate(docs):
        if not isinstance(doc, dict):
            return {"ok": False,
                    "error": f"document {index + 1} is not a mapping",
                    "documents": [], "count": 0}
        meta = doc.get("metadata") if isinstance(doc.get("metadata"), dict) else {}
        docs_annotations = meta.get("annotations") if isinstance(
            meta.get("annotations"), dict) else {}
        items.append({
            "index": index + 1,
            "api_version": str(doc.get("apiVersion") or ""),
            "kind": str(doc.get("kind") or ""),
            "name": str(meta.get("name") or ""),
            "namespace": str(meta.get("namespace") or ""),
            "cluster": str(docs_annotations.get("crdforge.io/cluster") or ""),
        })
    schema = validate.check_text(str(text or ""))
    return {"ok": True, "error": None, "documents": items, "count": len(items),
            "schema": {"ok": bool(schema.get("ok")),
                       "errors": schema.get("errors") or [],
                       "warnings": schema.get("warnings") or [],
                       "unknown_kinds": schema.get("unknown_kinds") or []}}


@app.get("/api/manifests")
def api_list_manifests(group: str = "", request: Request = None):
    user = _require_request_access(request, scope="read")
    root, selected = _manifest_root(group, user)
    os.makedirs(root, exist_ok=True)
    files = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
        for name in sorted(filenames):
            if not name.lower().endswith((".yaml", ".yml")):
                continue
            full = os.path.join(dirpath, name)
            rel = os.path.relpath(full, root).replace("\\", "/")
            try:
                st = os.stat(full)
            except OSError:
                continue
            files.append({"path": rel, "name": name, "size": st.st_size,
                          "updated_at": st.st_mtime})
    return JSONResponse({"ok": True, "root": root, "group": selected,
                         "files": files})


@app.get("/api/manifests/file")
def api_read_manifest(path: str = "", group: str = "", request: Request = None):
    _require_request_access(request, scope="read")
    user = current_user(request)
    root, _selected = _manifest_root(group, user)
    rel = _safe_manifest_rel(path)
    target = _manifest_target(root, rel)
    if not os.path.isfile(target):
        raise HTTPException(status_code=404, detail="manifest not found")
    with open(target, encoding="utf-8") as fh:
        text = fh.read()
    return JSONResponse({"ok": True, "path": rel, "text": text,
                         "validation": _parse_manifest_text(text)})


class ManifestValidateBody(BaseModel):
    text: str = ""


@app.post("/api/manifests/validate")
def api_validate_manifest(body: ManifestValidateBody, request: Request = None):
    _require_request_access(request, scope="read")
    return JSONResponse(_parse_manifest_text(body.text))


class ManifestSaveBody(BaseModel):
    path: str
    text: str
    group: str = ""
    cluster: str = ""
    submit_approval: bool = False
    message: str = ""


@app.put("/api/manifests/file")
def api_save_manifest(body: ManifestSaveBody, request: Request = None):
    user = _require_request_access(request, scope="write")
    root, selected = _manifest_root(body.group, user)
    rel = _safe_manifest_rel(body.path)
    if not rel.lower().endswith((".yaml", ".yml")):
        raise HTTPException(status_code=400, detail="manifest path must end in .yaml or .yml")
    validation = _parse_manifest_text(body.text)
    if not validation.get("ok"):
        raise HTTPException(status_code=400, detail=validation.get("error"))
    if user:
        cfg = auth.load_user_config(user["username"])
        if cfg is None:
            cfg = config_mod.load_safe()
        default_cluster = str(body.cluster or cfg.get("kube_context") or "default").strip()
        for doc in validation["documents"]:
            cluster_name = doc.get("cluster") or default_cluster
            ns = doc.get("namespace") or str(cfg.get("default_namespace") or "default").strip()
            try:
                permissions.require(
                    user["username"], cluster=cluster_name, namespace=ns,
                    access="write", role=user.get("role"))
            except PermissionError as exc:
                raise HTTPException(status_code=403, detail=str(exc))
    target = _manifest_target(root, rel)
    os.makedirs(os.path.dirname(target) or root, exist_ok=True)
    with open(target, "w", encoding="utf-8") as fh:
        fh.write(str(body.text))
    actor = (user or {}).get("username") or "web"
    try:
        versions.record_manifest(target, body.text, actor=actor,
                                 context=body.cluster or "web-editor",
                                 detail=f"group={selected}")
    except Exception:
        pass
    try:
        audit.log("manifest.save", target, f"group={selected}", actor=actor)
    except Exception:
        pass
    approval = None
    if body.submit_approval:
        try:
            approval = approvals.submit(
                path=target, manifest=body.text,
                message=body.message or f"Save {rel}",
                group=selected, requester=actor, actor=actor)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
    return JSONResponse({"ok": True, "path": rel, "saved": target,
                         "validation": validation, "approval": approval})


# ---- Helm chart builder API ----------------------------------------------


def _chart_root(group, user):
    root, selected = _manifest_root(group, user)
    os.makedirs(root, exist_ok=True)
    return root, selected


def _safe_rel_file(path, suffixes=None, label="path"):
    rel = _safe_manifest_rel(path)
    if suffixes and not rel.lower().endswith(tuple(suffixes)):
        raise HTTPException(status_code=400,
                            detail=f"{label} must end in " + ", ".join(suffixes))
    return rel


@app.get("/api/charts")
def api_list_charts(group: str = "", request: Request = None):
    user = _require_request_access(request, scope="read")
    root, selected = _chart_root(group, user)
    charts = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
        rel = os.path.relpath(dirpath, root).replace("\\", "/")
        depth = 0 if rel == "." else rel.count("/") + 1
        if depth > 4:
            dirnames[:] = []
            continue
        if "Chart.yaml" in filenames or "templates" in dirnames:
            if rel != ".":
                charts.append({"path": rel,
                               "name": os.path.basename(dirpath)})
            dirnames[:] = []
    return JSONResponse({"ok": True, "root": root, "group": selected,
                         "charts": charts})


@app.get("/api/chart")
def api_read_chart(path: str = "", group: str = "", request: Request = None):
    _require_request_access(request, scope="read")
    user = current_user(request)
    root, selected = _chart_root(group, user)
    rel = _safe_manifest_rel(path)
    target = _manifest_target(root, rel)
    try:
        info = helm.read_chart(target)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    templates = [{"path": name, "text": text}
                 for name, text in info["templates"]]
    return JSONResponse({
        "ok": True, "path": rel, "root": info["root"],
        "group": selected,
        "chart": info["chart_text"] or "",
        "values": info["values_text"] or "",
        "templates": templates,
        "tpl_files": info["tpl_files"],
        "release": {"Name": "my-release", "Namespace": "default"},
    })


class ChartSaveBody(BaseModel):
    path: str
    group: str = ""
    chart: str = ""
    values: str = ""
    templates: dict[str, str] = {}
    tpl_files: dict[str, str] = {}
    delete_templates: list[str] = []
    delete_tpl_files: list[str] = []


@app.put("/api/chart")
def api_save_chart(body: ChartSaveBody, request: Request = None):
    user = _require_request_access(request, scope="write")
    root, selected = _chart_root(body.group, user)
    rel = _safe_manifest_rel(body.path)
    chart_root = _manifest_target(root, rel)
    tdir = os.path.join(chart_root, "templates")
    os.makedirs(tdir, exist_ok=True)
    with open(os.path.join(chart_root, "Chart.yaml"), "w", encoding="utf-8") as fh:
        fh.write(body.chart or "apiVersion: v2\nname: chart\nversion: 0.1.0\n")
    with open(os.path.join(chart_root, "values.yaml"), "w", encoding="utf-8") as fh:
        fh.write(body.values or "# default values\n")
    for name, text in (body.templates or {}).items():
        # Helm renders any non-partial file under templates/, so keep the
        # user's file name and extension (yaml, tpl, txt, or none).
        trel = _safe_manifest_rel(name)
        if not trel:
            continue
        dest = _manifest_target(tdir, trel)
        os.makedirs(os.path.dirname(dest) or tdir, exist_ok=True)
        with open(dest, "w", encoding="utf-8") as fh:
            fh.write(str(text))
    for name in body.delete_templates or []:
        trel = _safe_manifest_rel(name)
        dest = _manifest_target(tdir, trel)
        if os.path.isfile(dest):
            os.remove(dest)
    for name in body.delete_tpl_files or []:
        trel = _safe_manifest_rel(name)
        if not trel.lower().endswith(".tpl"):
            trel += ".tpl"
        dest = _manifest_target(tdir, trel)
        if os.path.isfile(dest):
            os.remove(dest)
    for name, text in (body.tpl_files or {}).items():
        trel = _safe_manifest_rel(name)
        if not trel.lower().endswith(".tpl"):
            trel += ".tpl"
        dest = _manifest_target(tdir, trel)
        os.makedirs(os.path.dirname(dest) or tdir, exist_ok=True)
        with open(dest, "w", encoding="utf-8") as fh:
            fh.write(str(text))
    actor = (user or {}).get("username") or "web"
    try:
        audit.log("chart.save", chart_root, f"group={selected}", actor=actor)
    except Exception:
        pass
    return JSONResponse({"ok": True, "path": rel, "saved": chart_root,
                         "group": selected})


class ChartRenderBody(BaseModel):
    chart: str = ""
    values: str = ""
    release: dict = {}
    templates: dict[str, str] = {}
    tpl_files: dict[str, str] = {}


@app.post("/api/chart/render")
def api_render_chart(body: ChartRenderBody, request: Request = None):
    _require_request_access(request, scope="read")
    out_parts = []
    items = []
    warnings = []
    errors = []
    for name in sorted((body.templates or {}).keys()):
        text = body.templates[name]
        try:
            rendered = helm.expand_helm(text, body.values, body.release,
                                        body.chart or None,
                                        body.tpl_files or None)
        except Exception as exc:
            errors.append(f"{name}: {exc}")
            continue
        rendered = rendered.strip("\n")
        if not rendered.strip():
            continue
        warnings.extend([f"{name}: {w}" for w in _parse_manifest_text(rendered).get(
            "schema", {}).get("warnings", [])])
        parsed = _parse_manifest_text(rendered)
        for doc in parsed.get("documents") or []:
            doc["template"] = name
            items.append(doc)
        out_parts.append(f"# Source: {name}\n{rendered}\n")
    if out_parts:
        out_parts[0] = out_parts[0].lstrip("\n")
    return JSONResponse({"ok": not errors, "output": "---\n".join(out_parts),
                         "items": items, "warnings": warnings,
                         "errors": errors})


class NamespaceRequestBody(BaseModel):
    group: str
    namespace: str
    cluster: str = ""
    reason: str = ""
    cpu: str = ""
    memory: str = ""
    storage: str = ""


class NamespaceDecisionBody(BaseModel):
    note: str = ""
    reviewer: str = ""


class NamespaceProvisionBody(BaseModel):
    context: str = ""
    apply: bool = False


@app.get("/api/namespaces")
def api_namespaces(status: str = "", group: str = "", request: Request = None):
    user = _require_request_access(request, scope="read")
    rows = namespaces.list_requests(status=status or None, group=group or None)
    if user and user.get("role") not in ("all", "cluster_admin"):
        allowed = {g["name"] for g in workspaces.user_groups(user["username"])}
        rows = [r for r in rows if r.get("group") in allowed]
    return JSONResponse({"requests": rows})


@app.post("/api/namespaces")
def api_request_namespace(body: NamespaceRequestBody, request: Request = None):
    user = _require_request_access(request, scope="write")
    actor = (user or {}).get("username") or "web"
    if user and user.get("role") not in ("all", "cluster_admin"):
        allowed = {g["name"] for g in workspaces.user_groups(user["username"])}
        if body.group not in allowed:
            raise HTTPException(status_code=403, detail="not a member of this group")
    try:
        row = namespaces.request_namespace(
            body.group, body.namespace, cluster_name=body.cluster,
            requester=actor, reason=body.reason, cpu=body.cpu,
            memory=body.memory, storage=body.storage, actor=actor)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return JSONResponse({"ok": True, "request": row})


@app.post("/api/namespaces/{req_id}/approve")
def api_approve_namespace(req_id: str, body: NamespaceDecisionBody = None,
                           request: Request = None):
    user = _require_request_access(request, scope="approve")
    reviewer = (body.reviewer if body else "") or (user or {}).get("username") or "web"
    try:
        row = namespaces.approve_request(
            req_id, reviewer=reviewer, note=(body.note if body else ""),
            actor=(user or {}).get("username") or reviewer)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return JSONResponse({"ok": True, "request": row})


@app.post("/api/namespaces/{req_id}/reject")
def api_reject_namespace(req_id: str, body: NamespaceDecisionBody = None,
                          request: Request = None):
    user = _require_request_access(request, scope="approve")
    reviewer = (body.reviewer if body else "") or (user or {}).get("username") or "web"
    try:
        row = namespaces.reject_request(
            req_id, reviewer=reviewer, note=(body.note if body else ""),
            actor=(user or {}).get("username") or reviewer)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return JSONResponse({"ok": True, "request": row})


@app.post("/api/namespaces/{req_id}/provision")
def api_provision_namespace(req_id: str, body: NamespaceProvisionBody = None,
                            request: Request = None):
    user = _require_request_access(request, scope="apply")
    try:
        row = namespaces.provision_request(
            req_id, context=(body.context if body else "") or None,
            apply=bool(body.apply) if body else False,
            actor=(user or {}).get("username") or "web")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return JSONResponse({"ok": True, "request": row})


@app.get("/api/dashboard")
def api_dashboard(request: Request = None, scan: bool = False,
                  context: str = ""):
    _require_request_access(request, scope="read")
    if scan:
        _require_request_access(request, scope="write")
        for group in workspaces.list_groups():
            try:
                dashboard.scan_team_drift(group["name"], context=context or None)
            except ValueError:
                pass
    return JSONResponse(dashboard.team_dashboard())


@app.get("/api/quotas/{group}/manifest")
def api_quota_manifest(group: str, namespace: str = "default",
                       name: str = "crdforge-team-quota",
                       request: Request = None):
    _require_request_access(request, scope="read")
    try:
        from . import teamquota
        text = teamquota.resource_quota_manifest(group, namespace, name=name)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    return JSONResponse({"ok": True, "group": group, "namespace": namespace,
                         "name": name, "yaml": text})


@app.get("/api/permissions/check")
def api_permission_check(cluster: str = "", namespace: str = "",
                         access: str = "read", request: Request = None):
    user = _require_request_access(request, scope="read")
    if not user:
        return JSONResponse({"ok": True, "allowed": True})
    try:
        allowed = permissions.check(
            user["username"], cluster=cluster or None,
            namespace=namespace or None, access=access,
            role=user.get("role"))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return JSONResponse({"ok": True, "allowed": bool(allowed)})


# ---- web versions of the remaining TUI sections --------------------------

def _require_entry(request, entry, scope="read"):
    user = _require_request_access(request, scope=scope)
    if user is not None:
        if not roles.entry_allowed(user.get("role"), entry):
            raise HTTPException(status_code=403, detail="role cannot open this section")
    return user


def _web_cfg(request):
    _user, cfg = _user_config(request)
    return cfg or {}


def _workspace_root(request, group=""):
    user = current_user(request)
    root, _selected = _manifest_root(group, user)
    return os.path.abspath(root)


def _cluster_ctx(context, cfg):
    return ((context or "").strip()
            or str((cfg or {}).get("kube_context") or "").strip() or None)


def _run_json(res):
    if isinstance(res, dict):
        return res
    return {"ok": bool(getattr(res, "ok", False)),
            "out": getattr(res, "out", "") or "",
            "err": getattr(res, "err", "") or ""}


# ---- manifest library -----------------------------------------------------

@app.get("/api/library")
def api_library(group: str = "", request: Request = None):
    _require_entry(request, ("library",))
    root = _workspace_root(request, group)
    rows = []
    for row in manifestlib.list_manifests(root):
        rel = os.path.relpath(row["path"], root).replace("\\", "/")
        rows.append({"name": row["name"], "path": rel,
                     "size": row.get("size", 0), "mtime": row.get("mtime", 0)})
    return JSONResponse({"ok": True, "root": root, "files": rows})


@app.get("/api/library/versions")
def api_library_versions(path: str = "", group: str = "",
                         request: Request = None):
    _require_entry(request, ("library",))
    root = _workspace_root(request, group)
    rel = _safe_manifest_rel(path)
    target = _manifest_target(root, rel)
    vroot = manifestlib.versions_root_for_config(config_mod.config_path())
    rows = [{"name": v["name"], "size": v.get("size", 0),
             "mtime": v.get("mtime", 0)}
            for v in manifestlib.list_versions(target, vroot)]
    return JSONResponse({"ok": True, "path": rel, "versions": rows})


class LibraryRestoreBody(BaseModel):
    path: str
    version: str
    group: str = ""


@app.post("/api/library/restore")
def api_library_restore(body: LibraryRestoreBody, request: Request = None):
    _require_entry(request, ("library",), scope="write")
    root = _workspace_root(request, body.group)
    rel = _safe_manifest_rel(body.path)
    target = _manifest_target(root, rel)
    vroot = manifestlib.versions_root_for_config(config_mod.config_path())
    versions_list = manifestlib.list_versions(target, vroot)
    version = next((v for v in versions_list if v["name"] == body.version), None)
    if version is None:
        raise HTTPException(status_code=404, detail="version not found")
    manifestlib.snapshot_file(target, vroot)
    ok, err = manifestlib.restore_version(version["path"], target)
    if not ok:
        raise HTTPException(status_code=400, detail=err or "restore failed")
    return JSONResponse({"ok": True, "path": rel, "version": body.version})


@app.delete("/api/library")
def api_library_delete(path: str = "", group: str = "", request: Request = None):
    _require_entry(request, ("library",), scope="write")
    root = _workspace_root(request, group)
    rel = _safe_manifest_rel(path)
    target = _manifest_target(root, rel)
    if not os.path.isfile(target):
        raise HTTPException(status_code=404, detail="manifest not found")
    manifestlib.snapshot_file(target, manifestlib.versions_root_for_config(
        config_mod.config_path()))
    ok, err = manifestlib.delete_manifest(target)
    if not ok:
        raise HTTPException(status_code=400, detail=err or "delete failed")
    return JSONResponse({"ok": True, "path": rel})


@app.get("/api/library/diff")
def api_library_diff(path: str = "", group: str = "", context: str = "",
                     request: Request = None):
    _require_entry(request, ("library",))
    cfg = _web_cfg(request)
    root = _workspace_root(request, group)
    rel = _safe_manifest_rel(path)
    target = _manifest_target(root, rel)
    if not os.path.isfile(target):
        raise HTTPException(status_code=404, detail="manifest not found")
    res = cluster.diff_manifest(_cluster_ctx(context, cfg), target)
    return JSONResponse({"ok": res.ok, "out": res.out or "",
                         "err": res.err or "", "path": rel})


# ---- import live object ---------------------------------------------------

class ImportLiveBody(BaseModel):
    kind: str
    name: str
    namespace: str = ""
    context: str = ""


@app.post("/api/import/live")
def api_import_live(body: ImportLiveBody, request: Request = None):
    _require_entry(request, ("import",))
    cfg = _web_cfg(request)
    if not body.kind.strip() or not body.name.strip():
        raise HTTPException(status_code=400, detail="kind and name are required")
    res = cluster.get_object(_cluster_ctx(body.context, cfg), body.kind.strip(),
                             body.name.strip(), body.namespace.strip() or None)
    if not res.ok:
        raise HTTPException(status_code=400,
                            detail=(res.err or res.out or "kubectl get failed").strip()[:300])
    try:
        doc = yaml.safe_load(res.out)
    except yaml.YAMLError as exc:
        raise HTTPException(status_code=400, detail=f"invalid YAML from cluster: {exc}")
    if not isinstance(doc, dict):
        raise HTTPException(status_code=400, detail="kubectl did not return a YAML object")
    meta = doc.get("metadata")
    if isinstance(meta, dict):
        for field in ("resourceVersion", "uid", "creationTimestamp",
                      "generation", "managedFields", "selfLink"):
            meta.pop(field, None)
    doc.pop("status", None)
    try:
        text = yaml.safe_dump(doc, sort_keys=False)
    except yaml.YAMLError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    kind = str(doc.get("kind") or body.kind).strip().lower() or "object"
    name = str((meta or {}).get("name") or body.name).strip() or "object"
    filename = f"{kind}-{name}.yaml".replace("/", "-")
    return JSONResponse({"ok": True, "text": text, "filename": filename,
                         "kind": doc.get("kind"),
                         "api_version": doc.get("apiVersion")})


# ---- cluster overview, resources, events, logs ----------------------------

@app.get("/api/cluster/overview")
def api_cluster_overview(context: str = "", request: Request = None):
    _require_entry(request, ("cluster",))
    cfg = _web_cfg(request)
    data = cluster.cluster_overview(_cluster_ctx(context, cfg))
    data["ok"] = bool(data.get("ok", True))
    return JSONResponse(data)


@app.get("/api/cluster/resources")
def api_cluster_resources(kind: str = "pods", namespace: str = "",
                          context: str = "", request: Request = None):
    _require_entry(request, ("resources",))
    cfg = _web_cfg(request)
    ctx = _cluster_ctx(context, cfg)
    res = cluster.list_resources(ctx, kind or "pods", namespace.strip() or None)
    nsres = cluster.list_namespaces(ctx)
    return JSONResponse({"ok": not res.get("error"), "kind": kind or "pods",
                         "namespace": namespace, "rows": res.get("rows") or [],
                         "error": res.get("error"),
                         "namespaces": nsres.get("namespaces") or []})


class ResourceActionBody(BaseModel):
    action: str
    kind: str = "pods"
    name: str = ""
    namespace: str = ""
    replicas: int = 1
    key: str = ""
    value: str = ""
    local: int = 0
    remote: int = 0
    context: str = ""


@app.post("/api/cluster/resource/action")
def api_cluster_resource_action(body: ResourceActionBody,
                                request: Request = None):
    _require_entry(request, ("resources",), scope="write")
    cfg = _web_cfg(request)
    ctx = _cluster_ctx(body.context, cfg)
    ns = body.namespace.strip() or None
    action = body.action.strip().lower()
    if not body.name.strip():
        raise HTTPException(status_code=400, detail="resource name is required")
    if action == "scale":
        res = cluster.scale_resource(ctx, body.kind, body.name, body.replicas, ns)
    elif action == "restart":
        res = cluster.restart_resource(ctx, body.kind, body.name, ns)
    elif action == "delete":
        res = cluster.delete_resource(ctx, body.kind, body.name, ns)
    elif action == "label":
        if not body.key.strip() or not body.value.strip():
            raise HTTPException(status_code=400, detail="label key and value are required")
        res = cluster.label_resource(ctx, body.kind, body.name, ns,
                                     body.key.strip(), body.value.strip())
    elif action == "port-forward":
        if body.local <= 0 or body.remote <= 0:
            raise HTTPException(status_code=400, detail="local and remote ports are required")
        pf = cluster.start_port_forward(ctx, body.kind, body.name,
                                        body.namespace.strip(), body.local, body.remote)
        return JSONResponse(pf)
    else:
        raise HTTPException(status_code=400, detail=f"unknown resource action: {action}")
    return JSONResponse(_run_json(res))


@app.get("/api/cluster/events")
def api_cluster_events(namespace: str = "", context: str = "",
                       request: Request = None):
    _require_entry(request, ("events",))
    cfg = _web_cfg(request)
    data = cluster.get_events(_cluster_ctx(context, cfg), namespace.strip() or None)
    return JSONResponse({"ok": not data.get("error"), **data})


@app.get("/api/cluster/logs/pods")
def api_cluster_log_pods(context: str = "", request: Request = None):
    _require_entry(request, ("logs",))
    cfg = _web_cfg(request)
    data = cluster.list_pods(_cluster_ctx(context, cfg))
    return JSONResponse({"ok": not data.get("error"), **data})


@app.get("/api/cluster/logs")
def api_cluster_logs(pod: str = "", namespace: str = "", tail: int = 200,
                     container: str = "", previous: bool = False,
                     context: str = "", request: Request = None):
    _require_entry(request, ("logs",))
    if not pod.strip() or not namespace.strip():
        raise HTTPException(status_code=400, detail="pod and namespace are required")
    cfg = _web_cfg(request)
    tail = min(max(int(tail), 1), 5000)
    res = cluster.pod_logs(_cluster_ctx(context, cfg), namespace.strip(),
                           pod.strip(), tail=tail,
                           container=container.strip() or None,
                           previous=bool(previous))
    return JSONResponse({"ok": res.ok, "out": res.out or "", "err": res.err or "",
                         "metrics": cluster.summarize_logs(res.out or "")})


# ---- security, nodes, ingress, storage, rbac, finalizers, quota -----------

class SecurityScanBody(BaseModel):
    mode: str = "cluster"
    text: str = ""
    context: str = ""


@app.post("/api/cluster/security/scan")
def api_cluster_security_scan(body: SecurityScanBody, request: Request = None):
    _require_entry(request, ("security",))
    cfg = _web_cfg(request)
    mode = (body.mode or "cluster").strip().lower()
    if mode == "manifest":
        try:
            docs = [d for d in yaml.safe_load_all(body.text or "") if isinstance(d, dict)]
        except yaml.YAMLError as exc:
            raise HTTPException(status_code=400, detail=f"invalid YAML: {exc}")
        report = security.scan_manifest(docs)
    else:
        report = security.scan_cluster(_cluster_ctx(body.context, cfg))
    findings = report.get("findings") or []
    return JSONResponse({"ok": True, "mode": mode, "report": report,
                         "summary": security.summarize(findings)})


class SecurityExportBody(BaseModel):
    fmt: str = "md"
    context: str = ""


@app.post("/api/cluster/security/export")
def api_cluster_security_export(body: SecurityExportBody,
                                request: Request = None):
    _require_entry(request, ("security",))
    cfg = _web_cfg(request)
    fmt = "html" if (body.fmt or "").lower() == "html" else "md"
    data = report_mod.build_report_data(_cluster_ctx(body.context, cfg))
    text = report_mod.html(data) if fmt == "html" else report_mod.markdown(data)
    return JSONResponse({"ok": True, "fmt": fmt, "text": text,
                         "filename": f"cluster-report.{fmt}"})


@app.get("/api/cluster/nodes")
def api_cluster_nodes(context: str = "", request: Request = None):
    _require_entry(request, ("nodes",))
    cfg = _web_cfg(request)
    data = cluster.node_health(_cluster_ctx(context, cfg))
    return JSONResponse({"ok": not data.get("error"), **data})


class NodeActionBody(BaseModel):
    name: str
    action: str = "cordon"
    force: bool = False
    context: str = ""


@app.post("/api/cluster/nodes/action")
def api_cluster_node_action(body: NodeActionBody, request: Request = None):
    _require_entry(request, ("nodes",), scope="write")
    if not body.name.strip():
        raise HTTPException(status_code=400, detail="node name is required")
    cfg = _web_cfg(request)
    ctx = _cluster_ctx(body.context, cfg)
    action = (body.action or "").lower()
    if action == "cordon":
        res = cluster.cordon_node(ctx, body.name, True)
    elif action == "uncordon":
        res = cluster.cordon_node(ctx, body.name, False)
    elif action == "drain":
        res = cluster.drain_node(ctx, body.name, force=bool(body.force))
    else:
        raise HTTPException(status_code=400, detail="action must be cordon, uncordon, or drain")
    return JSONResponse(_run_json(res))


@app.get("/api/cluster/ingress")
def api_cluster_ingress(context: str = "", request: Request = None):
    _require_entry(request, ("ingress",))
    cfg = _web_cfg(request)
    return JSONResponse({"ok": True,
                         **cluster.ingress_certificates(_cluster_ctx(context, cfg))})


@app.get("/api/cluster/storage")
def api_cluster_storage(context: str = "", request: Request = None):
    _require_entry(request, ("storage",))
    cfg = _web_cfg(request)
    return JSONResponse({"ok": True,
                         **cluster.storage_overview(_cluster_ctx(context, cfg))})


@app.get("/api/cluster/rbac")
def api_cluster_rbac(context: str = "", request: Request = None):
    _require_entry(request, ("rbac",))
    cfg = _web_cfg(request)
    data = cluster.rbac_overview(_cluster_ctx(context, cfg))
    return JSONResponse({"ok": not data.get("error"), **data})


class CanIBody(BaseModel):
    text: str = ""
    context: str = ""


@app.post("/api/cluster/rbac/can-i")
def api_cluster_can_i(body: CanIBody, request: Request = None):
    _require_entry(request, ("rbac",))
    cfg = _web_cfg(request)
    try:
        parsed = cluster.parse_cani_request(body.text or "")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    res = cluster.can_i(_cluster_ctx(body.context, cfg), parsed)
    raw = "\n".join(x for x in ((res.out or "").strip(), (res.err or "").strip()) if x)
    return JSONResponse({"ok": res.ok, "allowed": cluster.can_i_allowed(res),
                         "request": parsed, "out": res.out or "", "err": res.err or "",
                         "text": raw})


@app.get("/api/cluster/finalizers")
def api_cluster_finalizers(kind: str = "pvc", namespace: str = "",
                           context: str = "", request: Request = None):
    _require_entry(request, ("finalizers",))
    cfg = _web_cfg(request)
    data = cluster.list_finalizers(_cluster_ctx(context, cfg), kind.strip() or "pvc",
                                   namespace.strip() or None)
    return JSONResponse({"ok": not data.get("error"), **data})


class FinalizerRemoveBody(BaseModel):
    kind: str
    name: str
    namespace: str = ""
    context: str = ""


@app.post("/api/cluster/finalizers/remove")
def api_cluster_finalizers_remove(body: FinalizerRemoveBody,
                                  request: Request = None):
    _require_entry(request, ("finalizers",), scope="write")
    if not body.kind.strip() or not body.name.strip():
        raise HTTPException(status_code=400, detail="kind and name are required")
    cfg = _web_cfg(request)
    res = cluster.remove_finalizers(_cluster_ctx(body.context, cfg), body.kind,
                                    body.name, body.namespace.strip(), [])
    return JSONResponse(_run_json(res))


@app.get("/api/cluster/quota")
def api_cluster_quota(context: str = "", request: Request = None):
    _require_entry(request, ("quota",))
    cfg = _web_cfg(request)
    data = cluster.quota_overview(_cluster_ctx(context, cfg))
    return JSONResponse({"ok": not data.get("error"), **data})


# ---- network policy builder ----------------------------------------------

@app.get("/api/netpol/fields")
def api_netpol_fields(request: Request = None):
    _require_entry(request, ("netpol",))
    return JSONResponse({"ok": True, "fields": [
        {"id": i, "label": label, "default": default}
        for i, label, default in netpol.FIELDS]})


class NetpolPreviewBody(BaseModel):
    values: dict = {}


@app.post("/api/netpol/preview")
def api_netpol_preview(body: NetpolPreviewBody, request: Request = None):
    _require_entry(request, ("netpol",))
    text = netpol.policy_yaml(body.values or {})
    return JSONResponse({"ok": True, "yaml": text,
                         "policy": netpol.build_policy(body.values or {})})


class NetpolSaveBody(BaseModel):
    values: dict = {}
    group: str = ""


@app.post("/api/netpol/save")
def api_netpol_save(body: NetpolSaveBody, request: Request = None):
    _require_entry(request, ("netpol",), scope="write")
    root = _workspace_root(request, body.group)
    text = netpol.policy_yaml(body.values or {})
    policy = netpol.build_policy(body.values or {})
    name = str((policy.get("metadata") or {}).get("name") or "policy")
    safe = "".join(ch if ch.isalnum() or ch in "-_." else "-" for ch in name)
    rel = f"netpol-{safe}.yaml"
    target = _manifest_target(root, rel)
    os.makedirs(os.path.dirname(target) or root, exist_ok=True)
    with open(target, "w", encoding="utf-8") as fh:
        fh.write(text)
    return JSONResponse({"ok": True, "path": rel, "yaml": text})


# ---- CLI tools ------------------------------------------------------------

def _flag_json(d):
    return {"id": d.id, "label": d.label, "help": d.help,
            "kind": d.kind.ty, "multiline": bool(d.kind.multiline),
            "values": d.kind.values, "positional": bool(d.positional),
            "equals": bool(d.equals), "default_on": bool(d.default_on),
            "required": bool(d.required)}


def _cli_state(key, action=""):
    state = clitools.make_state(key)
    if action and state.action_def(action) is not None:
        state.pick_action(action)
    return state


def _cli_payload(key, state):
    actions = []
    for a in state.actions():
        actions.append({"id": a.action, "label": a.label, "blurb": a.blurb,
                        "word": a.word, "binary": a.binary})
    selected = state.action
    defs = state.flags_for_action(selected) if selected else []
    kinds = state.kinds_for_action(selected) if selected else []
    pipeline = state.pipeline_for_action(selected) if selected else []
    return {"ok": True, "tool": key, "title": state.tool_title(),
            "actions": actions, "action": selected,
            "flags": [_flag_json(d) for d in defs],
            "kinds": kinds, "name_required": state.name_required_action(selected) if selected else False,
            "binary": state.binary_for(selected) if selected else "",
            "pipeline": list(pipeline)}


@app.get("/api/cli/tools")
def api_cli_tools(request: Request = None):
    user = _require_entry(request, ("area", "cli"))
    role = (user or {}).get("role")
    tools = []
    for key in clitools.TOOL_KEYS:
        if user is not None and not roles.tool_allowed(role, key):
            continue
        meta = clitools.TOOL_META.get(key, {})
        tools.append({"key": key, "label": meta.get("label", key),
                      "command": meta.get("command", key),
                      "blurb": meta.get("blurb", ""),
                      "search": meta.get("search", "")})
    return JSONResponse({"ok": True, "tools": tools})


@app.get("/api/cli/tool")
def api_cli_tool(key: str = "kubectl", action: str = "",
                 request: Request = None):
    user = _require_entry(request, ("area", "cli"))
    if user is not None:
        if not roles.tool_allowed((user or {}).get("role"), key):
            raise HTTPException(status_code=403, detail="role cannot use this tool")
    try:
        state = _cli_state(key, action)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    return JSONResponse(_cli_payload(key, state))


class CliCommandBody(BaseModel):
    tool: str = "kubectl"
    action: str = "get"
    kind: str = ""
    name: str = ""
    namespace: str = ""
    flags: dict = {}
    exec_cmd: str = ""
    extra_args: str = ""
    custom_tail: str = ""
    context: str = ""


@app.post("/api/cli/command")
def api_cli_command(body: CliCommandBody, request: Request = None):
    user = _require_entry(request, ("area", "cli"))
    if user is not None and not roles.tool_allowed((user or {}).get("role"), body.tool):
        raise HTTPException(status_code=403, detail="role cannot use this tool")
    try:
        state = _cli_state(body.tool, body.action)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    if state.action is None:
        raise HTTPException(status_code=400, detail="unknown action")
    state.kind = (body.kind or "").strip()
    state.name = (body.name or "").strip()
    state.exec_cmd = body.exec_cmd or ""
    state.extra_args = body.extra_args or ""
    state.custom_tail = body.custom_tail or ""
    flags = body.flags or {}
    for d in state.flags_for_action(state.action):
        if d.id not in flags:
            continue
        v = flags[d.id]
        if d.kind.ty == "toggle":
            state.set_flag(d.id, kubectl.FlagValue("bool", bool(v)))
        elif d.kind.ty == "choice":
            if str(v) == kubectl.JSONPATH_CHOICE:
                state.set_flag(d.id, kubectl.FlagValue("jsonpath", ""))
            else:
                state.set_flag(d.id, kubectl.FlagValue("choice", str(v)))
        else:
            state.set_flag(d.id, kubectl.FlagValue("text", str(v)))
    if body.namespace.strip():
        state.set_flag("namespace", kubectl.FlagValue("text", body.namespace.strip()))
    cmd = kubectl.command_text(state) or ""
    res = {"ok": True, "command": cmd, "warnings": kubectl.warnings(state),
           "tool": body.tool, "action": state.action,
           "binary": state.binary_for(state.action)}
    return JSONResponse(res)


class CliRunBody(BaseModel):
    command: str
    tool: str = ""
    context: str = ""


@app.post("/api/cli/run")
def api_cli_run(body: CliRunBody, request: Request = None):
    _require_entry(request, ("area", "cli"), scope="write")
    command = (body.command or "").strip()
    if not command:
        raise HTTPException(status_code=400, detail="command is required")
    try:
        args = shlex.split(command)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if not args:
        raise HTTPException(status_code=400, detail="command is required")
    cfg = _web_cfg(request)
    context = _cluster_ctx(body.context, cfg)
    if context and args[0] == "kubectl" and "--context" not in args:
        args = [args[0], "--context", context] + args[1:]
    try:
        timeout = int(cfg.get("command_timeout") or 60)
    except (TypeError, ValueError):
        timeout = 60
    try:
        proc = subprocess.run(args, capture_output=True, text=True,
                              timeout=max(1, min(timeout, 600)), cwd=_workspace_root(request))
        out, err, code = proc.stdout or "", proc.stderr or "", proc.returncode
        ok = code == 0
    except FileNotFoundError:
        out, err, code, ok = "", f"{args[0]} is not installed or not on PATH", 127, False
    except subprocess.TimeoutExpired:
        out, err, code, ok = "", f"command timed out after {timeout}s", 124, False
    except OSError as exc:
        out, err, code, ok = "", str(exc), 1, False
    if ok:
        try:
            history_mod.add(command)
        except Exception:
            pass
    return JSONResponse({"ok": ok, "out": out, "err": err, "code": code})


@app.get("/api/history")
def api_history(request: Request = None):
    _require_entry(request, ("history",))
    return JSONResponse({"ok": True, "commands": history_mod.load()})


class HistoryAddBody(BaseModel):
    command: str


@app.post("/api/history")
def api_history_add(body: HistoryAddBody, request: Request = None):
    _require_entry(request, ("history",), scope="write")
    if not body.command.strip():
        raise HTTPException(status_code=400, detail="command is required")
    return JSONResponse({"ok": True, "commands": history_mod.add(body.command)})


@app.delete("/api/history")
def api_history_delete(command: str = "", request: Request = None):
    _require_entry(request, ("history",), scope="write")
    items = history_mod.remove(command) if command else history_mod.clear()
    return JSONResponse({"ok": True, "commands": items})


# ---- contexts and port-forwards ------------------------------------------

@app.get("/api/contexts")
def api_contexts(request: Request = None):
    _require_entry(request, ("contexts",))
    data = cluster.list_contexts()
    return JSONResponse({"ok": not data.get("error"), **data})


@app.get("/api/portforwards")
def api_portforwards(prune: bool = False, request: Request = None):
    _require_entry(request, ("portforwards",))
    entries = portforward.list_entries(prune=bool(prune))
    return JSONResponse({"ok": True, "entries": entries,
                         "labels": [portforward.label(e) for e in entries]})


class PortForwardStopBody(BaseModel):
    pid: int


@app.post("/api/portforwards/stop")
def api_portforward_stop(body: PortForwardStopBody, request: Request = None):
    _require_entry(request, ("portforwards",), scope="write")
    ok, err = portforward.stop(body.pid)
    return JSONResponse({"ok": bool(ok), "error": err})


@app.post("/api/portforwards/clear-dead")
def api_portforward_clear_dead(request: Request = None):
    _require_entry(request, ("portforwards",), scope="write")
    kept = portforward.clear_dead()
    return JSONResponse({"ok": True, "kept": len(kept)})


class PortForwardStartBody(BaseModel):
    kind: str = "pod"
    name: str
    namespace: str = ""
    local: int = 8080
    remote: int = 80
    context: str = ""


@app.post("/api/portforwards/start")
def api_portforward_start(body: PortForwardStartBody, request: Request = None):
    _require_entry(request, ("portforwards",), scope="write")
    if not body.name.strip() or body.local <= 0 or body.remote <= 0:
        raise HTTPException(status_code=400,
                            detail="name and positive local/remote ports are required")
    cfg = _web_cfg(request)
    res = cluster.start_port_forward(_cluster_ctx(body.context, cfg), body.kind,
                                     body.name.strip(), body.namespace.strip(),
                                     int(body.local), int(body.remote))
    return JSONResponse(res)


# ---- changelog ------------------------------------------------------------

@app.get("/api/changelog")
def api_changelog(request: Request = None):
    _require_entry(request, ("changelog",))
    try:
        entries = changelog_mod.load()
    except Exception:
        entries = []
    return JSONResponse({"ok": True, "entries": entries})


@app.delete("/api/changelog/{index}")
def api_changelog_delete(index: int, request: Request = None):
    _require_entry(request, ("changelog",), scope="write")
    return JSONResponse({"ok": True,
                         "entries": changelog_mod.remove(index)})


@app.delete("/api/changelog")
def api_changelog_clear(request: Request = None):
    _require_entry(request, ("changelog",), scope="write")
    return JSONResponse({"ok": True, "entries": changelog_mod.clear()})


# ---- image puller ---------------------------------------------------------

def _image_payload(images, mirrors, namespace, source_registry, credentials,
                   nodes, pin_digest):
    images = [str(x).strip() for x in (images or []) if str(x).strip()]
    mirrors = [str(x).strip() for x in (mirrors or []) if str(x).strip()]
    credentials = [str(x).strip() for x in (credentials or []) if str(x).strip()]
    nodes = [str(x).strip() for x in (nodes or []) if str(x).strip()]
    entries = imagepull.build_plan(images, mirrors,
                                   namespace=namespace or "k8s.io",
                                   default_registry=source_registry or "registry.k8s.io")
    for entry in entries:
        entry["pin_digest"] = bool(pin_digest)
    script = imagepull.script(entries, namespace or "k8s.io", mirrors, credentials)
    ssh_script = imagepull.ssh_script(nodes, entries, namespace or "k8s.io",
                                      mirrors, credentials)
    return {"ok": True, "images": images, "mirrors": mirrors,
            "namespace": namespace or "k8s.io",
            "source_registry": source_registry or "registry.k8s.io",
            "credentials": credentials, "nodes": nodes,
            "pin_digest": bool(pin_digest), "entries": entries,
            "script": script, "ssh_script": ssh_script}


def _cfg_list(value):
    if isinstance(value, (list, tuple)):
        return [str(x).strip() for x in value if str(x).strip()]
    if isinstance(value, str):
        return [x.strip() for x in value.replace("\n", ",").split(",") if x.strip()]
    return []


@app.get("/api/imagepull")
def api_imagepull_get(request: Request = None):
    _require_entry(request, ("imagepull",))
    cfg = _web_cfg(request)
    return JSONResponse(_image_payload(
        _cfg_list(cfg.get("image_pull_images")),
        _cfg_list(cfg.get("image_mirrors")),
        cfg.get("image_namespace") or "k8s.io",
        cfg.get("image_source_registry") or "registry.k8s.io",
        _cfg_list(cfg.get("image_registry_credentials")),
        _cfg_list(cfg.get("image_pull_nodes")),
        bool(cfg.get("image_pin_digest"))))


class ImagePullBody(BaseModel):
    images: list = []
    mirrors: list = []
    namespace: str = "k8s.io"
    source_registry: str = "registry.k8s.io"
    credentials: list = []
    nodes: list = []
    pin_digest: bool = False
    save: bool = False


@app.post("/api/imagepull")
def api_imagepull_post(body: ImagePullBody, request: Request = None):
    _require_entry(request, ("imagepull",), scope="write" if body.save else "read")
    payload = _image_payload(body.images, body.mirrors, body.namespace,
                             body.source_registry, body.credentials,
                             body.nodes, body.pin_digest)
    if body.save:
        try:
            config_mod.set_values({
                "image_pull_images": payload["images"],
                "image_mirrors": payload["mirrors"],
                "image_namespace": payload["namespace"],
                "image_source_registry": payload["source_registry"],
                "image_registry_credentials": payload["credentials"],
                "image_pull_nodes": payload["nodes"],
                "image_pin_digest": payload["pin_digest"],
            })
        except OSError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        payload["saved"] = True
    return JSONResponse(payload)


# ---- stacks ---------------------------------------------------------------

def _stacks_payload(request, group=""):
    root = _workspace_root(request, group)
    rows = []
    for stack in stacks_mod.load():
        row = dict(stack)
        row["missing"] = stacks_mod.missing(stack)
        row["items"] = []
        for path in stack.get("paths") or []:
            rel = ""
            try:
                rel = os.path.relpath(path, root).replace("\\", "/")
            except ValueError:
                rel = path
            row["items"].append({"path": path, "rel": rel,
                                 "exists": os.path.isfile(path)})
        rows.append(row)
    return {"ok": True, "root": root, "stacks": rows}


@app.get("/api/stacks")
def api_stacks(group: str = "", request: Request = None):
    _require_entry(request, ("stacks",))
    return JSONResponse(_stacks_payload(request, group))


class StackBody(BaseModel):
    action: str
    name: str = ""
    path: str = ""
    group: str = ""


@app.post("/api/stacks")
def api_stacks_action(body: StackBody, request: Request = None):
    _require_entry(request, ("stacks",), scope="write")
    action = (body.action or "").lower()
    name = (body.name or "").strip()
    root = _workspace_root(request, body.group)
    ok, err = True, None
    if action == "create":
        ok, err = stacks_mod.create(name)
    elif action in ("add", "remove"):
        if not name:
            raise HTTPException(status_code=400, detail="stack name is required")
        if not body.path.strip():
            raise HTTPException(status_code=400, detail="manifest path is required")
        if os.path.isabs(body.path):
            target = os.path.abspath(body.path)
            if action == "add":
                raise HTTPException(status_code=400, detail="use a workspace-relative path")
        else:
            rel = _safe_manifest_rel(body.path)
            target = _manifest_target(root, rel)
        if action == "add":
            if not os.path.isfile(target):
                raise HTTPException(status_code=404, detail="manifest not found in workspace")
            ok, err = stacks_mod.add_path(name, target)
        else:
            stack = stacks_mod.get(name)
            if stack is None:
                raise HTTPException(status_code=404, detail="stack not found")
            match = next((p for p in stack.get("paths") or []
                          if p == target or os.path.basename(p) == body.path.strip()), None)
            if match is None:
                raise HTTPException(status_code=404, detail="manifest is not in this stack")
            ok, err = stacks_mod.remove_path(name, match)
    elif action == "delete":
        ok, err = stacks_mod.delete(name)
    else:
        raise HTTPException(status_code=400, detail=f"unknown stack action: {action}")
    if not ok:
        raise HTTPException(status_code=400, detail=err or "stack action failed")
    return JSONResponse(_stacks_payload(request, body.group))


class StackRunBody(BaseModel):
    name: str
    dry_run: bool = True
    context: str = ""


@app.post("/api/stacks/run")
def api_stacks_run(body: StackRunBody, request: Request = None):
    _require_entry(request, ("stacks",), scope="write")
    stack = stacks_mod.get(body.name)
    if stack is None:
        raise HTTPException(status_code=404, detail="stack not found")
    cfg = _web_cfg(request)
    ctx = _cluster_ctx(body.context, cfg)
    results = []
    for path in stack.get("paths") or []:
        if not os.path.isfile(path):
            results.append({"path": path, "ok": False, "out": "",
                            "err": "file not found"})
            continue
        fn = cluster.dry_run_manifest if body.dry_run else cluster.apply_manifest
        res = fn(ctx, path)
        results.append({"path": path, "ok": res.ok, "out": res.out or "",
                        "err": res.err or ""})
        if not res.ok and not body.dry_run:
            break
    return JSONResponse({"ok": all(r["ok"] for r in results),
                         "dry_run": bool(body.dry_run), "results": results})


# ---- folder drift ---------------------------------------------------------

@app.get("/api/drift")
def api_drift(dir: str = "", context: str = "", group: str = "",
              request: Request = None):
    _require_entry(request, ("drift",))
    cfg = _web_cfg(request)
    root = _workspace_root(request, group)
    directory = root
    if dir.strip():
        if os.path.isabs(dir):
            raise HTTPException(status_code=400, detail="use a workspace-relative folder")
        target = _manifest_target(root, _safe_manifest_rel(dir))
        if os.path.isdir(target):
            directory = target
    res = drift.scan(_cluster_ctx(context, cfg), directory)
    return JSONResponse({"ok": True, "directory": directory,
                         "root": root, **res})


# ---- backups --------------------------------------------------------------

def _backup_dir(cfg):
    return os.path.abspath(os.path.expanduser(
        cfg.get("backup_dir", "backups") or "backups"))


def _backup_archive(cfg, path):
    base = _backup_dir(cfg)
    target = os.path.abspath(os.path.expanduser(path or ""))
    if target != base and not target.startswith(base + os.sep):
        raise HTTPException(status_code=400, detail="invalid backup path")
    return target


def _backup_rows(cfg):
    return backup_mod.list_backups(_backup_dir(cfg))


@app.get("/api/backups")
def api_backups(request: Request = None):
    _require_entry(request, ("backups",))
    cfg = _web_cfg(request)
    return JSONResponse({"ok": True, "dir": _backup_dir(cfg),
                         "backups": _backup_rows(cfg)})


class BackupCreateBody(BaseModel):
    context: str = ""
    group: str = ""


@app.post("/api/backups")
def api_backups_create(body: BackupCreateBody = None, request: Request = None):
    _require_entry(request, ("backups",), scope="write")
    cfg = _web_cfg(request)
    root = _workspace_root(request, body.group if body else "")
    sources = []
    for path in backup_mod.collect_saved_files(root):
        sources.append(path)
    for raw in (cfg.get("helm_dir", ""), cfg.get("diagram_dir", "")):
        if not raw:
            continue
        path = os.path.abspath(os.path.expanduser(raw))
        if os.path.exists(path) and path not in sources:
            sources.append(path)
    res = backup_mod.create_backup(
        cfg.get("backup_dir", "backups"), sources=sources,
        meta={"context": _cluster_ctx(body.context if body else "", cfg) or ""})
    if not res.get("ok"):
        raise HTTPException(status_code=400, detail=res.get("error") or "backup failed")
    return JSONResponse({"ok": True, "result": res,
                         "backups": _backup_rows(cfg)})


class BackupPathBody(BaseModel):
    path: str


@app.post("/api/backups/test")
def api_backups_test(body: BackupPathBody, request: Request = None):
    _require_entry(request, ("backups",))
    cfg = _web_cfg(request)
    archive = _backup_archive(cfg, body.path)
    if not os.path.isfile(archive):
        raise HTTPException(status_code=404, detail="backup archive not found")
    return JSONResponse(backup_mod.test_restore(archive))


@app.post("/api/backups/restore")
def api_backups_restore(body: BackupPathBody, request: Request = None):
    _require_entry(request, ("backups",), scope="write")
    cfg = _web_cfg(request)
    archive = _backup_archive(cfg, body.path)
    if not os.path.isfile(archive):
        raise HTTPException(status_code=404, detail="backup archive not found")
    base = _backup_dir(cfg)
    dest = os.path.join(base, "restore-" + time.strftime("%Y%m%d-%H%M%S"))
    if os.path.exists(dest):
        dest += f"-{int(time.time() * 1000) % 1000}"
    res = backup_mod.restore_backup(archive, dest)
    return JSONResponse(res)


@app.delete("/api/backups")
def api_backups_delete(path: str = "", request: Request = None):
    _require_entry(request, ("backups",), scope="write")
    cfg = _web_cfg(request)
    archive = _backup_archive(cfg, path)
    if not os.path.isfile(archive):
        raise HTTPException(status_code=404, detail="backup archive not found")
    try:
        os.remove(archive)
    except OSError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return JSONResponse({"ok": True, "backups": _backup_rows(cfg)})


# ---- deployment diagram ---------------------------------------------------

class DiagramBody(BaseModel):
    text: str = ""
    path: str = ""
    context: str = ""
    group: str = ""
    prefix: str = "deploy"


def _split_yaml_docs(text):
    docs = []
    cur = []
    for line in str(text or "").splitlines():
        if re.match(r"^\s*---\s*$", line):
            if cur:
                docs.append("\n".join(cur))
                cur = []
        else:
            cur.append(line)
    if cur:
        docs.append("\n".join(cur))
    return docs


def _diagram_docs(text):
    """Parse diagram input document by document, keeping valid documents."""
    docs = []
    warnings = []
    for chunk in _split_yaml_docs(text):
        body = [ln for ln in chunk.splitlines()
                if ln.strip() and not ln.strip().startswith("#")]
        if not body:
            continue
        parsed = None
        try:
            parsed = yaml.safe_load(chunk)
        except yaml.YAMLError as exc:
            if "{{" in chunk:
                try:
                    parsed = yaml.safe_load(helm.placeholder_yaml(chunk))
                    if parsed is not None:
                        warnings.append(
                            "one document used Helm actions; rendered with placeholders")
                except yaml.YAMLError:
                    parsed = None
            if parsed is None:
                mk = re.search(r"(?m)^\s*kind:\s*([A-Za-z0-9_.-]+)\s*$", chunk)
                if mk:
                    kind = mk.group(1)
                    av = re.search(r"(?m)^\s*apiVersion:\s*([A-Za-z0-9_./-]+)\s*$", chunk)
                    nm = re.search(r"(?m)^\s*name:\s*(\S[^\n]*?)\s*$", chunk)
                    ns = re.search(r"(?m)^\s*namespace:\s*(\S[^\n]*?)\s*$", chunk)
                    meta = {"name": nm.group(1).strip("'\"") if nm else kind.lower()}
                    if ns:
                        meta["namespace"] = ns.group(1).strip("'\"")
                    parsed = {"apiVersion": av.group(1) if av else "v1",
                              "kind": kind, "metadata": meta}
                    warnings.append(f"recovered {kind} from invalid YAML: {str(exc).splitlines()[0]}")
                else:
                    warnings.append(
                        f"skipped a document with invalid YAML: {str(exc).splitlines()[0]}")
        if isinstance(parsed, dict):
            docs.append(parsed)
        elif isinstance(parsed, list):
            docs.extend([d for d in parsed if isinstance(d, dict)])
    return docs, warnings


def _diagram_model(body, request):
    cfg = _web_cfg(request)
    text = body.text or ""
    if not text.strip() and body.path.strip():
        root = _workspace_root(request, body.group)
        target = _manifest_target(root, _safe_manifest_rel(body.path))
        if not os.path.isfile(target):
            raise HTTPException(status_code=404, detail="manifest not found")
        with open(target, encoding="utf-8") as fh:
            text = fh.read()
    docs, warnings = _diagram_docs(text)
    ctx = _cluster_ctx(body.context, cfg) or ""
    pairs = [(SimpleNamespace(kind=str(doc.get("kind") or "Resource")), doc)
             for doc in docs]
    model = diagram_mod.build_model(pairs, context=ctx)
    if warnings:
        model["warnings"] = warnings
    return model, ctx


@app.post("/api/diagram")
def api_diagram(body: DiagramBody, request: Request = None):
    _require_entry(request, ("diagram",))
    model, ctx = _diagram_model(body, request)
    boxes = diagram_mod.boxes_text(model)
    if not isinstance(boxes, str):
        boxes = "\n".join(str(line) for line in boxes)
    items = sum(len(ns.get("items") or []) for ns in model.get("namespaces") or [])
    return JSONResponse({"ok": True, "boxes": boxes,
                         "mermaid": diagram_mod.mermaid_text(model),
                         "namespaces": [ns.get("name") for ns in model.get("namespaces") or []],
                         "items": items, "context": ctx,
                         "warnings": model.get("warnings") or []})


@app.post("/api/diagram/save")
def api_diagram_save(body: DiagramBody, request: Request = None):
    _require_entry(request, ("diagram",), scope="write")
    cfg = _web_cfg(request)
    model, ctx = _diagram_model(body, request)
    directory = os.path.expanduser(cfg.get("diagram_dir", "diagrams") or "diagrams")
    prefix = "".join(ch if ch.isalnum() or ch in "-_." else "-" for ch in
                     (body.prefix or "deploy")) or "deploy"
    try:
        res = diagram_mod.save_diagram(model, directory, context=ctx, prefix=prefix)
    except OSError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    res = dict(res)
    res["png_name"] = os.path.basename(res.get("png", ""))
    res["mmd_name"] = os.path.basename(res.get("mmd", ""))
    res["image_url"] = "/api/diagram/image?name=" + res["png_name"]
    return JSONResponse(res)


@app.get("/api/diagram/image")
def api_diagram_image(name: str = "", request: Request = None):
    _require_entry(request, ("diagram",))
    cfg = _web_cfg(request)
    directory = os.path.abspath(os.path.expanduser(
        cfg.get("diagram_dir", "diagrams") or "diagrams"))
    target = os.path.abspath(os.path.join(directory, os.path.basename(name or "")))
    if not target.startswith(directory + os.sep) or not os.path.isfile(target):
        raise HTTPException(status_code=404, detail="diagram image not found")
    return FileResponse(target, media_type="image/png")


# ---- plugins --------------------------------------------------------------

def _plugin_dir(cfg):
    return os.path.expanduser(cfg.get("plugin_dir", "plugins") or "plugins")


@app.get("/api/plugins")
def api_plugins(request: Request = None):
    _require_entry(request, ("plugins",))
    cfg = _web_cfg(request)
    res = plugins_mod.load_plugins(_plugin_dir(cfg))
    return JSONResponse({"ok": True, "dir": _plugin_dir(cfg),
                         "actions": res.get("actions") or [],
                         "errors": res.get("errors") or []})


class PluginRunBody(BaseModel):
    command: str
    name: str = ""


@app.post("/api/plugins/run")
def api_plugins_run(body: PluginRunBody, request: Request = None):
    _require_entry(request, ("plugins",), scope="write")
    command = (body.command or "").strip()
    if not command:
        raise HTTPException(status_code=400, detail="command is required")
    cfg = _web_cfg(request)
    try:
        timeout = int(cfg.get("command_timeout") or 60)
    except (TypeError, ValueError):
        timeout = 60
    try:
        proc = subprocess.run(command, shell=True, capture_output=True, text=True,
                              timeout=max(1, min(timeout, 600)), cwd=_workspace_root(request))
        return JSONResponse({"ok": proc.returncode == 0, "out": proc.stdout or "",
                             "err": proc.stderr or "", "code": proc.returncode})
    except subprocess.TimeoutExpired:
        return JSONResponse({"ok": False, "out": "",
                             "err": f"command timed out after {timeout}s", "code": 124})
    except OSError as exc:
        return JSONResponse({"ok": False, "out": "", "err": str(exc), "code": 1})


# ---- profiles -------------------------------------------------------------

def _profile_dir(cfg):
    return os.path.expanduser(cfg.get("profile_dir", "profiles") or "profiles")


@app.get("/api/profiles")
def api_profiles(request: Request = None):
    _require_entry(request, ("profiles",))
    cfg = _web_cfg(request)
    directory = _profile_dir(cfg)
    rows = [{"name": r["name"], "size": r.get("size", 0),
             "mtime": r.get("mtime", 0)}
            for r in profiles.list_profiles(directory)]
    return JSONResponse({"ok": True, "dir": directory, "profiles": rows})


class ProfileBody(BaseModel):
    action: str = "save"
    name: str = ""
    context: str = ""


@app.post("/api/profiles")
def api_profiles_action(body: ProfileBody, request: Request = None):
    _require_entry(request, ("profiles",), scope="write")
    cfg = _web_cfg(request)
    directory = _profile_dir(cfg)
    action = (body.action or "save").lower()
    name = (body.name or "").strip()
    if action == "save":
        if not name:
            raise HTTPException(status_code=400, detail="profile name is required")
        res = profiles.save_profile(directory, name, cfg, context=body.context.strip())
        if not res.get("ok"):
            raise HTTPException(status_code=400, detail=res.get("error") or "save failed")
        return JSONResponse({"ok": True, "path": res.get("path")})
    if action == "apply":
        row = next((r for r in profiles.list_profiles(directory)
                    if r["name"] == name or os.path.basename(r["path"]) == name), None)
        if row is None:
            raise HTTPException(status_code=404, detail="profile not found")
        res = profiles.apply_profile(row["path"])
        if not res.get("ok"):
            raise HTTPException(status_code=400, detail=res.get("error") or "load failed")
        return JSONResponse({"ok": True, "name": row["name"],
                             "context": (res.get("config") or {}).get("kube_context", "")})
    raise HTTPException(status_code=400, detail=f"unknown profile action: {action}")


class ProfileDeleteBody(BaseModel):
    name: str


@app.post("/api/profiles/delete")
def api_profiles_delete(body: ProfileDeleteBody, request: Request = None):
    _require_entry(request, ("profiles",), scope="write")
    cfg = _web_cfg(request)
    directory = _profile_dir(cfg)
    row = next((r for r in profiles.list_profiles(directory)
                if r["name"] == body.name or os.path.basename(r["path"]) == body.name), None)
    if row is None:
        raise HTTPException(status_code=404, detail="profile not found")
    ok, err = profiles.delete_profile(row["path"])
    if not ok:
        raise HTTPException(status_code=400, detail=err or "delete failed")
    return JSONResponse({"ok": True, "name": row["name"]})


# ---- services -------------------------------------------------------------

@app.get("/api/services")
def api_services(group: str = "", request: Request = None):
    _require_entry(request, ("services",))
    cfg = _web_cfg(request)
    rows = services.status(cfg)
    return JSONResponse({"ok": True, "rows": rows,
                         "directory": _workspace_root(request, group)})


class ServiceGitopsBody(BaseModel):
    app_name: str = ""
    namespace: str = ""
    group: str = ""


@app.post("/api/services/gitops")
def api_services_gitops(body: ServiceGitopsBody, request: Request = None):
    _require_entry(request, ("services",), scope="write")
    cfg = _web_cfg(request)
    root = _workspace_root(request, body.group)
    res = services.gitops_bundle(root, app_name=body.app_name.strip() or None,
                                 namespace=body.namespace.strip() or None,
                                 config=cfg)
    if not res.get("ok"):
        raise HTTPException(status_code=400, detail=res.get("error") or "GitOps bundle failed")
    return JSONResponse({"ok": True, "directory": res.get("directory"),
                         "files": res.get("files") or [],
                         "redacted": bool(res.get("redacted"))})


class ServiceSecretBody(BaseModel):
    provider: str
    ref: str
    name: str = ""
    namespace: str = ""
    group: str = ""


@app.post("/api/services/secret")
def api_services_secret(body: ServiceSecretBody, request: Request = None):
    _require_entry(request, ("services",), scope="write")
    cfg = _web_cfg(request)
    root = _workspace_root(request, body.group)
    res = services.import_secret(body.provider.strip(), body.ref.strip(),
                                 name=body.name.strip() or None,
                                 namespace=body.namespace.strip() or None)
    if not res.get("ok"):
        raise HTTPException(status_code=400, detail=res.get("error") or "secret import failed")
    secret_name = res.get("name") or body.name.strip() or "secret"
    safe = "".join(ch if ch.isalnum() or ch in "-_." else "-" for ch in secret_name)
    rel = safe + ".yaml"
    target = _manifest_target(root, rel)
    os.makedirs(os.path.dirname(target) or root, exist_ok=True)
    with open(target, "w", encoding="utf-8") as fh:
        fh.write(res.get("manifest") or "")
    return JSONResponse({"ok": True, "path": rel, "name": secret_name})


class ServiceImageBody(BaseModel):
    image: str


@app.post("/api/services/image")
def api_services_image(body: ServiceImageBody, request: Request = None):
    _require_entry(request, ("services",))
    if not body.image.strip():
        raise HTTPException(status_code=400, detail="image is required")
    res = services.check_image(body.image.strip())
    if not res.get("ok"):
        raise HTTPException(status_code=400, detail=res.get("error") or "image check failed")
    return JSONResponse(res)


def run(port=8999, open_browser=True, host="127.0.0.1"):
    """Start the docs web server with uvicorn."""
    import uvicorn
    shown = "localhost" if host in ("0.0.0.0", "::") else host
    url = f"http://{shown}:{port}/"
    print(f"crdforge docs: {url}", flush=True)
    print("press Ctrl+C to stop", flush=True)
    if open_browser:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        from . import backupsched
        backupsched.start_scheduler()
    except Exception:
        pass
    uvicorn.run(app, host=host, port=int(port), log_level="warning")
