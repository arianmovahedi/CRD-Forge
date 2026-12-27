"""Tests for roles, full operator CRDs, storage/Git, SQLite users, web login,
and the deployment chart."""
from __future__ import annotations

import hashlib
import json
import os
import stat
import subprocess
import unittest
from unittest import mock

from click.testing import CliRunner

from crdforge_py import (app as appmod, auth, cli, config, render, roles,
                         schema, services, web)
from crdforge_py import cli as climod
from tests.base import BaseCase
from tests.test_render_term import StubScreen


class _Req:
    def __init__(self, token=None):
        self.cookies = {web.SESSION_COOKIE: token} if token else {}
        self.headers = {}


class RoleTests(BaseCase):
    def test_role_picker_is_first_screen(self):
        a = appmod.App()
        self.assertEqual(a.screen, appmod.SCREEN_ROLE)
        self.assertIsNone(a.role)
        render.init_colors()
        screen = StubScreen()
        render.draw(screen, a)
        out = screen.text()
        for label in ("All", "Cluster Admin", "SRE", "DevOps", "Developer"):
            self.assertIn(label, out)
        a.on_key("5")
        self.assertEqual(a.role, "developer")
        self.assertEqual(a.screen, appmod.SCREEN_MENU)
        screen2 = StubScreen()
        render.draw(screen2, a)
        self.assertIn("role: Developer", screen2.text())

    def test_roles_limit_groups_sections_and_tools(self):
        a = appmod.App(role="developer")
        self.assertEqual([e[1] for e in a.menu_entries()],
                         ["manifests", "tools"])
        a.menu_page = "tools"
        self.assertIn(("area", "cli"), a.menu_entries())
        self.assertNotIn(("portforwards",), a.menu_entries())
        a.menu_page = "crds"
        secs = schema.sections()
        shown = [secs[e[1]][0] for e in a.menu_entries()]
        self.assertIn("Native Kubernetes", shown)
        self.assertNotIn("Cilium", shown)
        self.assertLess(len(shown), len(secs))
        a.menu_page = "cli"
        tools = [e[1] for e in a.menu_entries()]
        self.assertEqual(tools, ["kubectl", "helm", "kind", "jq", "yq"])
        a.menu_page = "root"
        a.on_key("n")  # node health shortcut is blocked for developer
        self.assertEqual(a.screen, appmod.SCREEN_MENU)
        self.assertIn("cannot open", a.message)
        # Search also filters CRD sections and tools.
        a.menu_search = "cilium"
        self.assertEqual(a.menu_entries(), [])
        a.menu_search = "argocd"
        self.assertTrue(all(e[0] == "kind" for e in a.menu_entries()))

    def test_preset_role_skips_picker_and_cli_role_command(self):
        config.set_values({"role": "devops"})
        a = appmod.App()
        self.assertEqual(a.screen, appmod.SCREEN_MENU)
        self.assertEqual(a.role, "devops")
        runner = CliRunner()
        res = runner.invoke(climod.cli, ["role"])
        self.assertEqual(res.exit_code, 0)
        self.assertIn("preset role: devops", res.output)
        res = runner.invoke(climod.cli, ["role", "sre"])
        self.assertEqual(res.exit_code, 0)
        self.assertEqual(config.load_safe()["role"], "sre")
        res = runner.invoke(climod.cli, ["--role", "all", "role"])
        # subcommand wins; --role does not change config
        self.assertEqual(config.load_safe()["role"], "sre")


