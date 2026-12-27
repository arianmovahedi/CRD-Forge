"""Tests for team workspaces, templates, policies, approvals, notes, audit,
role presets, chart registry, multi-cluster, Jira/Confluence, admin panel,
and the single-container Docker run flow."""
from __future__ import annotations

import json
import os
import stat
import subprocess
import unittest
from unittest import mock

from click.testing import CliRunner

from crdforge_py import (admin_panel, admin_token, approvals, audit, auth,
                         cluster, config, notes, policy, presets, roles,
                         services, templates, workspaces)
from crdforge_py.cli import cli

from tests.base import BaseCase


class TeamFeatureBase(BaseCase):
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


class WorkspaceAndTemplateTests(TeamFeatureBase):
    def test_groups_members_sections_workspace_and_counts(self):
        team = workspaces.add_group("payments", description="Payments team",
                                    sections=["Cilium"], tools=["helm"])
        self.assertEqual(team["name"], "payments")
        self.assertTrue(os.path.isdir(team["workspace"]))
        auth.add_user("alice", "pw", role="developer")
        auth.add_user("bob", "pw", role="developer")
        workspaces.add_member("payments", "alice")
        info = workspaces.get_group("payments")
        self.assertEqual(info["members"], ["alice"])
        self.assertTrue(workspaces.user_section_allowed("alice", "developer", "Cilium"))
        self.assertFalse(workspaces.user_section_allowed("bob", "developer", "Cilium"))
        self.assertTrue(workspaces.user_section_allowed("alice", "developer", "Native Kubernetes"))
        self.assertIn("helm", workspaces.user_tools("alice", "developer"))
        # A wildcard group allows all sections.
        workspaces.add_group("admins", sections=["*"], tools=["*"])
        workspaces.add_member("admins", "bob")
        self.assertTrue(workspaces.user_section_allowed("bob", "developer", "Rook Ceph"))
        # Workspace files and counts.
        target = workspaces.save_group_file("payments", "values.yaml", "a: 1\n")
        self.assertTrue(os.path.isfile(target))
        self.assertEqual([f["name"] for f in workspaces.list_group_files("payments")],
                         ["values.yaml"])
        templates.save_template("cm", "kind: ConfigMap\n", group="payments",
                                username="alice")
        approvals.submit(manifest="kind: ConfigMap\n", group="payments",
                         requester="alice")
        counts = {g["name"]: g for g in workspaces.group_item_counts()}
        self.assertEqual(counts["payments"]["members"], 1)
        self.assertEqual(counts["payments"]["templates"], 1)
        self.assertEqual(counts["payments"]["approvals"], 1)
        self.assertEqual(counts["payments"]["files"], 1)
        self.assertTrue(workspaces.remove_member("payments", "alice"))
        self.assertEqual(workspaces.get_group("payments")["members"], [])
        self.assertTrue(workspaces.delete_group("payments", delete_files=True))
        self.assertFalse(os.path.isdir(team["workspace"]))

    def test_template_library_save_render_update_delete(self):
        body = ("apiVersion: v1\nkind: ConfigMap\nmetadata:\n"
                "  name: {{ name }}\n  namespace: {{ .Values.ns }}\n")
        tpl = templates.save_template("cm", body, description="Config map",
                                      group="dev", update=False)
        self.assertEqual(tpl["name"], "cm")
        with self.assertRaises(ValueError):
            templates.save_template("cm", body)
        rendered = templates.render_template("cm", {"name": "demo", "ns": "prod"})
        self.assertIn("name: demo", rendered)
        self.assertIn("namespace: prod", rendered)
        with self.assertRaises(ValueError):
            templates.render_template("cm", {"name": "demo"}, strict=True)
        self.assertEqual(len(templates.list_templates()), 1)
        out = self.write("out.yaml", "")
        templates.render_file("cm", {"name": "x", "ns": "y"}, out=out)
        self.assertIn("name: x", self.read(out))
        templates.save_template("cm", body + "# v2\n", update=True)
        self.assertIn("# v2", templates.get_template("cm")["body"])
        self.assertTrue(templates.delete_template("cm"))
        self.assertIsNone(templates.get_template("cm"))

    def test_cli_group_template_and_notes_and_audit(self):
        self.ok_cli("group", "add", "team-a", "--sections", "Native Kubernetes")
        self.ok_cli("user", "add", "alice", "--password", "pw", "--role", "developer",
                    "--group", "team-a")
        self.assertIn("alice", self.ok_cli("group", "members", "team-a").output)
        tpl_file = self.write("tpl.yaml", "kind: ConfigMap\nmetadata:\n  name: {{ name }}\n")
        self.ok_cli("template", "save", "cm", "--file", tpl_file, "--group", "team-a")
        rendered = self.ok_cli("template", "render", "cm", "--var", "name=demo").output
        self.assertIn("name: demo", rendered)
        manifest = self.write("cm.yaml", "kind: ConfigMap\nmetadata:\n  name: demo\n")
        self.ok_cli("note", "add", manifest, "check this", "--author", "alice")
        self.assertIn("check this", self.ok_cli("note", "list", manifest).output)
        self.ok_cli("group", "save", "team-a", "notes.txt", input="hello")
        files = self.ok_cli("group", "files", "team-a").output
        self.assertIn("notes.txt", files)
        audit_rows = self.ok_cli("audit", "list").output
        self.assertIn("user.add", audit_rows)
        self.assertIn("note.add", audit_rows)


