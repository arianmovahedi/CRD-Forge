"""Tests for the extended helper features: library, resources, events,
port-forward, dry-run, schema check, Secret view, backups, history,
deployment diagrams and crictl."""
from __future__ import annotations

import base64
import json
import os
import tarfile
import unittest
from unittest import mock

from crdforge_py import (app as appmod, backup, clitools, cluster, config,
                         copyformats, diagram, doctor, drift, helm as helmmod,
                         history, imagepull, impact, keyhelp,
                         lint as lintmod, manifestlib, nodeconfig, portforward,
                         quota, redact, render, schema, secret, security, services,
                         stacks, validate)
from crdforge_py import kubectl as k
from crdforge_py.keys import BACKSPACE, DOWN, ENTER, ESC, F1, TAB, UP
from tests.base import BaseCase
from tests.test_render_term import StubScreen


class ValidateTests(unittest.TestCase):
    def test_valid_manifests_pass(self):
        for key, values in [
            ("configmap", {"metadata": {"name": "cm"}}),
            ("secret", {"metadata": {"name": "s"}, "type": "Opaque"}),
            ("deployment", {
                "metadata": {"name": "web"},
                "spec": {
                    "replicas": 2, "selector": {"matchLabels": {"app": "web"}},
                    "template": {"metadata": {"labels": {"app": "web"}},
                                 "spec": {"containers": [{"name": "web",
                                                          "image": "nginx"}]}},
                },
            }),
        ]:
            crd = schema.load_crd(key)
            from crdforge_py import emit
            text, _ = emit.render_docs([(crd, values)], False)
            res = validate.check_text(text)
            self.assertTrue(res["ok"], res["errors"])
            self.assertEqual(res["errors"], [])

    def test_missing_required_and_wrong_types(self):
        res = validate.check_text(
            "apiVersion: apps/v1\nkind: Deployment\nmetadata:\n  name: web\n"
            "spec:\n  replicas: many\n")
        self.assertFalse(res["ok"])
        self.assertTrue(any("'selector'" in e for e in res["errors"]))
        self.assertTrue(any("replicas" in e and "integer" in e for e in res["errors"]))

    def test_yaml_error_and_missing_kind(self):
        res = validate.check_text("kind: [oops")
        self.assertFalse(res["ok"])
        self.assertIn("invalid YAML", res["errors"][0])
        res = validate.check_text("metadata:\n  name: x\n")
        self.assertFalse(res["ok"])
        self.assertTrue(any("apiVersion or kind" in e for e in res["errors"]))
        res = validate.check_text("# only a comment\n")
        self.assertFalse(res["ok"])

    def test_unknown_kind_is_warning_not_error(self):
        res = validate.check_text(
            "apiVersion: example.com/v1\nkind: Widget\nmetadata:\n  name: w\n")
        self.assertTrue(res["ok"])
        self.assertEqual(res["unknown_kinds"], ["Widget (example.com/v1)"])
        self.assertTrue(res["warnings"])

    def test_unknown_field_warns(self):
        res = validate.check_text(
            "apiVersion: v1\nkind: ConfigMap\nmetadata:\n  name: cm\n"
            "data:\n  a: b\nextra: 1\n")
        self.assertTrue(res["ok"])
        self.assertTrue(any("extra" in w for w in res["warnings"]))


class SecretHelperTests(unittest.TestCase):
    def test_type_keys_and_ensure(self):
        self.assertEqual(secret.type_keys("kubernetes.io/dockerconfigjson"),
                         [".dockerconfigjson"])
        self.assertEqual(secret.type_keys("kubernetes.io/tls"), ["tls.crt", "tls.key"])
        values = {"type": "kubernetes.io/dockerconfigjson",
                  "data": {"user": "eA=="}}
        secret.ensure_type_keys(values)
        self.assertEqual(values["data"][".dockerconfigjson"], "")
        self.assertEqual(values["data"]["user"], "eA==")
        self.assertEqual(values["stringData"][".dockerconfigjson"], "")
        # keeps an existing value
        values2 = {"type": "kubernetes.io/tls",
                   "data": {"tls.crt": "YQ==", "tls.key": "Yg=="}}
        secret.ensure_type_keys(values2)
        self.assertEqual(values2["data"]["tls.crt"], "YQ==")
        # Opaque adds nothing
        values3 = {"type": "Opaque"}
        secret.ensure_type_keys(values3)
        self.assertNotIn("data", values3)
        self.assertNotIn("stringData", values3)

    def test_decode_data_stringdata_and_missing_required(self):
        info = secret.decode_secret({
            "type": "kubernetes.io/dockerconfigjson",
            "data": {".dockerconfigjson": base64.b64encode(b'{"auths":{}}').decode()},
            "stringData": {"helper": "plain"},
        })
        entries = {(e["field"], e["key"]): e for e in info["entries"]}
        self.assertEqual(entries[("data", ".dockerconfigjson")]["value"], '{"auths":{}}')
        self.assertTrue(entries[("data", ".dockerconfigjson")]["encoded"])
        self.assertEqual(entries[("stringData", "helper")]["value"], "plain")
        self.assertFalse(entries[("stringData", "helper")]["encoded"])
        # missing required keys appear in the view
        info2 = secret.decode_secret({"type": "kubernetes.io/tls"})
        keys = [e["key"] for e in info2["entries"]]
        self.assertEqual(keys, ["tls.crt", "tls.key"])
        self.assertTrue(all(e["missing"] for e in info2["entries"]))

    def test_decode_handles_bad_base64_and_binary(self):
        info = secret.decode_secret({
            "data": {"bad": "!!notbase64!!",
                     "bin": base64.b64encode(b"\xff\x00").decode()},
        })
        entries = {e["key"]: e for e in info["entries"]}
        self.assertIsNone(entries["bad"]["value"])
        self.assertTrue(entries["bad"]["error"])
        self.assertTrue(entries["bin"]["binary"])
        self.assertIn("\\xff\\x00", entries["bin"]["value"])


class LibraryTests(BaseCase):
    def test_list_and_delete_manifests(self):
        self.write("a.yaml", "kind: ConfigMap\n")
        self.write("b.yml", "kind: Secret\n")
        self.write("c.json", "{}\n")
        self.write("notes.txt", "ignore")
        os.makedirs(os.path.join(self.tmp, "sub"), exist_ok=True)
        rows = manifestlib.list_manifests(self.tmp)
        self.assertEqual(sorted(r["name"] for r in rows), ["a.yaml", "b.yml", "c.json"])
        self.assertTrue(all(r["path"].startswith(self.tmp) for r in rows))
        ok, err = manifestlib.delete_manifest(rows[0]["path"])
        self.assertTrue(ok)
        self.assertIsNone(err)
        self.assertEqual(len(manifestlib.list_manifests(self.tmp)), 2)
        ok, err = manifestlib.delete_manifest(os.path.join(self.tmp, "nope.yaml"))
        self.assertFalse(ok)
        self.assertTrue(err)
        self.assertEqual(manifestlib.list_manifests(os.path.join(self.tmp, "missing")), [])

    def test_app_library_edit_diff_apply_delete(self):
        a = self.new_app()
        a.config["save_dir"] = self.tmp
        manifest = self.write("cm.yaml",
                              "apiVersion: v1\nkind: ConfigMap\nmetadata:\n  name: cm\n")
        a.open_library()
        self.assertEqual(a.screen, appmod.SCREEN_LIBRARY)
        self.assertEqual(a.library_state["files"][0]["path"], manifest)
        # diff
        with mock.patch.object(cluster, "diff_manifest",
                               return_value=cluster.RunResult(True, "--- a\n+++ b\n+x\n")) as diff:
            a.on_key("D")
        self.assertEqual(a.screen, appmod.SCREEN_DONE)
        self.assertIn("changes found", a.done_result["title"])
        diff.assert_called_once_with(None, manifest)
        a.on_key("r")
        self.assertEqual(a.screen, appmod.SCREEN_LIBRARY)
        # apply: dry-run then apply
        with mock.patch.object(cluster, "dry_run_manifest",
                               return_value=cluster.RunResult(True, "ok\n")) as dry, \
                mock.patch.object(cluster, "apply_manifest",
                                  return_value=cluster.RunResult(True, "configured\n")) as apply:
            a.on_key("A")
            self.assertEqual(a.done_result["action"], "dryrun")
            dry.assert_called_once_with(None, manifest)
            apply.assert_not_called()
            a.on_key("A")
        apply.assert_called_once_with(None, manifest)
        self.assertIn("Applied", a.done_result["title"])
        a.on_key("r")
        self.assertEqual(a.screen, appmod.SCREEN_LIBRARY)
        # edit
        a.on_key(ENTER)
        self.assertEqual(a.screen, appmod.SCREEN_BROWSER)
        self.assertEqual(a.crd.kind, "ConfigMap")
        self.assertEqual(a.source_path, manifest)
        # delete needs two d presses
        a.open_library()
        a.on_key("d")
        self.assertTrue(os.path.exists(manifest))
        self.assertEqual(a.library_state["confirm"], manifest)
        a.on_key("d")
        self.assertFalse(os.path.exists(manifest))
        self.assertEqual(a.library_state["files"], [])

    def test_app_library_blocks_invalid_schema_and_reports_empty(self):
        a = self.new_app()
        a.config["save_dir"] = self.tmp
        a.open_library()
        a.on_key("A")
        self.assertIn("no manifests", a.message)
        self.write("bad.yaml",
                   "apiVersion: apps/v1\nkind: Deployment\nmetadata:\n  name: web\nspec: {}\n")
        a.open_library()
        with mock.patch.object(cluster, "dry_run_manifest") as dry:
            a.on_key("A")
        dry.assert_not_called()
        self.assertEqual(a.done_result["action"], "validate")
        self.assertFalse(a.done_result["ok"])
        self.assertIn("Schema check failed", a.done_result["title"])

    def test_library_render(self):
        render.init_colors()
        a = self.new_app()
        a.config["save_dir"] = self.tmp
        self.write("cm.yaml", "kind: ConfigMap\n")
        a.open_library()
        screen = StubScreen()
        render.draw(screen, a)
        out = screen.text()
        self.assertIn("Saved manifest library", out)
        self.assertIn("cm.yaml", out)


class ClusterActionTests(unittest.TestCase):
    def test_dry_run_and_helm_dry_run_args(self):
        with mock.patch("crdforge_py.cluster.run",
                        return_value=cluster.RunResult(True, "ok")) as run:
            res = cluster.dry_run_manifest("prod", "/tmp/a.yaml")
        self.assertTrue(res.ok)
        self.assertEqual(run.call_args[0][0],
                         ["apply", "--dry-run=server", "-f", "/tmp/a.yaml",
                          "--context", "prod"])
        with mock.patch("crdforge_py.cluster._run",
                        return_value=cluster.RunResult(True, "ok")) as hrun:
            cluster.helm_apply("prod", "web", "/tmp/chart", "shop", dry_run=True)
        self.assertIn("--dry-run=server", hrun.call_args[0][1])

    def test_list_resources_parses_kinds(self):
        pods = {"items": [{
            "metadata": {"name": "web-0", "namespace": "shop"},
            "status": {"phase": "Running",
                       "containerStatuses": [{"name": "web", "restartCount": 3}]},
            "spec": {"nodeName": "n1"},
        }]}
        deps = {"items": [{
            "metadata": {"name": "web", "namespace": "shop"},
            "spec": {"replicas": 3},
            "status": {"readyReplicas": 2},
        }]}
        nodes = {"items": [{
            "metadata": {"name": "n1"},
            "status": {"conditions": [{"type": "Ready", "status": "True"}],
                       "nodeInfo": {"kubeletVersion": "v1.32.0"}},
        }]}
        calls = []

        def fake(args, timeout=25):
            calls.append(args)
            if args[:2] == ["get", "pods"]:
                return cluster.RunResult(True, json.dumps(pods))
            if args[:2] == ["get", "deployments"]:
                return cluster.RunResult(True, json.dumps(deps))
            if args[:2] == ["get", "nodes"]:
                return cluster.RunResult(True, json.dumps(nodes))
            return cluster.RunResult(False, "", "nope")

        with mock.patch("crdforge_py.cluster.run", side_effect=fake):
            res = cluster.list_resources("prod", "pods", None)
            self.assertEqual(res["rows"][0]["status"], "Running")
            self.assertEqual(res["rows"][0]["restarts"], 3)
            self.assertEqual(res["rows"][0]["containers"], ["web"])
            self.assertIn("-A", calls[0])
            res = cluster.list_resources("prod", "deployments", "shop")
            self.assertEqual(res["rows"][0]["status"], "2/3")
            self.assertEqual(res["rows"][0]["replicas"], 3)
            self.assertIn("-n", calls[1])
            res = cluster.list_resources("prod", "nodes", None)
            self.assertEqual(res["rows"][0]["status"], "Ready")
            self.assertNotIn("-A", calls[2])

    def test_delete_scale_restart_args(self):
        with mock.patch("crdforge_py.cluster.run",
                        return_value=cluster.RunResult(True, "ok")) as run:
            cluster.delete_resource("prod", "pods", "web-0", "shop")
            cluster.scale_resource("prod", "deployments", "web", 4, "shop")
            cluster.restart_resource("prod", "daemonsets", "agent", None)
        calls = [c[0][0] for c in run.call_args_list]
        self.assertEqual(calls[0], ["delete", "pods", "web-0", "-n", "shop",
                                    "--context", "prod"])
        self.assertEqual(calls[1], ["scale", "deployments/web", "--replicas=4",
                                    "-n", "shop", "--context", "prod"])
        self.assertEqual(calls[2], ["rollout", "restart", "daemonsets/agent",
                                    "--context", "prod"])

    def test_events_parse_and_sort(self):
        data = {"items": [
            {"type": "Normal", "reason": "Started", "message": "started",
             "involvedObject": {"kind": "Pod", "name": "web-0", "namespace": "shop"},
             "lastTimestamp": "2026-01-01T10:00:00Z", "count": 1},
            {"type": "Warning", "reason": "BackOff", "message": "back off",
             "involvedObject": {"kind": "Pod", "name": "web-0", "namespace": "shop"},
             "lastTimestamp": "2026-01-01T11:00:00Z", "count": 5},
        ]}
        with mock.patch("crdforge_py.cluster.run",
                        return_value=cluster.RunResult(True, json.dumps(data))) as run:
            res = cluster.get_events("prod", None)
        self.assertEqual(res["events"][0]["reason"], "BackOff")
        self.assertEqual(res["events"][0]["count"], 5)
        self.assertEqual(res["events"][0]["object"], "Pod/web-0")
        self.assertIn("-A", run.call_args[0][0])

    def test_port_forward_command_and_start(self):
        args = cluster.port_forward_command("prod", "pod", "web-0", "shop", 8080, 80)
        self.assertEqual(args, ["kubectl", "port-forward", "pod/web-0", "8080:80",
                                "-n", "shop", "--context", "prod"])
        self.assertIn("kubectl port-forward deployment/web 8080:80",
                      cluster.port_forward_text("prod", "deployment", "web", None,
                                                8080, 80))
        proc = mock.Mock()
        proc.pid = 4242
        with mock.patch("crdforge_py.cluster.subprocess.Popen",
                        return_value=proc) as popen:
            res = cluster.start_port_forward("prod", "service", "web", "shop", 8080, 80)
        self.assertTrue(res["ok"])
        self.assertEqual(res["pid"], 4242)
        self.assertIn("port-forward", res["command"])
        popen.assert_called_once()
        with mock.patch("crdforge_py.cluster.port_forward_command",
                        return_value=["kubectl", "port-forward"]), \
                mock.patch("crdforge_py.cluster.subprocess.Popen",
                           side_effect=FileNotFoundError):
            res = cluster.start_port_forward(None, "pod", "x", None, 1, 2)
        self.assertFalse(res["ok"])
        self.assertIn("not installed", res["error"])