class OperatorCrdTests(BaseCase):
    def test_opstree_redis_and_clickhouse_full_crds(self):
        expected = {
            "opstree_redis": ("Redis", "redis.redis.opstreelabs.in/v1beta2"),
            "opstree_rediscluster": ("RedisCluster", "redis.redis.opstreelabs.in/v1beta2"),
            "opstree_redisreplication": ("RedisReplication", "redis.redis.opstreelabs.in/v1beta2"),
            "opstree_redissentinel": ("RedisSentinel", "redis.redis.opstreelabs.in/v1beta2"),
            "clickhouseinstallation": ("ClickHouseInstallation", "clickhouse.altinity.com/v1"),
            "clickhousekeeperinstallation": ("ClickHouseKeeperInstallation", "clickhouse-keeper.altinity.com/v1"),
            "clickhousecluster": ("ClickHouseCluster", "clickhouse.com/v1alpha1"),
            "keepercluster": ("KeeperCluster", "clickhouse.com/v1alpha1"),
        }
        for key, (kind, api) in expected.items():
            crd = schema.load_crd(key)
            self.assertEqual((crd.kind, crd.api_version), (kind, api))
            self.assertEqual(crd.scope, "Namespaced")
        self.assertEqual(len(schema.BUNDLED), 381)
        names = [n for n, _ in schema.sections()]
        self.assertEqual(len(names), 34)
        self.assertIn("Opstree Redis Operator", names)
        self.assertIn("ClickHouse Operator", names)
        sec = dict(schema.sections())
        ch = [schema.BUNDLED[i].key for i in sec["ClickHouse Operator"]]
        for key in ("clickhouseinstallation", "clickhousecluster", "keepercluster"):
            self.assertIn(key, ch)
        # A full schema exposes nested spec fields.
        crd = schema.load_crd("opstree_rediscluster")
        spec = next(c for c in crd.root.kind.children if c.name == "spec")
        self.assertTrue(spec.kind.children)


