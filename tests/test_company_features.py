"""Tests for OIDC/SAML login, separation of duties, applied version diffs,
API tokens, metrics/health, team quotas, global search, admin bulk actions,
and CLI/admin panel parity.
"""
from __future__ import annotations

import base64
import os
import stat
import subprocess
import unittest
from unittest import mock

from click.testing import CliRunner

from crdforge_py import (admin_panel, api_tokens, approvals, audit, auth,
                         cluster, config, db, metrics, notes, roles, search, sso,
                         teamquota, templates, versions, web, workspaces)
from crdforge_py.models import ApiToken
from crdforge_py.cli import cli

from tests.base import BaseCase


class CompanyBase(BaseCase):
    def setUp(self):
        super().setUp()
        self._env_old = {}
        for key, value in (
            ("CRDFORGE_DB", os.path.join(self.tmp, "users.db")),
            ("CRDFORGE_USERS_HOME", os.path.join(self.tmp, "users")),
            ("CRDFORGE_WORKSPACES_HOME", os.path.join(self.tmp, "workspaces")),
            ("CRDFORGE_ADMIN_TOKEN_FILE", os.path.join(self.tmp, ".admin_token")),
        ):
            self._env_old[key] = os.environ.get(key)
            os.environ[key] = value
        os.environ.pop("CRDFORGE_DATABASE_URL", None)
        config.load_safe()

    def tearDown(self):
        for key, old in self._env_old.items():
            if old is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = old
        super().tearDown()

    def cli(self, *args, input=None):
        return CliRunner().invoke(cli, list(args), input=input)

    def ok_cli(self, *args, input=None):
        res = self.cli(*args, input=input)
        self.assertEqual(res.exit_code, 0, res.output)
        return res


class DummyRequest:
    def __init__(self, token=None, cookie=None, headers=None):
        self.headers = dict(headers or {})
        if token:
            self.headers["authorization"] = "Bearer " + token
        self.query_params = {}
        self.cookies = {"crdforge_admin": cookie} if cookie else {}

    @property
    def base_url(self):
        return "http://testserver/"