class PolicyApprovalTests(TeamFeatureBase):
    def test_policy_checks_and_config_rules(self):
        manifest = self.write("bad.yaml", """
apiVersion: apps/v1
kind: Deployment
metadata:
  name: web
spec:
  template:
    spec:
      containers:
        - name: app
          image: nginx:latest
""")
        findings = policy.check_path(manifest)
        rules = {f["rule"] for f in findings}
        self.assertIn("require_labels", rules)
        rules_conf = {"require_labels": [], "deny_latest_tag": True,
                      "require_non_root": True, "require_resource_limits": True,
                      "allowed_registries": ["registry.example.com"]}
        findings = policy.check_path(manifest, rules_conf)
        rules = {f["rule"] for f in findings}
        self.assertIn("deny_latest_tag", rules)
        self.assertIn("require_non_root", rules)
        self.assertIn("require_resource_limits", rules)
        self.assertIn("allowed_registries", rules)
        good = self.write("good.yaml", """
apiVersion: apps/v1
kind: Deployment
metadata:
  name: web
  labels:
    app.kubernetes.io/name: web
spec:
  template:
    spec:
      securityContext:
        runAsNonRoot: true
      containers:
        - name: app
          image: registry.example.com/team/app:1.2.3
          resources:
            limits:
              cpu: 100m
              memory: 128Mi
""")
        self.assertEqual(policy.check_path(good, {"require_labels": ["app.kubernetes.io/name"],
                                                 "deny_latest_tag": True,
                                                 "require_non_root": True,
                                                 "require_resource_limits": True,
                                                 "allowed_registries": ["registry.example.com"]}), [])
        policy_file = self.write("policy.json", json.dumps({"require_labels": ["owner"],
                                                           "require_namespace": True}))
        custom = policy.check_path(good, policy.load_policy(policy_file))
        self.assertTrue(any(f["rule"] == "require_labels" for f in custom))
        res = self.cli("policy", manifest, "--policy", policy_file, "--json")
        self.assertEqual(res.exit_code, 1)
        self.assertTrue(json.loads(res.output))

    def test_approval_workflow_notes_and_has_approval(self):
        manifest = self.write("cm.yaml", "kind: ConfigMap\nmetadata:\n  name: demo\n")
        req = approvals.submit(path=manifest, message="add cm", requester="alice",
                               group="team-a")
        self.assertEqual(req["status"], "pending")
        self.assertFalse(approvals.has_approval(manifest))
        approvals.add_note(req["id"], "looks good", actor="bob")
        done = approvals.decide(req["id"], True, reviewer="bob", note="approved")
        self.assertEqual(done["status"], "approved")
        self.assertTrue(approvals.has_approval(manifest))
        self.assertIn("looks good", done["review_note"])
        with self.assertRaises(ValueError):
            approvals.decide(req["id"], False)
        req2 = approvals.submit(manifest="kind: Service\n", requester="alice")
        rej = approvals.decide(req2["id"], False, reviewer="bob", note="no")
        self.assertEqual(rej["status"], "rejected")
        req3 = approvals.submit(manifest="kind: Secret\n", requester="alice")
        self.assertEqual(approvals.cancel(req3["id"])["status"], "cancelled")
        rows = approvals.list_requests(status="approved")
        self.assertEqual([r["id"] for r in rows], [req["id"]])

    def test_manifest_notes_crud(self):
        path = self.write("saved/cm.yaml", "kind: ConfigMap\n")
        row = notes.add_note(path, "first note", author="alice")
        self.assertEqual(row["author"], "alice")
        self.assertEqual(len(notes.list_notes(path)), 1)
        self.assertEqual(len(notes.list_notes(author="alice")), 1)
        updated = notes.update_note(row["id"], "changed")
        self.assertEqual(updated["note"], "changed")
        self.assertTrue(notes.delete_note(row["id"]))
        self.assertEqual(notes.list_notes(path), [])

    def test_policy_requires_approval_before_apply(self):
        self.write("config.toml", "require_approval = true\n")
        manifest = self.write("cm.yaml", "kind: ConfigMap\nmetadata:\n  name: demo\n")
        a = self.new_app()
        a.pending_apply = {"path": manifest, "back": a.screen, "label": "demo"}
        with mock.patch("crdforge_py.cluster.apply_manifest") as apply_mock:
            a._apply_now(manifest, a.screen, "demo")
            apply_mock.assert_not_called()
        self.assertFalse(a.done_result["ok"])
        self.assertIn("Approval required", a.done_result["title"])