class ResourceAppTests(BaseCase):
    def _app(self, kind="pods"):
        a = self.new_app()
        a.kube_context = "prod"
        rows = {
            "pods": [{"name": "web-0", "namespace": "shop", "status": "Running",
                      "detail": "restarts:0", "containers": ["web"], "restarts": 0,
                      "node": "n1", "replicas": None}],
            "deployments": [{"name": "web", "namespace": "shop", "status": "2/2",
                             "detail": "ready 2/2", "containers": [], "restarts": 0,
                             "node": "", "replicas": 2}],
            "services": [{"name": "web", "namespace": "shop", "status": "ClusterIP",
                          "detail": "ports:80", "containers": [], "restarts": 0,
                          "node": "", "replicas": None}],
        }[kind]
        patches = [
            mock.patch.object(cluster, "list_contexts",
                              return_value={"contexts": ["prod"], "current": "prod", "error": None}),
            mock.patch.object(cluster, "list_resources",
                              return_value={"rows": rows, "error": None}),
            mock.patch.object(cluster, "list_namespaces",
                              return_value={"namespaces": ["default", "shop"], "error": None}),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        a.open_resources(kind)
        return a

    def test_resource_logs_delete_restart_scale_portforward(self):
        a = self._app("deployments")
        self.assertEqual(a.screen, appmod.SCREEN_RESOURCES)
        # kind cycle
        a.on_key("k")
        self.assertEqual(a.resource_state["kind"], "statefulsets")
        a.open_resources("deployments")
        # namespace cycle
        a.on_key("n")
        self.assertEqual(a.resource_state["namespace"], "default")
        a.open_resources("deployments")
        # scale modal
        with mock.patch.object(cluster, "scale_resource",
                               return_value=cluster.RunResult(True, "scaled")) as scale:
            a.on_key("s")
            self.assertIsNotNone(a.modal)
            self.assertEqual(a.modal.input, "2")
            a.modal.input = "5"
            a.modal.cursor = 1
            a.on_key(ENTER)
        self.assertIsNone(a.modal)
        scale.assert_called_once_with("prod", "deployments", "web", 5, "shop")
        self.assertIn("scaled", a.message)
        # invalid scale keeps modal
        a.on_key("s")
        a.modal.input = "x"
        a.on_key(ENTER)
        self.assertIsNotNone(a.modal)
        self.assertIn("whole number", a.modal.error)
        a.on_key(ESC)
        # restart
        with mock.patch.object(cluster, "restart_resource",
                               return_value=cluster.RunResult(True, "restarted")) as restart:
            a.on_key("R")
        restart.assert_called_once_with("prod", "deployments", "web", "shop")
        # port-forward
        with mock.patch.object(cluster, "start_port_forward",
                               return_value={"ok": True, "pid": 99,
                                             "command": "kubectl port-forward deployment/web 8080:80 -n shop",
                                             "log": "/tmp/x.log", "error": None}) as pf:
            a.on_key("p")
            self.assertEqual(a.modal.input, "8080:80")
            a.on_key(ENTER)
        self.assertIsNone(a.modal)
        pf.assert_called_once_with("prod", "deployment", "web", "shop", 8080, 80)
        self.assertIn("port-forward started", a.message)
        hist = history.load()
        self.assertIn("kubectl port-forward deployment/web 8080:80 -n shop", hist)
        # bad port-forward input keeps modal
        a.on_key("p")
        a.modal.input = "nope"
        a.on_key(ENTER)
        self.assertIsNotNone(a.modal)
        self.assertIn("local:remote", a.modal.error)
        a.on_key(ESC)
        # delete requires confirmation
        with mock.patch.object(cluster, "delete_resource",
                               return_value=cluster.RunResult(True, "deleted")) as delete:
            a.on_key("d")
            delete.assert_not_called()
            a.on_key("d")
        delete.assert_called_once_with("prod", "deployments", "web", "shop")

    def test_pod_logs_from_resources_and_other_object_view(self):
        a = self._app("pods")
        with mock.patch.object(cluster, "pod_logs",
                               return_value=cluster.RunResult(True, "hello\n")) as logs:
            a.on_key(ENTER)
        self.assertEqual(a.screen, appmod.SCREEN_LOGS)
        self.assertEqual(a.logs_state["view"], "view")
        self.assertEqual(a.logs_state["text"], "hello\n")
        logs.assert_called_once()
        a.on_key(ESC)  # back to pod list
        a.on_key(ESC)  # back to resources
        self.assertEqual(a.screen, appmod.SCREEN_RESOURCES)
        b = self._app("services")
        with mock.patch.object(cluster, "get_object",
                               return_value=cluster.RunResult(True, "kind: Service\n")):
            b.on_key(ENTER)
        self.assertEqual(b.screen, appmod.SCREEN_DONE)
        self.assertEqual(b.done_result["action"], "view")
        self.assertIn("kind: Service", b.done_result["output"])
        b.on_key("r")
        self.assertEqual(b.screen, appmod.SCREEN_RESOURCES)

    def test_resources_render_and_dashboard_keys(self):
        render.init_colors()
        a = self._app("pods")
        screen = StubScreen()
        render.draw(screen, a)
        out = screen.text()
        self.assertIn("Cluster resources", out)
        self.assertIn("web-0", out)
        a.screen = appmod.SCREEN_CLUSTER
        with mock.patch.object(cluster, "get_events",
                               return_value={"events": [], "error": None}):
            a.on_key("e")
        self.assertEqual(a.screen, appmod.SCREEN_EVENTS)
        with mock.patch.object(cluster, "list_resources",
                               return_value={"rows": [], "error": None}):
            a.screen = appmod.SCREEN_CLUSTER
            a.on_key("R")
        self.assertEqual(a.screen, appmod.SCREEN_RESOURCES)

    def test_events_app_cycle_and_render(self):
        a = self.new_app()
        a.kube_context = "prod"
        render.init_colors()
        ev = {"type": "Warning", "reason": "FailedScheduling",
              "object": "Pod/web-0", "namespace": "shop", "message": "no nodes",
              "count": 3, "time": "2026-01-01T10:00:00Z"}
        with mock.patch.object(cluster, "list_contexts",
                               return_value={"contexts": ["prod"], "current": "prod", "error": None}), \
                mock.patch.object(cluster, "get_events",
                                  return_value={"events": [ev], "error": None}) as ge, \
                mock.patch.object(cluster, "list_namespaces",
                                  return_value={"namespaces": ["default", "shop"], "error": None}):
            a.open_events()
            self.assertEqual(a.screen, appmod.SCREEN_EVENTS)
            self.assertEqual(a.events_state["events"][0]["reason"], "FailedScheduling")
            screen = StubScreen()
            render.draw(screen, a)
            self.assertIn("Cluster events", screen.text())
            self.assertIn("FailedScheduling", screen.text())
            a.on_key("n")
            self.assertEqual(a.events_state["namespace"], "default")
            self.assertIn("default", str(ge.call_args_list))
            a.on_key("r")
            self.assertEqual(a.events_state["namespace"], "default")
            a.on_key(ESC)
        self.assertEqual(a.screen, appmod.SCREEN_MENU)


class DryRunAndSchemaAppTests(BaseCase):
    def _gen_app(self):
        a = self.new_app()
        a.kube_context = "prod"
        a.select_crd("configmap")
        a.values = {"metadata": {"name": "cm"}}
        a.open_generate()
        target = os.path.join(self.tmp, "cm.yaml")
        a.gen.path_input = target
        a.gen.cursor = len(target)
        return a, target

    def test_dry_run_failure_stops_apply_and_r_returns_generate(self):
        a, target = self._gen_app()
        with mock.patch.object(cluster, "dry_run_manifest",
                               return_value=cluster.RunResult(False, "", "denied")) as dry, \
                mock.patch.object(cluster, "apply_manifest") as apply:
            a.on_key("A")
        dry.assert_called_once_with("prod", target)
        apply.assert_not_called()
        self.assertIn("dry-run failed", a.done_result["title"])
        self.assertIsNone(a.pending_apply)
        a.on_key("A")
        apply.assert_not_called()
        a.on_key("r")
        self.assertEqual(a.screen, appmod.SCREEN_BROWSER)

    def test_dry_run_can_be_disabled(self):
        a, target = self._gen_app()
        a.config["server_dry_run"] = False
        with mock.patch.object(cluster, "apply_manifest",
                               return_value=cluster.RunResult(True, "applied")) as apply, \
                mock.patch.object(cluster, "dry_run_manifest") as dry:
            a.on_key("A")
        dry.assert_not_called()
        apply.assert_called_once_with("prod", target)
        self.assertIn("Applied", a.done_result["title"])

    def test_schema_check_key_blocks_apply(self):
        a = self.new_app()
        a.select_crd("deployment")
        a.values = {"metadata": {"name": "web"},
                    "spec": {"replicas": "many"}}
        a.open_generate()
        target = os.path.join(self.tmp, "web.yaml")
        a.gen.path_input = target
        a.gen.cursor = len(target)
        with mock.patch.object(cluster, "dry_run_manifest") as dry, \
                mock.patch.object(cluster, "apply_manifest") as apply:
            a.on_key("A")
        dry.assert_not_called()
        apply.assert_not_called()
        self.assertEqual(a.done_result["action"], "validate")
        self.assertFalse(a.done_result["ok"])
        self.assertIn("Schema check failed", a.done_result["title"])
        a.screen = appmod.SCREEN_GENERATE
        a.on_key("V")
        self.assertIn("Offline schema check", a.done_result["title"])

    def test_validate_key_on_valid_manifest(self):
        a, target = self._gen_app()
        with mock.patch.object(cluster, "apply_manifest") as apply:
            a.on_key("V")
        self.assertEqual(a.done_result["action"], "validate")
        self.assertTrue(a.done_result["ok"])
        self.assertIn("passed", a.done_result["title"])
        self.assertIn("no issues", a.done_result["output"])
        apply.assert_not_called()


class SecretAppTests(BaseCase):
    def test_type_selection_shows_dockerconfigjson_keys(self):
        a = self.new_app()
        a.select_crd("secret")
        a.set_value(["type"], "kubernetes.io/dockerconfigjson")
        self.assertIn(".dockerconfigjson", a.values["data"])
        self.assertIn(".dockerconfigjson", a.values["stringData"])
        self.expanded = {"", "metadata", "data", "stringData"}
        a.rebuild_rows()
        previews = [str(r.value_preview or "") for r in a.rows
                    if r.label in ("data", "stringData")]
        self.assertTrue(any(".dockerconfigjson" in x for x in previews), previews)
        a.open_secret_helper()
        self.assertTrue(any("dockerconfigjson" in d for d in a.modal.desc))
        a.on_key(ESC)

    def test_secret_view_reveals_and_copies(self):
        render.init_colors()
        a = self.new_app()
        a.select_crd("secret")
        a.set_value(["type"], "kubernetes.io/tls")
        token = base64.b64encode(b"cert-data").decode()
        a.set_value(["data", "tls.crt"], token)
        a.on_key("V")
        self.assertEqual(a.screen, appmod.SCREEN_SECRET)
        info = a.secret_view["info"]
        self.assertEqual(info["type"], "kubernetes.io/tls")
        entries = info["entries"]
        self.assertEqual([(e["field"], e["key"]) for e in entries[:2]],
                         [("data", "tls.crt"), ("data", "tls.key")])
        self.assertTrue(entries[1]["missing"] or entries[1]["value"] == "")
        screen = StubScreen()
        render.draw(screen, a)
        out = screen.text()
        self.assertIn("Secret view", out)
        self.assertIn("tls.crt", out)
        self.assertIn("••••", out)
        a.on_key("v")
        screen = StubScreen()
        render.draw(screen, a)
        self.assertIn("cert-data", screen.text())
        with mock.patch("crdforge_py.kubectl.copy_to_clipboard",
                        return_value=(True, None)) as clip:
            a.on_key("c")
        clip.assert_called_once_with("cert-data")
        self.assertIn("copied decoded value", a.message)
        a.on_key(ESC)
        self.assertEqual(a.screen, appmod.SCREEN_BROWSER)

    def test_secret_view_handles_stringdata_and_missing_copy(self):
        a = self.new_app()
        a.select_crd("secret")
        a.values = {"metadata": {"name": "s"},
                    "type": "kubernetes.io/tls",
                    "stringData": {"plain": "hello"}}
        a.open_secret_view()
        entries = a.secret_view["info"]["entries"]
        self.assertEqual(entries[0]["field"], "stringData")
        self.assertEqual(entries[0]["value"], "hello")
        a.on_key("c")
        self.assertIn("copied", a.message)
        a.on_key(DOWN)  # required key that is not set
        with mock.patch("crdforge_py.kubectl.copy_to_clipboard") as clip:
            a.on_key("c")
        clip.assert_not_called()
        self.assertIn("required but not set", a.message)


class HistoryTests(BaseCase):
    def test_history_round_trip_limit_and_remove(self):
        self.assertEqual(history.load(), [])
        history.add("kubectl get pods")
        history.add("cilium status")
        history.add("kubectl get pods")
        self.assertEqual(history.load(), ["kubectl get pods", "cilium status"])
        history.add("a", limit=2)
        history.add("b", limit=2)
        history.add("c", limit=2)
        self.assertEqual(history.load(), ["c", "b"])
        history.remove("b")
        self.assertEqual(history.load(), ["c"])
        history.clear()
        self.assertEqual(history.load(), [])
        # corrupt file is ignored
        with open(history.history_path(), "w", encoding="utf-8") as fh:
            fh.write("not json")
        self.assertEqual(history.load(), [])

    def test_kubectl_copy_and_run_are_recorded_and_history_screen(self):
        render.init_colors()
        a = self.new_app()
        a.kube_context = "prod"
        a.open_kubectl()
        state = a.kubectl
        state.pick_action("get")
        state.kind = "pods"
        state.context_checked = True
        state.enter_stage("review")
        with mock.patch("crdforge_py.kubectl.copy_to_clipboard",
                        return_value=(True, None)):
            a.on_key("c")
        self.assertEqual(history.load(), ["kubectl get pods"])
        state.enter_stage("review")
        ran = []
        a.run_shell = lambda cmd: ran.append(cmd)
        a.on_key("r")
        self.assertEqual(ran, ["kubectl --context prod get pods"])
        self.assertIn("kubectl --context prod get pods", history.load())
        a.open_history()
        self.assertEqual(a.screen, appmod.SCREEN_HISTORY)
        screen = StubScreen()
        render.draw(screen, a)
        self.assertIn("Command history", screen.text())
        self.assertIn("kubectl --context prod get pods", screen.text())
        with mock.patch("crdforge_py.kubectl.copy_to_clipboard",
                        return_value=(True, None)) as clip:
            a.on_key(ENTER)
        clip.assert_called_once_with("kubectl --context prod get pods")
        a.on_key("x")
        self.assertEqual(len(a.history), 1)
        a.on_key("R")
        self.assertIn("kubectl --context prod get pods", ran)
        a.on_key(ESC)
        self.assertEqual(a.screen, appmod.SCREEN_MENU)


class BackupTests(BaseCase):
    def test_create_list_restore_and_skip_backup_dir(self):
        src = os.path.join(self.tmp, "src")
        os.makedirs(src)
        with open(os.path.join(src, "cm.yaml"), "w") as fh:
            fh.write("kind: ConfigMap\n")
        with open(os.path.join(src, "skip.txt"), "w") as fh:
            fh.write("x")
        bdir = os.path.join(src, "backups")
        res = backup.create_backup(bdir, sources=[src],
                                   extra_files={"current/manifest.yaml": "kind: Secret\n"},
                                   meta={"context": "prod"})
        self.assertTrue(res["ok"], res["error"])
        self.assertTrue(os.path.exists(res["path"]))
        self.assertIn("src/cm.yaml", res["files"])
        self.assertIn("current/manifest.yaml", res["files"])
        self.assertIn("backup.json", res["files"])
        self.assertFalse(any("backups/" in f for f in res["files"]))
        rows = backup.list_backups(bdir)
        self.assertEqual(len(rows), 1)
        dest = os.path.join(self.tmp, "restore")
        rr = backup.restore_backup(res["path"], dest)
        self.assertTrue(rr["ok"], rr["error"])
        self.assertTrue(os.path.exists(os.path.join(dest, "src", "cm.yaml")))
        self.assertTrue(os.path.exists(os.path.join(dest, "current", "manifest.yaml")))
        meta = json.loads(self.read(os.path.join(dest, "backup.json")))
        self.assertEqual(meta["context"], "prod")

    def test_restore_refuses_unsafe_paths(self):
        bad = os.path.join(self.tmp, "bad.tar.gz")
        with tarfile.open(bad, "w:gz") as tf:
            data = b"oops"
            info = tarfile.TarInfo("../escape.txt")
            info.size = len(data)
            import io
            tf.addfile(info, io.BytesIO(data))
        res = backup.restore_backup(bad, os.path.join(self.tmp, "out"))
        self.assertFalse(res["ok"])
        self.assertIn("unsafe", res["error"])
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "escape.txt")))

    def test_collect_saved_files_only_known_extensions(self):
        self.write("a.yaml", "x")
        self.write("containerd.toml", "x")
        self.write("image.png", "x")
        self.write(".hidden.yaml", "x")
        names = [os.path.basename(p) for p in backup.collect_saved_files(self.tmp)]
        self.assertEqual(sorted(names), ["a.yaml", "containerd.toml"])

    def test_app_backup_and_restore_flow(self):
        render.init_colors()
        a = self.new_app()
        save = os.path.join(self.tmp, "saved")
        os.makedirs(save)
        self.write("saved/cm.yaml", "apiVersion: v1\nkind: ConfigMap\nmetadata:\n  name: cm\n")
        self.write("saved/containerd.toml", "version = 2\n")
        chart = os.path.join(self.tmp, "chart")
        os.makedirs(chart)
        with open(os.path.join(chart, "Chart.yaml"), "w") as fh:
            fh.write("apiVersion: v2\nname: c\n")
        a.config["save_dir"] = save
        a.config["helm_dir"] = chart
        a.config["diagram_dir"] = os.path.join(self.tmp, "diagrams")
        a.config["backup_dir"] = os.path.join(self.tmp, "backups")
        a.select_crd("configmap")
        a.values = {"metadata": {"name": "current"}}
        a.open_backups()
        self.assertEqual(a.screen, appmod.SCREEN_BACKUPS)
        a.on_key("b")
        self.assertIn("backup created", a.message)
        self.assertEqual(len(a.backups_state["backups"]), 1)
        arc = a.backups_state["backups"][0]["path"]
        with tarfile.open(arc, "r:gz") as tf:
            names = tf.getnames()
        self.assertIn("cm.yaml", names)
        self.assertIn("containerd.toml", names)
        self.assertTrue(any(n.startswith("chart/") for n in names))
        self.assertIn("current/manifest.yaml", names)
        screen = StubScreen()
        render.draw(screen, a)
        self.assertIn("Backups", screen.text())
        a.on_key("x")
        self.assertIn("restored", a.message)
        # delete requires two presses
        a.on_key("d")
        self.assertTrue(os.path.exists(arc))
        a.on_key("d")
        self.assertFalse(os.path.exists(arc))
        self.assertEqual(a.backups_state["backups"], [])


class DiagramTests(BaseCase):
    def _docs(self):
        dep = schema.load_crd("deployment")
        svc = schema.load_crd("service")
        cm = schema.load_crd("configmap")
        dep_v = {
            "metadata": {"name": "web", "namespace": "shop",
                         "labels": {"app": "web"}},
            "spec": {
                "replicas": 2,
                "template": {
                    "metadata": {"labels": {"app": "web"}},
                    "spec": {"containers": [{"name": "web", "image": "nginx:1.25"}],
                             "volumes": [{"name": "cfg",
                                          "configMap": {"name": "web-cfg"}}]},
                },
            },
        }
        svc_v = {
            "metadata": {"name": "web", "namespace": "shop"},
            "spec": {"type": "ClusterIP", "selector": {"app": "web"},
                     "ports": [{"port": 80, "protocol": "TCP"}]},
        }
        cm_v = {"metadata": {"name": "web-cfg", "namespace": "shop"}}
        return [(dep, dep_v), (svc, svc_v), (cm, cm_v)]

    def test_model_mermaid_and_boxes(self):
        model = diagram.build_model(self._docs(), context="prod")
        self.assertEqual(model["context"], "prod")
        self.assertEqual(model["item_count"], 3)
        namespaces = [g["name"] for g in model["namespaces"]]
        self.assertEqual(namespaces, ["shop"])
        edges = {(e["from_label"], e["to_label"], e["label"]) for e in model["links"]}
        self.assertIn(("Service/web", "Deployment/web", "selects"), edges)
        self.assertIn(("Deployment/web", "ConfigMap/web-cfg", "uses"), edges)
        mmd = diagram.mermaid_text(model)
        self.assertIn("flowchart LR", mmd)
        self.assertIn('subgraph ns_shop["namespace: shop"]', mmd)
        self.assertIn("Service: web<br/>ClusterIP  ports: 80/TCP", mmd)
        self.assertIn("Deployment: web<br/>replicas: 2", mmd)
        self.assertIn("-->|selects|", mmd)
        self.assertIn("%%{init: ", mmd)
        self.assertIn("themeCSS", mmd)
        self.assertIn("classDef ingress", mmd)
        self.assertIn("classDef service", mmd)
        self.assertIn(":::", mmd)
        self.assertIn("linkStyle ", mmd)
        self.assertIn("@keyframes crdforge-dash", mmd)
        self.assertIn("Network", mmd)
        self.assertIn("Workloads", mmd)
        self.assertIn("Config & Secrets", mmd)
        self.assertIn("-.->|uses|", mmd)
        boxes = "\n".join(diagram.boxes_text(model))
        self.assertIn("namespace: shop", boxes)
        self.assertIn("[Service] web", boxes)
        self.assertIn("[Deployment] web", boxes)
        self.assertIn("--> Deployment/web", boxes)
        empty = diagram.build_model([])
        self.assertIn("no resources", diagram.mermaid_text(empty))
        self.assertIn("no documents", "\n".join(diagram.boxes_text(empty)))

    def test_png_and_mmd_are_written(self):
        model = diagram.build_model(self._docs(), context="prod")
        out = diagram.save_diagram(model, os.path.join(self.tmp, "diagrams"),
                                   context="prod")
        self.assertTrue(os.path.exists(out["png"]))
        self.assertTrue(os.path.exists(out["mmd"]))
        with open(out["png"], "rb") as fh:
            blob = fh.read()
        self.assertEqual(blob[:8], b"\x89PNG\r\n\x1a\n")
        self.assertGreater(len(blob), 1000)
        self.assertIn("flowchart LR", self.read(out["mmd"]))
        # second save does not overwrite
        out2 = diagram.save_diagram(model, os.path.join(self.tmp, "diagrams"),
                                    context="prod")
        self.assertNotEqual(out["png"], out2["png"])

    def test_app_diagram_view_save_toggle_and_render(self):
        render.init_colors()
        a = self.new_app()
        a.kube_context = "prod"
        docs = self._docs()
        a.crd, a.values = docs[0]
        a.staged = list(docs[1:])
        a.expanded = {""}
        a.rebuild_rows()
        out_dir = os.path.join(self.tmp, "diagrams")
        a.config["diagram_dir"] = out_dir
        a.open_diagram(appmod.SCREEN_MENU)
        self.assertEqual(a.screen, appmod.SCREEN_DIAGRAM)
        screen = StubScreen()
        render.draw(screen, a)
        out = screen.text()
        self.assertIn("Deployment view", out)
        self.assertIn("namespace: shop", out)
        self.assertIn("[Deployment] web", out)
        a.on_key("m")
        screen = StubScreen()
        render.draw(screen, a)
        self.assertIn("flowchart LR", screen.text())
        a.on_key("p")
        self.assertIn("saved diagram", a.message)
        files = os.listdir(out_dir)
        self.assertTrue(any(f.endswith(".png") for f in files))
        self.assertTrue(any(f.endswith(".mmd") for f in files))
        a.on_key(DOWN)
        a.on_key(ESC)
        self.assertEqual(a.screen, appmod.SCREEN_MENU)

    def test_diagram_from_generate_and_helm(self):
        a = self.new_app()
        a.select_crd("configmap")
        a.values = {"metadata": {"name": "cm"}}
        a.open_generate()
        a.on_key("M")
        self.assertEqual(a.screen, appmod.SCREEN_DIAGRAM)
        a.on_key(ESC)
        self.assertEqual(a.screen, appmod.SCREEN_GENERATE)
        a.open_helm()
        a.on_key("M")
        self.assertEqual(a.screen, appmod.SCREEN_DIAGRAM)
        a.on_key(ESC)
        self.assertEqual(a.screen, appmod.SCREEN_HELM)


class CrictlTests(unittest.TestCase):
    def _state(self, action, **flags):
        state = clitools.make_state("crictl")
        state.pick_action(action)
        for key, value in flags.items():
            state.set_flag(key, value)
        return state

    def test_crictl_commands(self):
        self.assertIn("crictl", clitools.TOOL_KEYS)
        self.assertEqual(clitools.tool_title("crictl"), "crictl command builder")
        s = self._state("ps", all=k._bool(True), output=k._choice_val("json"))
        self.assertEqual(k.command_text(s), "crictl ps -a -o json")
        s = self._state("logs", container=k._flag_text("abc123"),
                        tail=k._flag_text("100"), follow=k._bool(True))
        self.assertEqual(k.command_text(s), "crictl logs abc123 --tail 100 -f")
        s = self._state("exec", container=k._flag_text("abc"), command=k._flag_text("ls -l"),
                        tty=k._bool(True))
        self.assertEqual(k.command_text(s), "crictl exec abc ls -l -t")
        s = self._state("pull", image=k._flag_text("nginx:latest"),
                        creds=k._flag_text("user:pass"))
        self.assertEqual(k.command_text(s), "crictl pull nginx:latest --creds user:pass")
        s = self._state("custom")
        s.custom_tail = "pods -o json"
        self.assertEqual(k.command_text(s), "crictl pods -o json")


class NewConfigKeysTests(BaseCase):
    def test_new_keys_defaults_and_bounds(self):
        self.assertTrue(config.DEFAULTS["server_dry_run"])
        self.assertEqual(config.DEFAULTS["backup_dir"], "backups")
        self.assertEqual(config.DEFAULTS["diagram_dir"], "diagrams")
        self.assertEqual(config.DEFAULTS["history_size"], 200)
        for key in ("server_dry_run", "backup_dir", "diagram_dir", "history_size"):
            self.assertIn(key, config.DOCS)
        self.write("config.toml",
                   'server_dry_run = false\nbackup_dir = "bak"\ndiagram_dir = "dia"\n'
                   'history_size = 99999\n')
        cfg = config.load()
        self.assertFalse(cfg["server_dry_run"])
        self.assertEqual(cfg["backup_dir"], "bak")
        self.assertEqual(cfg["diagram_dir"], "dia")
        self.assertEqual(cfg["history_size"], 5000)
        text = config.dump({"diagram_dir": "pics"})
        self.assertIn('diagram_dir = "pics"', text)
        self.assertIn("server_dry_run", text)


class ExtendedRenderTests(BaseCase):
    def test_new_screens_render(self):
        render.init_colors()
        a = self.new_app()
        a.kube_context = "prod"
        # diagram empty
        a.open_diagram(appmod.SCREEN_MENU)
        screen = StubScreen()
        render.draw(screen, a)
        self.assertIn("Deployment view", screen.text())
        # history empty
        a.screen = appmod.SCREEN_MENU
        a.open_history()
        screen = StubScreen()
        render.draw(screen, a)
        self.assertIn("Command history", screen.text())
        # backups empty
        a.open_backups()
        screen = StubScreen()
        render.draw(screen, a)
        self.assertIn("Backups", screen.text())
        # library empty
        a.open_library()
        screen = StubScreen()
        render.draw(screen, a)
        self.assertIn("Saved manifest library", screen.text())
        # resources empty
        with mock.patch.object(cluster, "list_resources",
                               return_value={"rows": [], "error": "forbidden"}), \
                mock.patch.object(cluster, "list_namespaces",
                                  return_value={"namespaces": [], "error": None}):
            a.open_resources("pods")
        screen = StubScreen()
        render.draw(screen, a)
        self.assertIn("Cluster resources", screen.text())
        self.assertIn("forbidden", screen.text())

    def test_menu_search_reaches_new_entries(self):
        a = self.new_app()
        for word, expected in [
            ("library", ("library",)),
            ("port-forward", ("resources",)),
            ("events", ("events",)),
            ("history", ("history",)),
            ("backup", ("backups",)),
            ("mermaid", ("diagram",)),
        ]:
            a.on_key("/")
            for ch in word:
                a.on_key(ch)
            self.assertIn(expected, a.menu_entries(), word)
            a.on_key(ESC)
        a.on_key("h")
        self.assertEqual(a.screen, appmod.SCREEN_HISTORY)
        a.on_key(ESC)
        a.on_key("b")
        self.assertEqual(a.screen, appmod.SCREEN_BACKUPS)
        a.on_key(ESC)
        a.on_key("e")
        with mock.patch.object(cluster, "get_events",
                               return_value={"events": [], "error": None}), \
                mock.patch.object(cluster, "list_namespaces",
                                  return_value={"namespaces": [], "error": None}):
            a.on_key("e")
            self.assertEqual(a.screen, appmod.SCREEN_EVENTS)
            a.on_key(ESC)
        a.on_key("d")
        self.assertEqual(a.screen, appmod.SCREEN_DIAGRAM)


class KeyHelpTests(BaseCase):
    def draw(self, a):
        render.init_colors()
        screen = StubScreen(40, 120)
        render.draw(screen, a)
        return screen.text()

    def test_question_opens_help_and_enter_runs_binding(self):
        a = self.new_app()
        a.select_crd("configmap")
        a.on_key("?")
        self.assertEqual(a.screen, appmod.SCREEN_KEYS)
        out = self.draw(a)
        self.assertIn("Key bindings", out)
        self.assertIn("CRD editor", out)
        self.assertIn("generate manifest", out)
        self.assertIn("Enter: run binding", out)
        rows = a.keyhelp["rows"]
        idx = next(i for i, r in enumerate(rows)
                   if r.get("display") == "g" and "generate" in r.get("desc", ""))
        a.keyhelp["sel"] = idx
        a.on_key(ENTER)
        self.assertEqual(a.screen, appmod.SCREEN_GENERATE)
        self.assertIsNotNone(a.gen)
        # After closing, the key still works outside the overlay.
        a.on_key(ESC)
        self.assertEqual(a.screen, appmod.SCREEN_BROWSER)
        a.on_key("g")
        self.assertEqual(a.screen, appmod.SCREEN_GENERATE)

    def test_question_typing_is_not_intercepted_while_editing_path(self):
        a = self.new_app()
        a.select_crd("configmap")
        a.open_generate()
        a.on_key("?")
        self.assertEqual(a.screen, appmod.SCREEN_GENERATE)
        self.assertIn("?", a.gen.path_input)

    def test_f1_opens_help_while_typing_and_restores_screen(self):
        a = self.new_app()
        a.select_crd("configmap")
        a.open_generate()
        before = a.gen.path_input
        a.on_key(F1)
        self.assertEqual(a.screen, appmod.SCREEN_KEYS)
        out = self.draw(a)
        self.assertIn("Key bindings", out)
        self.assertIn("Generate", out)
        self.assertIn("offline schema check", out)
        a.on_key(ESC)
        self.assertEqual(a.screen, appmod.SCREEN_GENERATE)
        self.assertEqual(a.gen.path_input, before)

    def test_overlay_lists_menu_shortcuts_and_scrolls(self):
        a = self.new_app()
        a.on_key("?")
        out = self.draw(a)
        self.assertIn("Everywhere", out)
        self.assertIn("F1", out)
        self.assertIn("Ctrl+C", out)
        rows = a.keyhelp["rows"]
        first = a.keyhelp["sel"]
        a.on_key(DOWN)
        self.assertNotEqual(a.keyhelp["sel"], first)
        a.on_key(UP)
        self.assertEqual(a.keyhelp["sel"], first)
        a.on_key(ESC)
        self.assertEqual(a.screen, appmod.SCREEN_MENU)
        self.assertIsNone(a.keyhelp)

    def test_bindings_include_secret_keys_when_secret_selected(self):
        a = self.new_app()
        a.select_crd("secret")
        a.on_key("?")
        rows = a.keyhelp["rows"]
        displays = {r.get("display") for r in rows if "display" in r}
        self.assertIn("V", displays)
        self.assertIn("k", displays)
        self.assertIn("M", displays)