class SSOTests(CompanyBase):
    def test_oidc_authorize_exchange_provision_and_web_callback(self):
        workspaces.add_group("platform", sections=["Native Kubernetes"])
        self.write("config.toml", """
oidc_enabled = true
oidc_issuer = "https://idp.example.com"
oidc_client_id = "crdforge"
oidc_client_secret = "secret"
oidc_verify_signature = false
sso_default_role = "developer"
sso_public_url = "https://crd.example.com"
""")
        cfg = config.load_safe()
        discovery = {"authorization_endpoint": "https://idp.example.com/auth",
                     "token_endpoint": "https://idp.example.com/token",
                     "userinfo_endpoint": "https://idp.example.com/userinfo",
                     "jwks_uri": "https://idp.example.com/jwks"}
        with mock.patch.object(sso, "_http_json", return_value=discovery):
            url, state = sso.oidc_authorize_url(cfg)
        self.assertIn("https://idp.example.com/auth?", url)
        self.assertIn("client_id=crdforge", url)
        self.assertIn("redirect_uri=https%3A%2F%2Fcrd.example.com%2Fauth%2Foidc%2Fcallback", url)
        # Callback consumes the state and creates the user and group membership.
        def fake_token(token_endpoint, fields, **_kw):
            self.assertEqual(fields["code"], "abc")
            payload = {"sub": "u1", "preferred_username": "sso-user",
                       "email": "sso@example.com", "groups": ["platform", "missing"]}
            head = base64.urlsafe_b64encode(b'{"alg":"none"}').decode().rstrip("=")
            body = base64.urlsafe_b64encode(
                __import__("json").dumps(payload).encode()).decode().rstrip("=")
            return {"id_token": f"{head}.{body}.sig", "access_token": "tok"}
        with mock.patch.object(sso, "_http_json", return_value=discovery), \
                mock.patch.object(sso, "_http_post_form", side_effect=fake_token):
            identity = sso.oidc_callback("abc", state, cfg)
        self.assertEqual(identity["username"], "sso-user")
        user, added = sso.provision_user(identity, cfg)
        self.assertEqual(user["role"], "developer")
        self.assertEqual(user["address"], "sso@example.com")
        self.assertEqual(added, ["platform"])
        self.assertIn("sso-user", workspaces.get_group("platform")["members"])
        # Reusing the same state fails.
        with self.assertRaises(ValueError):
            sso.oidc_callback("abc", state, cfg)
        # Web endpoint sets a session cookie on success.
        state2, _nonce = sso._save_state("oidc")
        with mock.patch.object(web.sso, "oidc_callback",
                               return_value={"provider": "oidc", "username": "web-user",
                                             "email": "w@example.com", "groups": []}):
            resp = web.oidc_callback("abc", state2, DummyRequest())
        self.assertEqual(resp.status_code, 302)
        self.assertIn("crdforge_session", resp.headers.get("set-cookie", ""))
        self.assertIsNotNone(auth.get_user("web-user"))
        self.assertEqual(web.api_sso().body.decode(), '{"oidc":true,"saml":false}')

    def test_saml_login_response_and_provision(self):
        self.write("config.toml", """
saml_enabled = true
saml_sso_url = "https://idp.example.com/sso"
saml_sp_entity_id = "crdforge-sp"
saml_verify_signature = false
sso_public_url = "https://crd.example.com"
""")
        cfg = config.load_safe()
        url, state = sso.saml_authorize_url(cfg)
        self.assertIn("https://idp.example.com/sso?", url)
        self.assertIn("SAMLRequest=", url)
        xml = """<samlp:Response xmlns:samlp="urn:oasis:names:tc:SAML:2.0:protocol"
xmlns:saml="urn:oasis:names:tc:SAML:2.0:assertion" ID="r1" Version="2.0">
<samlp:Status><samlp:StatusCode Value="urn:oasis:names:tc:SAML:2.0:status:Success"/></samlp:Status>
<saml:Assertion ID="a1" Version="2.0">
<saml:Issuer>https://idp.example.com</saml:Issuer>
<saml:Subject><saml:NameID>saml-user</saml:NameID></saml:Subject>
<saml:Conditions><saml:AudienceRestriction><saml:Audience>crdforge-sp</saml:Audience></saml:AudienceRestriction></saml:Conditions>
<saml:AttributeStatement>
<saml:Attribute Name="email"><saml:AttributeValue>sam@example.com</saml:AttributeValue></saml:Attribute>
<saml:Attribute Name="groups"><saml:AttributeValue>team-a</saml:AttributeValue></saml:Attribute>
</saml:AttributeStatement>
</saml:Assertion></samlp:Response>"""
        encoded = base64.b64encode(xml.encode()).decode()
        identity = sso.saml_callback(encoded, state, cfg)
        self.assertEqual(identity["username"], "saml-user")
        self.assertEqual(identity["email"], "sam@example.com")
        self.assertEqual(identity["groups"], ["team-a"])
        user, _added = sso.provision_user(identity, cfg)
        self.assertEqual(user["username"], "saml-user")
        # Wrong audience fails.
        bad = xml.replace("<saml:Audience>crdforge-sp</saml:Audience>",
                          "<saml:Audience>other</saml:Audience>")
        with self.assertRaises(ValueError):
            sso.saml_identity(bad, cfg)
        # Web login redirects to the IdP.
        resp = web.saml_login(DummyRequest())
        self.assertEqual(resp.status_code, 302)
        self.assertIn("idp.example.com", resp.headers.get("location", ""))
        self.assertEqual(self.ok_cli("sso", "--json").exit_code, 0)

    def test_sso_status_and_role_and_domain_checks(self):
        self.write("config.toml", """
oidc_enabled = true
oidc_issuer = "https://idp.example.com"
oidc_client_id = "crdforge"
oidc_auto_create = false
sso_allowed_domains = "example.com"
sso_public_url = "https://crd.example.com"
""")
        cfg = config.load_safe()
        self.assertTrue(sso.oidc_enabled(cfg))
        with self.assertRaises(ValueError):
            sso.provision_user({"provider": "oidc", "username": "nobody",
                                "email": "n@example.com", "groups": []}, cfg)
        with self.assertRaises(ValueError):
            sso.provision_user({"provider": "oidc", "username": "x",
                                "email": "x@other.com", "groups": []}, cfg)
        auth.add_user("existing", "pw", role="developer")
        auth.set_disabled("existing", True)
        with self.assertRaises(ValueError):
            sso.provision_user({"provider": "oidc", "username": "existing",
                                "email": "e@example.com", "groups": []}, cfg)


