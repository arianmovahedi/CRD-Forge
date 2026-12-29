"""Tests for API pages, client, web editor, namespaces, quotas, dashboard,
migrations, database backups, MFA, scoped permissions, and SSO group rules."""
from __future__ import annotations

import base64
import io
import json
import os
import unittest
from unittest import mock

from crdforge_py import (admin_panel, admin_token, auth, backupsched, client,
                         config, dashboard, db, dbbackup, groupmap, mfa,
                         migrationlib, namespaces, openapi_page, permissions,
                         sso, teamquota, web, workspaces)
from tests.test_company_features import CompanyBase


class TokenRequest:
    def __init__(self, root=None, token=None):
        self.headers = {}
        self.query_params = {}
        self.cookies = {}
        self.base_url = "http://testserver/"
        if root:
            self.headers["x-root-key"] = root
        if token:
            self.headers["authorization"] = "Bearer " + token


class OpenApiAndPagesTests(CompanyBase):
    def test_openapi_pages_and_web_pages(self):
        page = web.openapi_page_route().body.decode()
        self.assertIn("/api/approvals", page)
        self.assertIn("/openapi.json", page)
        self.assertIn("/api/namespaces", page)
        self.assertTrue(web.editor_page().path.endswith("editor.html"))
        self.assertTrue(web.dashboard_page().path.endswith("dashboard.html"))
        token = admin_token.ensure_token()
        resp = admin_panel.openapi_page_route(TokenRequest(root=token))
        self.assertEqual(resp.status_code, 200)
        self.assertIn("/api/quotas", resp.body.decode())


class ClientTests(unittest.TestCase):
    class FakeResponse:
        def __init__(self, payload):
            self.payload = payload
            self.status = 200

        def read(self):
            return json.dumps(self.payload).encode()

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    def test_client_token_requests(self):
        seen = []

        def fake_urlopen(req, timeout=None):
            seen.append((req.method, req.full_url, req.headers.get("Authorization"),
                         req.data))
            if "approvals" in req.full_url and req.method == "POST":
                return self.FakeResponse({"ok": True, "request": {"id": "req-1"}})
            if "error" in req.full_url:
                import urllib.error
                raise urllib.error.HTTPError(req.full_url, 403, "no", {},
                                             io.BytesIO(b'{"detail":"denied"}'))
            return self.FakeResponse({"ok": True})

        c = client.CrdforgeClient("http://example.test", token="crdforge-api-x",
                                  admin_url="http://admin.test")
        c._urlopen = fake_urlopen
        self.assertEqual(c.me()["ok"], True)
        submit = c.submit_approval(manifest="kind: ConfigMap\n", message="demo")
        self.assertEqual(submit["request"]["id"], "req-1")
        self.assertEqual(seen[-1][0], "POST")
        self.assertEqual(seen[-1][2], "Bearer crdforge-api-x")
        self.assertIn(b"ConfigMap", seen[-1][3])
        c.admin_overview()
        self.assertTrue(seen[-1][1].startswith("http://admin.test/api/overview"))
        with self.assertRaises(client.CrdforgeError) as ctx:
            c.request("GET", "/error")
        self.assertEqual(ctx.exception.status, 403)
        self.assertIn("denied", str(ctx.exception))


class WebEditorTests(CompanyBase):
    def test_manifest_editor_validate_save_read_and_permission(self):
        config.set_values({"save_dir": os.path.join(self.tmp, "manifests")})
        text = ("apiVersion: v1\nkind: ConfigMap\nmetadata:\n  name: demo\n"
                "  namespace: default\n")
        v = web.api_validate_manifest(web.ManifestValidateBody(text=text))
        self.assertEqual(v.status_code, 200)
        self.assertTrue(json.loads(v.body)["ok"])
        bad = web.api_validate_manifest(web.ManifestValidateBody(text="a: [\n"))
        self.assertFalse(json.loads(bad.body)["ok"])
        res = web.api_save_manifest(web.ManifestSaveBody(path="demo.yaml", text=text))
        self.assertEqual(res.status_code, 200)
        listed = json.loads(web.api_list_manifests().body)
        self.assertEqual(listed["files"][0]["path"], "demo.yaml")
        read = json.loads(web.api_read_manifest(path="demo.yaml").body)
        self.assertIn("ConfigMap", read["text"])
        # A user with a scope rule can save only in that scope.
        auth.add_user("alice", "pw")
        permissions.set_permission("alice", cluster="prod", namespace="apps",
                                   access="write")
        session = auth.create_session("alice")
        req = TokenRequest(token=session)
        body = web.ManifestSaveBody(
            path="denied.yaml",
            text="apiVersion: v1\nkind: ConfigMap\nmetadata:\n  name: x\n  namespace: other\n",
            cluster="prod")
        from fastapi import HTTPException
        with self.assertRaises(HTTPException) as ctx:
            web.api_save_manifest(body, request=req)
        self.assertEqual(ctx.exception.status_code, 403)
        allowed = web.ManifestSaveBody(
            path="allowed.yaml",
            text="apiVersion: v1\nkind: ConfigMap\nmetadata:\n  name: x\n  namespace: apps\n",
            cluster="prod")
        ok = web.api_save_manifest(allowed, request=req)
        self.assertEqual(ok.status_code, 200)


