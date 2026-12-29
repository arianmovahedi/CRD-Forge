"""Local documentation web server for `crdforge doc --web`.

Serves the interactive docs page and a small JSON API backed by the real
bundled schemas, the YAML emitter, and the Helm template renderer.
"""
from __future__ import annotations

import os
import threading
import time
import webbrowser

import yaml
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import (FileResponse, HTMLResponse, JSONResponse,
                               PlainTextResponse, RedirectResponse)
from pydantic import BaseModel

from . import (api_tokens, approvals, audit, auth, dashboard, docdata, emit,
               helm, mfa, metrics, namespaces, notes, openapi_page,
               permissions, roles, schema, search as search_mod, sso,
               templates as templates_mod, validate, versions, workspaces)
from . import config as config_mod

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
def api_kinds(q: str = "", request: Request = None):
    user = _require_request_access(request)
    role = (user or {}).get("role")
    needle = q.strip().lower()
    out = []
    allowed = [b for b in schema.BUNDLED
               if _section_ok(user, schema.section_of(b))]
    total = len(allowed)
    for b in allowed:
        if needle:
            hay = " ".join((b.key, b.label, b.api_version, b.blurb,
                            schema.section_of(b))).lower()
            if needle not in hay:
                continue
        out.append(_bundle_json(b))
        if len(out) >= 80:
            break
    sections = [s for s in docdata_sections() if _section_ok(user, s)]
    return JSONResponse({"kinds": out, "total": total,
                         "sections": sections})


def docdata_sections():
    return [name for name, _items in schema.sections()]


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
        trel = _safe_rel_file(name, (".yaml", ".yml"), "template path")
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