class SeparationAndVersionTests(CompanyBase):
    def test_separation_of_duties_blocks_self_approval(self):
        req = approvals.submit(manifest="kind: ConfigMap\n", requester="alice")
        with self.assertRaises(ValueError) as ctx:
            approvals.decide(req["id"], True, reviewer="alice")
        self.assertIn("separation of duties", str(ctx.exception))
        with self.assertRaises(ValueError):
            approvals.decide(req["id"], False, reviewer="ALICE")
        done = approvals.decide(req["id"], True, reviewer="bob")
        self.assertEqual(done["status"], "approved")
        # Explicit config can allow self approval.
        self.write("config.toml", "separation_of_duties = false\n")
        req2 = approvals.submit(manifest="kind: Service\n", requester="alice")
        done2 = approvals.decide(req2["id"], True, reviewer="alice",
                                 config=config.load_safe())
        self.assertEqual(done2["status"], "approved")

    def test_applied_version_record_diff_and_cli(self):
        self.write("config.toml", "require_approval = false\n")
        manifest = self.write("app.yaml", "kind: ConfigMap\nmetadata:\n  name: app\n")
        a = self.new_app()
        a.pending_apply = {"path": manifest, "back": a.screen, "label": "demo"}
        ok_result = cluster.RunResult(True, "applied")
        with mock.patch("crdforge_py.cluster.apply_manifest", return_value=ok_result):
            a._apply_now(manifest, a.screen, "demo")
        first = versions.list_versions()[-1]
        self.assertEqual(first["actor"], "tui")
        self.assertEqual(first["context"], "demo")
        # A failed apply does not add a version.
        self.write("app.yaml", "kind: ConfigMap\nmetadata:\n  name: app2\n")
        fail_result = cluster.RunResult(False, "", "bad")
        with mock.patch("crdforge_py.cluster.apply_manifest", return_value=fail_result):
            a.pending_apply = {"path": manifest, "back": a.screen, "label": "demo"}
            a._apply_now(manifest, a.screen, "demo")
        self.assertEqual(len(versions.list_versions()), 1)
        # Record a second version by another actor.
        v2 = versions.record_manifest(manifest, "kind: ConfigMap\nmetadata:\n  name: app2\n",
                                      actor="bob", context="prod")
        diff = versions.diff_versions(first["id"], v2["id"])
        self.assertIn("tui", diff["text"])
        self.assertIn("bob", diff["text"])
        self.assertIn("-  name: app", diff["diff"])
        self.assertIn("+  name: app2", diff["diff"])
        self.assertGreater(diff["changed_lines"], 0)
        listed = self.ok_cli("version", "list").output
        self.assertIn(v2["id"], listed)
        out = self.ok_cli("version", "diff", first["id"], v2["id"]).output
        self.assertIn("bob", out)
        shown = self.ok_cli("version", "show", v2["id"]).output
        self.assertIn("name: app2", shown)
        with self.assertRaises(ValueError):
            versions.diff_versions("missing", v2["id"])