class NamespaceAndQuotaTests(CompanyBase):
    def test_namespace_request_approve_provision_and_quota_link(self):
        auth.add_user("bob", "pw")
        auth.add_user("alice", "pw")
        workspaces.add_group("team-a")
        teamquota.set_quota("team-a", cpu="8", memory="32Gi", storage="100Gi",
                            namespaces=1)
        req = namespaces.request_namespace("team-a", "app-ns", cluster_name="prod",
                                           requester="bob", reason="new app")
        self.assertEqual(req["status"], "pending")
        with self.assertRaises(ValueError):
            namespaces.request_namespace("team-a", "other-ns", requester="bob")
        # Separation of duties blocks self approval.
        with self.assertRaises(ValueError):
            namespaces.approve_request(req["id"], reviewer="bob")
        approved = namespaces.approve_request(req["id"], reviewer="alice", note="ok")
        self.assertEqual(approved["status"], "approved")
        done = namespaces.provision_request(req["id"])
        self.assertEqual(done["status"], "provisioned")
        self.assertIn("ResourceQuota", done["manifest"])
        self.assertIn("crdforge.io/team: team_a", done["manifest"])
        self.assertIn("requests.cpu: '8'", done["manifest"])
        self.assertTrue(os.path.isfile(done["manifest_path"]))
        manifest = teamquota.resource_quota_manifest("team-a", "ns1")
        self.assertIn("kind: ResourceQuota", manifest)
        self.assertIn("requests.memory: 32Gi", manifest)
        rows = [{"team": "team_a", "namespace": "app-ns"},
                {"team": "other", "namespace": "x"}]
        with mock.patch("crdforge_py.cluster.quota_overview",
                        return_value={"rows": rows, "error": None}):
            usage = teamquota.cluster_usage("team-a")
        self.assertEqual(len(usage["rows"]), 1)
        # CLI flow.
        workspaces.add_group("team-b")
        res = self.ok_cli("namespace", "request", "team-b", "cli-ns",
                          "--requester", "bob")
        req_id = res.output.split()[0]
        self.ok_cli("namespace", "approve", req_id, "--reviewer", "alice")
        prov = self.ok_cli("namespace", "provision", req_id)
        self.assertIn("provisioned", prov.output)
        self.ok_cli("quota", "manifest", "team-b", "cli-ns")
        self.ok_cli("namespace", "list", "--status", "provisioned")


class DashboardTests(CompanyBase):
    def test_dashboard_quota_approvals_drift_and_cli(self):
        workspaces.add_group("team-a")
        teamquota.set_quota("team-a", cpu="2", namespaces=2)
        from crdforge_py import approvals
        approvals.submit(manifest="kind: ConfigMap\n", requester="bob",
                         group="team-a")
        scan = {"counts": {"changed": 1, "in-sync": 2, "missing": 0, "error": 0},
                "rows": [{"name": "a.yaml", "path": "a", "status": "changed",
                          "detail": "diff"}]}
        with mock.patch("crdforge_py.drift.scan", return_value=scan):
            drift_row = dashboard.scan_team_drift("team-a", context="prod")
        self.assertEqual(drift_row["changed"], 1)
        data = dashboard.team_dashboard()
        team = data["teams"][0]
        self.assertEqual(team["group"], "team_a")
        self.assertEqual(team["pending_approvals"], 1)
        self.assertEqual(team["drift"]["changed"], 1)
        self.assertIn("quota", team)
        res = self.ok_cli("dashboard", "--json")
        self.assertEqual(json.loads(res.output)["totals"]["pending_approvals"], 1)
        token = admin_token.ensure_token()
        resp = admin_panel.api_dashboard(TokenRequest(root=token))
        self.assertEqual(resp.status_code, 200)