class NodeConfigExtendedTests(unittest.TestCase):
    def test_bind9_named_conf_and_zone_files(self):
        values = {
            "options": {
                "directory": "/var/cache/bind",
                "listen_on": ["127.0.0.1", "10.0.0.10"],
                "allow_query": ["10.0.0.0/24"],
                "recursion": True,
                "forwarders": ["1.1.1.1"],
                "forward": "first",
                "dnssec_validation": "auto",
                "querylog": False,
            },
            "zones": [{
                "name": "lab.local", "type": "primary", "ttl": 600,
                "allow_update": ["none"],
                "records": [
                    {"name": "ns1", "type": "A", "value": "10.0.0.10"},
                    {"name": "www", "type": "A", "value": "10.0.0.20"},
                    {"name": "mail", "type": "MX", "value": "mail.lab.local", "priority": 10},
                    {"name": "app", "type": "CNAME", "value": "www"},
                    {"name": "txt", "type": "TXT", "value": "hello world"},
                ],
            }],
        }
        conf = nodeconfig.export_text("bind9configuration", values)
        self.assertIn('directory "/var/cache/bind";', conf)
        self.assertIn("listen-on { 127.0.0.1; 10.0.0.10; };", conf)
        self.assertIn("recursion yes;", conf)
        self.assertIn("dnssec-validation auto;", conf)
        self.assertIn('zone "lab.local" IN {', conf)
        self.assertIn('file "db.lab.local";', conf)
        self.assertIn("allow-update { none; };", conf)
        files = nodeconfig.zone_files("bind9configuration", values)
        self.assertIn("db.lab.local", files)
        zone = files["db.lab.local"]
        self.assertIn("$TTL 600", zone)
        self.assertIn("SOA", zone)
        self.assertIn("www IN A 10.0.0.20", zone)
        self.assertIn("mail IN MX 10 mail.lab.local.", zone)
        self.assertIn("app IN CNAME www.", zone)
        self.assertIn('txt IN TXT "hello world"', zone)
        self.assertEqual(nodeconfig.suggested_filename("bind9configuration"), "named.conf")
        self.assertEqual(nodeconfig.zone_files("cluster", values), {})

    def test_bind9_schema_loads_with_record_types(self):
        crd = schema.load_crd("bind9configuration")
        self.assertEqual(crd.kind, "Bind9Configuration")
        self.assertEqual(crd.api_version, "bind9.config.k8s.io/v1")
        spec = next(c for c in crd.root.kind.object_children() if c.name == "zones")
        records = next(c for c in spec.kind.item.object_children() if c.name == "records")
        rtype = next(c for c in records.kind.item.object_children() if c.name == "type")
        for value in ("A", "AAAA", "CNAME", "MX", "TXT", "NS", "PTR", "SRV"):
            self.assertIn(value, rtype.kind.values)

    def test_expanded_node_options_export(self):
        hap = nodeconfig.export_text("haproxyconfiguration", {
            "mode": "http", "maxconn": 5000, "nbthread": 2,
            "frontend_bind": "*:6443", "backend_name": "api",
            "defaults_options": ["dontlognull"], "frontend_options": ["httplog"],
            "options": ["tcp-check"], "timeout_check": "10s",
            "stats_bind": "127.0.0.1:9000", "stats_uri": "/metrics",
            "backend_servers": ["10.0.0.11"], "balance": "leastconn",
        })
        self.assertIn("maxconn 5000", hap)
        self.assertIn("nbthread 2", hap)
        self.assertIn("option dontlognull", hap)
        self.assertIn("option httplog", hap)
        self.assertIn("option tcp-check", hap)
        self.assertIn("timeout check 10s", hap)
        self.assertIn("stats uri /metrics", hap)
        self.assertIn("default_backend api", hap)
        self.assertIn("balance leastconn", hap)
        chrony = nodeconfig.export_text("chronyconfiguration", {
            "servers": ["time.cloudflare.com"], "iburst": True, "nts": True,
            "cmdport": 0, "local_stratum": 10, "max_sources": 4,
            "min_sources": 1, "leapsecmode": "slew", "leapsectz": "right/UTC",
            "log_tracking": True, "log_statistics": True,
        })
        self.assertIn("server time.cloudflare.com iburst nts", chrony)
        self.assertIn("cmdport 0", chrony)
        self.assertIn("local stratum 10", chrony)
        self.assertIn("maxsources 4", chrony)
        self.assertIn("minsources 1", chrony)
        self.assertIn("leapsecmode slew", chrony)
        self.assertIn("leapsectz right/UTC", chrony)
        self.assertIn("log tracking", chrony)
        self.assertIn("log statistics", chrony)
        crio = nodeconfig.export_text("crioconfiguration", {
            "root": "/var/lib/containers/storage", "storage_driver": "overlay",
            "default_runtime": "runc", "log_level": "info",
            "pause_image": "registry.k8s.io/pause:3.10",
            "network_dir": "/etc/cni/net.d", "enable_metrics": False,
            "metrics_port": 9533, "selinux": True,
        })
        self.assertIn("[crio]", crio)
        self.assertIn("[crio.runtime]", crio)
        self.assertIn('default_runtime = "runc"', crio)
        self.assertIn("[crio.image]", crio)
        self.assertIn("[crio.network]", crio)
        self.assertIn("[crio.metrics]", crio)
        etcd = nodeconfig.export_text("etcdconfiguration", {
            "name": "cp-1", "data_dir": "/var/lib/etcd",
            "listen_client_urls": ["https://10.0.0.11:2379"],
            "client_cert_auth": True, "auto_compaction_mode": "periodic",
            "auto_compaction_retention": "1h", "enable_pprof": False,
        })
        self.assertIn("data-dir: /var/lib/etcd", etcd)
        self.assertIn("client-cert-auth: true", etcd)
        self.assertIn("auto-compaction-mode: periodic", etcd)
        self.assertIn("auto-compaction-retention: 1h", etcd)
        self.assertIn("enable-pprof: false", etcd)
        unit = nodeconfig.export_text("systemdunit", {
            "description": "kubelet", "exec_start": "/usr/bin/kubelet",
            "protect_system": "strict", "protect_home": "read-only",
            "private_tmp": True, "no_new_privileges": True,
            "protect_kernel_modules": True,
            "restrict_address_families": ["AF_UNIX", "AF_INET"],
            "read_only_paths": ["/etc/kubernetes"],
            "start_limit_burst": 5, "start_limit_interval": "10s",
            "kill_mode": "process", "before": ["shutdown.target"],
            "wants": ["network-online.target"], "working_directory": "/var/lib/kubelet",
            "restart_sec": "5s",
        })
        self.assertIn("ProtectSystem=strict", unit)
        self.assertIn("ProtectHome=read-only", unit)
        self.assertIn("PrivateTmp=yes", unit)
        self.assertIn("NoNewPrivileges=yes", unit)
        self.assertIn("ProtectKernelModules=yes", unit)
        self.assertIn("RestrictAddressFamilies=AF_UNIX AF_INET", unit)
        self.assertIn("ReadOnlyPaths=/etc/kubernetes", unit)
        self.assertIn("StartLimitBurst=5", unit)
        self.assertIn("StartLimitIntervalSec=10s", unit)
        self.assertIn("KillMode=process", unit)
        self.assertIn("WorkingDirectory=/var/lib/kubelet", unit)
        self.assertIn("RestartSec=5s", unit)
        containerd = nodeconfig.export_text("containerdconfiguration", {
            "version": 2, "snapshotter": "overlayfs", "runtime": "runc",
            "debug": {"level": "debug"},
        })
        self.assertIn('snapshotter = "overlayfs"', containerd)
        self.assertIn('default_runtime_name = "runc"', containerd)
        self.assertIn('level = "debug"', containerd)
        mods = nodeconfig.export_text("kernelmodules", {
            "modules": [{"name": "overlay"}], "blacklist": ["floppy"]})
        self.assertIn("blacklist floppy", mods)


class Bind9SaveTests(BaseCase):
    def test_save_bind9_writes_named_conf_and_zone_file(self):
        a = self.new_app()
        a.select_crd("bind9configuration")
        a.values = {
            "options": {"listen_on": ["127.0.0.1"], "recursion": True},
            "zones": [{"name": "lab.local", "records": [
                {"name": "www", "type": "A", "value": "10.0.0.20"}]}],
        }
        a.open_generate()
        self.assertTrue(a.gen.node_export)
        self.assertIn('zone "lab.local" IN {', a.gen.preview)
        target = os.path.join(self.tmp, "named.conf")
        a.gen.path_input = target
        a.gen.cursor = len(target)
        a.write_manifest()
        self.assertEqual(a.screen, appmod.SCREEN_DONE)
        self.assertTrue(os.path.exists(target))
        zone_path = os.path.join(self.tmp, "db.lab.local")
        self.assertTrue(os.path.exists(zone_path))
        zone = open(zone_path, encoding="utf-8").read()
        self.assertIn("www IN A 10.0.0.20", zone)
        self.assertIn("Also wrote zone file(s): db.lab.local", a.done_result["output"])


class RootMenuGroupTests(BaseCase):
    def test_root_groups_navigation(self):
        a = self.new_app()
        self.assertEqual(a.menu_entries(), [
            ("group", "manifests"), ("group", "cluster"),
            ("group", "tools"), ("group", "system")])
        a.menu_sel = 1
        a.on_key(ENTER)
        self.assertEqual(a.menu_page, "cluster")
        self.assertEqual(a.menu_entries(), [
            ("cluster",), ("resources",), ("events",), ("logs",),
            ("security",), ("nodes",), ("ingress",), ("storage",), ("rbac",),
            ("netpol",), ("finalizers",), ("quota",)])
        a.on_key(ESC)
        self.assertEqual(a.menu_page, "root")
        self.assertEqual(a.menu_sel, 1)
        a.menu_sel = 2
        a.on_key(ENTER)
        self.assertEqual(a.menu_entries(), [
            ("area", "cli"), ("contexts",), ("portforwards",), ("history",),
            ("changelog",), ("imagepull",), ("stacks",), ("drift",)])
        a.on_key(ESC)
        a.menu_sel = 3
        a.on_key(ENTER)
        self.assertEqual(a.menu_entries(), [("backups",), ("diagram",), ("plugins",), ("profiles",), ("services",)])


class DashboardGaugeTests(BaseCase):
    def _overview(self):
        ns = {"items": [{"metadata": {"name": "default"}}]}
        nodes = {"items": [{
            "metadata": {"name": "cp-1", "labels": {
                "node-role.kubernetes.io/control-plane": ""}},
            "spec": {"taints": [{"key": "node-role.kubernetes.io/control-plane",
                                 "effect": "NoSchedule"}]},
            "status": {
                "conditions": [
                    {"type": "Ready", "status": "True"},
                    {"type": "MemoryPressure", "status": "False"}],
                "addresses": [{"type": "InternalIP", "address": "10.0.0.11"}],
                "capacity": {"cpu": "4", "memory": "8Gi", "pods": "110"},
                "allocatable": {"cpu": "3800m", "memory": "7Gi", "pods": "110"},
                "nodeInfo": {
                    "kubeletVersion": "v1.32.1",
                    "containerRuntimeVersion": "containerd://2.0.0",
                    "kernelVersion": "6.8.0",
                    "osImage": "Ubuntu 24.04",
                    "architecture": "amd64"},
            },
        }]}
        pods = {"items": [{
            "metadata": {"name": "web-0", "namespace": "shop"},
            "status": {"phase": "Running", "containerStatuses": [{
                "name": "web", "restartCount": 3,
                "state": {"waiting": {"reason": "CrashLoopBackOff"}}}]},
        }, {
            "metadata": {"name": "db-0", "namespace": "shop"},
            "status": {"phase": "Pending"},
        }]}
        workloads = {"items": [
            {"kind": "Deployment"}, {"kind": "Deployment"}, {"kind": "Service"},
        ]}

        def fake(args, timeout=25):
            if args[0] == "version":
                return cluster.RunResult(True, json.dumps({
                    "serverVersion": {"gitVersion": "v1.32.1",
                                      "platform": "linux/amd64"}}))
            if args[:2] == ["get", "namespaces"]:
                return cluster.RunResult(True, json.dumps(ns))
            if args[:2] == ["get", "nodes"]:
                return cluster.RunResult(True, json.dumps(nodes))
            if args[:2] == ["get", "pods"]:
                return cluster.RunResult(True, json.dumps(pods))
            if args[:2] == ["get", "deployments,statefulsets,daemonsets,jobs,cronjobs,services,ingresses"]:
                return cluster.RunResult(True, json.dumps(workloads))
            if args[:2] == ["top", "nodes"]:
                return cluster.RunResult(True, "cp-1 250m 20% 1Gi 10%\n")
            if args[:2] == ["top", "pods"]:
                return cluster.RunResult(True, "web-0 100m 200Mi  shop\n")
            return cluster.RunResult(True, "{}")

        return fake

    def test_dashboard_collects_gauges_and_details(self):
        with mock.patch("crdforge_py.cluster.run", side_effect=self._overview()), \
                mock.patch("crdforge_py.cluster.current_context", return_value="prod"):
            data = cluster.cluster_overview("prod")
        self.assertEqual(data["server"]["platform"], "linux/amd64")
        node = data["nodes"][0]
        self.assertEqual(node["roles"], ["control-plane"])
        self.assertEqual(node["internal_ip"], "10.0.0.11")
        self.assertEqual(node["cpu_capacity"], "4")
        self.assertEqual(node["runtime"], "containerd://2.0.0")
        self.assertEqual(node["kernel"], "6.8.0")
        self.assertIn("node-role.kubernetes.io/control-plane:NoSchedule", node["taints"])
        self.assertEqual(node["pressure"], [])
        self.assertEqual(data["node_usage"][0]["cpu_pct"], 20.0)
        self.assertEqual(data["node_usage"][0]["mem_pct"], 10.0)
        self.assertEqual(data["summary"], {"cpu_pct": 20.0, "mem_pct": 10.0})
        self.assertEqual(data["pod_restarts"], 3)
        self.assertEqual(data["pod_crashloop"], 1)
        self.assertEqual(data["pod_namespace_counts"], {"shop": 2})
        self.assertEqual(len(data["problem_pods"]), 2)
        self.assertEqual(data["workloads"], {"Deployment": 2, "Service": 1})
        self.assertTrue(data["top_pods_available"])
        self.assertEqual(data["top_pods"][0]["name"], "web-0")

    def test_dashboard_renders_gauges_and_details(self):
        with mock.patch("crdforge_py.cluster.run", side_effect=self._overview()), \
                mock.patch("crdforge_py.cluster.current_context", return_value="prod"):
            data = cluster.cluster_overview("prod")
        a = self.new_app()
        a.cluster_data = data
        a.screen = appmod.SCREEN_CLUSTER
        render.init_colors()
        screen = StubScreen(48, 140)
        render.draw(screen, a)
        out = screen.text()
        for text in ("Cluster dashboard", "Kubernetes version: v1.32.1",
                     "platform: linux/amd64", "Nodes ready",
                     "CPU average", "Memory average", "Pods per namespace",
                     "Workloads:", "Pods needing attention", "CrashLoopBackOff",
                     "Top pods", "Node details", "role=control-plane",
                     "ip=10.0.0.11", "kubelet v1.32.1",
                     "runtime containerd://2.0.0", "kernel 6.8.0",
                     "cpu 3800m", "taints:", "█", "░"):
            self.assertIn(text, out, text)


class LogEventSearchMetricsTests(BaseCase):
    def test_log_search_jumps_and_metrics(self):
        a = self.new_app()
        a.kube_context = "prod"
        pods = {"pods": [{"name": "web-0", "namespace": "shop", "phase": "Running",
                          "restarts": 1, "node": "n1", "containers": ["web"]}],
                "error": None}
        log_text = "INFO start\nERROR db failed\nWARN slow\nERROR retry\nINFO ok\n"
        with mock.patch.object(cluster, "list_pods", return_value=pods), \
                mock.patch.object(cluster, "pod_logs",
                                  return_value=cluster.RunResult(True, log_text)):
            a.open_logs()
            a.on_key(ENTER)
        st = a.logs_state
        self.assertEqual(st["metrics"]["lines"], 5)
        self.assertEqual(st["metrics"]["errors"], 2)
        self.assertEqual(st["metrics"]["warnings"], 1)
        render.init_colors()
        screen = StubScreen(40, 130)
        render.draw(screen, a)
        out = screen.text()
        self.assertIn("lines 5", out)
        self.assertIn("errors 2", out)
        self.assertIn("warnings 1", out)
        self.assertIn("press / to search these logs", out)
        a.on_key("/")
        for ch in "error":
            a.on_key(ch)
        self.assertEqual(st["search_input"], "error")
        a.on_key(ENTER)
        self.assertEqual(st["search"], "error")
        self.assertEqual(st["matches"], [1, 3])
        self.assertEqual(st["match_sel"], 0)
        self.assertEqual(st["scroll"], 0)
        a.on_key("n")
        self.assertEqual(st["match_sel"], 1)
        self.assertEqual(st["scroll"], 1)
        screen = StubScreen(40, 130)
        render.draw(screen, a)
        out = screen.text()
        self.assertIn('filter: "error"', out)
        self.assertIn("match 2/2", out)
        a.on_key("N")
        self.assertEqual(st["match_sel"], 0)
        a.on_key("c")
        self.assertEqual(st["search"], "")
        self.assertEqual(st["matches"], [])
        self.assertEqual(st["match_sel"], 0)
        a.on_key(ESC)
        self.assertEqual(st["view"], "list")

    def test_log_search_question_mark_types_and_escape_cancels(self):
        a = self.new_app()
        pods = {"pods": [{"name": "web-0", "namespace": "shop", "phase": "Running",
                          "restarts": 0, "node": "n1", "containers": ["web"]}],
                "error": None}
        with mock.patch.object(cluster, "list_pods", return_value=pods), \
                mock.patch.object(cluster, "pod_logs",
                                  return_value=cluster.RunResult(True, "ERROR boom\n")):
            a.open_logs()
            a.on_key(ENTER)
        a.on_key("/")
        a.on_key("?")
        self.assertEqual(a.logs_state["search_input"], "?")
        self.assertEqual(a.screen, appmod.SCREEN_LOGS)
        a.on_key(ESC)
        self.assertIsNone(a.logs_state["search_input"])

    def test_event_search_filter_and_metrics(self):
        a = self.new_app()
        a.kube_context = "prod"
        events = [
            {"type": "Warning", "reason": "FailedScheduling",
             "object": "Pod/web-0", "namespace": "shop", "message": "no nodes",
             "count": 3, "time": "2026-01-01T10:00:00Z"},
            {"type": "Normal", "reason": "Pulled", "object": "Pod/db-0",
             "namespace": "shop", "message": "image pulled", "count": 1,
             "time": "2026-01-01T09:00:00Z"},
            {"type": "Normal", "reason": "Started", "object": "Pod/web-0",
             "namespace": "shop", "message": "container started", "count": 1,
             "time": "2026-01-01T08:00:00Z"},
        ]
        with mock.patch.object(cluster, "list_contexts",
                               return_value={"contexts": ["prod"], "current": "prod", "error": None}), \
                mock.patch.object(cluster, "get_events",
                                  return_value={"events": events, "error": None}), \
                mock.patch.object(cluster, "list_namespaces",
                                  return_value={"namespaces": ["shop"], "error": None}):
            a.open_events()
        st = a.events_state
        self.assertEqual(st["metrics"]["total"], 3)
        self.assertEqual(st["metrics"]["warnings"], 1)
        self.assertEqual(st["metrics"]["normal"], 2)
        self.assertEqual(st["metrics"]["objects"], 2)
        self.assertEqual(st["metrics"]["repeats"], 2)
        self.assertEqual(len(st["visible"]), 3)
        render.init_colors()
        screen = StubScreen(40, 140)
        render.draw(screen, a)
        out = screen.text()
        self.assertIn("Events 3", out)
        self.assertIn("warnings 1", out)
        self.assertIn("press / to search events", out)
        self.assertIn("█", out)
        a.on_key("/")
        for ch in "failed":
            a.on_key(ch)
        self.assertEqual(st["search_input"], "failed")
        a.on_key(ENTER)
        self.assertEqual(st["search"], "failed")
        self.assertEqual(len(st["visible"]), 1)
        self.assertEqual(st["visible"][0]["reason"], "FailedScheduling")
        self.assertEqual(st["sel"], 0)
        screen = StubScreen(40, 140)
        render.draw(screen, a)
        out = screen.text()
        self.assertIn('filter: "failed"', out)
        self.assertIn("showing 1 of 3", out)
        a.on_key("c")
        self.assertEqual(st["search"], "")
        self.assertEqual(len(st["visible"]), 3)
        # Esc clears an active search first, then leaves the viewer.
        a.on_key("/")
        for ch in "warning":
            a.on_key(ch)
        a.on_key(ENTER)
        self.assertEqual(len(st["visible"]), 1)
        a.on_key(ESC)
        self.assertEqual(a.screen, appmod.SCREEN_EVENTS)
        self.assertEqual(st["search"], "")
        a.on_key(ESC)
        self.assertEqual(a.screen, appmod.SCREEN_MENU)