class ApiTokenTests(CompanyBase):
    def test_token_create_scopes_expiry_and_web_auth(self):
        auth.add_user("ci", "pw", role="developer")
        workspaces.add_group("team-a", sections=["Native Kubernetes"])
        row = api_tokens.create_token("pipeline", "ci", scopes=["read", "apply"],
                                      expires_days=30)
        raw = row["token"]
        self.assertTrue(raw.startswith("crdforge-api-"))
        self.assertEqual(row["scopes"], ["read", "apply"])
        self.assertGreater(row["expires_at"], row["created_at"])
        with db.session_scope() as session:
            stored = session.get(ApiToken, row["id"]).token_hash
        self.assertNotIn(raw, stored)
        ok = api_tokens.verify_token(raw)
        self.assertEqual(ok["username"], "ci")
        self.assertIsNone(api_tokens.verify_token(raw, scope="admin"))
        self.assertEqual(api_tokens.verify_token(raw, scope="read")["id"], row["id"])
        # Web API token check: read scope can list, but not write.
        req = DummyRequest(token=raw)
        self.assertEqual(web.api_notes(request=req).status_code if hasattr(
            web.api_notes(request=req), "status_code") else 200, 200)
        from fastapi import HTTPException
        with self.assertRaises(HTTPException) as ctx:
            web.api_add_note(web.NoteBody(path="a.yaml", note="x"), request=req)
        self.assertEqual(ctx.exception.status_code, 403)
        with self.assertRaises(HTTPException):
            web._require_request_access(req, scope="approve")
        # Admin endpoints need the admin scope.
        admin_raw = api_tokens.create_token("adminbot", "ci", scopes=["admin"],
                                            expires_days=1)["token"]
        self.assertEqual(admin_panel.api_overview(DummyRequest(token=admin_raw)).status_code, 200)
        self.assertEqual(admin_panel.api_overview(req).status_code, 401)
        # Expired token is rejected.
        with db.session_scope() as session:
            session.get(ApiToken, row["id"]).expires_at = 1.0
        self.assertIsNone(api_tokens.verify_token(raw))
        # Revoked token is rejected.
        raw2 = api_tokens.create_token("revoke-me", "ci", scopes="read")["token"]
        info = api_tokens.verify_token(raw2)
        self.assertTrue(api_tokens.revoke_token(info["id"]))
        self.assertIsNone(api_tokens.verify_token(raw2))
        # CLI create/list/revoke.
        res = self.ok_cli("token", "create", "nightly", "--user", "ci",
                          "--scopes", "read,write", "--expires-days", "60")
        self.assertIn("token: crdforge-api-", res.output)
        self.assertIn("nightly", self.ok_cli("token", "list").output)
        self.assertIn("revoke-me", self.ok_cli("token", "show", info["id"]).output)
        with self.assertRaises(ValueError):
            api_tokens.create_token("bad", "ci", scopes="unknown")
        with self.assertRaises(ValueError):
            api_tokens.create_token("bad", "ci", expires_days=99999)
        # Disabled user tokens do not work.
        auth.set_disabled("ci", True)
        self.assertIsNone(api_tokens.verify_token(raw2))


class MetricsAndHealthTests(CompanyBase):
    def test_health_and_prometheus_metrics(self):
        auth.add_user("u1", "pw")
        metrics.inc_http("web", "GET", 200)
        payload = web.healthz().body.decode()
        self.assertIn('"ok":true', payload)
        self.assertIn("web", payload)
        body = web.prom_metrics().body.decode()
        for name in ("crdforge_users 1", "crdforge_groups",
                     "crdforge_approvals_pending", "crdforge_http_requests_total",
                     "crdforge_api_tokens_active", "crdforge_uptime_seconds"):
            self.assertIn(name, body)
        self.assertIn('service="web"', body)
        admin_health = admin_panel.healthz()
        self.assertTrue(admin_health.get("ok"))
        admin_body = admin_panel.prom_metrics().body.decode()
        self.assertIn("crdforge_users 1", admin_body)
        self.assertIn('service="admin"', admin_body)
        self.assertTrue(metrics.health("web")["ok"])