class MfaTests(CompanyBase):
    def test_mfa_setup_login_recovery_and_web_flow(self):
        auth.add_user("alice", "pw", role="developer")
        row = mfa.setup_mfa("alice")
        self.assertIn("otpauth://totp/", row["uri"])
        self.assertEqual(len(row["recovery_codes"]), 8)
        with self.assertRaises(ValueError):
            mfa.confirm_mfa("alice", "000000")
        code = mfa.totp_code(row["secret"])
        self.assertTrue(mfa.confirm_mfa("alice", code))
        self.assertTrue(mfa.is_enabled("alice"))
        login = web.api_login({"username": "alice", "password": "pw"})
        self.assertEqual(login.status_code, 401)
        self.assertTrue(json.loads(login.body)["mfa_required"])
        bad = web.api_login({"username": "alice", "password": "pw", "mfa_code": "123"})
        self.assertEqual(bad.status_code, 401)
        expired = web.api_login({"username": "alice", "password": "pw",
                                 "mfa_code": "000000"})
        self.assertEqual(expired.status_code, 401)
        good = web.api_login({"username": "alice", "password": "pw",
                              "mfa_code": mfa.totp_code(row["secret"])})
        self.assertEqual(good.status_code, 200)
        self.assertTrue(mfa.verify_mfa("alice", row["recovery_codes"][0]))
        self.assertFalse(mfa.verify_mfa("alice", row["recovery_codes"][0]))
        self.assertTrue(mfa.disable_mfa("alice"))
        self.assertFalse(mfa.is_enabled("alice"))
        self.ok_cli("user", "mfa-setup", "alice")
        status = self.ok_cli("user", "mfa-status", "alice")
        self.assertIn("configured: True", status.output)
        self.ok_cli("user", "mfa-reset", "alice")


class PermissionTests(CompanyBase):
    def test_cluster_namespace_rules_and_group_rule(self):
        auth.add_user("alice", "pw", role="developer")
        workspaces.add_group("team-a")
        workspaces.add_member("team-a", "alice")
        self.assertTrue(permissions.check("alice", cluster="prod",
                                          namespace="app", access="write"))
        p = permissions.set_permission("alice", cluster="prod", namespace="app",
                                       access="write")
        self.assertTrue(permissions.check("alice", cluster="prod",
                                          namespace="app", access="write"))
        self.assertFalse(permissions.check("alice", cluster="prod",
                                           namespace="other", access="write"))
        self.assertFalse(permissions.check("alice", cluster="dev",
                                           namespace="app", access="read"))
        self.assertTrue(permissions.check("alice", cluster="prod",
                                          namespace="app", access="read"))
        # Group rule adds another scope.
        permissions.set_permission("team-a", cluster="dev", namespace="*",
                                   access="read", subject_type="group")
        self.assertTrue(permissions.check("alice", cluster="dev",
                                          namespace="anything", access="read"))
        self.assertFalse(permissions.check("alice", cluster="dev",
                                           namespace="anything", access="write"))
        self.assertEqual(len(permissions.list_permissions("alice")), 1)
        self.assertEqual(len(permissions.list_permissions("team_a", "group")), 1)
        admin_panel_tok = admin_token.ensure_token()
        req = TokenRequest(root=admin_panel_tok)
        listed = admin_panel.api_permissions(req)
        self.assertEqual(listed.status_code, 200)
        removed = admin_panel.api_delete_permission(p["id"], req)
        self.assertTrue(json.loads(removed.body)["ok"])
        res = self.ok_cli("permission", "set", "--user", "alice", "--cluster",
                          "prod", "--namespace", "app", "--access", "read")
        self.assertIn("perm-", res.output)
        self.ok_cli("permission", "check", "alice", "--cluster", "prod",
                    "--namespace", "app", "--access", "read")