class PresetAndRegistryTests(TeamFeatureBase):
    def test_custom_role_preset_applies_to_user_and_access(self):
        preset = presets.save_preset("ops", label="Ops Team",
                                     sections="Native Kubernetes",
                                     tools="kubectl,helm")
        self.assertEqual(preset["name"], "ops")
        self.assertIn("ops", roles.ROLE_ORDER)
        self.assertTrue(roles.section_allowed("ops", "Native Kubernetes"))
        self.assertFalse(roles.section_allowed("ops", "Rook Ceph"))
        self.assertTrue(roles.tool_allowed("ops", "helm"))
        self.assertFalse(roles.tool_allowed("ops", "vault"))
        user = auth.add_user("carol", "pw", role="ops")
        self.assertEqual(user["role"], "ops")
        self.assertTrue(presets.delete_preset("ops"))
        self.assertNotIn("ops", roles.ROLE_ORDER)

    def test_helm_chart_registry_push_and_pull(self):
        chart = os.path.join(self.tmp, "mychart")
        os.makedirs(chart)
        self.write("mychart/Chart.yaml", "apiVersion: v2\nname: mychart\nversion: 1.2.3\n")
        self.write("mychart/templates/cm.yaml", "kind: ConfigMap\n")
        ok = {"ok": True, "out": "ok", "err": "", "code": 0, "missing": False,
              "command": "helm"}
        cfg = {"helm_registry": "oci://registry.example.com/team",
               "helm_registry_username": "u", "helm_registry_password": "p"}
        with mock.patch.object(services, "_run", return_value=ok) as run:
            res = services.helm_chart_push(chart, config=cfg)
            self.assertTrue(res["ok"])
            self.assertEqual(res["ref"], "oci://registry.example.com/team/mychart:1.2.3")
            args = [call[0][0] for call in run.call_args_list]
            self.assertTrue(any(a[:2] == ["helm", "registry"] for a in args))
            self.assertTrue(any(a[:2] == ["helm", "push"] for a in args))
            self.assertTrue(any(str(x).endswith(".tar.gz") for a in args for x in a))
        with mock.patch.object(services, "_run", return_value=ok) as run:
            res = services.helm_chart_pull("mychart", out_dir=self.tmp, untar=True,
                                           config={"helm_registry": "oci://registry.example.com/team"})
            self.assertTrue(res["ok"])
            pull_args = [call[0][0] for call in run.call_args_list if call[0][0][:2] == ["helm", "pull"]]
            self.assertIn("--untar", pull_args[0])
            self.assertIn("--destination", pull_args[0])
        with mock.patch.object(services, "_run", return_value=ok):
            res = services.helm_chart_push(chart, config={})
            self.assertFalse(res["ok"])
            self.assertIn("helm_registry", res["error"])

    def test_jira_and_confluence_export_payloads(self):
        manifest = self.write("cm.yaml", "kind: ConfigMap\nmetadata:\n  name: demo\n")
        cfg = {"jira_url": "https://company.atlassian.net", "jira_email": "a@b.c",
               "jira_token": "tok", "jira_project": "OPS"}
        response = {"ok": True, "status": 201, "data": {"key": "OPS-1"},
                    "error": None}
        with mock.patch.object(services, "_atlassian_request", return_value=response) as req:
            res = services.jira_export_manifest(manifest, config=cfg)
            self.assertTrue(res["ok"])
            self.assertEqual(res["key"], "OPS-1")
            self.assertEqual(res["url"], "https://company.atlassian.net/browse/OPS-1")
            self.assertEqual(req.call_args[0][0], "https://company.atlassian.net/rest/api/2/issue")
            payload = req.call_args[0][1]
            self.assertEqual(payload["fields"]["project"]["key"], "OPS")
        cfg2 = {"confluence_url": "https://company.atlassian.net/wiki",
                "confluence_email": "a@b.c", "confluence_token": "tok",
                "confluence_space": "OPS"}
        response2 = {"ok": True, "status": 200, "data": {"id": "42"}, "error": None}
        with mock.patch.object(services, "_atlassian_request", return_value=response2) as req:
            res = services.confluence_export_manifest(manifest, config=cfg2)
            self.assertTrue(res["ok"])
            self.assertEqual(res["id"], "42")
            self.assertTrue(req.call_args[0][0].endswith("/rest/api/content"))
            self.assertEqual(req.call_args[0][1]["space"]["key"], "OPS")
        with mock.patch.object(services, "_atlassian_request", return_value=response2):
            self.assertFalse(services.confluence_export_manifest(manifest, config={})["ok"])