class TeamQuotaTests(CompanyBase):
    def test_quota_set_usage_check_cli_and_panel(self):
        workspaces.add_group("payments", sections=["Native Kubernetes"])
        manifest = """apiVersion: apps/v1
kind: Deployment
metadata:
  name: web
  namespace: pay-ns
spec:
  replicas: 2
  template:
    spec:
      containers:
        - name: app
          resources:
            requests:
              cpu: 500m
              memory: 256Mi
---
apiVersion: v1
kind: PersistentVolumeClaim
metadata:
  name: data
  namespace: pay-ns
spec:
  resources:
    requests:
      storage: 10Gi
---
apiVersion: v1
kind: Namespace
metadata:
  name: pay-ns
"""
        workspaces.save_group_file("payments", "app.yaml", manifest)
        row = teamquota.set_quota("payments", cpu="2", memory="2Gi",
                                  storage="20Gi", namespaces=2)
        self.assertEqual(row["group"], "payments")
        self.assertEqual(row["namespaces"], 2)
        result = teamquota.check_quota("payments")
        self.assertTrue(result["ok"], result)
        self.assertAlmostEqual(result["usage"]["cpu"], 1.0)
        self.assertAlmostEqual(result["usage"]["memory"], 512 * 1024 * 1024)
        self.assertEqual(result["usage"]["namespaces"], 1)
        self.assertAlmostEqual(result["usage"]["storage"], 10 * 1024 ** 3)
        # Lower quota fails check and CLI exits with 1.
        teamquota.set_quota("payments", cpu="500m", memory="2Gi",
                            storage="20Gi", namespaces=1)
        result = teamquota.check_quota("payments")
        self.assertFalse(result["ok"])
        res = self.cli("quota", "check", "payments")
        self.assertEqual(res.exit_code, 1)
        self.assertIn("OVER", res.output)
        self.assertIn("payments", self.ok_cli("quota", "list").output)
        self.assertIn("payments", self.ok_cli("quota", "show", "payments").output)
        with self.assertRaises(ValueError):
            teamquota.set_quota("payments", cpu="many")
        with self.assertRaises(ValueError):
            teamquota.set_quota("missing", cpu="1")
        token = admin_panel.admin_token.show_token()
        req = DummyRequest(token=token)
        listed = admin_panel.api_quotas(req)
        self.assertEqual(listed.status_code, 200)
        checked = admin_panel.api_check_quota("payments", req)
        self.assertFalse(__import__("json").loads(checked.body)["ok"])
        saved = admin_panel.api_set_quota(
            admin_panel.QuotaBody(group="payments", cpu="4", memory="4Gi",
                                  storage="50Gi", namespaces=3), req)
        self.assertEqual(saved.status_code, 200)
        self.assertEqual(admin_panel.api_delete_quota("payments", req).status_code, 200)
        self.assertEqual(self.cli("quota", "remove", "payments").exit_code, 1)


class SearchTests(CompanyBase):
    def test_search_templates_manifests_notes_audit(self):
        self.write("config.toml", f'save_dir = "{self.tmp}/manifests"\n')
        self.write("manifests/web.yaml", "kind: Deployment\nmetadata:\n  name: needle-app\n")
        templates.save_template("needle-tpl", "kind: ConfigMap\nmetadata:\n  name: {{ name }}\n")
        auth.add_user("alice", "pw")
        notes.add_note(os.path.join(self.tmp, "manifests", "web.yaml"),
                       "needle note here", author="alice")
        audit.log("needle.action", "needle-target", "needle detail", actor="alice")
        rows = search.search("needle")
        kinds = {r["type"] for r in rows}
        self.assertEqual(kinds, {"manifest", "template", "note", "audit"})
        only_notes = search.search("needle", types="note")
        self.assertEqual({r["type"] for r in only_notes}, {"note"})
        self.assertEqual(search.search(""), [])
        out = self.ok_cli("search", "needle", "--type", "note").output
        self.assertIn("needle note here", out)
        js = self.ok_cli("search", "needle", "--type", "template", "--json").output
        self.assertIn("needle-tpl", js)
        # Web search endpoint enforces read scope for API tokens.
        auth.add_user("ci", "pw")
        raw = api_tokens.create_token("bot", "ci", scopes=["read"])["token"]
        res = web.api_search(q="needle", request=DummyRequest(token=raw))
        self.assertEqual(res.status_code, 200)
        self.assertIn("needle", res.body.decode())
        token = admin_panel.admin_token.show_token()
        panel_res = admin_panel.api_search(DummyRequest(token=token), q="needle")
        self.assertEqual(panel_res.status_code, 200)