class SsoGroupRuleTests(CompanyBase):
    def test_sso_group_rule_mapping_auto_create_and_cli(self):
        rule = groupmap.add_rule("team-*", "team_*", auto_create=True)
        self.assertEqual(rule["group"], "team_*")
        self.write("config.toml", "sso_group_auto_create = false\n")
        identity = {"provider": "saml", "username": "carol",
                    "email": "carol@example.com",
                    "groups": ["team-beta", "unmapped"]}
        user, added = sso.provision_user(identity, config.load_safe())
        self.assertIn("team_beta", added)
        self.assertTrue(workspaces.get_group("team_beta") is not None)
        self.assertIsNone(workspaces.get_group("unmapped"))
        # Config map adds another mapping and auto creation.
        self.write("config.toml",
                   "sso_group_auto_create = true\n"
                   "sso_group_map = \"idp-dev=dev_team\"\n")
        user2, added2 = sso.provision_user(
            {"provider": "saml", "username": "dave", "email": "d@example.com",
             "groups": ["idp-dev"]}, config.load_safe())
        self.assertIn("dev_team", added2)
        self.ok_cli("sso", "group-map", "list")
        out = self.ok_cli("sso", "group-map", "add", "ops", "ops-team",
                          "--auto-create").output
        rule_id = out.split()[0]
        self.ok_cli("sso", "group-map", "remove", rule_id)


class MigrationAndBackupTests(CompanyBase):
    def test_alembic_upgrade_current_and_legacy_stamp(self):
        fresh = os.path.join(self.tmp, "fresh.db")
        os.environ["CRDFORGE_DB"] = fresh
        config.load_safe()
        self.assertIn("upgraded to head", migrationlib.upgrade())
        self.assertIn("0001 (head)", migrationlib.current())
        from sqlalchemy import create_engine, inspect
        engine = create_engine("sqlite:///" + fresh)
        try:
            tables = set(inspect(engine).get_table_names())
        finally:
            engine.dispose()
        for name in ("users", "namespace_requests", "scope_permissions",
                     "user_mfa", "sso_group_rules", "team_drift"):
            self.assertIn(name, tables)
        self.assertIn("upgraded to head", migrationlib.upgrade())
        # Existing database without alembic_version gets stamped.
        os.environ["CRDFORGE_DB"] = os.path.join(self.tmp, "legacy.db")
        config.load_safe()
        auth.add_user("legacy", "pw")
        self.assertIn("stamped existing database", migrationlib.upgrade())

    def test_database_backup_restore_test_and_cli(self):
        config.set_values({"backup_dir": os.path.join(self.tmp, "backs")})
        auth.add_user("alice", "pw")
        res = dbbackup.backup_database()
        self.assertTrue(res["ok"])
        self.assertTrue(os.path.isfile(res["path"]))
        info = dbbackup.test_restore_database(res["path"])
        self.assertTrue(info["ok"])
        self.assertGreaterEqual(info["users"], 1)
        auth.add_user("bob", "pw")
        restored = dbbackup.restore_database(res["path"])
        self.assertTrue(restored["ok"], restored.get("error"))
        self.assertTrue(restored["safety_backup"])
        self.assertIsNone(auth.get_user("bob"))
        self.assertIsNotNone(auth.get_user("alice"))
        backup_cli = self.ok_cli("db", "backup")
        self.assertIn("sqlite backup", backup_cli.output)
        archive = backup_cli.output.strip().split(": ", 1)[1].split(" (")[0]
        test_cli = self.ok_cli("db", "restore-test", archive)
        self.assertIn("restore test ok", test_cli.output)
        self.ok_cli("db", "restore", archive)
        self.ok_cli("db", "backups")

    def test_scheduled_backup_due_force_and_cli(self):
        config.set_values({
            "backup_dir": os.path.join(self.tmp, "sched-backs"),
            "backup_schedule_hours": 1,
            "backup_include_db": True,
            "backup_include_files": True,
        })
        auth.add_user("alice", "pw")
        first = backupsched.run_scheduled(force=True, now=1000.0)
        self.assertTrue(first["ok"], first.get("errors"))
        self.assertTrue(os.path.isfile(first["database"]["path"]))
        self.assertTrue(os.path.isfile(first["files"]["path"]))
        skipped = backupsched.run_scheduled(now=1100.0)
        self.assertTrue(skipped["skipped"])
        due = backupsched.run_scheduled(now=5000.0)
        self.assertFalse(due["skipped"])
        self.assertTrue(due["ok"])
        st = backupsched.status()
        self.assertTrue(st["enabled"])
        self.assertIn("ok=True", backupsched.format_status(st))
        self.ok_cli("backup", "run")
        self.ok_cli("backup", "status")
        self.ok_cli("backup", "list")


if __name__ == "__main__":
    unittest.main()