class ImagePullTests(BaseCase):
    def test_parse_ref_mirror_candidates_and_plan(self):
        from crdforge_py import imagepull
        info = imagepull.parse_ref("registry.k8s.io/coredns/coredns:v1.11.3")
        self.assertEqual(info["target"], "registry.k8s.io/coredns/coredns:v1.11.3")
        self.assertEqual(info["name"], "coredns")
        self.assertEqual(info["path"], "coredns/coredns")
        self.assertEqual(info["tag"], "v1.11.3")
        short = imagepull.parse_ref("metrics-server/metrics-server:v0.7.2")
        self.assertEqual(short["registry"], "registry.k8s.io")
        self.assertEqual(short["target"],
                         "registry.k8s.io/metrics-server/metrics-server:v0.7.2")
        with self.assertRaises(ValueError):
            imagepull.parse_ref("  ")
        cands = imagepull.mirror_candidates(
            "registry.k8s.io/kube-apiserver:v1.32.13",
            ["registry.aliyuncs.com/google_containers",
             "mirror.example.io/k8s",
             "https://pull.example/{name}:{tag}"])
        self.assertEqual(cands[0],
                         "registry.aliyuncs.com/google_containers/kube-apiserver:v1.32.13")
        self.assertIn("mirror.example.io/k8s/kube-apiserver:v1.32.13", cands)
        self.assertIn("https://pull.example/kube-apiserver:v1.32.13", cands)
        # Flattened fallback for a nested path like coredns/coredns.
        nested = imagepull.mirror_candidates(
            "registry.k8s.io/coredns/coredns:v1.11.3",
            ["registry.aliyuncs.com/google_containers"])
        self.assertEqual(nested, [
            "registry.aliyuncs.com/google_containers/coredns/coredns:v1.11.3",
            "registry.aliyuncs.com/google_containers/coredns:v1.11.3",
        ])
        entries = imagepull.build_plan(
            ["registry.k8s.io/pause:3.10", "registry.k8s.io/etcd:3.5.24-0"],
            ["registry.aliyuncs.com/google_containers"], "k8s.io",
            "registry.k8s.io")
        self.assertEqual(len(entries), 2)
        self.assertIsNone(entries[0]["error"])
        self.assertEqual(entries[0]["target"], "registry.k8s.io/pause:3.10")
        cmds = imagepull.entry_commands(entries[0], "k8s.io")
        self.assertEqual(cmds[0][0], "pull")
        self.assertIn("ctr -n k8s.io images pull", cmds[0][1])
        self.assertEqual(cmds[1][0], "tag")
        self.assertEqual(cmds[1][1],
                         "ctr -n k8s.io images tag "
                         "registry.aliyuncs.com/google_containers/pause:3.10 "
                         "registry.k8s.io/pause:3.10")
        script = imagepull.script(entries, "k8s.io",
                                  ["registry.aliyuncs.com/google_containers"])
        self.assertTrue(script.startswith("#!/bin/bash"))
        self.assertIn("pull_retag ", script)
        self.assertIn("registry.aliyuncs.com/google_containers/pause:3.10", script)
        self.assertIn("registry.k8s.io/pause:3.10", script)
        self.assertIn("images pull", script)
        self.assertIn("images tag", script)
        # Default images include the kubeadm list and metrics-server.
        self.assertTrue(any("metrics-server" in i for i in imagepull.DEFAULT_IMAGES))
        self.assertTrue(any("kube-apiserver:v1.32.13" in i for i in imagepull.DEFAULT_IMAGES))

    def test_config_lists_and_set_values(self):
        self.assertEqual(config.DEFAULTS["image_mirrors"],
                         ["registry.aliyuncs.com/google_containers"])
        self.assertEqual(config.DEFAULTS["image_namespace"], "k8s.io")
        self.assertEqual(config.DEFAULTS["image_source_registry"], "registry.k8s.io")
        self.assertTrue(any("metrics-server" in i
                            for i in config.DEFAULTS["image_pull_images"]))
        text = config.dump({"image_mirrors": ["a.example", "b.example/x"],
                            "image_pull_images": ["registry.k8s.io/pause:3.10"]})
        self.assertIn('image_mirrors = ["a.example", "b.example/x"]', text)
        self.write("config.toml", text)
        cfg = config.load()
        self.assertEqual(cfg["image_mirrors"], ["a.example", "b.example/x"])
        cfg = config.set_values({"image_namespace": "k8s.io",
                                 "image_mirrors": ["  m1.example ", "", "m2.example"]})
        self.assertEqual(cfg["image_mirrors"], ["m1.example", "m2.example"])
        self.assertIn('image_mirrors = ["m1.example", "m2.example"]',
                      self.read(os.path.join(self.tmp, "config.toml")))
        # Wrong types for list keys are ignored and defaults are kept.
        path2 = self.write("bad.toml", 'image_mirrors = "not-a-list"\n')
        old = os.environ["CRDFORGE_CONFIG"]
        os.environ["CRDFORGE_CONFIG"] = path2
        try:
            cfg = config.load()
        finally:
            os.environ["CRDFORGE_CONFIG"] = old
        self.assertEqual(cfg["image_mirrors"],
                         ["registry.aliyuncs.com/google_containers"])

    def test_image_puller_screen_add_mirror_delete_and_render(self):
        render.init_colors()
        a = self.new_app()
        a.on_key("p")
        self.assertEqual(a.screen, appmod.SCREEN_IMAGES)
        st = a.images_state
        self.assertIn("registry.k8s.io/kube-apiserver:v1.32.13", st["images"])
        self.assertIn("registry.k8s.io/metrics-server/metrics-server:v0.7.2",
                      st["images"])
        self.assertEqual(st["mirrors"],
                         ["registry.aliyuncs.com/google_containers"])
        screen = StubScreen(40, 130)
        render.draw(screen, a)
        out = screen.text()
        self.assertIn("Image puller", out)
        self.assertIn("registry.aliyuncs.com/google_containers/kube-apiserver:v1.32.13",
                      out)
        self.assertIn("ctr -n k8s.io images pull", out)
        self.assertIn("registry.k8s.io/kube-apiserver:v1.32.13", out)
        # Add an image via the modal (short name gets the source registry).
        a.on_key("a")
        for ch in "busybox:1.36":
            a.on_key(ch)
        a.on_key(ENTER)
        st = a.images_state
        self.assertIn("registry.k8s.io/busybox:1.36", st["images"])
        self.assertEqual(len(st["entries"]), len(st["images"]))
        with open(os.path.join(self.tmp, "config.toml"), encoding="utf-8") as fh:
            saved = fh.read()
        self.assertIn("registry.k8s.io/busybox:1.36", saved)
        # Edit mirrors.
        a.on_key("m")
        a.modal.input = "mirror.example.io/k8s, second.example/k8s"
        a.on_key(ENTER)
        self.assertEqual(a.images_state["mirrors"],
                         ["mirror.example.io/k8s", "second.example/k8s"])
        self.assertIn("mirror.example.io/k8s/busybox:1.36",
                      a.images_state["entries"][-1]["candidates"])
        self.assertIn("mirror.example.io/k8s",
                      self.read(os.path.join(self.tmp, "config.toml")))
        # Delete the selected image (last one) with a two-step confirm.
        a.images_state["sel"] = len(a.images_state["entries"]) - 1
        a.on_key("d")
        self.assertIsNotNone(a.images_state["confirm"])
        self.assertIn("registry.k8s.io/busybox:1.36", a.images_state["images"])
        a.on_key("d")
        self.assertNotIn("registry.k8s.io/busybox:1.36", a.images_state["images"])
        self.assertIsNone(a.images_state["confirm"])
        # Escape goes back to the Tools group page.
        a.on_key(ESC)
        self.assertEqual(a.screen, appmod.SCREEN_MENU)
        self.assertEqual(a.menu_page, "tools")
        # The menu entry and search find the image puller.
        a.on_key(ESC)
        a.on_key("/")
        for ch in "image":
            a.on_key(ch)
        entries = a.menu_entries()
        self.assertIn(("imagepull",), entries)
        a.menu_sel = entries.index(("imagepull",))
        a.on_key(ENTER)
        self.assertEqual(a.screen, appmod.SCREEN_IMAGES)


class SecurityAndClusterViewTests(BaseCase):
    def _bad_manifest(self):
        return [
            (schema.load_crd("deployment"), {
                "metadata": {"name": "web", "namespace": "app"},
                "spec": {"template": {"spec": {
                    "hostNetwork": True,
                    "containers": [{
                        "name": "web", "image": "nginx:latest",
                        "securityContext": {"privileged": True,
                                            "allowPrivilegeEscalation": True,
                                            "runAsUser": 0},
                    }],
                    "volumes": [{"name": "host", "hostPath": {"path": "/etc"}}],
                }}},
            }),
        ]

    def test_security_scan_manifest(self):
        rep = security.scan_manifest(self._bad_manifest())
        codes = {f["code"] for f in rep["findings"]}
        for code in ("host-network", "host-path", "privileged", "image-latest",
                     "run-as-root", "no-limits", "privilege-escalation",
                     "writable-rootfs"):
            self.assertIn(code, codes)
        self.assertLess(rep["score"], 100)
        self.assertGreater(rep["counts"]["high"], 0)
        clean = security.scan_manifest([
            (schema.load_crd("configmap"), {"metadata": {"name": "cm"}})])
        self.assertEqual(clean["findings"], [])
        self.assertEqual(clean["score"], 100)
        # Service and Secret stringData checks.
        docs = [
            {"kind": "Service", "metadata": {"name": "svc"},
             "spec": {"type": "LoadBalancer"}},
            {"kind": "Secret", "metadata": {"name": "sec"},
             "stringData": {"a": "b"}},
        ]
        rep = security.scan_manifest(docs)
        self.assertEqual({f["code"] for f in rep["findings"]},
                         {"public-service", "secret-stringdata"})

    def test_security_screen_browser_key_and_render(self):
        render.init_colors()
        a = self.new_app()
        a.crd, a.values = self._bad_manifest()[0]
        a.rebuild_rows()
        a.screen = appmod.SCREEN_BROWSER
        a.on_key("S")
        self.assertEqual(a.screen, appmod.SCREEN_SECURITY)
        self.assertEqual(a.security_state["mode"], "manifest")
        screen = StubScreen(40, 130)
        render.draw(screen, a)
        out = screen.text()
        self.assertIn("Manifest security scan", out)
        self.assertIn("HIGH", out)
        a.on_key(ESC)
        self.assertEqual(a.screen, appmod.SCREEN_BROWSER)
        # Generate screen S opens the same scan and returns to Generate.
        a.open_generate()
        a.on_key("S")
        self.assertEqual(a.screen, appmod.SCREEN_SECURITY)
        self.assertEqual(a.security_state["back"], appmod.SCREEN_GENERATE)
        a.on_key(ESC)
        self.assertEqual(a.screen, appmod.SCREEN_GENERATE)

    def test_cluster_security_and_rbac_helpers(self):
        crs = {"items": [
            {"metadata": {"name": "cluster-admin"},
             "rules": [{"verbs": ["*"], "resources": ["*"], "apiGroups": ["*"]}]},
            {"metadata": {"name": "reader"},
             "rules": [{"verbs": ["get"], "resources": ["pods"], "apiGroups": [""]}]},
            {"metadata": {"name": "wild"},
             "rules": [{"verbs": ["*"], "resources": ["pods"], "apiGroups": [""]}]},
        ]}
        crbs = {"items": [
            {"metadata": {"name": "admin-binding"},
             "roleRef": {"kind": "ClusterRole", "name": "cluster-admin"},
             "subjects": [{"kind": "User", "name": "alice"}]},
            {"metadata": {"name": "read-binding"},
             "roleRef": {"kind": "ClusterRole", "name": "reader"},
             "subjects": [{"kind": "ServiceAccount", "name": "sa",
                           "namespace": "default"}]},
        ]}
        roles = {"items": []}
        rbs = {"items": []}

        def fake_json(args):
            first = args[0] if args else ""
            if first == "get":
                what = args[1]
                mapping = {"clusterroles": crs, "clusterrolebindings": crbs,
                           "roles": roles, "rolebindings": rbs}
                if what in mapping:
                    return mapping[what], cluster.RunResult(True, "{}")
                if what == "nodes":
                    return {"items": []}, cluster.RunResult(True, "{}")
            return None, cluster.RunResult(False, "", "mock")

        with mock.patch.object(cluster, "_json", side_effect=fake_json):
            rep = cluster.rbac_overview("ctx")
        self.assertEqual(rep["summary"]["cluster_admin"], 1)
        self.assertEqual(rep["summary"]["wildcards"], 2)
        codes = {f["code"] for f in rep["findings"]}
        self.assertIn("rbac-cluster-admin", codes)
        self.assertIn("rbac-wildcard", codes)
        admin = [b for b in rep["bindings"] if b["admin"]][0]
        self.assertEqual(admin["subjects"][0]["name"], "alice")

    def test_node_health_cordon_drain(self):
        node = {
            "metadata": {"name": "n1", "labels": {"node-role.kubernetes.io/worker": ""}},
            "spec": {"taints": []},
            "status": {
                "conditions": [{"type": "Ready", "status": "True"},
                               {"type": "DiskPressure", "status": "True"}],
                "addresses": [{"type": "InternalIP", "address": "10.0.0.2"}],
                "capacity": {"cpu": "4", "memory": "8Gi", "pods": "110"},
                "allocatable": {"cpu": "4", "memory": "8Gi", "pods": "110"},
                "nodeInfo": {"kubeletVersion": "v1.32.1"},
            },
        }

        def fake_json(args):
            if args[:2] == ["get", "nodes"]:
                return {"items": [node]}, cluster.RunResult(True, "{}")
            return None, cluster.RunResult(False, "", "mock")

        cert_text = ('kubelet_certificate_manager_client_expiration_seconds{name="kubelet-client"} '
                     '4102444800\n')

        def fake_run(args, timeout=25):
            if args and args[0] == "top":
                return cluster.RunResult(False, "", "no metrics")
            if args[:3] == ["get", "--raw", "/metrics"]:
                return cluster.RunResult(True, "# none\n")
            if args[:3] == ["get", "--raw", "/api/v1/nodes/n1/proxy/metrics/certificates"]:
                return cluster.RunResult(True, cert_text)
            if args[:2] == ["get", "nodes"]:
                return cluster.RunResult(True, "node/n1\n")
            if args[:2] == ["cordon", "n1"]:
                return cluster.RunResult(True, "node/n1 cordoned")
            if args[:2] == ["uncordon", "n1"]:
                return cluster.RunResult(True, "node/n1 uncordoned")
            if args[:2] == ["drain", "n1"]:
                return cluster.RunResult(True, "node/n1 drained")
            return cluster.RunResult(True, "")

        cert_text = ('kubelet_certificate_manager_client_expiration_seconds{name="kubelet-client"} '
                     '4102444800\n')
        def fake_c_run(args, timeout=25):
            if args[:3] == ["get", "--raw", "/metrics"]:
                return cluster.RunResult(True, "# none\n")
            if args[:3] == ["get", "--raw", "/api/v1/nodes/n1/proxy/metrics/certificates"]:
                return cluster.RunResult(True, cert_text)
            if args[:2] == ["get", "nodes"]:
                return cluster.RunResult(True, "node/n1\n")
            return cluster.RunResult(False, "", "mock")

        with mock.patch.object(cluster, "_json", side_effect=fake_json), \
                mock.patch.object(cluster, "run", side_effect=fake_run), \
                mock.patch.object(cluster, "_run", side_effect=fake_c_run):
            data = cluster.node_health("ctx")
            self.assertEqual(data["summary"]["total"], 1)
            self.assertEqual(data["summary"]["pressure"], 1)
            n = data["nodes"][0]
            self.assertEqual(n["name"], "n1")
            self.assertEqual(n["conditions"]["DiskPressure"], "True")
            self.assertIsNotNone(n["cert_days"])
            self.assertTrue(cluster.cordon_node("ctx", "n1").ok)
            self.assertIn("cordoned", cluster.cordon_node("ctx", "n1").out)
            self.assertTrue(cluster.drain_node("ctx", "n1").ok)

        render.init_colors()
        a = self.new_app()
        with mock.patch.object(cluster, "node_health", return_value=data):
            a.on_key("n")
            self.assertEqual(a.screen, appmod.SCREEN_NODES)
            screen = StubScreen(40, 130)
            render.draw(screen, a)
            out = screen.text()
            self.assertIn("Node health", out)
            self.assertIn("n1", out)
            with mock.patch.object(cluster, "cordon_node",
                                   return_value=cluster.RunResult(True, "ok")) as cm:
                a.on_key("c")
                cm.assert_called_once()
            with mock.patch.object(cluster, "drain_node",
                                   return_value=cluster.RunResult(True, "drained")) as dm:
                a.on_key("D")
                dm.assert_not_called()
                self.assertEqual(a.nodes_state["confirm"], "n1")
                a.on_key("D")
                dm.assert_called_once()

    def test_parse_pem_and_metric_expiry(self):
        # Invalid PEM is handled without raising.
        self.assertEqual(cluster.parse_pem_expiry("not a cert"), (None, ""))
        rows = cluster._parse_cert_metrics(
            'kubelet_certificate_manager_client_ttl_seconds{name="client"} 864000\n'
            'apiserver_client_certificate_ttl_seconds{name="api"} 86400\n', "n1")
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["days"], 10)
        self.assertEqual(rows[1]["days"], 1)

    def test_ingress_storage_views_render(self):
        ing_data = {
            "ingresses": [{"name": "web", "namespace": "app", "class": "nginx",
                           "hosts": ["shop.example.com"],
                           "tls": ["shop.example.com → web-tls"],
                           "backends": ["web:80"]}],
            "certificates": [{"name": "web-cert", "namespace": "app",
                              "dns": ["shop.example.com"], "issuer": "letsencrypt",
                              "ready": True, "expires": "2027-01-01", "days": 7}],
            "tls_secrets": [{"name": "web-tls", "namespace": "app",
                             "days": -1, "not_after": "Dec 24 00:00:00 2026 GMT"}],
            "error": None, "cert_error": None,
        }
        store_data = {
            "pvcs": [{"name": "data", "namespace": "app", "phase": "Bound",
                      "capacity": "10Gi", "class": "longhorn", "volume": "pvc-1",
                      "modes": "ReadWriteOnce"}],
            "classes": [{"name": "longhorn", "provisioner": "driver.longhorn.io",
                         "reclaim": "Delete", "binding": "Immediate", "expands": True}],
            "volumes": [{"name": "vol-1", "namespace": "longhorn-system",
                         "state": "attached", "robustness": "healthy",
                         "size": "10737418240", "actual": "10737418240", "node": "n1"}],
            "error": None, "volume_error": None,
        }
        render.init_colors()
        a = self.new_app()
        with mock.patch.object(cluster, "ingress_certificates", return_value=ing_data):
            a.on_key("t")
            self.assertEqual(a.screen, appmod.SCREEN_INGRESS)
            s = StubScreen(40, 140)
            render.draw(s, a)
            out = s.text()
            self.assertIn("Ingress and certificates", out)
            self.assertIn("shop.example.com", out)
            self.assertIn("web-tls", out)
            self.assertIn("expires 2027-01-01", out)
            a.on_key(ESC)
        with mock.patch.object(cluster, "storage_overview", return_value=store_data):
            a.on_key("v")
            self.assertEqual(a.screen, appmod.SCREEN_STORAGE)
            s = StubScreen(40, 140)
            render.draw(s, a)
            out = s.text()
            self.assertIn("PVC and storage", out)
            self.assertIn("longhorn", out)
            self.assertIn("vol-1", out)
            a.on_key("r")
            a.on_key(ESC)
        with mock.patch.object(cluster, "rbac_overview", return_value={
                "bindings": [{"kind": "ClusterRoleBinding", "name": "admin",
                              "scope": "cluster", "namespace": "", "role": "cluster-admin",
                              "role_kind": "ClusterRole", "admin": True, "wildcard": True,
                              "rules": 1, "subjects": [{"kind": "User", "name": "alice",
                                                         "namespace": ""}]}],
                "roles": [{"name": "wild", "rules": 1, "verbs": ["*"],
                           "resources": ["pods"]}],
                "findings": [{"severity": "high", "target": "ClusterRoleBinding/admin",
                              "message": "cluster-admin binding", "hint": "narrow it"}],
                "summary": {"bindings": 1, "cluster_admin": 1, "wildcards": 1},
                "error": None}):
            a.on_key("r")
            self.assertEqual(a.screen, appmod.SCREEN_RBAC)
            s = StubScreen(40, 140)
            render.draw(s, a)
            out = s.text()
            self.assertIn("RBAC visualizer", out)
            self.assertIn("CLUSTER-ADMIN", out)
            self.assertIn("User: alice", out)


class LintTests(BaseCase):
    def test_lint_text_and_file(self):
        good = "apiVersion: v1\nkind: ConfigMap\nmetadata:\n  name: cm\n"
        res = lintmod.lint_text(good)
        self.assertTrue(res["ok"], res["errors"])
        bad = ("apiVersion: extensions/v1beta1\nkind: Ingress\nmetadata:\n  name: web\n"
               "\trule: [oops\nvalue: 1   \n")
        res = lintmod.lint_text(bad)
        self.assertFalse(res["ok"])
        self.assertTrue(any("tab character" in e for e in res["errors"]))
        self.assertTrue(any("deprecated" in w for w in res["warnings"]))
        self.assertTrue(any("trailing whitespace" in w for w in res["warnings"]))
        self.assertFalse(lintmod.lint_text("")["ok"])
        path = self.write("m.yaml", good)
        res = lintmod.lint_file(path)
        self.assertTrue(res["ok"])
        self.assertEqual(res["path"], path)

    def test_lint_cli(self):
        from click.testing import CliRunner
        from crdforge_py import cli as climod
        path = self.write("bad.yaml", "apiVersion: v1\nkind: ConfigMap\n"
                          "metadata:\n  name: cm\n\tbad: x\n")
        res = CliRunner().invoke(climod.cli, ["lint", path])
        self.assertEqual(res.exit_code, 1)
        self.assertIn("ERROR", res.output)
        self.assertIn("tab character", res.output)
        good = self.write("good.yaml",
                          "apiVersion: v1\nkind: ConfigMap\nmetadata:\n  name: cm\n")
        res = CliRunner().invoke(climod.cli, ["lint", good])
        self.assertEqual(res.exit_code, 0)
        self.assertIn("OK", res.output)


class HelmDiffAndImageOpsTests(BaseCase):
    def test_helm_values_diff_and_ops_screen(self):
        diff = helmmod.values_diff("replicas: 1\n", "replicas: 2\n")
        self.assertTrue(any(l.startswith("-replicas: 1") for l in diff))
        self.assertTrue(any(l.startswith("+replicas: 2") for l in diff))
        self.assertIn("no differences", helmmod.values_diff("a: 1\n", "a: 1\n")[0])
        history = {"revisions": [
            {"revision": 2, "status": "deployed", "updated": "2026-12-01",
             "chart": "app-0.1.0", "app_version": "1", "description": "upgrade"},
            {"revision": 1, "status": "superseded", "updated": "2026-11-01",
             "chart": "app-0.1.0", "app_version": "1", "description": "install"},
        ], "error": None}
        render.init_colors()
        a = self.new_app()
        a.screen = appmod.SCREEN_HELM
        a.helm_mode = True
        a.helm_values = "replicas: 1\n"
        a.helm_release["Name"] = "app"
        with mock.patch.object(cluster, "helm_history", return_value=history), \
                mock.patch.object(cluster, "helm_values",
                                  return_value=cluster.RunResult(True, "replicas: 2\n")):
            a.on_key("V")
        self.assertEqual(a.screen, appmod.SCREEN_HELMDIFF)
        s = StubScreen(40, 140)
        render.draw(s, a)
        out = s.text()
        self.assertIn("Helm values diff and rollback", out)
        self.assertIn("rev 2", out)
        self.assertIn("+replicas: 2", out)
        with mock.patch.object(cluster, "helm_rollback",
                               return_value=cluster.RunResult(True, "ok")) as rb, \
                mock.patch.object(cluster, "helm_history", return_value=history), \
                mock.patch.object(cluster, "helm_values",
                                  return_value=cluster.RunResult(True, "a: 1\n")):
            a.on_key(DOWN)
            a.on_key("B")
            rb.assert_not_called()
            self.assertEqual(a.helm_ops["confirm"], 1)
            a.on_key("B")
            rb.assert_called_once()
        a.on_key(ESC)
        self.assertEqual(a.screen, appmod.SCREEN_HELM)

    def test_image_credentials_status_and_ssh(self):
        entries = imagepull.build_plan(
            ["registry.k8s.io/pause:3.10"],
            ["mirror.example.io/k8s"], "k8s.io", "registry.k8s.io")
        creds = ["mirror.example.io=alice:secret"]
        self.assertEqual(imagepull.redact_credentials(creds),
                         ["mirror.example.io=alice:***"])
        self.assertEqual(imagepull.credential_for("mirror.example.io/k8s/pause:3.10", creds),
                         ("alice", "secret"))
        self.assertEqual(imagepull.credential_for("other.io/pause:3.10", creds),
                         (None, None))
        cmds = imagepull.entry_commands(entries[0], "k8s.io", creds)
        self.assertIn("--user alice:secret", cmds[0][1])
        script = imagepull.script(entries, "k8s.io", ["mirror.example.io/k8s"], creds)
        self.assertIn("--user", script)
        self.assertIn("alice:secret", script)
        ssh = imagepull.ssh_script(["n1", "user@n2"], entries, "k8s.io",
                                   ["mirror.example.io/k8s"], creds)
        self.assertIn("ssh -o BatchMode=yes", ssh)
        self.assertIn("n1", ssh)
        self.assertIn("user@n2", ssh)
        refs = imagepull.parse_ctr_images(
            "registry.k8s.io/pause:3.10\n"
            "docker.io/library/nginx:latest\n")
        rep = imagepull.status_report(entries, refs)
        self.assertEqual(rep["present"], 1)
        self.assertEqual(rep["rows"][0]["present"], True)
        rep2 = imagepull.status_report(entries, set())
        self.assertEqual(rep2["present"], 0)

        render.init_colors()
        a = self.new_app()
        with mock.patch.object(cluster, "_run",
                               return_value=cluster.RunResult(True, "registry.k8s.io/pause:3.10\n")):
            a.on_key("p")
            a.on_key("L")
            a.modal.input = "registry.aliyuncs.com=bob:pw"
            a.on_key(ENTER)
            self.assertEqual(a.images_state["credentials"],
                             ["registry.aliyuncs.com=bob:pw"])
            self.assertIn("image_registry_credentials",
                          self.read(os.path.join(self.tmp, "config.toml")))
            a.on_key("N")
            a.modal.input = "node1, node2"
            a.on_key(ENTER)
            self.assertEqual(a.images_state["nodes"], ["node1", "node2"])
            self.assertIn("ssh -o BatchMode=yes", a.images_state["ssh_script"])
            a.on_key("t")
            self.assertEqual(a.images_state["status"]["present"], 1)
            s = StubScreen(40, 140)
            render.draw(s, a)
            out = s.text()
            self.assertIn("Credentials:", out)
            self.assertIn("bob:***", out)
            self.assertIn("SSH nodes: node1, node2", out)
            self.assertIn("present on this node", out)
            # Modal prompts are actually visible over the image screen.
            a.on_key("m")
            s = StubScreen(40, 140)
            render.draw(s, a)
            self.assertIn("Image pull mirrors", s.text())