class AdminBulkAndParityTests(CompanyBase):
    def test_bulk_disable_groups_and_reassign_workspace(self):
        token = admin_panel.admin_token.show_token()
        req = DummyRequest(token=token)
        workspaces.add_group("team-a", sections=["Native Kubernetes"])
        workspaces.add_group("team-b", sections=["Native Kubernetes"])
        for name in ("alice", "bob", "carol"):
            auth.add_user(name, "pw", role="developer")
        workspaces.add_member("team-a", "alice")
        workspaces.add_member("team-a", "bob")
        alice_home = auth.ensure_user_home("alice")
        with open(os.path.join(alice_home, "file.txt"), "w", encoding="utf-8") as fh:
            fh.write("data")
        # Disable users in bulk.
        res = admin_panel.api_bulk_users(
            admin_panel.BulkBody(action="disable", usernames=["alice", "bob"]), req)
        self.assertEqual(res.status_code, 200)
        self.assertIsNone(auth.authenticate("alice", "pw"))
        with self.assertRaises(ValueError):
            auth.create_session("alice")
        self.assertEqual(admin_panel.api_enable_user("alice", req).status_code, 200)
        self.assertIsNotNone(auth.authenticate("alice", "pw"))
        # Add, remove, and set groups in bulk.
        res = admin_panel.api_bulk_users(
            admin_panel.BulkBody(action="add_groups", usernames=["carol"],
                                 groups=["team-b"]), req)
        self.assertEqual(res.status_code, 200)
        self.assertIn("carol", workspaces.get_group("team-b")["members"])
        admin_panel.api_bulk_users(
            admin_panel.BulkBody(action="set_groups", usernames=["bob"],
                                 groups=["team-b"]), req)
        self.assertNotIn("bob", workspaces.get_group("team-a")["members"])
        self.assertIn("bob", workspaces.get_group("team-b")["members"])
        # Move users between groups (all remaining members by default).
        workspaces.add_member("team-a", "carol")
        moved = self.ok_cli("group", "move-users", "team-a", "team-b", "--users", "carol")
        self.assertIn("carol", moved.output)
        self.assertIn("carol", workspaces.get_group("team-b")["members"])
        self.assertNotIn("carol", workspaces.get_group("team-a")["members"])
        res = admin_panel.api_bulk_users(
            admin_panel.BulkBody(action="move_group", from_group="team-b",
                                 to_group="team-a", usernames=["bob"]), req)
        self.assertEqual(res.status_code, 200)
        self.assertIn("bob", workspaces.get_group("team-a")["members"])
        # Reassign user workspace (bulk) moves files and updates the home path.
        new_base = os.path.join(self.tmp, "newhomes")
        res = admin_panel.api_bulk_users(
            admin_panel.BulkBody(action="reassign_workspace", usernames=["alice"],
                                 workspace=new_base), req)
        self.assertEqual(res.status_code, 200, res.body)
        new_home = os.path.join(new_base, "alice")
        self.assertEqual(auth.get_user("alice")["home"], new_home)
        self.assertTrue(os.path.isfile(os.path.join(new_home, "file.txt")))
        self.assertFalse(os.path.isdir(alice_home))
        # CLI individual actions match the panel.
        self.ok_cli("user", "disable", "bob")
        self.assertIsNone(auth.authenticate("bob", "pw"))
        self.ok_cli("user", "enable", "bob")
        self.assertIsNotNone(auth.authenticate("bob", "pw"))
        cli_home = os.path.join(self.tmp, "clihome", "bob")
        self.ok_cli("user", "set-workspace", "bob", cli_home)
        self.assertEqual(auth.get_user("bob")["home"], cli_home)
        self.assertTrue(os.path.isdir(cli_home))
        group_home = os.path.join(self.tmp, "grouphome")
        self.ok_cli("group", "set-workspace", "team-a", group_home)
        self.assertEqual(workspaces.get_group("team-a")["workspace"], group_home)
        # Bad bulk requests are rejected.
        bad = admin_panel.api_bulk_users(
            admin_panel.BulkBody(action="disable", usernames=[]), req)
        self.assertEqual(bad.status_code, 400)
        bad = admin_panel.api_bulk_users(
            admin_panel.BulkBody(action="unknown", usernames=["alice"]), req)
        self.assertEqual(bad.status_code, 400)
        # Unauthorized bulk is denied.
        self.assertEqual(admin_panel.api_bulk_users(
            admin_panel.BulkBody(action="disable", usernames=["alice"]),
            DummyRequest()).status_code, 401)

    def test_panel_group_approval_version_endpoints_and_cli_parity(self):
        token = admin_panel.admin_token.show_token()
        req = DummyRequest(token=token)
        # Group create, member add/remove, workspace move, delete.
        res = admin_panel.api_save_group(
            admin_panel.GroupBody(name="ops", description="Ops",
                                  sections=["Native Kubernetes"], tools=["helm"]), req)
        self.assertEqual(res.status_code, 200, res.body)
        self.assertIsNotNone(workspaces.get_group("ops"))
        dup = admin_panel.api_save_group(admin_panel.GroupBody(name="ops"), req)
        self.assertEqual(dup.status_code, 400)
        upd = admin_panel.api_save_group(
            admin_panel.GroupBody(name="ops", description="New desc", update=True), req)
        self.assertEqual(upd.status_code, 200)
        self.assertEqual(workspaces.get_group("ops")["description"], "New desc")
        self.assertEqual(workspaces.get_group("ops")["sections"], ["Native Kubernetes"])
        auth.add_user("dave", "pw")
        self.assertEqual(admin_panel.api_group_add_member(
            "ops", {"username": "dave"}, req).status_code, 200)
        self.assertIn("dave", workspaces.get_group("ops")["members"])
        self.assertEqual(admin_panel.api_group_remove_member(
            "ops", "dave", req).status_code, 200)
        new_ws = os.path.join(self.tmp, "ops-ws")
        self.assertEqual(admin_panel.api_group_workspace(
            "ops", {"path": new_ws}, req).status_code, 200)
        self.assertTrue(os.path.isdir(new_ws))
        # Approvals: separation of duties also applies in the panel.
        change = approvals.submit(manifest="kind: ConfigMap\n", requester="dave")
        self.assertEqual(admin_panel.api_reject(
            change["id"], {"reviewer": "dave", "note": "self"}, req).status_code, 400)
        approved = admin_panel.api_approve(
            change["id"], {"reviewer": "lead", "note": "ok"}, req)
        self.assertEqual(approved.status_code, 200, approved.body)
        # Applied versions endpoints.
        v1 = versions.record_manifest("a.yaml", "kind: ConfigMap\n", actor="alice")
        v2 = versions.record_manifest("a.yaml", "kind: Secret\n", actor="bob")
        listed = admin_panel.api_versions(req)
        self.assertEqual(listed.status_code, 200)
        self.assertNotIn("manifest", __import__("json").loads(listed.body)["versions"][0])
        diff = admin_panel.api_versions_diff(req, old=v1["id"], new=v2["id"])
        self.assertEqual(diff.status_code, 200)
        self.assertIn("bob", __import__("json").loads(diff.body)["text"])
        # Panel role/address/workspace/disable endpoints match CLI user commands.
        self.assertEqual(admin_panel.api_update_user(
            "dave", {"role": "devops", "address": "d@example.com"}, req).status_code, 200)
        self.assertEqual(auth.get_user("dave")["role"], "devops")
        self.assertEqual(admin_panel.api_user_workspace(
            "dave", {"path": os.path.join(self.tmp, "dave-ws")}, req).status_code, 200)
        self.assertEqual(admin_panel.api_disable_user("dave", req).status_code, 200)
        self.assertTrue(auth.get_user("dave")["disabled"])
        self.ok_cli("user", "set-role", "dave", "sre")
        self.assertEqual(auth.get_user("dave")["role"], "sre")
        self.ok_cli("group", "delete", "ops")
        self.assertIsNone(workspaces.get_group("ops"))
        self.assertEqual(admin_panel.api_delete_group("ops", req).status_code, 404)
        # Panel HTML includes the new controls.
        for word in ("bulk actions", "/api/users/bulk", "API tokens", "/api/tokens",
                     "team quotas", "/api/quotas", "search", "/api/search",
                     "approvals", "applied versions"):
            self.assertIn(word, admin_panel.PANEL_HTML)


