"""Python client SDK for the crdforge web and admin APIs.

Example::

    from crdforge_py.client import CrdforgeClient
    client = CrdforgeClient("http://localhost:8999", token="crdforge-api-...")
    print(client.me())
    client.submit_approval(manifest=open("app.yaml").read(), message="demo")
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request


class CrdforgeError(RuntimeError):
    """Raised when the API returns an error response."""

    def __init__(self, status, message, payload=None):
        self.status = int(status or 0)
        self.message = str(message or "request failed")
        self.payload = payload
        super().__init__(f"HTTP {self.status}: {self.message}")


class CrdforgeClient:
    """Small synchronous client for one crdforge web server and admin panel."""

    def __init__(self, base_url, token=None, admin_url=None, timeout=30):
        self.base_url = str(base_url or "").rstrip("/")
        if not self.base_url:
            raise ValueError("base_url is empty")
        self.admin_url = str(admin_url or "").rstrip("/") or self.base_url
        self.token = str(token or "").strip()
        self.timeout = float(timeout)
        self._urlopen = urllib.request.urlopen

    @classmethod
    def from_environment(cls, prefix="CRDFORGE"):
        base = os.environ.get(f"{prefix}_URL") or os.environ.get("CRDFORGE_WEB_URL") or \
            "http://localhost:8999"
        token = os.environ.get(f"{prefix}_API_TOKEN") or \
            os.environ.get("CRDFORGE_TOKEN") or ""
        admin = os.environ.get(f"{prefix}_ADMIN_URL") or os.environ.get("CRDFORGE_ADMIN_URL")
        return cls(base, token=token, admin_url=admin)

    def _headers(self):
        headers = {"Accept": "application/json"}
        if self.token:
            headers["Authorization"] = "Bearer " + self.token
        return headers

    def request(self, method, path, data=None, params=None, admin=False):
        """Send one JSON request and return the decoded response body."""
        base = self.admin_url if admin else self.base_url
        url = base + "/" + str(path or "").lstrip("/")
        if params:
            query = urllib.parse.urlencode(
                {k: v for k, v in params.items() if v is not None})
            if query:
                url += ("&" if "?" in url else "?") + query
        body = None
        headers = self._headers()
        if data is not None:
            body = json.dumps(data).encode("utf-8")
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(url, data=body, headers=headers,
                                     method=method.upper())
        try:
            with self._urlopen(req, timeout=self.timeout) as resp:
                raw = resp.read()
                status = getattr(resp, "status", 200)
        except urllib.error.HTTPError as exc:
            raw = exc.read() if hasattr(exc, "read") else b""
            status = exc.code
            payload = _decode(raw)
            message = ""
            if isinstance(payload, dict):
                message = str(payload.get("detail") or payload.get("error") or "")
            raise CrdforgeError(status, message or str(exc.reason), payload)
        except urllib.error.URLError as exc:
            raise CrdforgeError(0, str(getattr(exc, "reason", exc)), None)
        payload = _decode(raw)
        return payload if payload is not None else {}

    def get(self, path, params=None, admin=False):
        return self.request("GET", path, params=params, admin=admin)

    def post(self, path, data=None, admin=False):
        return self.request("POST", path, data=data or {}, admin=admin)

    def put(self, path, data=None, admin=False):
        return self.request("PUT", path, data=data or {}, admin=admin)

    def delete(self, path, admin=False):
        return self.request("DELETE", path, admin=admin)

    # ---- web API helpers --------------------------------------------------
    def health(self):
        return self.get("/healthz")

    def me(self):
        return self.get("/api/me")

    def kinds(self, q=""):
        return self.get("/api/kinds", params={"q": q} if q else None)

    def schema(self, key):
        return self.get("/api/schema/" + urllib.parse.quote(str(key), safe=""))

    def emit(self, key, values=None, comments=True, indent=2, wrap=78):
        return self.post("/api/emit", {"key": key, "values": values or {},
                                       "comments": comments, "indent": indent,
                                       "wrap": wrap})

    def search(self, q, types=None, group=None, limit=50):
        return self.get("/api/search", {"q": q, "types": types, "group": group,
                                        "limit": limit})

    def list_notes(self, path=None):
        return self.get("/api/notes", {"path": path} if path else None)

    def add_note(self, path, note):
        return self.post("/api/notes", {"path": path, "note": note})

    def delete_note(self, note_id):
        return self.delete("/api/notes/" + urllib.parse.quote(str(note_id), safe=""))

    def list_templates(self, group=None):
        return self.get("/api/templates", {"group": group} if group else None)

    def save_template(self, name, body, description="", group="", update=False):
        return self.post("/api/templates", {
            "name": name, "body": body, "description": description,
            "group": group, "update": update})

    def render_template(self, name, variables=None, strict=False):
        return self.post("/api/templates/" + urllib.parse.quote(str(name), safe="") +
                         "/render", {"variables": variables or {}, "strict": strict})

    def delete_template(self, name):
        return self.delete("/api/templates/" + urllib.parse.quote(str(name), safe=""))

    def list_approvals(self, status=None):
        return self.get("/api/approvals", {"status": status} if status else None)

    def submit_approval(self, path="", manifest="", message="", group=""):
        return self.post("/api/approvals", {
            "path": path, "manifest": manifest, "message": message, "group": group})

    def approve(self, req_id, note=""):
        return self.post("/api/approvals/" + urllib.parse.quote(str(req_id), safe="") +
                         "/approve", {"note": note})

    def reject(self, req_id, note=""):
        return self.post("/api/approvals/" + urllib.parse.quote(str(req_id), safe="") +
                         "/reject", {"note": note})

    def list_versions(self, manifest_path=None, limit=50):
        return self.get("/api/versions", {"path": manifest_path, "limit": limit})

    def diff_versions(self, old, new):
        return self.get("/api/versions/diff", {"old": old, "new": new})

    def list_manifests(self, group=None):
        return self.get("/api/manifests", {"group": group} if group else None)

    def read_manifest(self, path, group=None):
        return self.get("/api/manifests/file", {"path": path, "group": group})

    def validate_manifest(self, text):
        return self.post("/api/manifests/validate", {"text": text})

    def save_manifest(self, path, text, group=None):
        return self.put("/api/manifests/file", {"path": path, "text": text,
                                                "group": group or ""})

    def list_namespaces(self, status=None, group=None):
        return self.get("/api/namespaces", {"status": status, "group": group})

    def request_namespace(self, group, namespace, cluster="", reason="",
                          cpu="", memory="", storage=""):
        return self.post("/api/namespaces", {
            "group": group, "namespace": namespace, "cluster": cluster,
            "reason": reason, "cpu": cpu, "memory": memory, "storage": storage})

    def approve_namespace(self, req_id, note=""):
        return self.post("/api/namespaces/" + urllib.parse.quote(str(req_id), safe="") +
                         "/approve", {"note": note})

    def reject_namespace(self, req_id, note=""):
        return self.post("/api/namespaces/" + urllib.parse.quote(str(req_id), safe="") +
                         "/reject", {"note": note})

    def provision_namespace(self, req_id, context=None, apply=False):
        return self.post("/api/namespaces/" + urllib.parse.quote(str(req_id), safe="") +
                         "/provision", {"context": context, "apply": apply})

    def dashboard(self):
        return self.get("/api/dashboard")

    def namespace_quota_manifest(self, group, namespace, name=None):
        return self.get("/api/quotas/" + urllib.parse.quote(str(group), safe="") +
                        "/manifest", {"namespace": namespace, "name": name})

    def permission_check(self, access="read", cluster=None, namespace=None):
        return self.get("/api/permissions/check", {
            "access": access, "cluster": cluster, "namespace": namespace})

    # ---- admin panel helpers ---------------------------------------------
    def admin_overview(self):
        return self.get("/api/overview", admin=True)

    def admin_dashboard(self, scan=False, context=None):
        return self.get("/api/dashboard", {"scan": "1" if scan else None,
                                           "context": context}, admin=True)

    def admin_quotas(self):
        return self.get("/api/quotas", admin=True)

    def set_quota(self, group, cpu="", memory="", storage="", namespaces=0):
        return self.post("/api/quotas", {"group": group, "cpu": cpu,
                                         "memory": memory, "storage": storage,
                                         "namespaces": namespaces}, admin=True)

    def admin_tokens(self, include_revoked=False):
        return self.get("/api/tokens", {"include_revoked": include_revoked},
                        admin=True)

    def create_token(self, name, username, scopes=None, expires_days=90):
        return self.post("/api/tokens", {
            "name": name, "username": username,
            "scopes": scopes or ["read"], "expires_days": expires_days}, admin=True)

    def revoke_token(self, token_id):
        return self.delete("/api/tokens/" + urllib.parse.quote(str(token_id), safe=""),
                           admin=True)

    def admin_permissions(self):
        return self.get("/api/permissions", admin=True)

    def set_permission(self, subject, cluster="*", namespace="*", access="read",
                       subject_type="user"):
        return self.post("/api/permissions", {
            "subject": subject, "subject_type": subject_type,
            "cluster": cluster, "namespace": namespace, "access": access},
            admin=True)

    def remove_permission(self, permission_id):
        return self.delete("/api/permissions/" +
                           urllib.parse.quote(str(permission_id), safe=""),
                           admin=True)

    def admin_sso_group_rules(self):
        return self.get("/api/sso/groups", admin=True)

    def add_sso_group_rule(self, claim, group, auto_create=False, enabled=True):
        return self.post("/api/sso/groups", {
            "claim": claim, "group": group, "auto_create": auto_create,
            "enabled": enabled}, admin=True)

    def remove_sso_group_rule(self, rule_id):
        return self.delete("/api/sso/groups/" +
                           urllib.parse.quote(str(rule_id), safe=""), admin=True)

    def admin_namespaces(self, status=None, group=None):
        return self.get("/api/namespaces", {"status": status, "group": group},
                        admin=True)


def _decode(raw):
    if not raw:
        return None
    try:
        return json.loads(raw.decode("utf-8"))
    except Exception:
        return raw.decode("utf-8", "replace")