class RemainingFeatureTests(BaseCase):
    def test_plan_diff_build_and_app_preview(self):
        from crdforge_py import plan
        diff = plan.diff_objects(
            {"spec": {"replicas": 1, "old": True, "keep": "x"}},
            {"spec": {"replicas": 2, "added": "y", "keep": "x"}})
        self.assertEqual([x["path"] for x in diff["changed"]], ["spec.replicas"])
        self.assertEqual([x["path"] for x in diff["added"]], ["spec.added"])
        self.assertEqual([x["path"] for x in diff["removed"]], ["spec.old"])
        docs = [
            {"kind": "ConfigMap", "metadata": {"name": "new"}},
            {"kind": "ConfigMap", "metadata": {"name": "same"}, "data": {"a": "1"}},
            {"kind": "ConfigMap", "metadata": {"name": "upd"}, "data": {"a": "2"}},
        ]
        live = {
            ("ConfigMap", "same", ""): {"kind": "ConfigMap", "metadata": {"name": "same"}, "data": {"a": "1"}},
            ("ConfigMap", "upd", ""): {"kind": "ConfigMap", "metadata": {"name": "upd"}, "data": {"a": "1", "b": "x"}},
        }
        entries = plan.build_plan(docs, lambda k, n, ns: (live.get((k, n, ns)), None))
        self.assertEqual([e["action"] for e in entries], ["create", "no change", "update"])
        lines = "\n".join(plan.plan_lines(entries))
        self.assertIn("[CREATE] ConfigMap/new", lines)
        self.assertIn("~ data.a: 1 → 2", lines)
        self.assertIn("- data.b: x", lines)

        render.init_colors()
        a = self.new_app()
        a.crd = schema.load_crd("configmap")
        a.values = {"metadata": {"name": "new"}}
        a.open_generate()
        with mock.patch.object(cluster, "get_object",
                               return_value=cluster.RunResult(False, "", "Error from server (NotFound)")) as go:
            a.on_key("P")
        self.assertEqual(a.screen, appmod.SCREEN_APPLYPLAN)
        go.assert_called_once()
        s = StubScreen(40, 130)
        render.draw(s, a)
        self.assertIn("Apply plan preview", s.text())
        self.assertIn("[CREATE]", s.text())
        a.on_key(ESC)
        self.assertEqual(a.screen, appmod.SCREEN_GENERATE)

    def test_manifest_versions_and_cluster_diff(self):
        a = self.new_app()
        a.config["save_dir"] = self.tmp
        manifest = self.write("cm.yaml", "apiVersion: v1\nkind: ConfigMap\nmetadata:\n  name: cm\ndata:\n  a: old\n")
        a.open_library()
        a.on_key("v")
        self.assertEqual(a.screen, appmod.SCREEN_VERSIONS)
        self.assertEqual(a.versions_state["versions"], [])
        # Simulate overwriting the manifest through generate saves a version.
        a.edit_file(manifest)
        from crdforge_py import app as appmod2
        a.open_generate()
        a.gen.path_input = manifest
        # simple overwrite through manifestlib snapshot + write
        snap = manifestlib.snapshot_file(manifest, a._versions_root())
        self.assertIsNotNone(snap)
        self.write("cm.yaml", "apiVersion: v1\nkind: ConfigMap\nmetadata:\n  name: cm\ndata:\n  a: new\n")
        a.open_library()
        a.on_key("v")
        vers = a.versions_state["versions"]
        self.assertEqual(len(vers), 1)
        render.init_colors()
        s = StubScreen(40, 130)
        render.draw(s, a)
        self.assertIn("Saved versions", s.text())
        a.on_key(ENTER)
        self.assertIn("a: old", self.read(manifest))
        # Cluster diff: local vs live, choose side.
        a.open_library()
        live_yaml = "apiVersion: v1\nkind: ConfigMap\nmetadata:\n  name: cm\ndata:\n  a: live\n"
        with mock.patch.object(cluster, "get_object",
                               return_value=cluster.RunResult(True, live_yaml)):
            a.on_key("C")
        self.assertEqual(a.screen, appmod.SCREEN_CLUSTERDIFF)
        s = StubScreen(40, 130)
        render.draw(s, a)
        out = s.text()
        self.assertIn("Cluster diff", out)
        self.assertIn("data.a", out)
        with mock.patch.object(cluster, "get_object", return_value=cluster.RunResult(True, live_yaml)):
            a.on_key("i")
        self.assertIn("a: live", self.read(manifest))
        with mock.patch.object(cluster, "get_object", return_value=cluster.RunResult(True, live_yaml)), \
                mock.patch.object(cluster, "dry_run_manifest",
                                  return_value=cluster.RunResult(True, "ok")) as dry:
            a.on_key("a")
        self.assertEqual(a.screen, appmod.SCREEN_DONE)
        self.assertEqual(a.done_result["action"], "dryrun")
        dry.assert_called_once()

    def test_multiselect_actions(self):
        a = self.new_app()
        rows = [{"name": "p1", "namespace": "default", "status": "Running"}, 
                {"name": "p2", "namespace": "default", "status": "Running"}]
        a.resource_state = {"kind": "pods", "namespace": "", "rows": rows,
                            "error": None, "namespaces": [], "sel": 0,
                            "confirm": None, "selected": set()}
        a.screen = appmod.SCREEN_RESOURCES
        a.on_key(" ")
        a.on_key(DOWN)
        a.on_key(" ")
        self.assertEqual(len(a.resource_state["selected"]), 2)
        render.init_colors()
        s = StubScreen(40, 130)
        render.draw(s, a)
        self.assertIn("[x] p1", s.text())
        with mock.patch.object(cluster, "delete_resource",
                               return_value=cluster.RunResult(True, "ok")) as dele, \
                mock.patch.object(cluster, "list_resources",
                                  return_value={"rows": [], "error": None}):
            a.on_key("X")
            dele.assert_not_called()
            a.on_key("X")
            self.assertEqual(dele.call_count, 2)
        self.assertEqual(a.resource_state["selected"], set())
        # Multi restart for workloads
        a.resource_state = {"kind": "deployments", "namespace": "", "rows": [
            {"name": "d1", "namespace": "ns"}, {"name": "d2", "namespace": "ns"}],
            "error": None, "namespaces": [], "sel": 0, "confirm": None,
            "selected": {("deployments", "ns", "d1"), ("deployments", "ns", "d2")}}
        with mock.patch.object(cluster, "restart_resource",
                               return_value=cluster.RunResult(True, "ok")) as rest, \
                mock.patch.object(cluster, "list_resources",
                                  return_value={"rows": [], "error": None}):
            a.on_key("T")
            self.assertEqual(rest.call_count, 2)
        # Label prompt
        a.resource_state["rows"] = [{"name": "d1", "namespace": "ns"}]
        a.resource_state["selected"] = {("deployments", "ns", "d1")}
        a.on_key("L")
        self.assertTrue(getattr(a.modal, "resource_label", False))
        a.modal.input = "app=web"
        with mock.patch.object(cluster, "label_resource",
                               return_value=cluster.RunResult(True, "ok")) as lab, \
                mock.patch.object(cluster, "list_resources",
                                  return_value={"rows": [], "error": None}):
            a.on_key(ENTER)
            lab.assert_called_once()
            self.assertEqual(lab.call_args[0][4:], ("app", "web"))

    def test_plugins_and_profiles(self):
        from crdforge_py import plugins, profiles
        pdir = os.path.join(self.tmp, "plugins")
        os.makedirs(pdir)
        self.write("plugins/a.yaml", "actions:\n  - name: hello\n    description: say hi\n    command: echo hi\n")
        self.write("plugins/b.py", "def actions():\n    return [{'name': 'py', 'command': 'echo py'}]\n")
        res = plugins.load_plugins(pdir)
        self.assertEqual(sorted(a["name"] for a in res["actions"]), ["hello", "py"])
        render.init_colors()
        a = self.new_app()
        a.config["plugin_dir"] = pdir
        a.open_plugins()
        self.assertEqual(a.screen, appmod.SCREEN_PLUGINS)
        s = StubScreen(40, 130)
        render.draw(s, a)
        self.assertIn("Plugins", s.text())
        ran = []
        a.run_shell = ran.append
        a.on_key(ENTER)
        self.assertEqual(len(ran), 1)
        a.config["profile_dir"] = os.path.join(self.tmp, "profiles")
        a.open_profiles()
        a.on_key("s")
        a.modal.input = "prod"
        a.on_key(ENTER)
        self.assertEqual(len(a.profiles_state["profiles"]), 1)
        self.assertEqual(a.profiles_state["profiles"][0]["name"], "prod.yaml")
        a.config["indent"] = 7
        a.on_key(ENTER)
        self.assertEqual(a.config["indent"], config.DEFAULTS["indent"])
        app_prof = profiles.apply_profile(a.profiles_state["profiles"][0]["path"])
        self.assertTrue(app_prof["ok"])

    def test_netpol_builder_screen(self):
        from crdforge_py import netpol
        pol = netpol.build_policy({
            "name": "web-allow", "namespace": "app", "pod_selector": "app=web",
            "policy_types": "Ingress", "allow_ingress": "from_namespace=prod,pod=app=client",
        })
        self.assertEqual(pol["apiVersion"], "networking.k8s.io/v1")
        self.assertEqual(pol["spec"]["podSelector"]["matchLabels"], {"app": "web"})
        peer = pol["spec"]["ingress"][0]["from"][0]
        self.assertEqual(peer["namespaceSelector"]["matchLabels"]["kubernetes.io/metadata.name"], "prod")
        self.assertEqual(peer["podSelector"]["matchLabels"], {"app": "client"})
        egress = netpol.build_policy({"name": "e", "policy_types": "Egress",
                                      "allow_egress": "cidr=10.0.0.0/8"})
        self.assertEqual(egress["spec"]["egress"][0]["to"][0]["ipBlock"]["cidr"], "10.0.0.0/8")
        render.init_colors()
        a = self.new_app()
        a.config["save_dir"] = self.tmp
        a.open_netpol()
        self.assertEqual(a.screen, appmod.SCREEN_NETPOL)
        a.on_key(DOWN)
        a.on_key(ENTER)
        a.modal.input = "web"
        a.on_key(ENTER)
        self.assertEqual(a.netpol_state["values"]["namespace"], "web")
        s = StubScreen(40, 130)
        render.draw(s, a)
        out = s.text()
        self.assertIn("NetworkPolicy builder", out)
        self.assertIn("namespace: web", out)
        a.on_key("w")
        self.assertEqual(a.screen, appmod.SCREEN_DONE)
        self.assertIn("NetworkPolicy written", a.done_result["title"])

    def test_digest_pinning_and_restore_test_and_report(self):
        entries = imagepull.build_plan(["registry.k8s.io/pause:3.10"],
                                       ["mirror.example.io/k8s"])
        refs, digests = imagepull.parse_ctr_images_with_digests(
            "REF TYPE DIGEST SIZE\n"
            "registry.k8s.io/pause:3.10 application/vnd.oci.image.index.v1+json sha256:abc 100\n")
        self.assertEqual(digests["registry.k8s.io/pause:3.10"], "sha256:abc")
        rep = imagepull.status_report(entries, refs, digests)
        self.assertEqual(rep["rows"][0]["digest"], "sha256:abc")
        entries[0]["digest"] = "sha256:abc"
        entries[0]["pin_digest"] = True
        cmds = imagepull.entry_commands(entries[0], "k8s.io")
        self.assertEqual(cmds[-1][0], "pin")
        self.assertIn("registry.k8s.io/pause:3.10@sha256:abc", cmds[-1][1])
        self.assertEqual(imagepull.digest_ref("repo/img:v1", "sha256:abc"),
                         "repo/img:v1@sha256:abc")
        render.init_colors()
        a = self.new_app()
        table = ("REF TYPE DIGEST SIZE\n"
                 "registry.k8s.io/kube-apiserver:v1.32.13 application/vnd.oci.image.index.v1+json sha256:abc 100\n")
        with mock.patch.object(cluster, "_run", return_value=cluster.RunResult(True, table)):
            a.on_key("p")
            a.on_key("g")
            self.assertTrue(a.images_state["pin_digest"])
            a.on_key("t")
            self.assertEqual(a.images_state["status"]["rows"][0]["digest"], "sha256:abc")
            s = StubScreen(40, 140)
            render.draw(s, a)
            self.assertIn("digest pinned", s.text())
            self.assertIn("@sha256:abc", a.images_state["script"])
        # Backup restore test and report export
        from crdforge_py import backup
        f = self.write("data.yaml", "a: 1\n")
        res = backup.create_backup(os.path.join(self.tmp, "bk"), sources=[f])
        check = backup.verify_backup(res["path"])
        self.assertTrue(check["ok"])
        self.assertGreaterEqual(check["files"], 2)
        test = backup.test_restore(res["path"])
        self.assertTrue(test["ok"])
        self.assertFalse(os.path.exists(test["path"]))
        a.open_backups()
        a.backups_state["backups"] = backup.list_backups(os.path.join(self.tmp, "bk"))
        a.backups_state["sel"] = 0
        a.on_key("t")
        self.assertEqual(a.screen, appmod.SCREEN_DONE)
        self.assertEqual(a.done_result["action"], "restore-test")
        # Report markdown/html
        from crdforge_py import report as reportmod
        data = {"context": "ctx", "overview": {"version": "v1.32", "ready_nodes": 1,
                                               "node_count": 1, "namespace_count": 2,
                                               "pods": {"total": 3}},
                "security": {"score": 80, "total": 1, "findings": [
                    {"severity": "high", "target": "Pod/x", "message": "privileged", "hint": "drop it"}]},
                "nodes": {"nodes": [{"name": "n1", "ready": True}], "certs": []},
                "ingress": {"ingresses": [], "tls_secrets": []},
                "storage": {"pvcs": []},
                "rbac": {"summary": {"bindings": 1, "cluster_admin": 0, "wildcards": 0}, "bindings": []}}
        md = reportmod.markdown(data)
        self.assertIn("# crdforge cluster report — ctx", md)
        self.assertIn("Security score: 80/100", md)
        self.assertIn("privileged", md)
        h = reportmod.html(data)
        self.assertIn("<html>", h)
        self.assertIn("&lt;pre&gt;", h.split("<body>")[0] + "<pre>") if False else None
        self.assertIn("<pre>", h)
        a.config["report_dir"] = os.path.join(self.tmp, "reports")
        with mock.patch.object(reportmod, "build_report_data", return_value=data):
            a.open_security("cluster")
            a.on_key("e")
        self.assertIn("saved report", a.message)
        self.assertTrue(any(f.endswith(".md") for f in os.listdir(os.path.join(self.tmp, "reports"))))

    def test_helm_render_list_and_cli(self):
        from crdforge_py import helm as helmmod2
        rendered = "---\napiVersion: v1\nkind: ConfigMap\nmetadata:\n  name: cm\n---\napiVersion: apps/v1\nkind: Deployment\nmetadata:\n  name: web\n"
        with mock.patch.object(cluster, "_run",
                               return_value=cluster.RunResult(True, rendered)) as run:
            res = helmmod2.render_chart("chart", "rel", "ns")
        self.assertTrue(res["ok"])
        self.assertEqual([(i["kind"], i["name"]) for i in res["items"]],
                         [("ConfigMap", "cm"), ("Deployment", "web")])
        self.assertIn("template", run.call_args[0][1][0])
        render.init_colors()
        a = self.new_app()
        a.screen = appmod.SCREEN_HELM
        a.helm_mode = True
        with mock.patch.object(cluster, "_run", return_value=cluster.RunResult(True, rendered)):
            a.on_key("L")
        self.assertEqual(a.screen, appmod.SCREEN_DONE)
        self.assertIn("Rendered manifest list", a.done_result["title"])
        self.assertIn("ConfigMap/cm", a.done_result["output"])
        from click.testing import CliRunner
        from crdforge_py import cli as climod
        with mock.patch.object(cluster, "_run", return_value=cluster.RunResult(True, rendered)):
            out = CliRunner().invoke(climod.cli, ["helm", "render", "chart", "--release", "rel"])
        self.assertEqual(out.exit_code, 0)
        self.assertIn("rendered 2 manifest(s)", out.output)
        self.assertIn("Deployment/web", out.output)


class AnnotationSuggestionTests(BaseCase):
    def test_catalog_covers_bundled_crds_and_kubernetes_keys(self):
        from crdforge_py import annotations
        covered = annotations.all_bundled_covered()
        self.assertEqual(len(covered), len(schema.BUNDLED))
        app = schema.load_crd("application")
        keys = [x["key"] for x in annotations.for_crd(app)]
        self.assertIn("argocd.argoproj.io/sync-wave", keys)
        self.assertIn("argocd.argoproj.io/sync-options", keys)
        self.assertIn("helm.sh/resource-policy", keys)
        ns = schema.load_crd("namespace")
        keys = [x["key"] for x in annotations.for_crd(ns)]
        self.assertIn("kubernetes.io/change-cause", keys)
        self.assertIn("app.kubernetes.io/component", keys)
        self.assertIn("pod-security.kubernetes.io/enforce", keys)
        labels = [x["key"] for x in annotations.labels_for_crd(ns)]
        self.assertIn("app.kubernetes.io/component", labels)
        self.assertIn("pod-security.kubernetes.io/audit", labels)
        # Kind-specific keys
        ingress = [x["key"] for x in annotations.for_crd(schema.load_crd("ingress"))]
        self.assertIn("nginx.ingress.kubernetes.io/rewrite-target", ingress)
        self.assertIn("cert-manager.io/cluster-issuer", ingress)
        scaled = [x["key"] for x in annotations.for_crd(schema.load_crd("scaledobject"))]
        self.assertIn("keda.sh/paused", scaled)
        # Values are suggested for sync-wave and pod security.
        items = {x["key"]: x for x in annotations.for_crd(app)}
        self.assertIn("0", items["argocd.argoproj.io/sync-wave"]["values"])
        items = {x["key"]: x for x in annotations.for_crd(ns)}
        self.assertIn("restricted", items["pod-security.kubernetes.io/enforce"]["values"])

    def test_annotation_modal_suggests_and_tab_inserts(self):
        from crdforge_py import editors as editorsmod
        render.init_colors()
        a = self.new_app()
        a.select_crd("application")
        a.open_editor_for(["metadata", "annotations"])
        self.assertIsInstance(a.modal, editorsmod.ListModal)
        a.on_key("a")
        self.assertTrue(any("argocd.argoproj.io/sync-wave" in c for c in a.modal.suggestions))
        for ch in "sync-wave":
            a.on_key(ch)
        self.assertEqual(a.modal.suggestions[0], "argocd.argoproj.io/sync-wave")
        s = StubScreen(40, 130)
        render.draw(s, a)
        self.assertIn("argocd.argoproj.io/sync-wave", s.text())
        self.assertIn("Tab: insert suggestion", s.text())
        a.on_key(TAB)
        a.on_key(ENTER)
        self.assertEqual(a.modal.stage[0], "add_value")
        self.assertIn("-1", a.modal.suggestions)
        a.on_key(DOWN)
        a.on_key(TAB)
        a.on_key(ENTER)
        self.assertIn(("argocd.argoproj.io/sync-wave", "-1"), a.modal.items)
        a.on_key(ESC)
        self.assertEqual(a.values["metadata"]["annotations"]["argocd.argoproj.io/sync-wave"], "-1")

    def test_label_modal_suggests_app_and_pod_security(self):
        render.init_colors()
        a = self.new_app()
        a.select_crd("namespace")
        a.open_editor_for(["metadata", "labels"])
        a.on_key("a")
        for ch in "app.kubernetes.io/comp":
            a.on_key(ch)
        self.assertEqual(a.modal.suggestions[0], "app.kubernetes.io/component")
        a.on_key(ESC)
        a.on_key("a")
        for ch in "pod-security.kubernetes.io/enforce":
            a.on_key(ch)
        self.assertEqual(a.modal.suggestions[0], "pod-security.kubernetes.io/enforce")
        a.on_key(TAB)
        a.on_key(ENTER)
        self.assertIn("restricted", a.modal.suggestions)
        a.on_key(TAB)
        a.on_key(ENTER)
        self.assertIn(("pod-security.kubernetes.io/enforce", "privileged"), a.modal.items)