class FeatureDocsTests(unittest.TestCase):
    def test_terminal_web_docs_have_one_section_per_category(self):
        from crdforge_py import docdata
        runs = []
        for p in docdata.PAGES:
            if not runs or runs[-1] != p["category"]:
                runs.append(p["category"])
        self.assertEqual(len(runs), len(set(runs)))
        self.assertEqual(runs, docdata.CATEGORIES)
        # The terminal page list shows one TUI screens header.
        from crdforge_py import doc
        entries, _map = doc._build_entries(docdata.PAGES)
        tui_headers = [e for e in entries if e[0] == "cat" and e[1] == "TUI screens"]
        self.assertEqual(len(tui_headers), 1)

    def test_docs_cover_new_company_features_and_single_container_admin(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(root, "docs", "features.md"), encoding="utf-8") as fh:
            features = fh.read()
        for term in ("OIDC", "SAML", "separation of duties", "API tokens",
                     "Prometheus", "health endpoint", "Team quotas",
                     "Global search", "Bulk actions", "applied versions"):
            self.assertIn(term, features)
        with open(os.path.join(root, "docs", "configuration.md"), encoding="utf-8") as fh:
            cfg = fh.read()
        for term in ("oidc_enabled", "saml_enabled", "separation_of_duties",
                     "sso_public_url"):
            self.assertIn(term, cfg)
        with open(os.path.join(root, "docs", "usage.md"), encoding="utf-8") as fh:
            usage = fh.read()
        for term in ("crdforge token create", "crdforge quota set", "crdforge search",
                     "crdforge version diff", "crdforge user disable"):
            self.assertIn(term, usage)
        with open(os.path.join(root, "docs", "docker.md"), encoding="utf-8") as fh:
            docker = fh.read()
        self.assertIn("8090", docker)
        with open(os.path.join(root, "docs", "installation.md"), encoding="utf-8") as fh:
            install = fh.read()
        self.assertIn("8090", install)
        self.assertIn("admin panel", install.lower())
        self.assertIn("admin token", install.lower())
        with open(os.path.join(root, "docs", "index.md"), encoding="utf-8") as fh:
            index = fh.read()
        self.assertIn("admin panel", index.lower())
        with open(os.path.join(root, "README.md"), encoding="utf-8") as fh:
            readme = fh.read()
        for term in ("OIDC", "API tokens", "Prometheus", "8090"):
            self.assertIn(term, readme)
        # The embedded docs mention the single-container admin panel.
        from crdforge_py import docdata
        pages = {p["id"]: p for p in docdata.PAGES}
        self.assertIn("8090", pages["docker"]["body"])
        self.assertIn("admin panel", pages["docker"]["body"].lower())


if __name__ == "__main__":
    unittest.main()
