"""Tests for cluster context, dashboard, logs, apply/diff, import, secrets,
node config export, undo/redo/copy/paste, and the new config keys."""
from __future__ import annotations

import base64
import os
import unittest
from unittest import mock

import yaml

from crdforge_py import app as appmod
from crdforge_py import cluster, config, helm, nodeconfig, render, schema, secret
from crdforge_py.keys import BACKSPACE, DOWN, ENTER, ESC, TAB, UP
from tests.base import BaseCase
from tests.test_render_term import StubScreen


class ClusterModuleTests(unittest.TestCase):
    def test_list_contexts_parses_names_and_current(self):
        def fake(args, timeout=25):
            if args[:3] == ["config", "get-contexts", "-o"]:
                return cluster.RunResult(True, "dev\nprod\n")
            if args == ["config", "current-context"]:
                return cluster.RunResult(True, "dev\n")
            return cluster.RunResult(False, "", "unexpected")

        with mock.patch("crdforge_py.cluster.run", side_effect=fake):
            info = cluster.list_contexts()
        self.assertEqual(info["contexts"], ["dev", "prod"])
        self.assertEqual(info["current"], "dev")
        self.assertIsNone(info["error"])

    def test_list_contexts_missing_kubectl(self):
        with mock.patch("crdforge_py.cluster.run",
                        return_value=cluster.RunResult(False, "", "kubectl missing", missing=True)):
            info = cluster.list_contexts()
        self.assertEqual(info["contexts"], [])
        self.assertTrue(info["error"])

    def test_overview_collects_namespaces_nodes_pods_usage(self):
        ns = {"items": [{"metadata": {"name": "b"}}, {"metadata": {"name": "a"}}]}
        nodes = {"items": [
            {"metadata": {"name": "n1"},
             "status": {"conditions": [{"type": "Ready", "status": "True"}],
                        "nodeInfo": {"kubeletVersion": "v1.32.0"}}},
            {"metadata": {"name": "n2"},
             "status": {"conditions": [{"type": "Ready", "status": "False"}]}},
        ]}
        pods = {"items": [
            {"status": {"phase": "Running"}}, {"status": {"phase": "Running"}},
            {"status": {"phase": "Pending"}}, {"status": {"phase": "Failed"}},
        ]}

        def fake(args, timeout=25):
            if args[0] == "version":
                return cluster.RunResult(True, '{"serverVersion": {"gitVersion": "v1.32.1"}}')
            if args[:2] == ["get", "namespaces"]:
                return cluster.RunResult(True, __import__("json").dumps(ns))
            if args[:2] == ["get", "nodes"]:
                return cluster.RunResult(True, __import__("json").dumps(nodes))
            if args[:2] == ["get", "pods"]:
                return cluster.RunResult(True, __import__("json").dumps(pods))
            if args[:2] == ["top", "nodes"]:
                return cluster.RunResult(True, "n1 250m 20% 1Gi 10%\n")
            return cluster.RunResult(True, "{}")

        with mock.patch("crdforge_py.cluster.run", side_effect=fake):
            data = cluster.cluster_overview("prod")
        self.assertTrue(data["ok"])
        self.assertEqual(data["context"], "prod")
        self.assertEqual(data["version"], "v1.32.1")
        self.assertEqual(data["namespaces"], ["a", "b"])
        self.assertEqual(data["namespace_count"], 2)
        self.assertEqual(data["node_count"], 2)
        self.assertEqual(data["ready_nodes"], 1)
        self.assertEqual(data["pods"]["total"], 4)
        self.assertEqual(data["pods"]["running"], 2)
        self.assertEqual(data["pods"]["pending"], 1)
        self.assertEqual(data["pods"]["failed"], 1)
        self.assertTrue(data["usage_available"])
        self.assertIn("n1", data["usage"][0])

    def test_overview_handles_missing_kubectl(self):
        with mock.patch("crdforge_py.cluster.run",
                        return_value=cluster.RunResult(False, "", "kubectl missing", missing=True)):
            data = cluster.cluster_overview(None)
        self.assertFalse(data["ok"])
        self.assertIn("kubectl missing", data["error"])

    def test_pod_listing_and_logs(self):
        pods = {"items": [{
            "metadata": {"name": "web-0", "namespace": "shop"},
            "status": {"phase": "Running", "containerStatuses": [
                {"name": "web", "restartCount": 2}]},
            "spec": {"nodeName": "n1"},
        }]}
        calls = []

        def fake(args, timeout=25):
            calls.append(args)
            if args[:2] == ["get", "pods"]:
                return cluster.RunResult(True, __import__("json").dumps(pods))
            if args[:1] == ["logs"]:
                return cluster.RunResult(True, "hello\nworld\n")
            return cluster.RunResult(False, "", "nope")

        with mock.patch("crdforge_py.cluster.run", side_effect=fake):
            res = cluster.list_pods("prod")
            self.assertEqual(res["pods"][0]["name"], "web-0")
            self.assertEqual(res["pods"][0]["restarts"], 2)
            self.assertEqual(res["pods"][0]["containers"], ["web"])
            logs = cluster.pod_logs("prod", "shop", "web-0", tail=50, container="web")
        self.assertTrue(logs.ok)
        self.assertIn("logs", calls[-1])
        self.assertIn("--context", calls[-1])
        self.assertEqual(calls[-1][calls[-1].index("--context") + 1], "prod")
        self.assertIn("--tail", calls[-1])

    def test_apply_and_diff_and_helm(self):
        with mock.patch("crdforge_py.cluster.run",
                        return_value=cluster.RunResult(True, "ok", "", 0)) as run:
            res = cluster.apply_manifest("prod", "/tmp/a.yaml")
        self.assertTrue(res.ok)
        self.assertEqual(run.call_args[0][0], ["apply", "-f", "/tmp/a.yaml", "--context", "prod"])
        with mock.patch("crdforge_py.cluster.run",
                        return_value=cluster.RunResult(False, "--- a\n+++ b\n", "", 1)):
            res = cluster.diff_manifest("dev", "/tmp/a.yaml")
        self.assertTrue(res.ok)
        self.assertIn("+++ b", res.out)
        with mock.patch("crdforge_py.cluster._run",
                        return_value=cluster.RunResult(True, "Release upgraded", "", 0)) as hrun:
            res = cluster.helm_apply("prod", "web", "/tmp/chart", "shop")
        self.assertTrue(res.ok)
        self.assertEqual(hrun.call_args[0][0], "helm")
        self.assertEqual(hrun.call_args[0][1],
                         ["upgrade", "--install", "web", "/tmp/chart",
                          "--kube-context", "prod", "-n", "shop", "--create-namespace"])