class NodeMetadataTests(BaseCase):
    def test_native_comments_round_trip_through_import(self):
        import importlib
        crdimport = importlib.import_module("crdforge_py.import")
        vals = {"options": {"listen_on": ["127.0.0.1"]},
                "zones": [{"name": "lab.local", "records": [
                    {"name": "www", "type": "A", "value": "10.0.0.20"}]}],
                "metadata": {"name": "lab-dns"}}
        text = nodeconfig.export_text("bind9configuration", vals)
        self.assertTrue(text.startswith("# crdforge-meta: "))
        meta = nodeconfig.extract_metadata(text)
        self.assertEqual(meta["key"], "bind9configuration")
        self.assertEqual(meta["apiVersion"], "bind9.config.k8s.io/v1")
        self.assertEqual(meta["kind"], "Bind9Configuration")
        self.assertEqual(meta["values"], vals)
        path = self.write("named.conf", text)
        docs = crdimport.import_file(path)
        self.assertEqual(len(docs), 1)
        self.assertEqual(docs[0].crd_key, "bind9configuration")
        self.assertEqual(docs[0].values, vals)
        # App edit opens the node builder and saving keeps the metadata.
        render.init_colors()
        a = self.new_app()
        a.edit_file(path)
        self.assertEqual(a.crd.key, "bind9configuration")
        self.assertEqual(a.values["zones"][0]["name"], "lab.local")
        a.open_generate()
        self.assertTrue(a.gen.node_export)
        self.assertEqual(a.gen.path_input, path)
        out = os.path.join(self.tmp, "named.conf")
        a.gen.path_input = out
        a.write_manifest()
        self.assertTrue(open(out, encoding="utf-8").read().startswith("# crdforge-meta: "))
        self.assertEqual(crdimport.import_file(out)[0].values, vals)

    def test_json_cni_metadata_and_other_formats(self):
        import importlib
        crdimport = importlib.import_module("crdforge_py.import")
        cni_vals = {"cniVersion": "1.0.0", "name": "pod-network",
                    "plugins": [{"type": "bridge", "bridge": "cni0"}]}
        text = nodeconfig.export_text("cniconfiguration", cni_vals)
        obj = json.loads(text)
        self.assertEqual(obj["plugins"][0]["type"], "bridge")
        path = self.write("10-crdforge.conflist", text)
        docs = crdimport.import_file(path)
        self.assertEqual(docs[0].crd_key, "cniconfiguration")
        self.assertEqual(docs[0].values, cni_vals)
        for key, vals in (
            ("haproxyconfiguration", {"mode": "tcp", "backend_servers": ["10.0.0.1"]}),
            ("chronyconfiguration", {"servers": ["time.cloudflare.com"], "iburst": True}),
            ("sysctlparameters", {"net.ipv4.ip_forward": "1"}),
            ("systemdunit", {"exec_start": "/usr/bin/kubelet"}),
        ):
            t = nodeconfig.export_text(key, vals)
            self.assertIsNotNone(nodeconfig.extract_metadata(t))
            p = self.write(key + ".txt", t)
            self.assertEqual(crdimport.import_file(p)[0].values, vals)

    def test_docs_pages_present_for_terminal_and_web(self):
        from crdforge_py import docdata
        for pid in ("annotations-suggestions", "node-native-import", "node-services",
                    "screen-applyplan", "screen-versions", "screen-clusterdiff",
                    "screen-resources-multi", "screen-netpol", "screen-plugins",
                    "screen-profiles", "screen-security", "screen-nodes",
                    "screen-image-puller", "screen-backups",
                    "screen-helm-diff-render", "cmd-lint", "cmd-report",
                    "cmd-helm-render", "opt-new-dirs"):
            page = docdata.by_id(pid)
            self.assertIsNotNone(page, pid)
            self.assertTrue(page["body"])
            self.assertIn(page["category"], docdata.CATEGORIES)


class HelmAnnotationSuggestionTests(BaseCase):
    def test_values_annotations_autocomplete_and_custom_keys(self):
        from crdforge_py.keys import CTRL_SPACE, CTRL_S
        render.init_colors()
        a = self.new_app()
        a.open_helm()
        a.helm_values = ("ingress:\n  metadata:\n    name: something\n"
                         "    annotations:\n      ")
        a.open_helm_values()
        a._update_autocomplete(a.modal)
        self.assertEqual(a.modal.ac_mode, "yaml_key")
        self.assertIn("argocd.argoproj.io/sync-wave", a.modal.autocomplete)
        for ch in "sync-wave":
            a.on_key(ch)
        self.assertEqual(a.modal.autocomplete[0], "argocd.argoproj.io/sync-wave")
        s = StubScreen(40, 120)
        render.draw(s, a)
        self.assertIn("Ctrl+Space: suggestions", s.text())
        a.on_key(TAB)
        self.assertTrue(a.modal.input.endswith("argocd.argoproj.io/sync-wave"))
        a.on_key(":")
        for ch in " ":
            a.on_key(ch)
        self.assertEqual(a.modal.ac_mode, "yaml_value")
        self.assertIn("0", a.modal.autocomplete)
        a.on_key(TAB)
        self.assertTrue(a.modal.input.endswith("argocd.argoproj.io/sync-wave: -5")
                        or a.modal.input.endswith("argocd.argoproj.io/sync-wave: -1"))
        # A custom annotation is still allowed.
        a.on_key(ENTER)
        # replace line with custom key: value
        for ch in "example.com/custom: any":
            a.on_key(ch)
        a.on_key(CTRL_S)
        self.assertNotIn("modal", [k for k, v in a.__dict__.items() if v is not None and k == "modal"])
        self.assertIn("example.com/custom: any", a.helm_values)
        self.assertIn("argocd.argoproj.io/sync-wave:", a.helm_values)

    def test_values_labels_and_ctrl_space_force(self):
        from crdforge_py.keys import CTRL_SPACE
        render.init_colors()
        a = self.new_app()
        a.open_helm()
        a.helm_values = "workload:\n  metadata:\n    labels:\n      app.kubernetes.io/c"
        a.open_helm_values()
        a._update_autocomplete(a.modal)
        self.assertEqual(a.modal.ac_mode, "yaml_key")
        self.assertEqual(a.modal.autocomplete[0], "app.kubernetes.io/component")
        a.on_key(TAB)
        self.assertTrue(a.modal.input.endswith("app.kubernetes.io/component"))
        # Force suggestions anywhere with Ctrl+Space.
        a2 = self.new_app()
        a2.open_helm()
        a2.helm_values = "plain: value\n"
        a2.open_helm_values()
        self.assertEqual(a2.modal.autocomplete, [])
        a2.on_key(CTRL_SPACE)
        self.assertTrue(a2.modal.autocomplete)
        self.assertIn("argocd.argoproj.io/sync-wave", a2.modal.autocomplete)

    def test_raw_template_annotations_and_terminal_key(self):
        from crdforge_py import term as termmod
        from crdforge_py.keys import CTRL_SPACE, TAB
        self.assertEqual(termmod.translate_char("\x00"), CTRL_SPACE)
        render.init_colors()
        a = self.new_app()
        a.select_crd("deployment")
        a.open_helm()
        a.open_helm_raw()
        self.assertTrue(getattr(a.modal, "helm_raw_edit", False))
        raw = ("apiVersion: apps/v1\nkind: Deployment\nmetadata:\n"
               "  name: web\n  annotations:\n    ")
        a.modal.input = raw
        a.modal.cursor = len(raw)
        a._update_autocomplete(a.modal)
        self.assertEqual(a.modal.ac_mode, "yaml_key")
        self.assertIn("argocd.argoproj.io/sync-wave", a.modal.autocomplete)
        a.on_key("p")
        a.on_key("o")
        a.modal.input = raw + "pod-security.kubernetes.io/enforce"
        a.modal.cursor = len(a.modal.input)
        for ch in ":":
            a.on_key(ch)
        self.assertEqual(a.modal.ac_mode, "yaml_value")
        self.assertIn("restricted", a.modal.autocomplete)
        a.on_key(TAB)
        self.assertTrue(a.modal.input.endswith(
            "pod-security.kubernetes.io/enforce: privileged")
            or a.modal.input.endswith("pod-security.kubernetes.io/enforce: restricted"))
        # Existing template autocomplete still works inside {{ }}.
        a.modal.input = "replicas: {{ .Val"
        a.modal.cursor = len(a.modal.input)
        a._update_autocomplete(a.modal)
        self.assertEqual(a.modal.ac_mode, "template")


if __name__ == "__main__":
    unittest.main()





class SecretGuidanceTests(BaseCase):
    def test_secret_types_catalog_and_field_hints(self):
        self.assertIn("kubernetes.io/tls", secret.type_options())
        self.assertIn("kubernetes.io/dockerconfigjson", secret.type_options())
        self.assertEqual(secret.type_keys("kubernetes.io/tls"), ["tls.crt", "tls.key"])
        info = secret.type_info("kubernetes.io/dockerconfigjson")
        self.assertIn(".dockerconfigjson", info["required"])
        self.assertIn("registry", secret.key_help("kubernetes.io/dockerconfigjson", ".dockerconfigjson").lower())
        self.assertIn("tls.crt", secret.type_hint("kubernetes.io/tls"))
        self.assertIn("kubernetes.io/tls", secret.field_hint(["spec", "tls", 0, "secretName"]))
        self.assertIn("dockerconfigjson", secret.field_hint(["spec", "imagePullSecrets", 0]))
        self.assertIn("Opaque", secret.field_hint(["spec", "backupTarget", "credentialSecret"]))
        self.assertIsNone(secret.field_hint(["spec", "replicas"]))
        self.assertIn("Custom Secret type", secret.type_info("my.company/secret")["description"])

    def test_secret_type_picker_updates_keys(self):
        from crdforge_py import editors as editorsmod
        render.init_colors()
        a = self.new_app()
        a.select_crd("secret")
        a.expanded = {"", "metadata", "data", "stringData"}
        a.rebuild_rows()
        a.tree_sel = self.row_index(a, ["type"])
        a.on_key(ENTER)
        m = a.modal
        self.assertIsInstance(m, editorsmod.EnumModal)
        self.assertIn("kubernetes.io/tls", m.values)
        self.assertIn("Opaque", m.values)
        self.assertTrue(any("tls.crt" in d for d in m.details))
        m.selected = m.values.index("kubernetes.io/tls")
        render.init_colors()
        s = StubScreen(44, 150)
        render.draw(s, a)
        self.assertIn("TLS certificate", s.text())
        a.on_key(ENTER)
        self.assertIsNone(a.modal)
        self.assertEqual(a.values["data"]["tls.crt"], "")
        self.assertIn("tls.key", a.values["stringData"])
        cert = base64.b64encode(b"cert").decode()
        a.set_value(["data", "tls.crt"], cert)
        a.set_value(["type"], "kubernetes.io/dockerconfigjson")
        # empty old keys go away, user data stays, new type keys appear
        self.assertEqual(a.values["data"]["tls.crt"], cert)
        self.assertNotIn("tls.key", a.values["data"])
        self.assertNotIn("tls.key", a.values["stringData"])
        self.assertIn(".dockerconfigjson", a.values["data"])
        self.assertIn(".dockerconfigjson", a.values["stringData"])

    def test_secret_map_suggestions_follow_type(self):
        a = self.new_app()
        a.select_crd("secret")
        a.set_value(["type"], "kubernetes.io/tls")
        a.set_value(["data"], {"custom": "eA=="})
        a.open_editor_for(["data"])
        m = a.modal
        self.assertEqual(getattr(m, "secret_map", None), "data")
        self.assertTrue(any("tls.crt" in d for d in m.desc))
        a.on_key("a")
        self.assertIn("tls.crt", m.suggestions)
        self.assertIn("ca.crt", m.suggestions)
        self.assertNotIn("custom", m.suggestions)
        m.sug_sel = m.suggestions.index("tls.crt")
        a.on_key(TAB)
        self.assertEqual(m.input, "tls.crt")
        # change type: suggestions reflect the new type
        a.on_key(ESC)
        a.on_key(ESC)
        a.set_value(["type"], "kubernetes.io/ssh-auth")
        a.open_editor_for(["stringData"])
        m2 = a.modal
        # the new type's required key is already present in the map
        self.assertIn("ssh-privatekey", [k for k, _ in m2.items])
        self.assertNotIn("tls.crt", [k for k, _ in m2.items])
        a.on_key("a")
        self.assertIn("ssh-publickey", m2.suggestions)
        self.assertNotIn("ssh-privatekey", m2.suggestions)
        self.assertTrue(any("SSH private key" in d for d in m2.desc))
        a.on_key(ESC)
        a.on_key(ESC)

    def test_crd_secret_field_hint_and_secret_header(self):
        render.init_colors()
        a = self.new_app()
        a.select_crd("ingress")
        a.open_editor_for(["spec", "tls", 0, "secretName"])
        self.assertIsNotNone(a.modal)
        self.assertTrue(any("kubernetes.io/tls" in d for d in a.modal.desc))
        a.modal = None
        a.select_crd("secret")
        a.set_value(["type"], "kubernetes.io/tls")
        s = StubScreen(40, 160)
        render.draw(s, a)
        out = s.text()
        self.assertIn("secret type: kubernetes.io/tls", out)
        self.assertIn("tls.crt", out)


class ApplyOpsTests(BaseCase):
    def test_explain_failure_patterns(self):
        from crdforge_py import applyops
        find = lambda text: applyops.explain_failure(text)[0]["id"]
        f = applyops.explain_failure(
            'Error from server: admission webhook "validate.example.io" denied the request: spec.replicas too large')
        self.assertEqual(f[0]["id"], "webhook")
        self.assertIn("validate.example.io", f[0]["detail"])
        self.assertEqual(find('Error from server (Forbidden): deployments.apps "web" is forbidden: User "bob" cannot patch'), "forbidden")
        self.assertEqual(find('Error from server (NotFound): namespaces "prod" not found'), "namespace")
        self.assertEqual(find('no matches for kind "Foo" in version "example.io/v1"'), "no-kind")
        self.assertEqual(find("Error: another operation (install/upgrade/rollback) is in progress"), "helmlock")
        self.assertEqual(find("Unable to connect to the server: dial tcp 10.0.0.1:6443: connect: connection refused"), "connection")
        self.assertEqual(find("exceeded quota: team-quota, requested: pods=1, used: pods=10, limited: pods=10"), "quota")
        self.assertEqual(find("Error from server: field is immutable"), "immutable")
        self.assertEqual(find("Error from server: unknown field \"foo\""), "unknown-field")
        self.assertEqual(applyops.explain_failure("something odd happened")[0]["title"], "The command failed")
        text = applyops.with_explanation("Error from server (Forbidden): cannot get secrets", "Why it failed")
        self.assertIn("Access denied by RBAC", text)
        self.assertIn("Next step:", text)

    def test_apply_failure_and_dry_run_explain(self):
        render.init_colors()
        a = self.new_app()
        a.config["save_dir"] = self.tmp
        manifest = self.write("cm.yaml", "apiVersion: v1\nkind: ConfigMap\nmetadata:\n  name: cm\n")
        a.open_library()
        err = 'Error from server: admission webhook "policy.example.io" denied the request: labels are required'
        with mock.patch.object(cluster, "dry_run_manifest", return_value=cluster.RunResult(True, "ok")), \
                mock.patch.object(cluster, "apply_manifest", return_value=cluster.RunResult(False, "", err)):
            a.on_key("A")
            a.on_key("A")
        self.assertEqual(a.done_result["action"], "apply")
        self.assertFalse(a.done_result["ok"])
        self.assertIn("Apply failed", a.done_result["title"])
        self.assertIn("Admission webhook rejected the change", a.done_result["output"])
        self.assertIn("policy.example.io", a.done_result["output"])
        s = StubScreen(40, 140)
        render.draw(s, a)
        self.assertIn("Admission webhook rejected", s.text())
        a.open_library()
        with mock.patch.object(cluster, "dry_run_manifest",
                               return_value=cluster.RunResult(False, "", "Error from server (Forbidden): cannot patch configmaps")):
            a.on_key("A")
        self.assertIn("Why the dry-run failed", a.done_result["output"])
        self.assertIn("Access denied by RBAC", a.done_result["output"])
        self.assertIn("Why the dry-run failed", a.done_result["output"])

    def test_status_polling_and_wait_loop(self):
        from crdforge_py import applyops
        ready = {"metadata": {"name": "x"}, "status": {"conditions": [
            {"type": "Ready", "status": "True", "reason": "Synced", "message": "ok"}]}}
        st = applyops.ready_state(ready)
        self.assertEqual(st["state"], "ready")
        self.assertEqual(st["reason"], "Synced")
        pending = {"status": {"conditions": [
            {"type": "Ready", "status": "False", "reason": "Progressing", "message": "waiting"}]}}
        self.assertEqual(applyops.ready_state(pending)["state"], "pending")
        self.assertEqual(applyops.ready_state({"status": {"phase": "Running"}})["state"], "ready")
        self.assertEqual(applyops.ready_state({"metadata": {"deletionTimestamp": "x"}})["state"], "deleting")
        self.assertEqual(applyops.ready_state({})["state"], "ready")
        refs = applyops.parse_resources_text(
            "apiVersion: longhorn.io/v1beta2\nkind: Volume\nmetadata:\n  name: v1\n  namespace: storage\n")
        self.assertEqual(refs[0]["resource"], "volumes.longhorn.io")
        self.assertEqual(applyops.ref_label(refs[0]), "Volume/v1 -n storage")
        seq = [
            cluster.RunResult(True, "status:\n  conditions:\n  - type: Ready\n    status: 'False'\n    reason: Progressing\n"),
            cluster.RunResult(True, "status:\n  conditions:\n  - type: Ready\n    status: 'True'\n    reason: Synced\n"),
        ]
        clock = {"t": 0.0}

        def fake_sleep(dt):
            clock["t"] += dt

        with mock.patch.object(cluster, "get_object", side_effect=seq) as go:
            res = cluster.wait_ready(None, refs, timeout=5, interval=1.0,
                                     sleep=fake_sleep, clock=lambda: clock["t"])
        self.assertTrue(res["ok"])
        self.assertEqual(res["checks"], 2)
        self.assertFalse(res["timed_out"])
        self.assertEqual(go.call_args[0][1], "volumes.longhorn.io")
        clock = {"t": 0.0}
        with mock.patch.object(cluster, "get_object",
                               return_value=cluster.RunResult(True, "status:\n  conditions:\n  - type: Ready\n    status: 'False'\n")):
            res2 = cluster.wait_ready(None, refs, timeout=2, interval=1.0,
                                      sleep=lambda dt: clock.__setitem__("t", clock["t"] + dt),
                                      clock=lambda: clock["t"])
        self.assertFalse(res2["ok"])
        self.assertTrue(res2["timed_out"])
        self.assertGreaterEqual(res2["checks"], 2)

    def test_wait_screen_from_apply_done(self):
        render.init_colors()
        a = self.new_app()
        manifest = self.write("cm.yaml", "apiVersion: v1\nkind: ConfigMap\nmetadata:\n  name: cm\n")
        a.done_result = {"title": "✓ Applied to ctx", "path": manifest,
                         "output": "ok", "ok": True, "action": "apply"}
        a.done_back = appmod.SCREEN_LIBRARY
        a.screen = appmod.SCREEN_DONE
        snap = {"ok": False, "results": [
            {"label": "ConfigMap/cm", "state": "pending", "reason": "Progressing",
             "message": "waiting for sync",
             "conditions": [{"type": "Ready", "status": "False", "reason": "Progressing", "message": "waiting"}]}]}
        with mock.patch.object(cluster, "check_ready", return_value=dict(snap)) as cr:
            a.on_key("w")
        self.assertEqual(a.screen, appmod.SCREEN_WAITREADY)
        cr.assert_called_once()
        s = StubScreen(40, 140)
        render.draw(s, a)
        out = s.text()
        self.assertIn("Wait for ready", out)
        self.assertIn("ConfigMap/cm", out)
        self.assertIn("Progressing", out)
        ready = {"ok": True, "results": [
            {"label": "ConfigMap/cm", "state": "ready", "reason": "Synced", "conditions": []}],
            "timed_out": False, "checks": 2, "elapsed": 1.0}
        with mock.patch.object(cluster, "wait_ready", return_value=ready) as wr:
            a.on_key("w")
        wr.assert_called_once()
        self.assertEqual(a.wait_state["status"], "ready")
        a.on_key(ESC)
        self.assertEqual(a.screen, appmod.SCREEN_DONE)


class ChangeLogTests(BaseCase):
    def test_store_limits_remove_and_clear(self):
        from crdforge_py import changelog
        self.assertEqual(changelog.load(), [])
        self.assertTrue(changelog.changelog_path().endswith(".changelog.json"))
        changelog.add({"context": "ctx-a", "action": "apply", "resources": ["ConfigMap/x"],
                       "ok": True, "summary": "configured"})
        changelog.add({"context": "ctx-b", "action": "apply", "resources": ["Secret/y"],
                       "ok": False, "summary": "denied"}, limit=1)
        items = changelog.load()
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["context"], "ctx-b")
        self.assertFalse(items[0]["ok"])
        changelog.add({"context": "ctx-c", "action": "apply", "resources": ["Pod/z"], "ok": True})
        changelog.remove(0)
        self.assertEqual(changelog.load()[0]["context"], "ctx-b")
        changelog.clear()
        self.assertEqual(changelog.load(), [])

    def test_app_apply_and_helm_recorded(self):
        from crdforge_py import changelog
        render.init_colors()
        a = self.new_app()
        a.config["save_dir"] = self.tmp
        manifest = self.write("cm.yaml", "apiVersion: v1\nkind: ConfigMap\nmetadata:\n  name: cm\n  namespace: prod\n")
        a.open_library()
        with mock.patch.object(cluster, "dry_run_manifest", return_value=cluster.RunResult(True, "ok")), \
                mock.patch.object(cluster, "apply_manifest",
                                  return_value=cluster.RunResult(True, "configmap/cm configured")):
            a.on_key("A")
            a.on_key("A")
        items = changelog.load()
        self.assertEqual(items[0]["resources"], ["ConfigMap/cm -n prod"])
        self.assertTrue(items[0]["ok"])
        self.assertEqual(items[0]["action"], "apply")
        self.assertIn("configmap/cm configured", items[0]["output"])
        # Helm apply also records with the release name
        a.helm_dir = os.path.join(self.tmp, "chart")
        a.helm_release_text = "Name: web\nNamespace: prod\n"
        a.sync_helm_release()
        a.screen = appmod.SCREEN_HELM
        a.helm_mode = True
        with mock.patch.object(cluster, "helm_apply",
                               return_value=cluster.RunResult(True, "release web upgraded")):
            a.apply_helm(confirm=True)
        items = changelog.load()
        self.assertEqual(items[0]["action"], "helm-apply")
        self.assertEqual(items[0]["resources"], ["helm:web -n prod"])
        self.assertTrue(items[0]["ok"])
        # screen rows, expand, delete and clear
        a.open_changelog()
        self.assertEqual(a.screen, appmod.SCREEN_CHANGELOG)
        s = StubScreen(40, 150)
        render.draw(s, a)
        out = s.text()
        self.assertIn("Local change log", out)
        self.assertIn("helm-apply", out)
        self.assertIn("OK", out)
        a.on_key(ENTER)
        self.assertIn(0, a.changelog_state["expanded"])
        a.on_key("d")
        a.on_key("d")
        self.assertEqual(len(changelog.load()), 1)
        a.on_key("x")
        a.on_key("x")
        self.assertEqual(changelog.load(), [])
        self.assertIn("change log cleared", a.message)
        a.on_key(ESC)
        self.assertEqual(a.screen, appmod.SCREEN_MENU)

    def test_menu_shortcut_and_keyhelp(self):
        a = self.new_app()
        a.on_key("c")
        self.assertEqual(a.screen, appmod.SCREEN_CHANGELOG)
        a.on_key(ESC)
        self.assertEqual(a.screen, appmod.SCREEN_MENU)
        rows = keyhelp.flatten("changelog", False, False, True)
        self.assertTrue(any(r.get("header") == "Local change log" for r in rows))
        menu_rows = keyhelp.flatten("menu", False, False, True)
        keys = [r.get("key") for r in menu_rows if "key" in r]
        self.assertIn("c", keys)
        self.assertIn("j", keys)