class StorageGitTests(BaseCase):
    def test_storage_commands_folder_tar_and_config(self):
        self.assertEqual(
            services.storage_command("/tmp/d", "s3://b/x", tool="aws", recursive=True),
            ["aws", "s3", "cp", "/tmp/d", "s3://b/x", "--recursive"])
        self.assertEqual(
            services.storage_command("/tmp/d", "s3://b/x", tool="mc", recursive=True),
            ["mc", "cp", "--recursive", "/tmp/d", "s3://b/x"])
        self.assertEqual(
            services.storage_command("/tmp/d", "s3://b/x", tool="rclone", recursive=True),
            ["rclone", "copy", "/tmp/d", "s3://b/x"])
        self.assertEqual(
            services.storage_command("/tmp/d", "gs://b/x", tool="gsutil", recursive=True),
            ["gsutil", "-m", "cp", "-r", "/tmp/d", "gs://b/x"])
        cfg = config.load()
        cfg.update({"storage_bucket": "my-bucket", "storage_prefix": "team/app",
                    "storage_endpoint": "https://s3.example.com",
                    "storage_region": "eu-west-1", "storage_access_key": "AK",
                    "storage_secret_key": "SK"})
        self.assertEqual(services.default_storage_dest(cfg),
                         "s3://my-bucket/team/app/")
        env = services._storage_env(cfg)
        self.assertEqual(env["AWS_ENDPOINT_URL"], "https://s3.example.com")
        self.assertEqual(env["AWS_ACCESS_KEY_ID"], "AK")
        self.assertEqual(env["AWS_SECRET_ACCESS_KEY"], "SK")
        self.assertEqual(env["AWS_REGION"], "eu-west-1")

    def test_upload_folder_tar_and_file_with_mock(self):
        work = os.path.join(self.tmp, "chart")
        os.makedirs(os.path.join(work, "templates"))
        self.write("chart/Chart.yaml", "apiVersion: v2\nname: demo\n")
        self.write("chart/templates/cm.yaml", "kind: ConfigMap\n")
        ok = {"ok": True, "out": "ok", "err": "", "code": 0, "missing": False,
              "command": "aws s3 cp ..."}
        cfg = config.load()
        cfg["storage_bucket"] = "bucket"
        with mock.patch.object(services, "_run", return_value=ok) as run:
            res = services.upload_path(work, config=cfg)
        self.assertTrue(res["ok"])
        self.assertEqual(res["mode"], "folder")
        self.assertIn("--recursive", run.call_args[0][0])
        with mock.patch.object(services, "_run", return_value=ok) as run:
            res = services.upload_path(work, tar=True, config=cfg)
        self.assertTrue(res["ok"])
        self.assertEqual(res["mode"], "tar")
        self.assertTrue(os.path.isfile(res["archive"]))
        self.assertTrue(res["archive"].endswith(".tar.gz"))
        self.assertTrue(any(str(x).endswith(".tar.gz") for x in run.call_args[0][0]))
        path = self.write("cm.yaml", "kind: ConfigMap\n")
        with mock.patch.object(services, "_run", return_value=ok):
            res = services.upload_path(path, config=cfg)
        self.assertTrue(res["ok"])
        self.assertEqual(res["mode"], "file")

    def test_git_push_with_config_and_local_remote(self):
        remote = os.path.join(self.tmp, "remote.git")
        work = os.path.join(self.tmp, "repo")
        os.makedirs(work)
        subprocess.run(["git", "init", "--bare", remote], check=True,
                       capture_output=True)
        self.write("repo/cm.yaml", "kind: ConfigMap\n")
        cfg = {"git_repo_url": remote, "git_remote_name": "origin",
               "git_branch": "main", "git_author_name": "Test",
               "git_author_email": "test@example.com", "git_token": ""}
        res = services.git_push(work, message="add cm", config=cfg)
        self.assertTrue(res["ok"], res)
        log = subprocess.run(["git", "-C", remote, "log", "--oneline", "main"],
                             capture_output=True, text=True)
        self.assertIn("add cm", log.stdout)
        # auto commit after upload
        self.write("repo/cm2.yaml", "kind: ConfigMap\n")
        cfg2 = dict(cfg, git_auto_commit=True, storage_bucket="bucket")
        with mock.patch.object(services, "_run",
                               return_value={"ok": True, "out": "", "err": "",
                                             "code": 0, "missing": False,
                                             "command": "aws s3 cp"}):
            res = services.upload_path(os.path.join(work, "cm2.yaml"), config=cfg2)
        self.assertTrue(res["ok"])
        self.assertTrue((res.get("git") or {}).get("ok"), res.get("git"))

    def test_app_storage_git_actions_for_manifest_and_helm(self):
        self.write("config.toml", 'save_dir = "%s"\nhelm_dir = "%s"\n' %
                   (self.tmp, os.path.join(self.tmp, "chart")))
        a = self.new_app()
        a.select_crd("configmap")
        a.values["metadata"] = {"name": "demo"}
        ok = {"ok": True, "command": "cmd", "output": "ok", "mode": "file"}
        with mock.patch.object(services, "upload_path", return_value=ok) as up:
            a.upload_current_manifest()
        self.assertTrue(up.called)
        path = os.path.join(self.tmp, "demo.yaml")
        self.assertTrue(os.path.isfile(path))
        with mock.patch.object(services, "git_version_path",
                               return_value={"ok": True, "output": "done"}) as git:
            a.git_current_manifest()
        self.assertTrue(git.called)
        # Helm folder and tar upload keys
        os.makedirs(a.helm_dir, exist_ok=True)
        with mock.patch.object(a, "generate_helm", lambda target=None: None), \
                mock.patch.object(services, "upload_path",
                                  return_value=dict(ok, mode="folder")) as up2:
            a.upload_helm_chart(False)
            a.upload_helm_chart(True)
        self.assertEqual(up2.call_count, 2)
        self.assertFalse(up2.call_args_list[0].kwargs.get("tar", False))
        self.assertTrue(up2.call_args_list[1].kwargs.get("tar", False))


