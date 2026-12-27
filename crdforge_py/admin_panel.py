"""Separate monitoring admin panel with its own port and root token."""
from __future__ import annotations

import os

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from pydantic import BaseModel

from . import admin_token, audit, auth, config as config_mod, presets, roles, workspaces

app = FastAPI(title="crdforge admin panel", docs_url=None, redoc_url=None)
COOKIE = "crdforge_admin"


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
    return admin_token.session_valid(token)


def _deny():
    return JSONResponse({"error": "admin root token required"}, status_code=401)


def _user_items():
    rows = auth.list_users()
    out = []
    for user in rows:
        username = user["username"]
        with auth._connect() as conn:
            notes = conn.execute("SELECT COUNT(*) AS n FROM manifest_notes WHERE author = ?",
                                 (username,)).fetchone()["n"]
            templates = conn.execute("SELECT COUNT(*) AS n FROM templates WHERE created_by = ?",
                                     (username,)).fetchone()["n"]
            approvals = conn.execute("SELECT COUNT(*) AS n FROM change_requests WHERE requester = ?",
                                     (username,)).fetchone()["n"]
            config_row = conn.execute("SELECT username FROM user_configs WHERE username = ?",
                                      (username,)).fetchone()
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
            "home": home, "groups": groups, "group_count": len(groups),
            "notes": notes, "templates": templates, "approvals": approvals,
            "files": files, "has_config": config_row is not None,
            "items": notes + templates + approvals + files,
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
    with auth._connect() as conn:
        templates = conn.execute("SELECT COUNT(*) AS n FROM templates").fetchone()["n"]
        approvals = conn.execute("SELECT COUNT(*) AS n FROM change_requests").fetchone()["n"]
        pending = conn.execute(
            "SELECT COUNT(*) AS n FROM change_requests WHERE status = 'pending'").fetchone()["n"]
        notes = conn.execute("SELECT COUNT(*) AS n FROM manifest_notes").fetchone()["n"]
        configs = conn.execute("SELECT COUNT(*) AS n FROM user_configs").fetchone()["n"]
        audit_count = conn.execute("SELECT COUNT(*) AS n FROM audit_log").fetchone()["n"]
    backups = []
    backup_dir = str(config_mod.load_safe().get("backup_dir") or "")
    if backup_dir and os.path.isdir(backup_dir):
        backups = sorted(os.listdir(backup_dir))[-10:]
    return {
        "totals": {
            "users": len(users), "groups": len(groups), "templates": templates,
            "approvals": approvals, "approvals_pending": pending, "notes": notes,
            "user_configs": configs, "audit_entries": audit_count,
            "role_presets": len(presets.list_presets()),
            "backups": len(backups),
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
    return {"ok": True, "service": "crdforge-admin"}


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
        for group in groups:
            workspaces.add_member(group, username)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    try:
        audit.log("admin.user.create", username, f"role={user['role']}", actor="admin-panel")
    except Exception:
        pass
    return JSONResponse({"ok": True, "user": user})


@app.post("/api/users/{username}/password")
def api_set_user_password(username: str, body: dict, request: Request):
    if not _authorized(request):
        return _deny()
    password = str((body or {}).get("password") or "")
    if not password:
        return JSONResponse({"error": "password is empty"}, status_code=400)
    if not auth.set_password(username, password):
        return JSONResponse({"error": "user not found"}, status_code=404)
    return JSONResponse({"ok": True})


@app.post("/api/users/{username}/role")
def api_set_user_role(username: str, body: dict, request: Request):
    if not _authorized(request):
        return _deny()
    role = str((body or {}).get("role") or "")
    try:
        ok = auth.set_role(username, role)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    if not ok:
        return JSONResponse({"error": "user not found"}, status_code=404)
    return JSONResponse({"ok": True})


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
    return JSONResponse({"groups": workspaces.group_item_counts()})


@app.get("/api/audit")
def api_audit(request: Request, limit: int = 100):
    if not _authorized(request):
        return _deny()
    return JSONResponse({"entries": audit.list_entries(limit=limit)})


@app.get("/api/approvals")
def api_approvals(request: Request):
    if not _authorized(request):
        return _deny()
    from . import approvals
    return JSONResponse({"requests": approvals.list_requests()})


@app.get("/api/templates")
def api_templates(request: Request):
    if not _authorized(request):
        return _deny()
    from . import templates as templates_mod
    rows = [{k: v for k, v in t.items() if k != "body"}
            for t in templates_mod.list_templates()]
    return JSONResponse({"templates": rows})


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
h1,h2{color:#5fe3a1;margin:12px 0 6px} .bar{color:#667}
table{border-collapse:collapse;width:100%;margin-bottom:18px}
th,td{border:1px solid #17324a;padding:4px 7px;text-align:left;vertical-align:top}
th{color:#7fd6ff;background:#0d1824} .k{color:#5fe3a1} .warn{color:#ffcc66}
button{font:13px monospace;background:#11202c;color:#9df;border:1px solid #285;
padding:5px 9px;cursor:pointer} a{color:#7fd6ff}
</style>
<h1>crdforge admin panel</h1>
<div class="bar">root token session · <button onclick="load()">refresh</button>
<button onclick="logout()">logout</button> · <span id="ts"></span></div>
<h2>create user</h2>
<div class="bar" id="create">
<input id="nu" placeholder="username" size="18">
<input id="np" placeholder="password" type="password" size="18">
<select id="nr"></select>
<input id="na" placeholder="address / email" size="24">
<input id="ng" placeholder="groups comma-separated" size="24">
<button onclick="createUser()">create user</button>
<span id="nmsg"></span>
</div>
<div id="out">loading...</div>
<script>
function esc(s){return String(s??'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));}
function table(cols,rows){if(!rows||!rows.length)return '<p class="bar">none</p>';
let h='<table><tr>'+cols.map(c=>'<th>'+esc(c)+'</th>').join('')+'</tr>';
for(const r of rows){h+='<tr>'+cols.map(c=>'<td>'+esc(r[c])+'</td>').join('')+'</tr>';}
return h+'</table>';}
async function load(){const r=await fetch('/api/overview');if(r.status===401){location.href='/login';return;}
const d=await r.json();const t=d.totals;
let h='<h2>counts</h2><p>'+Object.keys(t).map(k=>'<span class="k">'+esc(k)+'</span>='+esc(t[k])).join(' &nbsp; ')+'</p>';
h+='<h2>users and item counts</h2>'+table(['username','role','address','groups','group_count','items','notes','templates','approvals','files','has_config'],
 d.users.map(u=>({...u,groups:(u.groups||[]).join(', ')})));
const sel=document.getElementById('nr');const keep=sel.value;
sel.innerHTML=(d.roles||[]).map(r=>'<option value="'+esc(r.key)+'">'+esc(r.label)+' ('+esc(r.key)+')</option>').join('');
if(keep)sel.value=keep;
if(!sel.value)sel.value='developer';
h+='<h2>groups</h2>'+table(['name','description','members','templates','approvals','files','sections','tools'],
 d.groups.map(g=>({...g,sections:(g.sections||[]).join(', '),tools:(g.tools||[]).join(', ')})));
h+='<h2>recent audit</h2>'+table(['ts','actor','action','target','detail'],
 d.recent_audit.map(a=>({...a,ts:new Date(a.ts*1000).toLocaleString()})));
h+='<h2>backups</h2><p>'+esc((d.backups||[]).join(', ')||'none')+'</p>';
document.getElementById('out').innerHTML=h;document.getElementById('ts').textContent=new Date().toLocaleTimeString();}
async function createUser(){const msg=document.getElementById('nmsg');
const body={username:document.getElementById('nu').value,password:document.getElementById('np').value,
role:document.getElementById('nr').value,address:document.getElementById('na').value,
groups:document.getElementById('ng').value.split(',').map(x=>x.trim()).filter(Boolean)};
const r=await fetch('/api/users',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
const d=await r.json();if(!r.ok){msg.textContent=d.error||'failed';return;}
msg.textContent='created '+body.username;document.getElementById('np').value='';load();}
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
    uvicorn.run(app, host=h, port=p, log_level="warning")