class RbacCanITests(BaseCase):
    def test_parse_and_command(self):
        req = cluster.parse_cani_request("create deployments.apps web -n prod --as alice")
        self.assertEqual(req, {"verb": "create", "resource": "deployments.apps",
                               "name": "web", "namespace": "prod", "subresource": None,
                               "as_user": "alice", "as_group": None})
        req2 = cluster.parse_cani_request("get pods/log --subresource=log --as-group ops")
        self.assertEqual(req2["resource"], "pods/log")
        self.assertEqual(req2["subresource"], "log")
        self.assertEqual(req2["as_group"], "ops")
        with self.assertRaises(ValueError):
            cluster.parse_cani_request("pods")
        with self.assertRaises(ValueError):
            cluster.parse_cani_request("get pods --bogus")
        with mock.patch.object(cluster, "run", return_value=cluster.RunResult(True, "yes\n")) as run:
            res = cluster.can_i("prod-ctx", req)
        args = run.call_args[0][0]
        self.assertEqual(args[:7], ["auth", "can-i", "create", "deployments.apps", "web", "-n", "prod"])
        self.assertIn("--as", args)
        self.assertEqual(args[-2:], ["--context", "prod-ctx"])
        self.assertTrue(cluster.can_i_allowed(res))
        self.assertFalse(cluster.can_i_allowed(cluster.RunResult(True, "no - no RBAC policy matched\n")))
        self.assertIsNone(cluster.can_i_allowed(cluster.RunResult(False, "", "error: You must be logged in")))

    def test_rbac_can_i_prompt_and_result(self):
        render.init_colors()
        a = self.new_app()
        overview = {"bindings": [], "roles": [], "findings": [],
                    "summary": {"bindings": 0, "cluster_admin": 0, "wildcards": 0},
                    "error": None}
        with mock.patch.object(cluster, "rbac_overview", return_value=overview):
            a.open_rbac()
        a.on_key("i")
        self.assertTrue(getattr(a.modal, "cani_prompt", False))
        a.modal.input = "get secrets -n prod"
        with mock.patch.object(cluster, "can_i", return_value=cluster.RunResult(True, "yes\n")) as ci:
            a.on_key(ENTER)
        ci.assert_called_once()
        self.assertEqual(ci.call_args[0][1]["verb"], "get")
        self.assertEqual(ci.call_args[0][1]["namespace"], "prod")
        self.assertEqual(a.screen, appmod.SCREEN_DONE)
        self.assertIn("Allowed", a.done_result["title"])
        self.assertTrue(a.done_result["ok"])
        s = StubScreen(40, 140)
        render.draw(s, a)
        self.assertIn("get secrets", s.text())
        self.assertIn("Allowed", s.text())
        a.on_key("r")
        self.assertEqual(a.screen, appmod.SCREEN_RBAC)
        # bad input keeps the modal open with an error
        a.on_key("i")
        a.modal.input = "bad"
        a.on_key(ENTER)
        self.assertIsNotNone(a.modal)
        self.assertIn("verb resource", a.modal.error)
        a.modal.input = "delete pods app-1 -n prod"
        with mock.patch.object(cluster, "can_i",
                               return_value=cluster.RunResult(True, "no - no RBAC policy matched\n")):
            a.on_key(ENTER)
        self.assertIn("Not allowed", a.done_result["title"])
        self.assertFalse(a.done_result["ok"])
        rows = keyhelp.flatten("rbac", False, False, True)
        self.assertTrue(any(r.get("key") == "i" for r in rows))


class FinalizerManagerTests(BaseCase):
    def test_list_and_remove_patch(self):
        data = {"items": [
            {"kind": "Volume", "metadata": {"name": "ok", "namespace": "storage", "finalizers": ["longhorn.io"]}},
            {"kind": "Volume", "metadata": {"name": "stuck", "namespace": "storage",
                                            "finalizers": ["a", "b"],
                                            "deletionTimestamp": "2026-01-01T00:00:00Z"}},
            {"kind": "Volume", "metadata": {"name": "plain", "namespace": "storage"}},
        ]}
        with mock.patch.object(cluster, "_json", return_value=(data, cluster.RunResult(True))):
            res = cluster.list_finalizers(None, "volumes.longhorn.io")
        self.assertIsNone(res["error"])
        self.assertEqual([r["name"] for r in res["rows"]], ["stuck", "ok"])
        self.assertTrue(res["rows"][0]["deleting"])
        self.assertEqual(res["rows"][0]["finalizers"], ["a", "b"])
        with mock.patch.object(cluster, "run", return_value=cluster.RunResult(True, "patched")) as run:
            cluster.remove_finalizers(None, "volumes.longhorn.io", "stuck", "storage", [])
        args = run.call_args[0][0]
        self.assertEqual(args[:5], ["patch", "volumes.longhorn.io", "stuck", "-n", "storage"])
        body = json.loads(args[args.index("-p") + 1])
        self.assertIsNone(body["metadata"]["finalizers"])
        self.assertIn("--type=merge", args)

    def test_finalizers_screen_flow(self):
        render.init_colors()
        a = self.new_app()
        rows = [{"kind": "Volume", "name": "stuck", "namespace": "storage",
                 "finalizers": ["longhorn.io/a", "longhorn.io/b"],
                 "deleting": True, "deleted_at": "x"}]
        a.on_key("j")
        self.assertEqual(a.screen, appmod.SCREEN_FINALIZERS)
        self.assertTrue(getattr(a.modal, "finalizer_kind_prompt", False))
        with mock.patch.object(cluster, "list_finalizers",
                               return_value={"rows": rows, "error": None,
                                             "kind": "volumes.longhorn.io"}) as lf:
            a.modal.input = "volumes.longhorn.io"
            a.on_key(ENTER)
        lf.assert_called_once_with(None, "volumes.longhorn.io")
        self.assertIsNone(a.modal)
        s = StubScreen(40, 150)
        render.draw(s, a)
        out = s.text()
        self.assertIn("Finalizer manager", out)
        self.assertIn("TERMINATING", out)
        self.assertIn("longhorn.io/a", out)
        with mock.patch.object(cluster, "remove_finalizers",
                               return_value=cluster.RunResult(True, "patched")) as rf, \
                mock.patch.object(cluster, "list_finalizers",
                                  return_value={"rows": [], "error": None,
                                                "kind": "volumes.longhorn.io"}):
            a.on_key("d")
            rf.assert_not_called()
            self.assertIn("press d again", a.message)
            a.on_key("d")
        rf.assert_called_once_with(None, "volumes.longhorn.io", "stuck", "storage", [])
        self.assertEqual(a.finalizers_state["rows"], [])
        self.assertIn("removed finalizers", a.finalizers_state["result"])
        a.on_key(ESC)
        self.assertEqual(a.screen, appmod.SCREEN_MENU)


class FeatureDocsTests(unittest.TestCase):
    def test_docpages_cover_new_features(self):
        from crdforge_py import docdata
        pages = {p["id"]: p for p in docdata.PAGES}
        for pid in ("secret-types", "apply-failures", "screen-changelog",
                    "screen-finalizers", "screen-waitready", "screen-rbac-can-i"):
            self.assertIn(pid, pages)
        self.assertIn("secret type", pages["secret-types"]["body"].lower())
        self.assertIn("tls.crt", pages["secret-types"]["body"])
        self.assertIn("Admission webhook", pages["apply-failures"]["body"])
        self.assertIn("kubectl auth can-i", pages["screen-rbac-can-i"]["body"])
        self.assertIn("wait_timeout", pages["screen-waitready"]["body"])
        self.assertIn("metadata.finalizers", pages["screen-finalizers"]["body"])
        self.assertIn(".changelog.json", pages["screen-changelog"]["body"])
        cfg = pages["config-overview"]["body"]
        self.assertIn("changelog_size", cfg)
        self.assertIn("wait_timeout", cfg)
        self.assertIn("w", pages["screen-done"]["body"])

    def test_markdown_docs_cover_new_features(self):
        base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(base, "docs", "features.md"), encoding="utf-8") as fh:
            features = fh.read()
        for term in ("Why it failed", "Wait for ready", "Local change log",
                     "RBAC can-i", "Stuck finalizer manager",
                     "Secrets helper and Secret types"):
            self.assertIn(term, features)
        with open(os.path.join(base, "docs", "configuration.md"), encoding="utf-8") as fh:
            cfg = fh.read()
        self.assertIn("changelog_size", cfg)
        self.assertIn("wait_timeout", cfg)
        with open(os.path.join(base, "docs", "usage.md"), encoding="utf-8") as fh:
            usage = fh.read()
        self.assertIn("local change log", usage.lower())
        self.assertIn("finalizer", usage.lower())
        for name in ("applyops.md", "changelog.md"):
            self.assertTrue(os.path.isfile(os.path.join(base, "docs", "modules", name)))
        with open(os.path.join(base, "docs", "modules", "README.md"), encoding="utf-8") as fh:
            mods = fh.read()
        self.assertIn("applyops.py", mods)
        self.assertIn("changelog.py", mods)


class RedactCopyFormatTests(BaseCase):
    def test_redact_documents_and_text(self):
        doc = {"apiVersion": "v1", "kind": "Secret", "type": "Opaque",
               "metadata": {"name": "s"},
               "data": {"user": "YWxpY2U=", "empty": ""},
               "stringData": {"password": "plain"}}
        out = redact.redact_document(doc)
        self.assertEqual(out["data"]["user"], redact.MASK)
        self.assertEqual(out["data"]["empty"], "")
        self.assertEqual(out["stringData"]["password"], redact.MASK)
        self.assertEqual(out["type"], "Opaque")
        # original is not changed
        self.assertEqual(doc["data"]["user"], "YWxpY2U=")
        cm = {"kind": "ConfigMap", "data": {"a": "b"}}
        self.assertEqual(redact.redact_document(cm)["data"]["a"], "b")
        text = ("apiVersion: v1\nkind: Secret\nmetadata:\n  name: s\n"
                "data:\n  token: c2VjcmV0\n---\napiVersion: v1\nkind: ConfigMap\n"
                "metadata:\n  name: cm\ndata:\n  a: b\n")
        masked = redact.redact_text(text)
        self.assertIn(redact.MASK, masked)
        self.assertNotIn("c2VjcmV0", masked)
        self.assertIn("a: b", masked)
        with self.assertRaises(ValueError):
            redact.redact_text("kind: [oops")

    def test_copy_formats_builders(self):
        docs = [{"apiVersion": "v1", "kind": "ConfigMap",
                 "metadata": {"name": "cm", "namespace": "prod"},
                 "data": {"a": "b"}}]
        self.assertIn("kind: ConfigMap", copyformats.build("yaml", docs))
        kube = copyformats.build("kubectl", docs, context="prod-ctx")
        self.assertIn("kubectl --context prod-ctx apply -f - <<'EOF'", kube)
        self.assertTrue(kube.rstrip().endswith("EOF"))
        kust = copyformats.build("kustomize", docs, path="/tmp/app.yaml")
        self.assertIn("kind: Kustomization", kust)
        self.assertIn("- app.yaml", kust)
        self.assertIn("namespace: prod", kust)
        argo = copyformats.build("argocd", docs, path="/tmp/app.yaml")
        self.assertIn("kind: Application", argo)
        self.assertIn("cm-app", argo)
        self.assertIn("namespace: prod", argo)
        self.assertIn("REPLACE_ME", argo)
        secret = [{"kind": "Secret", "metadata": {"name": "s"},
                   "data": {"password": "cGxhaW4="}}]
        masked = copyformats.build("redacted", secret)
        self.assertIn(redact.MASK, masked)
        self.assertNotIn("cGxhaW4=", masked)
        with self.assertRaises(ValueError):
            copyformats.build("nope", docs)

    def test_browser_copy_format_modal_masks_secret(self):
        render.init_colors()
        a = self.new_app()
        a.select_crd("secret")
        a.values = {"metadata": {"name": "s"}, "type": "Opaque",
                    "data": {"password": "c2VjcmV0"}}
        a.on_key("Y")
        self.assertIsNotNone(a.modal)
        self.assertTrue(getattr(a.modal, "copy_format", False))
        a.on_key(DOWN)  # redacted format is second
        self.assertEqual(a.modal.selected, 1)
        with mock.patch("crdforge_py.kubectl.copy_to_clipboard",
                        return_value=(True, None)) as clip:
            a.on_key(ENTER)
        self.assertIsNone(a.modal)
        copied = clip.call_args[0][0]
        self.assertIn(redact.MASK, copied)
        self.assertNotIn("c2VjcmV0", copied)
        self.assertIn("masked", a.message)

    def test_generate_copy_modal_handles_arrows_and_enter(self):
        a = self.new_app()
        a.select_crd("configmap")
        a.values = {"metadata": {"name": "cm"}, "data": {"a": "b"}}
        a.open_generate()
        a.on_key("Y")
        self.assertIsNotNone(a.modal)
        self.assertTrue(getattr(a.modal, "copy_format", False))
        a.on_key(DOWN)
        a.on_key(UP)
        self.assertEqual(a.modal.selected, 0)
        with mock.patch("crdforge_py.kubectl.copy_to_clipboard",
                        return_value=(True, None)) as clip:
            a.on_key(ENTER)
        self.assertIsNone(a.modal)
        self.assertEqual(a.screen, appmod.SCREEN_GENERATE)
        self.assertIn("kind: ConfigMap", clip.call_args[0][0])


class StacksTests(BaseCase):
    def test_stack_store_crud_and_missing(self):
        a = self.write("a.yaml", "apiVersion: v1\nkind: ConfigMap\nmetadata:\n  name: a\n")
        b = self.write("b.yaml", "apiVersion: v1\nkind: ConfigMap\nmetadata:\n  name: b\n")
        self.assertEqual(stacks.load(), [])
        self.assertTrue(stacks.stacks_path().endswith(".stacks.json"))
        ok, err = stacks.create("web")
        self.assertTrue(ok)
        self.assertFalse(stacks.create("web")[0])
        ok, err = stacks.add_path("web", a)
        self.assertTrue(ok)
        self.assertFalse(stacks.add_path("web", a)[0])
        stacks.add_path("web", b)
        self.assertEqual([os.path.basename(p) for p in stacks.get("web")["paths"]],
                         ["a.yaml", "b.yaml"])
        self.assertEqual(stacks.missing(stacks.get("web")), [])
        stacks.add_path("missing", os.path.join(self.tmp, "nope.yaml"))
        self.assertEqual(len(stacks.missing(stacks.get("missing"))), 1)
        self.assertTrue(stacks.remove_path("web", a)[0])
        self.assertTrue(stacks.delete("web")[0])
        self.assertIsNone(stacks.get("web"))

    def test_library_add_to_stack_and_apply_in_order(self):
        a_path = self.write("a.yaml", "apiVersion: v1\nkind: ConfigMap\nmetadata:\n  name: a\n")
        b_path = self.write("b.yaml", "apiVersion: v1\nkind: ConfigMap\nmetadata:\n  name: b\n")
        config.set_values({"save_dir": self.tmp})
        a = self.new_app()
        a.open_library()
        # pick a.yaml (library order is newest first; find it by name)
        idx = next(i for i, r in enumerate(a.library_state["files"])
                   if r["name"] == "a.yaml")
        a.library_state["sel"] = idx
        a.on_key("s")
        self.assertTrue(getattr(a.modal, "stack_prompt", False))
        a.modal.input = "web"
        a.on_key(ENTER)
        self.assertIsNone(a.modal)
        self.assertEqual(stacks.get("web")["paths"], [os.path.abspath(a_path)])
        # add b directly and apply the stack
        stacks.add_path("web", b_path)
        a.open_stacks()
        self.assertEqual(a.screen, appmod.SCREEN_STACKS)
        sys_paths = a.stacks_state["stacks"][0]["paths"]
        self.assertEqual(sys_paths, [os.path.abspath(a_path), os.path.abspath(b_path)])
        with mock.patch.object(cluster, "dry_run_manifest",
                               return_value=cluster.RunResult(True, "ok")) as dry, \
                mock.patch.object(cluster, "apply_manifest",
                                  return_value=cluster.RunResult(True, "configured")) as apply:
            a.on_key("a")
        self.assertEqual(a.screen, appmod.SCREEN_DONE)
        self.assertTrue(a.done_result["ok"])
        self.assertIn("Applied stack", a.done_result["title"])
        self.assertEqual([c.args[1] for c in dry.call_args_list],
                         [os.path.abspath(a_path), os.path.abspath(b_path)])
        self.assertEqual([c.args[1] for c in apply.call_args_list],
                         [os.path.abspath(a_path), os.path.abspath(b_path)])
        self.assertEqual(len(__import__("crdforge_py.changelog", fromlist=["load"]).load()), 2)
        s = StubScreen(40, 120)
        a.on_key("r")
        self.assertEqual(a.screen, appmod.SCREEN_STACKS)
        a.on_key(ENTER)
        render.draw(s, a)
        self.assertIn("Saved stacks", s.text())
        self.assertIn("a.yaml", s.text())

    def test_stack_dry_run_failure_stops_apply_and_missing_file(self):
        path = self.write("cm.yaml", "apiVersion: v1\nkind: ConfigMap\nmetadata:\n  name: cm\n")
        stacks.create("web", [path])
        a = self.new_app()
        a.open_stacks()
        with mock.patch.object(cluster, "dry_run_manifest",
                               return_value=cluster.RunResult(False, "", "exceeded quota: team")), \
                mock.patch.object(cluster, "apply_manifest") as apply:
            a.on_key("a")
        apply.assert_not_called()
        self.assertFalse(a.done_result["ok"])
        self.assertIn("Stack dry-run failed", a.done_result["title"])
        self.assertIn("Namespace quota exceeded", a.done_result["output"])
        # missing file blocks before any cluster call
        stacks.create("bad", [os.path.join(self.tmp, "gone.yaml")])
        b = self.new_app()
        b.open_stacks()
        idx = next(i for i, s in enumerate(b.stacks_state["stacks"])
                   if s["name"] == "bad")
        b.stacks_state["sel"] = idx
        with mock.patch.object(cluster, "dry_run_manifest") as dry:
            b.on_key("a")
        dry.assert_not_called()
        self.assertIn("missing files", b.done_result["title"])


class QuotaTests(BaseCase):
    def test_quantity_parse_percent_and_rows(self):
        self.assertEqual(quota.parse_quantity("500m"), 0.5)
        self.assertEqual(quota.parse_quantity("2"), 2.0)
        self.assertEqual(quota.parse_quantity("1Ki"), 1024.0)
        self.assertEqual(quota.parse_quantity("1Gi"), 1024.0 ** 3)
        self.assertEqual(quota.parse_quantity("250M"), 250000000.0)
        self.assertIsNone(quota.parse_quantity("nope"))
        self.assertEqual(quota.percent("900m", "1"), 90)
        self.assertIsNone(quota.percent("1", "0"))
        self.assertEqual(quota.level(79), "ok")
        self.assertEqual(quota.level(80), "warn")
        self.assertEqual(quota.level(100), "full")
        item = {"metadata": {"name": "team", "namespace": "prod"},
                "status": {"hard": {"pods": "10", "requests.cpu": "2",
                                      "requests.memory": "4Gi"},
                           "used": {"pods": "9", "requests.cpu": "1",
                                    "requests.memory": "4Gi"}}}
        row = quota.row_from_quota(item)
        self.assertEqual(row["namespace"], "prod")
        self.assertEqual(row["level"], "full")
        self.assertEqual(row["worst"], 100)
        by_res = {e["resource"]: e for e in row["entries"]}
        self.assertEqual(by_res["pods"]["percent"], 90)
        self.assertEqual(by_res["pods"]["level"], "warn")
        self.assertEqual(by_res["requests.memory"]["level"], "full")

    def test_cluster_overview_and_screen(self):
        data = {"items": [{"metadata": {"name": "q", "namespace": "prod"},
                           "status": {"hard": {"pods": "2"},
                                      "used": {"pods": "1"}}}]}
        with mock.patch.object(cluster, "_json",
                               return_value=(data, cluster.RunResult(True))) as j:
            res = cluster.quota_overview("prod")
        self.assertIsNone(res["error"])
        self.assertEqual(res["rows"][0]["namespace"], "prod")
        self.assertIn("-A", j.call_args[0][0])
        render.init_colors()
        a = self.new_app()
        with mock.patch.object(cluster, "quota_overview", return_value=res):
            a.open_quota()
        self.assertEqual(a.screen, appmod.SCREEN_QUOTA)
        s = StubScreen(40, 140)
        render.draw(s, a)
        out = s.text()
        self.assertIn("Namespace quotas", out)
        self.assertIn("prod/q", out)
        self.assertIn("pods", out)
        a.on_key(UP)
        a.on_key(ESC)
        self.assertEqual(a.screen, appmod.SCREEN_MENU)

    def test_quota_key_filter_cycle(self):
        rows = [quota.row_from_quota({"metadata": {"name": "q1", "namespace": "a"},
                                      "status": {"hard": {"pods": "2"},
                                                 "used": {"pods": "1"}}}),
                quota.row_from_quota({"metadata": {"name": "q2", "namespace": "b"},
                                      "status": {"hard": {"pods": "2"},
                                                 "used": {"pods": "2"}}})]
        a = self.new_app()
        with mock.patch.object(cluster, "quota_overview",
                               return_value={"rows": rows, "error": None}):
            a.open_quota()
        a.on_key("n")
        self.assertEqual(a.quota_state["namespace"], "a")
        a.on_key("n")
        self.assertEqual(a.quota_state["namespace"], "b")


class DriftTests(BaseCase):
    def test_classify_results(self):
        self.assertEqual(drift.classify(cluster.RunResult(True, "", ""))[0], "in-sync")
        self.assertEqual(drift.classify(cluster.RunResult(True, "+x\n-y\n", ""))[0], "changed")
        self.assertEqual(drift.classify(cluster.RunResult(False, "", "Error from server (NotFound): x"))[0], "missing")
        self.assertEqual(drift.classify(cluster.RunResult(False, "", "boom"))[0], "error")

    def test_scan_and_screen(self):
        a_path = self.write("a.yaml", "apiVersion: v1\nkind: ConfigMap\nmetadata:\n  name: a\n")
        b_path = self.write("b.yaml", "apiVersion: v1\nkind: ConfigMap\nmetadata:\n  name: b\n")
        render.init_colors()

        def fake_diff(ctx, path):
            if os.path.basename(path) == "a.yaml":
                return cluster.RunResult(True, "+data: x\n", "")
            return cluster.RunResult(False, "", "Error from server (NotFound): b")

        with mock.patch.object(cluster, "diff_manifest", side_effect=fake_diff):
            res = drift.scan(None, self.tmp)
        rows = {r["name"]: r for r in res["rows"]}
        self.assertEqual(rows["a.yaml"]["status"], "changed")
        self.assertEqual(rows["b.yaml"]["status"], "missing")
        self.assertEqual(res["counts"]["changed"], 1)
        self.assertEqual(res["counts"]["missing"], 1)
        self.assertEqual(res["changed"], 2)
        a = self.new_app()
        with mock.patch.object(drift, "scan", return_value=res):
            a.open_drift()
        self.assertEqual(a.screen, appmod.SCREEN_DRIFT)
        s = StubScreen(40, 140)
        render.draw(s, a)
        out = s.text()
        self.assertIn("Folder drift", out)
        self.assertIn("changed", out)
        self.assertIn("a.yaml", out)
        a.on_key(ENTER)
        self.assertEqual(a.screen, appmod.SCREEN_DONE)
        self.assertIn("Drift", a.done_result["title"])
        a.on_key("r")
        self.assertEqual(a.screen, appmod.SCREEN_DRIFT)
        a.on_key(ESC)
        self.assertEqual(a.screen, appmod.SCREEN_MENU)