class AuthUserTests(BaseCase):
    def test_sha512_password_user_home_and_config_persistence(self):
        row = auth.add_user("alice", "secret", role="devops",
                            address="alice@example.com")
        self.assertEqual(row["role"], "devops")
        self.assertEqual(row["address"], "alice@example.com")
        self.assertTrue(os.path.isdir(row["home"]))
        self.assertEqual(stat.S_IMODE(os.stat(row["home"]).st_mode), 0o700)
        self.assertTrue(row["home"].startswith(os.path.join(self.tmp, "users")))
        other = auth.add_user("bob", "secret2", role="developer")
        self.assertNotEqual(row["home"], other["home"])
        with auth._connect() as con:
            stored = con.execute("SELECT password_hash FROM users WHERE username = ?",
                                 ("alice",)).fetchone()[0]
        self.assertEqual(stored, hashlib.sha512(b"secret").hexdigest())
        self.assertEqual(len(stored), 128)
        self.assertNotIn("secret", stored)
        self.assertIsNotNone(auth.authenticate("alice", "secret"))
        self.assertIsNone(auth.authenticate("alice", "wrong"))
        cfg = auth.load_user_config("alice")
        self.assertEqual(cfg["indent"], 2)
        auth.save_user_config("alice", 'indent = 4\nstorage_bucket = "b"\n')
        self.assertEqual(auth.load_user_config("alice")["indent"], 4)
        self.assertEqual(auth.load_user_config("alice")["storage_bucket"], "b")
        # Bob's config stays separate.
        self.assertEqual(auth.load_user_config("bob")["indent"], 2)
        token = auth.create_session("alice")
        self.assertEqual(auth.session_user(token)["username"], "alice")
        auth.delete_session(token)
        self.assertIsNone(auth.session_user(token))

    def test_user_cli_management_actions(self):
        runner = CliRunner()
        res = runner.invoke(climod.cli, ["user", "add", "alice", "--password", "pw",
                                  "--role", "sre", "--address", "a@example.com"])
        self.assertEqual(res.exit_code, 0, res.output)
        self.assertIn("home", res.output)
        res = runner.invoke(climod.cli, ["user", "list"])
        self.assertIn("alice", res.output)
        res = runner.invoke(climod.cli, ["user", "show", "alice"])
        self.assertIn("sre", res.output)
        self.assertIn("a@example.com", res.output)
        res = runner.invoke(climod.cli, ["user", "set-role", "alice", "devops"])
        self.assertEqual(res.exit_code, 0)
        res = runner.invoke(climod.cli, ["user", "set-address", "alice", "b@example.com"])
        self.assertEqual(res.exit_code, 0)
        row = auth.get_user("alice")
        self.assertEqual((row["role"], row["address"]), ("devops", "b@example.com"))
        res = runner.invoke(climod.cli, ["user", "config", "alice", "--set",
                                  "storage_bucket=my-bucket"])
        self.assertEqual(res.exit_code, 0, res.output)
        self.assertEqual(auth.load_user_config("alice")["storage_bucket"], "my-bucket")
        res = runner.invoke(climod.cli, ["user", "passwd", "alice", "--password", "new"])
        self.assertEqual(res.exit_code, 0)
        self.assertIsNotNone(auth.authenticate("alice", "new"))
        res = runner.invoke(climod.cli, ["user", "home", "alice"])
        self.assertEqual(res.exit_code, 0)
        self.assertTrue(os.path.isdir(res.output.strip()))
        res = runner.invoke(climod.cli, ["user", "delete", "alice"])
        self.assertEqual(res.exit_code, 0)
        self.assertIsNone(auth.get_user("alice"))