class MultiClusterAndAdminTests(TeamFeatureBase):
    def test_multicluster_dashboard(self):
        contexts = {"contexts": ["dev", "prod"], "current": "dev", "error": None}
        snaps = {
            "dev": {"ok": True, "error": None, "version": "v1.30.0", "node_count": 2,
                    "ready_nodes": 2, "namespace_count": 5,
                    "pods": {"total": 12, "running": 10, "pending": 1, "failed": 1},
                    "problem_pods": [{"name": "a"}], "pod_restarts": 3,
                    "workloads": {"Deployment": 2}, "summary": {"cpu_pct": 20.5, "mem_pct": 40.0}},
            "prod": {"ok": False, "error": "unreachable", "version": "unknown"},
        }
        with mock.patch.object(cluster, "list_contexts", return_value=contexts), \
                mock.patch.object(cluster, "cluster_overview", side_effect=lambda c: snaps[c]):
            data = __import__("crdforge_py.multicluster", fromlist=["dashboard"]).dashboard()
        self.assertFalse(data["ok"])
        self.assertEqual(data["totals"]["contexts"], 2)
        self.assertEqual(data["totals"]["ok"], 1)
        self.assertEqual(data["totals"]["pods"], 12)
        self.assertEqual(data["contexts"][0]["context"], "dev")
        text = __import__("crdforge_py.multicluster", fromlist=["format_dashboard"]).format_dashboard(data)
        self.assertIn("dev", text)
        self.assertIn("FAIL", text)
        res = self.ok_cli("clusters", "--json") if False else None  # covered via module to avoid live cluster

    def test_admin_token_show_rotate_and_sessions(self):
        token1 = admin_token.show_token()
        self.assertTrue(admin_token.verify_token(token1))
        session = admin_token.create_session()
        self.assertTrue(admin_token.session_valid(session))
        token2 = admin_token.rotate_token()
        self.assertNotEqual(token1, token2)
        self.assertFalse(admin_token.verify_token(token1))
        self.assertTrue(admin_token.verify_token(token2))
        self.assertFalse(admin_token.session_valid(session))
        self.assertEqual(admin_token.show_token(), token2)
        res = self.ok_cli("admin", "token", "--rotate")
        self.assertTrue(res.output.strip().startswith("crdforge-root-"))
        self.assertEqual(self.ok_cli("admin", "token").output.strip(), res.output.strip())

    def test_admin_panel_create_user_requires_token_and_groups(self):
        class Dummy:
            def __init__(self, token=None, cookie=None):
                self.headers = {"x-root-key": token} if token else {}
                self.query_params = {}
                self.cookies = {"crdforge_admin": cookie} if cookie else {}

        token = admin_token.show_token()
        self.assertEqual(admin_panel.api_overview(Dummy()).status_code, 401)
        self.assertEqual(admin_panel.api_overview(Dummy(token=token)).status_code, 200)
        workspaces.add_group("team-a", sections=["Native Kubernetes"])
        res = admin_panel.api_create_user(
            admin_panel.AdminUserBody(username="dave", password="pw", role="developer",
                                      address="dave@example.com", groups=["team-a"]),
            Dummy(token=token))
        self.assertEqual(res.status_code, 200, res.body)
        user = auth.get_user("dave")
        self.assertEqual(user["role"], "developer")
        self.assertIn("dave", workspaces.get_group("team-a")["members"])
        overview = admin_panel.overview_data()
        self.assertEqual(overview["totals"]["users"], 1)
        self.assertEqual(overview["users"][0]["group_count"], 1)
        self.assertTrue(any(r["key"] == "developer" for r in overview["roles"]))
        # Unauthorized create is denied.
        self.assertEqual(admin_panel.api_create_user(
            admin_panel.AdminUserBody(username="eve", password="pw"), Dummy()).status_code, 401)
        # Unknown group is rejected before the user is created.
        bad = admin_panel.api_create_user(
            admin_panel.AdminUserBody(username="frank", password="pw", groups=["missing"]),
            Dummy(token=token))
        self.assertEqual(bad.status_code, 400)
        self.assertIsNone(auth.get_user("frank"))
        # Session cookie also authorizes the panel API.
        session = admin_token.create_session()
        self.assertEqual(admin_panel.api_overview(Dummy(cookie=session)).status_code, 200)
        self.assertIn("create user", admin_panel.PANEL_HTML)
        self.assertIn("/api/users", admin_panel.PANEL_HTML)
        self.assertTrue(admin_panel.login_page().body)
        # User creation cannot use the normal login session without root key.
        self.assertEqual(admin_panel.api_delete_user("dave", Dummy()).status_code, 401)
        self.assertEqual(admin_panel.api_delete_user("dave", Dummy(token=token)).status_code, 200)