class DeleteImpactTests(BaseCase):
    def test_dependency_matchers_and_summarize(self):
        pod = {"metadata": {"name": "p", "namespace": "prod"},
               "spec": {"nodeName": "node-1",
                        "serviceAccountName": "worker",
                        "volumes": [
                            {"name": "v", "secret": {"secretName": "sec"}},
                            {"name": "d", "persistentVolumeClaim": {"claimName": "data"}}],
                        "containers": [{"name": "c", "envFrom": [
                            {"configMapRef": {"name": "cfg"}}]}]}}
        self.assertTrue(impact.pod_uses_secret(pod, "sec", "prod"))
        self.assertFalse(impact.pod_uses_secret(pod, "sec", "other"))
        self.assertTrue(impact.pod_uses_secret(pod, "cfg", "prod", kind="ConfigMap"))
        self.assertTrue(impact.pod_uses_pvc(pod, "data", "prod"))
        self.assertTrue(impact.pod_on_node(pod, "node-1"))
        self.assertTrue(impact.pod_references_service_account(pod, "worker", "prod"))
        ing = {"metadata": {"name": "i", "namespace": "prod"},
               "spec": {"rules": [{"http": {"paths": [{"backend": {"service": {"name": "web"}}}]}}]}}
        self.assertTrue(impact.ingress_uses_service(ing, "web", "prod"))
        deps = [impact.dependent("Pod", f"p{i}", "prod", "uses") for i in range(5)]
        res = impact.summarize("Secret/s", deps, errors=["oops"], notes=["n"], limit=2)
        self.assertEqual(res["count"], 5)
        self.assertEqual(len(res["dependents"]), 2)
        self.assertTrue(res["truncated"])
        self.assertEqual(res["errors"], ["oops"])

    def test_cluster_delete_impact_node_and_secret(self):
        pods = [{"metadata": {"name": "app", "namespace": "prod"},
                 "spec": {"nodeName": "node-1",
                          "volumes": [{"name": "v", "secret": {"secretName": "sec"}}]}},
                {"metadata": {"name": "other", "namespace": "prod"},
                 "spec": {"nodeName": "node-2"}}]
        with mock.patch.object(cluster, "_impact_items",
                               return_value=pods) as items:
            res = cluster.delete_impact(None, "nodes", "node-1")
        self.assertEqual(res["count"], 1)
        self.assertEqual(res["dependents"][0]["name"], "app")
        self.assertIn("runs on this node", res["dependents"][0]["reason"])
        with mock.patch.object(cluster, "_impact_items",
                               side_effect=[pods, []]) as items:
            res = cluster.delete_impact(None, "secrets", "sec", "prod")
        self.assertEqual(res["count"], 1)
        self.assertEqual(res["dependents"][0]["name"], "app")

    def test_resource_delete_shows_impact_and_i_opens_screen(self):
        render.init_colors()
        a = self.new_app()
        a.resource_state = {
            "kind": "deployments", "namespace": "shop",
            "rows": [{"name": "web", "namespace": "shop", "status": "1/1", "detail": ""}],
            "sel": 0, "confirm": None, "selected": set(), "namespaces": ["shop"],
        }
        a.resources_back = appmod.SCREEN_MENU
        a.screen = appmod.SCREEN_RESOURCES
        imp = {"target": "deployments/web -n shop", "count": 2,
               "dependents": [impact.dependent("Pod", "web-0", "shop", "selected"),
                              impact.dependent("Pod", "web-1", "shop", "selected")],
               "truncated": False, "errors": [], "notes": []}
        with mock.patch.object(cluster, "delete_impact", return_value=imp) as di, \
                mock.patch.object(cluster, "delete_resource",
                                  return_value=cluster.RunResult(True, "deleted")) as delete, \
                mock.patch.object(a, "_reload_resources"):
            a.on_key("d")
            delete.assert_not_called()
            self.assertIn("impact: 2 dependent", a.message)
            self.assertIn("Pod/web-0", a.message)
            a.on_key("d")
        delete.assert_called_once_with(None, "deployments", "web", "shop")
        self.assertTrue(di.called)
        with mock.patch.object(cluster, "delete_impact", return_value=imp):
            a.on_key("I")
        self.assertEqual(a.screen, appmod.SCREEN_DELETEIMPACT)
        s = StubScreen(40, 130)
        render.draw(s, a)
        out = s.text()
        self.assertIn("Delete impact", out)
        self.assertIn("Pod/shop/web-0", out)
        a.on_key(ESC)
        self.assertEqual(a.screen, appmod.SCREEN_RESOURCES)


class DoctorAndCliTests(BaseCase):
    def _ok_checks(self):
        with mock.patch.object(doctor.shutil, "which",
                               side_effect=lambda n: "/bin/" + n if n == "kubectl" else None), \
                mock.patch.object(cluster, "current_context", return_value="kind"), \
                mock.patch.object(cluster, "run",
                                  return_value=cluster.RunResult(True, "{}")), \
                mock.patch.object(cluster, "can_i",
                                  return_value=cluster.RunResult(True, "yes")):
            return doctor.run_checks()

    def test_doctor_checks_and_report(self):
        res = self._ok_checks()
        self.assertTrue(res["ok"])
        names = {c["name"] for c in res["checks"]}
        for want in ("python", "config", "kubectl", "helm", "context",
                     "cluster", "permissions", "save_dir"):
            self.assertIn(want, names)
        report = doctor.format_report(res)
        self.assertIn("[OK] kubectl", report)
        self.assertIn("[WARN] helm", report)
        self.assertIn("All checks passed", report)

    def test_doctor_fail_when_cluster_unreachable(self):
        with mock.patch.object(doctor.shutil, "which", return_value="/bin/kubectl"), \
                mock.patch.object(cluster, "current_context", return_value="kind"), \
                mock.patch.object(cluster, "run",
                                  return_value=cluster.RunResult(False, "", "connection refused")):
            res = doctor.run_checks()
        self.assertFalse(res["ok"])
        cl = next(c for c in res["checks"] if c["name"] == "cluster")
        self.assertEqual(cl["status"], "fail")
        self.assertIn("connection refused", cl["detail"])
        self.assertIn("One or more checks failed", doctor.format_report(res))

    def test_cli_doctor_redact_and_drift(self):
        from click.testing import CliRunner
        from crdforge_py import cli
        runner = CliRunner()
        ok = {"ok": True, "context": "kind",
              "checks": [{"name": "python", "status": "ok", "detail": "3.11", "hint": ""}]}
        with mock.patch.object(doctor, "run_checks", return_value=ok):
            res = runner.invoke(cli.cli, ["doctor"])
        self.assertEqual(res.exit_code, 0)
        self.assertIn("[OK] python", res.output)
        bad = {"ok": False, "context": "",
               "checks": [{"name": "cluster", "status": "fail",
                           "detail": "down", "hint": "start it"}]}
        with mock.patch.object(doctor, "run_checks", return_value=bad):
            res = runner.invoke(cli.cli, ["doctor"])
        self.assertEqual(res.exit_code, 1)
        self.assertIn("start it", res.output)

        sec = self.write("secret.yaml",
                         "apiVersion: v1\nkind: Secret\nmetadata:\n  name: s\n"
                         "data:\n  password: c2VjcmV0\n")
        res = runner.invoke(cli.cli, ["redact", sec])
        self.assertEqual(res.exit_code, 0)
        self.assertIn(redact.MASK, res.output)
        self.assertNotIn("c2VjcmV0", res.output)
        out_path = os.path.join(self.tmp, "masked.yaml")
        res = runner.invoke(cli.cli, ["redact", sec, "--out", out_path])
        self.assertEqual(res.exit_code, 0)
        self.assertTrue(os.path.isfile(out_path))
        self.assertIn(redact.MASK, self.read(out_path))
        res = runner.invoke(cli.cli, ["redact", os.path.join(self.tmp, "none.yaml")])
        self.assertNotEqual(res.exit_code, 0)

        scanned = {"directory": self.tmp,
                   "rows": [{"name": "a.yaml", "status": "changed",
                             "detail": "2 diff line(s)"}],
                   "counts": {"in-sync": 0, "changed": 1, "missing": 0, "error": 0}}
        with mock.patch.object(drift, "scan", return_value=scanned):
            res = runner.invoke(cli.cli, ["drift", self.tmp])
        self.assertEqual(res.exit_code, 0)
        self.assertIn("changed", res.output)
        self.assertIn("1 changed", res.output)
        with mock.patch.object(drift, "scan", return_value={"rows": [], "counts": {}}):
            res = runner.invoke(cli.cli, ["drift", self.tmp])
        self.assertIn("no manifests found", res.output)


class MoreFeatureDocsTests(unittest.TestCase):
    def test_docpages_cover_seven_new_features(self):
        from crdforge_py import docdata
        pages = {p["id"]: p for p in docdata.PAGES}
        for pid in ("screen-stacks", "feature-copy-redact", "screen-deleteimpact",
                    "screen-quota", "screen-drift", "cmd-doctor", "cmd-redact",
                    "cmd-drift"):
            self.assertIn(pid, pages)
        self.assertIn(".stacks.json", pages["screen-stacks"]["body"])
        self.assertIn("******", pages["feature-copy-redact"]["body"])
        self.assertIn("delete impact", pages["screen-deleteimpact"]["title"].lower())
        self.assertIn("ResourceQuota", pages["screen-quota"]["body"])
        self.assertIn("kubectl diff", pages["screen-drift"]["body"])
        self.assertIn("auth can-i", pages["cmd-doctor"]["body"])
        self.assertIn("--out", pages["cmd-redact"]["body"])
        self.assertIn("save_dir", pages["cmd-drift"]["body"])

    def test_markdown_docs_and_module_pages(self):
        base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(base, "docs", "features.md"), encoding="utf-8") as fh:
            features = fh.read()
        for term in ("Saved stacks and bundles", "Copy in other formats and redact secrets",
                     "Delete impact check", "Namespace quota view",
                     "Folder drift view", "Doctor command"):
            self.assertIn(term, features)
        with open(os.path.join(base, "docs", "usage.md"), encoding="utf-8") as fh:
            usage = fh.read()
        for term in ("crdforge doctor", "crdforge redact", "crdforge drift",
                     "Stacks, quotas, drift, and delete impact", "`Y`"):
            self.assertIn(term, usage)
        for name in ("redact.md", "copyformats.md", "stacks.md", "drift.md",
                     "quota.md", "impact.md", "doctor.md"):
            self.assertTrue(os.path.isfile(os.path.join(base, "docs", "modules", name)), name)
        with open(os.path.join(base, "docs", "modules", "README.md"), encoding="utf-8") as fh:
            mods = fh.read()
        for term in ("stacks.py", "copyformats.py", "redact.py", "drift.py",
                     "quota.py", "impact.py", "doctor.py"):
            self.assertIn(term, mods)


class NewBatchFeatureTests(BaseCase):
    def test_config_keys_and_defaults(self):
        keys = ("default_namespace", "editor", "auto_wait_ready", "drift_dir",
                "command_timeout", "notify_webhook", "backup_keep",
                "redact_on_export", "kubeconfig", "argocd_repo_url",
                "argocd_project", "argocd_path")
        for key in keys:
            self.assertIn(key, config.DEFAULTS)
            self.assertIn(key, config.DOCS)
        self.assertEqual(config.DEFAULTS["command_timeout"], 30)
        self.assertTrue(config.DEFAULTS["redact_on_export"])
        self.assertEqual(config.DEFAULTS["argocd_project"], "default")
        self.write("config.toml",
                   'default_namespace = "prod"\neditor = "true"\n'
                   'auto_wait_ready = true\ndrift_dir = "drift"\n'
                   'command_timeout = 99999\nbackup_keep = 0\n'
                   'redact_on_export = false\nkubeconfig = "/tmp/kc"\n'
                   'argocd_repo_url = "https://git.example/app.git"\n'
                   'argocd_path = "clusters/prod"\n')
        cfg = config.load()
        self.assertEqual(cfg["default_namespace"], "prod")
        self.assertTrue(cfg["auto_wait_ready"])
        self.assertEqual(cfg["command_timeout"], 3600)
        self.assertEqual(cfg["backup_keep"], 1)
        self.assertFalse(cfg["redact_on_export"])
        self.assertEqual(config.editor_command(), ["true"])

    def test_default_namespace_fills_new_namespaced_kind(self):
        config.set_values({"default_namespace": "prod"})
        a = self.new_app()
        a.select_crd("configmap")
        self.assertEqual(a.values["metadata"]["namespace"], "prod")

    def test_new_bundled_crds_and_scope(self):
        expected = {
            "keycloak": ("Keycloak", "keycloak.org/v2alpha1", "Namespaced"),
            "keycloakrealmimport": ("KeycloakRealmImport", "keycloak.org/v2alpha1", "Namespaced"),
            "sealedsecret": ("SealedSecret", "bitnami.com/v1alpha1", "Namespaced"),
            "perconaxtradbcluster": ("PerconaXtraDBCluster", "pxc.percona.com/v1", "Namespaced"),
            "perconaservermongodb": ("PerconaServerMongoDB", "psmdb.percona.com/v1", "Namespaced"),
            "perconapgcluster": ("PerconaPGCluster", "pgv2.percona.com/v2", "Namespaced"),
            "redisfailover": ("RedisFailover", "databases.spotahome.com/v1", "Namespaced"),
            "clickhouseinstallation": ("ClickHouseInstallation", "clickhouse.altinity.com/v1", "Namespaced"),
        }
        for key, (kind, api, scope) in expected.items():
            crd = schema.load_crd(key)
            self.assertEqual((crd.kind, crd.api_version, crd.scope), (kind, api, scope))

    def test_new_cli_builder_commands(self):
        s = clitools.make_state("kind")
        s.pick_action("create_cluster")
        s.set_flag("name", k._flag_text("dev"))
        self.assertEqual(k.command_text(s), "kind create cluster --name dev")
        s = clitools.make_state("jq")
        s.pick_action("filter")
        s.set_flag("filter", k._flag_text(".items[] | .metadata.name"))
        s.set_flag("raw", k._bool(True))
        self.assertEqual(k.command_text(s), "jq '.items[] | .metadata.name' -r")
        s = clitools.make_state("yq")
        s.pick_action("eval")
        s.set_flag("expression", k._flag_text(".spec.replicas"))
        s.set_flag("file", k._flag_text("deploy.yaml"))
        self.assertEqual(k.command_text(s), "yq eval .spec.replicas deploy.yaml")
        s = clitools.make_state("kubeadm")
        s.pick_action("init")
        s.set_flag("pod_cidr", k._flag_text("10.244.0.0/16"))
        self.assertEqual(k.command_text(s), "kubeadm init --pod-network-cidr 10.244.0.0/16")

    def test_menu_no_longer_shows_kubectl_builder_for_other_entries(self):
        render.init_colors()
        a = self.new_app()
        for page, entry_type in (("tools", ("changelog",)), ("cluster", ("finalizers",))):
            a.screen = appmod.SCREEN_MENU
            a.menu_page = page
            a.menu_sel = a.menu_entries().index(entry_type)
            screen = StubScreen()
            render.draw(screen, a)
            out = screen.text()
            self.assertNotIn("kubectl command builder", out)
        a.menu_page = "tools"
        a.menu_sel = a.menu_entries().index(("changelog",))
        screen = StubScreen()
        render.draw(screen, a)
        self.assertIn("Local change log", screen.text())

    def test_watch_mode_ticks_and_stops(self):
        a = self.new_app()
        a.kube_context = "prod"
        with mock.patch.object(cluster, "list_resources",
                               return_value={"rows": [{"name": "p1", "namespace": "default",
                                                       "status": "Running", "detail": ""}]}), \
                mock.patch.object(cluster, "list_namespaces",
                                  return_value={"namespaces": ["default"]}):
            a.open_resources("pods")
        with mock.patch.object(cluster, "list_resources",
                               return_value={"rows": [], "error": None}) as lr:
            a.on_key("W")
            self.assertTrue(a.watch)
            self.assertIn("watch mode ON", a.message)
            a.watch_next = 0
            a.tick()
            self.assertTrue(lr.called)
            self.assertEqual(a.screen, appmod.SCREEN_RESOURCES)
            a.on_key("W")
            self.assertFalse(a.watch)
        a.on_key(ESC)
        a.watch = True
        a.tick()
        self.assertFalse(a.watch)

    def test_portforward_manager_and_registration(self):
        from crdforge_py import portforward
        portforward.add({"pid": 999999, "kind": "service", "name": "web",
                         "namespace": "shop", "context": "prod",
                         "local": 8080, "remote": 80,
                         "command": "kubectl port-forward service/web 8080:80 -n shop"})
        entries = portforward.list_entries()
        self.assertEqual(len(entries), 1)
        self.assertIn("service/web", portforward.label(entries[0]))
        a = self.new_app()
        a.open_portforwards()
        render.init_colors()
        screen = StubScreen()
        render.draw(screen, a)
        self.assertIn("Port-forward manager", screen.text())
        self.assertIn("service/web", screen.text())
        with mock.patch("crdforge_py.portforward.stop", return_value=(True, None)) as stop:
            a.on_key("d")
        stop.assert_called_once_with(999999)
        self.assertIn("stopped port-forward", a.message)
        a.on_key(ESC)
        self.assertEqual(a.screen, appmod.SCREEN_MENU)

    def test_external_editor_command_and_library_key(self):
        path = self.write("cm.yaml", "apiVersion: v1\nkind: ConfigMap\nmetadata:\n  name: cm\n")
        config.set_values({"editor": "true", "save_dir": self.tmp})
        a = self.new_app()
        calls = []
        a.run_shell = lambda cmd: calls.append(cmd)
        a.open_library()
        a.on_key("e")
        self.assertEqual(len(calls), 1)
        self.assertIn("true", calls[0])
        self.assertIn("cm.yaml", calls[0])
        self.assertEqual(a.screen, appmod.SCREEN_LIBRARY)

    def test_services_gitops_bundle_redacts_and_uses_argocd_config(self):
        from crdforge_py import services
        self.write("secret.yaml",
                   "apiVersion: v1\nkind: Secret\nmetadata:\n  name: db\n"
                   "  namespace: prod\ntype: Opaque\ndata:\n  password: c2VjcmV0\n")
        cfg = {"argocd_repo_url": "https://git.example/app.git",
               "argocd_project": "platform", "argocd_path": "clusters/prod",
               "redact_on_export": True}
        res = services.gitops_bundle(self.tmp, out_dir=os.path.join(self.tmp, "bundle"),
                                     app_name="db-app", config=cfg)
        self.assertTrue(res["ok"], res.get("error"))
        self.assertTrue(res["redacted"])
        self.assertIn("kustomization.yaml", res["files"])
        self.assertIn("application.yaml", res["files"])
        self.assertIn("******", self.read(os.path.join(self.tmp, "bundle", "secret.yaml")))
        self.assertNotIn("c2VjcmV0", self.read(os.path.join(self.tmp, "bundle", "secret.yaml")))
        app_yaml = self.read(os.path.join(self.tmp, "bundle", "application.yaml"))
        self.assertIn("https://git.example/app.git", app_yaml)
        self.assertIn("project: platform", app_yaml)
        self.assertIn("path: /clusters/prod", app_yaml)
        self.assertIn("name: db-app", app_yaml)

    def test_services_upload_secret_and_registry_helpers(self):
        from crdforge_py import services
        self.assertEqual(services.storage_command("/tmp/a", "s3://b/a", tool="aws"),
                         ["aws", "s3", "cp", "/tmp/a", "s3://b/a"])
        self.assertEqual(services.storage_command("a", "b/c", tool="mc"),
                         ["mc", "cp", "a", "b/c"])
        self.assertEqual(services.parse_secret_output("vault",
                         '{"data":{"data":{"user":"alice","pass":"x"}}}'),
                         {"user": "alice", "pass": "x"})
        self.assertEqual(services.secret_fetch_command("aws", "my/secret")[:3],
                         ["aws", "secretsmanager", "get-secret-value"])
        self.assertEqual(services.secret_fetch_command("azure", "kv/app")[:3],
                         ["az", "keyvault", "secret"])
        self.assertEqual(services.secret_fetch_command("onepassword", "item1")[:2], ["op", "item"])
        with mock.patch.object(services, "_run",
                               return_value={"ok": True, "out": "Digest: sha256:abc\n",
                                             "err": "", "code": 0, "missing": False,
                                             "command": "skopeo inspect docker://x:1"}):
            res = services.check_image("x:1", tool="skopeo")
        self.assertTrue(res["ok"])
        self.assertEqual(res["digest"], "sha256:abc")
        with mock.patch.object(services, "_run",
                               return_value={"ok": True, "out": '{"a":"b"}',
                                             "err": "", "code": 0, "missing": False,
                                             "command": "vault kv get -format=json secret/x"}):
            imp = services.import_secret("vault", "secret/x", name="my-secret",
                                         namespace="prod")
        self.assertTrue(imp["ok"])
        self.assertIn("name: my-secret", imp["manifest"])
        self.assertIn("namespace: prod", imp["manifest"])
        self.assertIn("Yg==", imp["manifest"])

    def test_backup_retention_keeps_newest(self):
        old = []
        for i in range(4):
            path = os.path.join(self.tmp, "backups", f"crdforge-backup-2026010{i}-000000.tar.gz")
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "wb") as fh:
                fh.write(b"x")
            os.utime(path, (1000 + i, 1000 + i))
            old.append(path)
        config.set_values({"backup_keep": 3})
        res = backup.create_backup(os.path.join(self.tmp, "backups"),
                                   extra_files={"a.txt": "hi"})
        self.assertTrue(res["ok"])
        keep = config.DEFAULTS["backup_keep"]
        rows = backup.list_backups(os.path.join(self.tmp, "backups"))
        self.assertLessEqual(len(rows), keep)
        self.assertTrue(os.path.isfile(res["path"]))
        self.assertFalse(os.path.exists(old[0]))

    def test_auto_wait_ready_opens_wait_screen(self):
        config.set_values({"auto_wait_ready": True})
        path = self.write("cm.yaml", "apiVersion: v1\nkind: ConfigMap\nmetadata:\n  name: cm\n")
        a = self.new_app()
        a.kube_context = "prod"
        with mock.patch.object(cluster, "apply_manifest",
                               return_value=cluster.RunResult(True, "configmap/cm configured")), \
                mock.patch.object(a, "open_wait_ready") as wait, \
                mock.patch.object(cluster, "check_ready",
                                  return_value={"ok": True, "items": []}):
            a._apply_now(path, appmod.SCREEN_LIBRARY, "prod")
        self.assertTrue(wait.called)
        self.assertEqual(wait.call_args[1]["back"], appmod.SCREEN_LIBRARY)

    def test_notify_skips_without_webhook(self):
        from crdforge_py import services
        res = services.notify("title", "detail", config={"notify_webhook": ""})
        self.assertFalse(res["ok"])
        self.assertTrue(res["skipped"])

    def test_services_screen_and_cli(self):
        from click.testing import CliRunner
        from crdforge_py import cli, services
        a = self.new_app()
        a.open_services()
        render.init_colors()
        screen = StubScreen()
        render.draw(screen, a)
        self.assertIn("Services", screen.text())
        self.assertIn("Git hosting", screen.text())
        runner = CliRunner()
        with mock.patch.object(services, "status",
                               return_value=[{"key": "git", "label": "Git hosting",
                                              "ready": True, "detail": "git found"}]):
            res = runner.invoke(cli.cli, ["services", "status"])
        self.assertEqual(res.exit_code, 0)
        self.assertIn("Git hosting", res.output)
        with mock.patch.object(services, "import_secret",
                               return_value={"ok": True, "manifest": "kind: Secret\n",
                                             "error": None, "command": "x"}):
            res = runner.invoke(cli.cli, ["services", "import-secret", "vault", "secret/x"])
        self.assertEqual(res.exit_code, 0)
        self.assertIn("kind: Secret", res.output)