class WebAuthTests(BaseCase):
    def test_login_session_user_config_and_admin_api(self):
        auth.add_user("admin", "pw", role="all", address="admin@example.com")
        auth.add_user("dev", "pw2", role="developer")
        resp = web.api_login({"username": "admin", "password": "pw"})
        self.assertEqual(resp.status_code, 200)
        token = auth.create_session("admin")
        req = _Req(token)
        me = json.loads(web.api_me(req).body)
        self.assertEqual(me["user"]["username"], "admin")
        cfg_resp = json.loads(web.api_config(req).body)
        self.assertEqual(cfg_resp["path"], "sqlite://user/admin")
        body = web.ConfigTextBody(toml='indent = 6\nstorage_bucket = "kb"\n')
        saved = json.loads(web.api_save_user_config(body, req).body)
        self.assertTrue(saved["ok"])
        self.assertEqual(auth.load_user_config("admin")["indent"], 6)
        users = json.loads(web.api_users(req).body)["users"]
        self.assertEqual({u["username"] for u in users}, {"admin", "dev"})
        # Add, update, admin config, delete via API.
        added = json.loads(web.api_add_user(
            {"username": "sre1", "password": "pw3", "role": "sre",
             "address": "sre@example.com"}, req).body)
        self.assertTrue(added["ok"])
        self.assertTrue(os.path.isdir(added["user"]["home"]))
        upd = json.loads(web.api_update_user(
            "sre1", {"role": "devops", "address": "new@example.com",
                     "password": "pw4"}, req).body)
        self.assertEqual(upd["user"]["role"], "devops")
        self.assertIsNotNone(auth.authenticate("sre1", "pw4"))
        ucfg = json.loads(web.api_save_user_config_admin(
            "sre1", web.ConfigTextBody(toml="indent = 5\n"), req).body)
        self.assertEqual(ucfg["config"]["indent"], 5)
        deleted = json.loads(web.api_delete_user("sre1", req).body)
        self.assertTrue(deleted["ok"])
        # Developer role is not an admin and sees fewer kinds.
        dev_token = auth.create_session("dev")
        dev_req = _Req(dev_token)
        with self.assertRaises(Exception):
            web.api_users(dev_req)
        kinds = json.loads(web.api_kinds("", dev_req).body)
        self.assertLess(kinds["total"], len(schema.BUNDLED))
        self.assertNotIn("Cilium", kinds["sections"])

    def test_auth_required_redirects_and_protects_api(self):
        auth.add_user("alice", "pw", role="sre")
        with mock.patch.dict(os.environ, {"CRDFORGE_AUTH_REQUIRED": "1"}):
            resp = web.index(None)
            self.assertEqual(resp.status_code, 307)
            self.assertEqual(resp.headers.get("location"), "/login")
            with self.assertRaises(Exception):
                web.api_pages(None)
            login = web.login_page()
            self.assertTrue(str(login.path).endswith("login.html"))
            config_page = web.config_page(None)
            self.assertEqual(config_page.status_code, 307)


class DeploymentChartTests(unittest.TestCase):
    def test_chart_has_required_resources_and_values(self):
        root = os.path.join(os.path.dirname(os.path.dirname(__file__)),
                            "charts", "crdforge")
        for rel in ("Chart.yaml", "values.yaml", "templates/deployment.yaml",
                    "templates/service.yaml", "templates/pvc.yaml",
                    "templates/configmap.yaml", "templates/secret.yaml",
                    "templates/ingress.yaml", "templates/gateway.yaml",
                    "templates/serviceaccount.yaml", "templates/_helpers.tpl"):
            self.assertTrue(os.path.isfile(os.path.join(root, rel)), rel)
        with open(os.path.join(root, "values.yaml"), encoding="utf-8") as fh:
            vals = fh.read()
        for word in ("ingress:", "gateway:", "persistence:", "config:",
                     "secrets:", "storage_endpoint", "git_repo_url",
                     "usersHome", "auth:"):
            self.assertIn(word, vals)
        if not os.environ.get("HELM_BIN"):
            import shutil
            helm = shutil.which("helm")
            if not helm:
                return
        else:
            helm = os.environ["HELM_BIN"]
        res = subprocess.run(
            [helm, "template", "test", root, "--set", "ingress.enabled=true",
             "--set", "gateway.enabled=true"], capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, res.stderr)
        for kind in ("kind: Deployment", "kind: Service",
                     "kind: PersistentVolumeClaim", "kind: ConfigMap",
                     "kind: Secret", "kind: Ingress", "kind: Gateway",
                     "kind: HTTPRoute"):
            self.assertIn(kind, res.stdout)


class DockerImageTests(unittest.TestCase):
    def test_dockerfile_has_tools_entrypoint_and_auth_env(self):
        root = os.path.dirname(os.path.dirname(__file__))
        with open(os.path.join(root, "Dockerfile"), encoding="utf-8") as fh:
            text = fh.read()
        for word in ("git", "sqlite3", "awscli", "rclone", "mc", "skopeo",
                     "crane", "kubectl", "kubeadm", "helm", "kind", "jq",
                     "yq", "argocd", "cilium", "velero", "vault", "nano",
                     "/crdforge", "CRDFORGE_AUTH_REQUIRED", "CRDFORGE_DB",
                     "CRDFORGE_USERS_HOME"):
            self.assertIn(word, text)


if __name__ == "__main__":
    unittest.main()