class DeploymentAndDockerTests(unittest.TestCase):
    def _helm(self):
        helm = os.environ.get("HELM_BIN")
        if helm:
            return helm
        import shutil
        return shutil.which("helm")

    def test_chart_admin_panel_and_postgres_options(self):
        root = os.path.join(os.path.dirname(os.path.dirname(__file__)),
                            "charts", "crdforge")
        with open(os.path.join(root, "values.yaml"), encoding="utf-8") as fh:
            vals = fh.read()
        for word in ("admin:", "host: admin.crdforge.example.com", "database:",
                     "postgresql:", "database_url", "workspaces_home",
                     "policy_required_labels", "require_approval", "jira_token",
                     "confluence_token", "helm_registry"):
            self.assertIn(word, vals)
        helm = self._helm()
        if not helm:
            return
        res = subprocess.run(
            [helm, "template", "test", root, "--set", "ingress.enabled=true",
             "--set", "gateway.enabled=true"], capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, res.stderr)
        for word in ("name: test-crdforge-admin", "admin.crdforge.example.com",
                     "containerPort: 8090", "CRDFORGE_ADMIN_PORT",
                     "name: test-crdforge-admin\n  labels:", "kind: HTTPRoute"):
            self.assertIn(word, res.stdout)
        res = subprocess.run(
            [helm, "template", "test", root, "--set", "database.type=postgres",
             "--set", "postgresql.enabled=true"], capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, res.stderr)
        for word in ("postgres:16-alpine", "test-crdforge-postgres",
                     "CRDFORGE_DATABASE_URL",
                     "postgresql://crdforge:crdforge@test-crdforge-postgres:5432/crdforge"):
            self.assertIn(word, res.stdout)
        # External managed database URL is used directly.
        res = subprocess.run(
            [helm, "template", "test", root, "--set", "database.type=postgres",
             "--set", "database.url=postgresql://u:p@db.example.com:5432/crdforge"],
            capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("postgresql://u:p@db.example.com:5432/crdforge", res.stdout)

    def test_docker_single_container_compose_and_docs(self):
        root = os.path.dirname(os.path.dirname(__file__))
        with open(os.path.join(root, "Dockerfile"), encoding="utf-8") as fh:
            dockerfile = fh.read()
        for word in ("8090", "CRDFORGE_ADMIN_PORT", "CRDFORGE_WORKSPACES_HOME",
                     "psycopg", "postgresql-client"):
            self.assertIn(word, dockerfile)
        with open(os.path.join(root, "docker-entrypoint.sh"), encoding="utf-8") as fh:
            entry = fh.read()
        self.assertIn("admin panel", entry)
        self.assertIn("CRDFORGE_ADMIN_PORT", entry)
        with open(os.path.join(root, "docker-compose.yml"), encoding="utf-8") as fh:
            compose = fh.read()
        for word in ("8090:8090", "postgres:", "postgres:16-alpine",
                     "CRDFORGE_DATABASE_URL", "pgdata"):
            self.assertIn(word, compose)
        script = os.path.join(root, "docker-run.sh")
        self.assertTrue(os.path.isfile(script))
        self.assertTrue(os.stat(script).st_mode & stat.S_IXUSR)
        with open(script, encoding="utf-8") as fh:
            run_text = fh.read()
        for word in ("docker run", "8090:8090", "CRDFORGE_DB=/work/crdforge.db",
                     "SQLite", "CRDFORGE_ADMIN_PORT=8090", "admin token"):
            self.assertIn(word, run_text)
        with open(os.path.join(root, "docs", "docker.md"), encoding="utf-8") as fh:
            doc = fh.read()
        for word in ("docker run", "SQLite", "8090", "admin token", "--rotate",
                     "create users", "PostgreSQL"):
            self.assertIn(word, doc)
        with open(os.path.join(root, "docs", "features.md"), encoding="utf-8") as fh:
            features = fh.read()
        for word in ("Team workspaces", "Template library", "Policy checks",
                     "Approval workflow", "Audit log", "Helm chart registry",
                     "Multi-cluster", "Jira", "Confluence", "role presets",
                     "admin panel", "PostgreSQL"):
            self.assertIn(word, features)


if __name__ == "__main__":
    unittest.main()