class SecretTests(unittest.TestCase):
    def test_encode_value_and_file(self):
        import tempfile
        with tempfile.NamedTemporaryFile(delete=False) as fh:
            fh.write(b"raw-bytes")
            path = fh.name
        try:
            entries = secret.encode_entries(
                f"# comment\npassword=s3cret\ncert=@{path}\n")
        finally:
            os.unlink(path)
        self.assertEqual(base64.b64decode(entries["password"]).decode(), "s3cret")
        self.assertEqual(base64.b64decode(entries["cert"]), b"raw-bytes")

    def test_encode_errors(self):
        with self.assertRaises(secret.SecretError):
            secret.encode_entries("no-equals")
        with self.assertRaises(secret.SecretError):
            secret.encode_entries("=value")
        with self.assertRaises(secret.SecretError):
            secret.encode_entries("")
        with self.assertRaises(secret.SecretError):
            secret.encode_entries("key=@/no/such/file")

    def test_merge_keeps_existing_data(self):
        values = {"data": {"old": "eA=="}}
        secret.merge_into_secret(values, {"new": "eQ=="})
        self.assertEqual(values["data"], {"old": "eA==", "new": "eQ=="})


class NodeConfigTests(unittest.TestCase):
    def test_containerd_toml(self):
        text = nodeconfig.export_text("containerdconfiguration", {
            "version": 2, "root": "/var/lib/containerd",
            "grpc": {"address": "/run/containerd/containerd.sock"},
            "sandbox_image": "registry.k8s.io/pause:3.10",
            "cgroup_driver": "systemd",
            "max_concurrent_downloads": 5,
            "plugins": {"io.containerd.cri.v1.runtime": {"enable_selinux": False}},
            "metadata": {"name": "should-not-export"},
        })
        self.assertIn("version = 2", text)
        self.assertIn('root = "/var/lib/containerd"', text)
        self.assertIn("[grpc]", text)
        self.assertIn('address = "/run/containerd/containerd.sock"', text)
        self.assertIn('[plugins."io.containerd.grpc.v1.cri"]', text)
        self.assertIn('sandbox_image = "registry.k8s.io/pause:3.10"', text)
        self.assertIn("SystemdCgroup = true", text)
        self.assertIn('[plugins."io.containerd.cri.v1.runtime"]', text)
        self.assertIn("enable_selinux = false", text)
        self.assertNotIn("should-not-export", text)

    def test_native_exports_for_other_node_kinds(self):
        cni = nodeconfig.export_text("cniconfiguration", {
            "cniVersion": "1.0.0", "name": "pod-network",
            "plugins": [{"type": "bridge", "bridge": "cni0"}]})
        self.assertEqual(__import__("json").loads(cni)["plugins"][0]["type"], "bridge")
        sysctl = nodeconfig.export_text("sysctlparameters", {
            "net.ipv4.ip_forward": "1", "net.bridge.bridge-nf-call-iptables": "1"})
        self.assertIn("net.ipv4.ip_forward = 1", sysctl)
        mods = nodeconfig.export_text("kernelmodules", {
            "modules": [{"name": "overlay"}, {"name": "br_netfilter"}]})
        self.assertIn("overlay", mods)
        self.assertIn("br_netfilter", mods)
        unit = nodeconfig.export_text("systemdunit", {
            "description": "kubelet", "exec_start": "/usr/bin/kubelet",
            "restart": "always", "wanted_by": ["multi-user.target"]})
        self.assertIn("[Unit]", unit)
        self.assertIn("ExecStart=/usr/bin/kubelet", unit)
        self.assertIn("Restart=always", unit)
        hap = nodeconfig.export_text("haproxyconfiguration", {
            "mode": "tcp", "frontend_bind": "0.0.0.0:6443",
            "backend_servers": ["10.0.0.11", "10.0.0.12"], "backend_port": 6443})
        self.assertIn("frontend kubernetes-apiserver", hap)
        self.assertIn("server node1 10.0.0.11:6443 check", hap)
        chrony = nodeconfig.export_text("chronyconfiguration", {
            "servers": ["time.cloudflare.com"], "iburst": True})
        self.assertIn("server time.cloudflare.com iburst", chrony)
        self.assertIsNone(nodeconfig.export_text("cluster", {}))
        self.assertEqual(nodeconfig.suggested_filename("containerdconfiguration"),
                         "containerd.toml")
        self.assertEqual(nodeconfig.suggested_filename("systemdunit", {"metadata": {"name": "kubelet"}}),
                         "kubelet.service")


class NewConfigTests(BaseCase):
    def test_new_keys_have_defaults_and_round_trip(self):
        for key in ("kube_context", "helm_namespace", "log_tail"):
            self.assertIn(key, config.DEFAULTS)
            self.assertIn(key, config.DOCS)
        self.assertEqual(config.DEFAULTS["log_tail"], 200)
        self.assertEqual(config.DEFAULTS["kube_context"], "")
        self.write("config.toml",
                   'kube_context = "prod"\nhelm_namespace = "apps"\nlog_tail = 99999\n')
        cfg = config.load()
        self.assertEqual(cfg["kube_context"], "prod")
        self.assertEqual(cfg["helm_namespace"], "apps")
        self.assertEqual(cfg["log_tail"], 5000)
        text = config.dump({"log_tail": 50})
        self.assertIn("log_tail = 50", text)
        self.assertIn("kube_context", text)


class AppFeatureTests(BaseCase):
    def test_menu_context_selector_sets_context(self):
        a = self.new_app()
        info = {"contexts": ["dev", "prod"], "current": "dev", "error": None}
        with mock.patch.object(cluster, "list_contexts", return_value=info):
            a.on_key("x")
        self.assertEqual(a.screen, appmod.SCREEN_CONTEXTS)
        self.assertEqual(a.context_options(), ["", "dev", "prod"])
        a.on_key(DOWN)
        a.on_key(DOWN)
        a.on_key(ENTER)
        self.assertEqual(a.kube_context, "prod")
        self.assertEqual(a.screen, appmod.SCREEN_MENU)
        self.assertEqual(a.context_label(), "prod")
        # menu entry opens it too (Tools group -> Cluster contexts)
        self.assertEqual(a.menu_page, "tools")
        self.assertEqual(a.menu_sel, 1)
        with mock.patch.object(cluster, "list_contexts", return_value=info):
            a.on_key(ENTER)
        self.assertEqual(a.screen, appmod.SCREEN_CONTEXTS)
        a.on_key(UP)
        a.on_key(UP)
        a.on_key(ENTER)
        self.assertEqual(a.kube_context, "")

    def test_config_kube_context_is_initial_selection(self):
        self.write("config.toml", 'kube_context = "prod"\n')
        a = self.new_app()
        self.assertEqual(a.kube_context, "prod")

    def test_cluster_dashboard_and_log_reader_flow(self):
        a = self.new_app()
        data = {
            "ok": True, "error": None, "context": "prod", "version": "v1.32.1",
            "namespaces": ["default", "shop"], "namespace_count": 2,
            "nodes": [{"name": "n1", "ready": True, "kubelet": "v1.32.1", "os": ""}],
            "node_count": 1, "ready_nodes": 1,
            "pods": {"total": 3, "running": 2, "pending": 1, "failed": 0,
                     "succeeded": 0, "other": 0},
            "usage": ["n1  cpu 250m  mem 1Gi"], "usage_available": True,
            "usage_error": None,
        }
        with mock.patch.object(cluster, "list_contexts",
                               return_value={"contexts": ["prod"], "current": "prod", "error": None}), \
                mock.patch.object(cluster, "cluster_overview", return_value=data) as ov:
            a.open_cluster()
        self.assertEqual(a.screen, appmod.SCREEN_CLUSTER)
        ov.assert_called_once()
        pods = {"pods": [{"name": "web-0", "namespace": "shop", "phase": "Running",
                          "restarts": 0, "node": "n1", "containers": ["web"]}],
                "error": None}
        with mock.patch.object(cluster, "list_pods", return_value=pods), \
                mock.patch.object(cluster, "pod_logs",
                                  return_value=cluster.RunResult(True, "line1\nline2\n")):
            a.on_key("l")
            self.assertEqual(a.screen, appmod.SCREEN_LOGS)
            a.on_key(ENTER)
        self.assertEqual(a.logs_state["view"], "view")
        self.assertEqual(a.logs_state["text"], "line1\nline2\n")
        a.on_key(DOWN)
        self.assertEqual(a.logs_state["scroll"], 1)
        a.on_key(ESC)
        self.assertEqual(a.logs_state["view"], "list")
        a.on_key(ESC)
        self.assertEqual(a.screen, appmod.SCREEN_CLUSTER)
        a.on_key(ESC)
        self.assertEqual(a.screen, appmod.SCREEN_MENU)

    def test_log_reader_from_menu(self):
        a = self.new_app()
        with mock.patch.object(cluster, "list_pods", return_value={"pods": [], "error": None}):
            a.on_key("l")
        self.assertEqual(a.screen, appmod.SCREEN_LOGS)
        a.on_key(ESC)
        self.assertEqual(a.screen, appmod.SCREEN_MENU)

    def test_generate_apply_saves_file_and_uses_context(self):
        a = self.new_app()
        a.kube_context = "prod"
        a.select_crd("configmap")
        a.values = {"metadata": {"name": "cm"}}
        a.open_generate()
        target = os.path.join(self.tmp, "cm.yaml")
        a.gen.path_input = target
        a.gen.cursor = len(target)
        res = cluster.RunResult(True, "configmap/cm configured\n")
        with mock.patch.object(cluster, "dry_run_manifest",
                               return_value=cluster.RunResult(True, "configmap/cm configured (dry run)\n")) as dry, \
                mock.patch.object(cluster, "apply_manifest", return_value=res) as apply:
            a.on_key("A")
            self.assertEqual(a.screen, appmod.SCREEN_DONE)
            dry.assert_called_once_with("prod", target)
            apply.assert_not_called()
            self.assertEqual(a.done_result["action"], "dryrun")
            self.assertIn("dry-run passed", a.done_result["title"])
            a.on_key("A")
        self.assertEqual(a.screen, appmod.SCREEN_DONE)
        self.assertTrue(os.path.exists(target))
        doc = yaml.safe_load(self.read(target))
        self.assertEqual(doc["metadata"]["name"], "cm")
        apply.assert_called_once_with("prod", target)
        self.assertTrue(a.done_result["ok"])
        self.assertIn("Applied", a.done_result["title"])
        self.assertIn("configured", a.done_result["output"])
        a.on_key("r")
        self.assertEqual(a.screen, appmod.SCREEN_BROWSER)

    def test_generate_diff_shows_output(self):
        a = self.new_app()
        a.select_crd("configmap")
        a.values = {"metadata": {"name": "cm"}}
        a.open_generate()
        target = os.path.join(self.tmp, "cm.yaml")
        a.gen.path_input = target
        a.gen.cursor = len(target)
        res = cluster.RunResult(True, "--- a/cm\n+++ b/cm\n-name: old\n+name: cm\n")
        with mock.patch.object(cluster, "diff_manifest", return_value=res) as diff:
            a.on_key("D")
        self.assertEqual(a.screen, appmod.SCREEN_DONE)
        self.assertEqual(diff.call_args[0][0], None)
        self.assertIn("changes found", a.done_result["title"])
        self.assertIn("+name: cm", a.done_result["output"])
        self.assertTrue(os.path.exists(target))

    def test_generate_typing_letters_does_not_trigger_apply(self):
        a = self.new_app()
        a.select_crd("configmap")
        a.values = {"metadata": {"name": "cm"}}
        a.open_generate()
        a.gen.path_input = ""
        a.gen.cursor = 0
        with mock.patch.object(cluster, "apply_manifest") as apply, \
                mock.patch.object(cluster, "diff_manifest") as diff:
            for ch in "a.dat.yaml":
                a.on_key(ch)
        self.assertEqual(a.gen.path_input, "a.dat.yaml")
        apply.assert_not_called()
        diff.assert_not_called()

    def test_apply_failure_shows_error_result(self):
        a = self.new_app()
        a.select_crd("configmap")
        a.values = {"metadata": {"name": "cm"}}
        a.open_generate()
        target = os.path.join(self.tmp, "cm.yaml")
        a.gen.path_input = target
        a.gen.cursor = len(target)
        res = cluster.RunResult(False, "", "forbidden: user cannot apply")
        with mock.patch.object(cluster, "dry_run_manifest",
                               return_value=cluster.RunResult(True, "ok\n")), \
                mock.patch.object(cluster, "apply_manifest", return_value=res):
            a.on_key("A")
            a.on_key("A")
        self.assertEqual(a.screen, appmod.SCREEN_DONE)
        self.assertFalse(a.done_result["ok"])
        self.assertIn("forbidden", a.done_result["output"])
        self.assertTrue(os.path.exists(target))

    def test_node_config_generate_exports_and_saves_native_file(self):
        a = self.new_app()
        a.select_crd("containerdconfiguration")
        a.values = {"version": 2, "root": "/var/lib/containerd",
                    "grpc": {"address": "/run/containerd/containerd.sock"},
                    "cgroup_driver": "systemd"}
        self.assertEqual(os.path.basename(a.default_manifest_path()), "containerd.toml")
        a.open_generate()
        self.assertTrue(getattr(a.gen, "node_export", False))
        self.assertIn("version = 2", a.gen.preview)
        self.assertIn("SystemdCgroup = true", a.gen.preview)
        target = os.path.join(self.tmp, "containerd.toml")
        a.gen.path_input = target
        a.gen.cursor = len(target)
        with mock.patch.object(cluster, "apply_manifest") as apply:
            a.on_key("A")
        apply.assert_not_called()
        self.assertEqual(a.screen, appmod.SCREEN_GENERATE)
        a.on_key(ENTER)
        self.assertEqual(a.screen, appmod.SCREEN_DONE)
        self.assertEqual(self.read(target), a.gen.preview)

    def test_helm_apply_writes_chart_and_calls_helm(self):
        a = self.new_app()
        chart = os.path.join(self.tmp, "chart")
        a.helm_dir = chart
        a.open_helm()
        a.helm_release["Name"] = "web"
        a.helm_release["Namespace"] = "shop"
        a.kube_context = "prod"
        with mock.patch.object(cluster, "helm_apply",
                               return_value=cluster.RunResult(True, "Release upgraded\n")) as hap:
            a.on_key("A")
            self.assertEqual(a.done_result["action"], "helm-dryrun")
            hap.assert_called_once_with("prod", "web", chart, "shop", dry_run=True)
            a.on_key("A")
        self.assertEqual(a.screen, appmod.SCREEN_DONE)
        self.assertTrue(os.path.isdir(chart))
        self.assertTrue(os.path.exists(os.path.join(chart, "Chart.yaml")))
        hap.assert_called_with("prod", "web", chart, "shop")
        self.assertTrue(a.done_result["ok"])
        self.assertIn("web", a.done_result["title"])
        a.on_key("r")
        self.assertEqual(a.screen, appmod.SCREEN_HELM)

    def test_import_live_object(self):
        a = self.new_app()
        a.kube_context = "prod"
        raw = ("apiVersion: v1\nkind: ConfigMap\nmetadata:\n  name: app\n"
               "  namespace: shop\n  resourceVersion: '42'\n  uid: abc\n"
               "  creationTimestamp: '2026-01-01'\ndata:\n  mode: prod\n"
               "status:\n  phase: Ready\n")
        with mock.patch.object(cluster, "get_object",
                               return_value=cluster.RunResult(True, raw)) as get:
            a.on_key("i")
            self.assertIsNotNone(a.modal)
            for ch in "configmap app -n shop":
                a.on_key(ch)
            a.on_key(ENTER)
        get.assert_called_once_with("prod", "configmap", "app", "shop")
        self.assertEqual(a.screen, appmod.SCREEN_BROWSER)
        self.assertEqual(a.crd.kind, "ConfigMap")
        self.assertEqual(a.values["metadata"]["name"], "app")
        self.assertNotIn("resourceVersion", a.values["metadata"])
        self.assertNotIn("uid", a.values["metadata"])
        self.assertNotIn("status", a.values)
        self.assertEqual(a.values["data"]["mode"], "prod")

    def test_import_live_object_failure_keeps_modal(self):
        a = self.new_app()
        with mock.patch.object(cluster, "get_object",
                               return_value=cluster.RunResult(False, "", "NotFound")):
            a.open_import_prompt()
            a.modal.input = "configmap nope"
            a.modal.cursor = len(a.modal.input)
            a.on_key(ENTER)
        self.assertIsNotNone(a.modal)
        self.assertIn("NotFound", a.modal.error)
        a.on_key(ESC)
        self.assertIsNone(a.modal)

    def test_import_invalid_command(self):
        a = self.new_app()
        a.open_import_prompt()
        a.on_key(ENTER)
        self.assertIn("kind and a name", a.modal.error)
        a.on_key(ESC)

    def test_secret_helper_adds_base64_data(self):
        a = self.new_app()
        a.select_crd("secret")
        a.values = {"metadata": {"name": "creds"}, "data": {"old": "eA=="}}
        a.on_key("k")
        self.assertIsNotNone(a.modal)
        for ch in "password=s3cret":
            a.on_key(ch)
        a.on_key(TAB)
        self.assertIsNone(a.modal)
        self.assertEqual(base64.b64decode(a.values["data"]["password"]).decode(), "s3cret")
        self.assertEqual(a.values["data"]["old"], "eA==")
        self.assertEqual(a.crd.kind, "Secret")

    def test_secret_helper_bad_input_keeps_modal(self):
        a = self.new_app()
        a.select_crd("secret")
        a.on_key("k")
        for ch in "oops":
            a.on_key(ch)
        a.on_key(TAB)
        self.assertIsNotNone(a.modal)
        self.assertIn("key=value", a.modal.error)
        a.on_key(ESC)
        self.assertIsNone(a.modal)

    def test_undo_redo_values(self):
        a = self.new_app()
        a.select_crd("cluster")
        a.set_value(["metadata", "name"], "db")
        a.set_value(["spec", "instances"], 3)
        self.assertEqual(a.values["spec"]["instances"], 3)
        a.on_key("u")
        self.assertNotIn("instances", a.values.get("spec", {}))
        a.on_key("u")
        self.assertNotIn("name", a.values.get("metadata", {}))
        a.on_key("u")
        self.assertEqual(a.message, "nothing to undo")
        a.on_key("U")
        self.assertEqual(a.values["metadata"]["name"], "db")
        a.on_key("U")
        self.assertEqual(a.values["spec"]["instances"], 3)
        a.on_key("U")
        self.assertIn("nothing to redo", a.message)

    def test_copy_paste_array_subtree(self):
        a = self.new_app()
        a.select_crd("ingress")
        a.values = {"metadata": {"name": "web"},
                    "spec": {"rules": [
                        {"host": "a.example.com",
                         "http": {"paths": [{"path": "/a"}]}},
                        {"host": "b.example.com",
                         "http": {"paths": [{"path": "/b"}]}}]}}
        a.expanded = {"", "metadata", "spec", "spec.rules"}
        a.rebuild_rows()
        self.select_row(a, ["spec", "rules", 1])
        a.on_key("y")
        self.assertIsNotNone(a.tree_clip)
        a.on_key("p")
        rules = a.values["spec"]["rules"]
        self.assertEqual(len(rules), 3)
        self.assertEqual(rules[2], rules[1])
        rules[2]["host"] = "changed"
        self.assertEqual(rules[1]["host"], "b.example.com")
        # copy nested item inside an object
        self.select_row(a, ["spec", "rules", 0])
        a.on_key("y")
        a.on_key("p")
        self.assertEqual(len(a.values["spec"]["rules"]), 4)
        # undo one paste brings it back to 3
        a.on_key("u")
        self.assertEqual(len(a.values["spec"]["rules"]), 3)
        a.on_key("U")
        self.assertEqual(len(a.values["spec"]["rules"]), 4)

    def test_copy_list_row_and_paste_into_empty_array(self):
        a = self.new_app()
        a.select_crd("ingress")
        a.values = {"spec": {"rules": [{"host": "a"}, {"host": "b"}]}}
        a.expanded = {"", "spec", "spec.rules"}
        a.rebuild_rows()
        self.select_row(a, ["spec", "rules"])
        a.on_key("y")
        self.assertEqual(a.tree_clip["kind"], "list")
        a.values["spec"]["rules"] = []
        a.rebuild_rows()
        self.select_row(a, ["spec", "rules"])
        a.on_key("p")
        self.assertEqual([r["host"] for r in a.values["spec"]["rules"]], ["a", "b"])
        self.assertIn("pasted 2", a.message)

    def test_copy_paste_without_selection_or_clip(self):
        a = self.new_app()
        a.select_crd("configmap")
        a.expanded.add("metadata")
        a.rebuild_rows()
        self.select_row(a, ["metadata", "name"])
        a.on_key("y")
        self.assertIn("select an array", a.message)
        a.on_key("p")
        self.assertIn("clipboard is empty", a.message)

    def test_kubectl_run_uses_selected_context(self):
        a = self.new_app()
        a.kube_context = "prod"
        a.open_kubectl()
        k = a.kubectl
        self.assertEqual(k.context, "prod")
        k.pick_action("get")
        k.kind = "pods"
        k.enter_stage("review")
        ran = []
        a.run_shell = lambda cmd: ran.append(cmd)
        a.on_key("r")
        self.assertEqual(ran, ["kubectl --context prod get pods"])

    def test_render_new_screens(self):
        render.init_colors()
        screen = StubScreen()
        a = self.new_app()
        info = {"contexts": ["dev", "prod"], "current": "dev", "error": None}
        with mock.patch.object(cluster, "list_contexts", return_value=info):
            a.open_contexts()
        render.draw(screen, a)
        out = screen.text()
        self.assertIn("Cluster contexts", out)
        self.assertIn("prod", out)

        screen = StubScreen()
        a.kube_context = "prod"
        a.cluster_data = {
            "ok": True, "error": None, "context": "prod", "version": "v1.32.1",
            "namespaces": ["default"], "namespace_count": 1,
            "nodes": [{"name": "n1", "ready": True, "kubelet": "v1.32.1"}],
            "node_count": 1, "ready_nodes": 1,
            "pods": {"total": 2, "running": 2, "pending": 0, "failed": 0,
                     "succeeded": 0, "other": 0},
            "usage": ["n1  cpu 250m  mem 1Gi"], "usage_available": True,
            "usage_error": None,
        }
        a.screen = appmod.SCREEN_CLUSTER
        render.draw(screen, a)
        out = screen.text()
        self.assertIn("Cluster dashboard", out)
        self.assertIn("v1.32.1", out)
        self.assertIn("Namespaces: 1", out)
        self.assertIn("cpu 250m", out)

        screen = StubScreen()
        a.logs_state = {"pods": [{"name": "web-0", "namespace": "shop",
                                  "phase": "Running", "restarts": 0}],
                        "sel": 0, "text": "", "scroll": 0, "pod": None,
                        "error": None, "view": "list"}
        a.screen = appmod.SCREEN_LOGS
        render.draw(screen, a)
        self.assertIn("web-0", screen.text())
        a.logs_state.update({"view": "view", "pod": a.logs_state["pods"][0],
                             "text": "hello log\n"})
        screen = StubScreen()
        render.draw(screen, a)
        self.assertIn("hello log", screen.text())

        screen = StubScreen()
        a.helm_mode = False
        a.done_result = {"title": "✓ Applied to prod", "path": "/tmp/a.yaml",
                         "output": "--- a\n+++ b\n-x\n+y", "ok": True}
        a.done_scroll = 0
        a.screen = appmod.SCREEN_DONE
        render.draw(screen, a)
        out = screen.text()
        self.assertIn("Applied to prod", out)
        self.assertIn("+++ b", out)


if __name__ == "__main__":
    unittest.main()
