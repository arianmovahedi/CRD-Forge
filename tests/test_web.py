"""Unit tests for crdforge_py.web endpoint functions."""
from __future__ import annotations

import json
import os
import unittest
from unittest import mock

from crdforge_py import auth, cluster, config, manifestlib, web

from tests.base import BaseCase


def _json(resp):
    return json.loads(resp.body.decode("utf-8"))


class WebEndpointTests(BaseCase):
    def test_pages_endpoint(self):
        data = _json(web.api_pages())
        self.assertIn("categories", data)
        self.assertIn("pages", data)
        self.assertIn("defaultConfig", data)
        self.assertIn("configDocs", data)
        self.assertIn("line_numbers", data["configDocs"])
        self.assertTrue(data["defaultConfig"]["line_numbers"])
        self.assertIn("configPath", data)

    def test_config_endpoint(self):
        self.write("config.toml", "indent = 4\n")
        data = _json(web.api_config())
        self.assertEqual(data["config"]["indent"], 4)
        self.assertIn("indent = 4", data["toml"])
        self.assertTrue(data["path"].endswith("config.toml"))

    def test_kinds_endpoint_search(self):
        data = _json(web.api_kinds(""))
        self.assertEqual(data["total"], 381)
        self.assertTrue(data["kinds"])
        self.assertTrue(data["sections"])
        self.assertEqual(len(data["kinds"]), 80)
        self.assertEqual(len(data["sections"]), 34)
        for section in ("Cilium", "Traefik", "Istio", "Strimzi Kafka",
                        "KubeVirt", "MetalLB", "External Secrets Operator",
                        "Kubeadm", "Longhorn", "Node Configurations"):
            self.assertIn(section, data["sections"])
        pod = _json(web.api_kinds("pod"))
        self.assertTrue(any(k["key"] == "pod" for k in pod["kinds"]))
        self.assertLessEqual(len(pod["kinds"]), 80)
        kubeadm = _json(web.api_kinds("kubeadm"))
        self.assertTrue(any(k["key"] == "initconfiguration"
                            for k in kubeadm["kinds"]))
        self.assertEqual(kubeadm["total"], 381)
        self.assertEqual(kubeadm["sections"], data["sections"])
        full = _json(web.api_kinds("", full=1))
        self.assertEqual(len(full["kinds"]), 381)

    def test_schema_endpoint(self):
        data = _json(web.api_schema("cluster"))
        self.assertEqual(data["kind"], "Cluster")
        self.assertEqual(data["api_version"], "postgresql.cnpg.io/v1")
        self.assertEqual(data["root"]["kind"]["ty"], "object")
        missing = web.api_schema("nope")
        self.assertEqual(missing.status_code, 404)
        self.assertIn("error", _json(missing))

    def test_emit_endpoint(self):
        body = web.EmitBody(key="cluster", values={"metadata": {"name": "db"},
                                                    "spec": {"instances": 2}},
                            comments=False, indent=4, wrap=60)
        data = _json(web.api_emit(body))
        self.assertIn("instances: 2", data["yaml"])
        self.assertIn("    name: db", data["yaml"])
        self.assertIn("warnings", data)
        bad = web.api_emit(web.EmitBody(key="nope", values={}))
        self.assertEqual(bad.status_code, 400)

    def test_emit_restores_format_after_call(self):
        from crdforge_py import emit
        emit.set_format(2, 78)
        web.api_emit(web.EmitBody(key="cluster", values={}, indent=8, wrap=40))
        self.assertEqual((emit.INDENT, emit.WRAP), (2, 78))

    def test_render_template_endpoint(self):
        body = web.RenderBody(template="{{ .Values.x | upper }}",
                              values="x: hello\n")
        data = _json(web.api_render_template(body))
        self.assertEqual(data["output"], "HELLO")

    def test_path_endpoint(self):
        self.assertEqual(_json(web.api_path(web.PathBody(save_dir=".", name="db")))["path"], "db.yaml")
        self.assertEqual(_json(web.api_path(web.PathBody(save_dir="out", name="db")))["path"],
                         "out/db.yaml")
        self.assertEqual(web.emit_path("", ""), "KIND.yaml")

    def test_static_files_exist(self):
        self.assertTrue(web.index().path.endswith("index.html"))
        self.assertTrue(web.app_css().path.endswith("app.css"))
        self.assertTrue(web.app_js().path.endswith("app.js"))
        with open(web.editor_page().path, encoding="utf-8") as fh:
            html = fh.read()
        for needle in ("ed-ghost", "ed-ac", "help-toggle", "hamburger",
                       "/api/helm/autocomplete", "annotations", "shadow",
                       "lines-toggle", "ed-endprompt", "line_numbers",
                       "moveEndLine", "no-lines"):
            self.assertIn(needle, html.lower() if needle == "shadow" else html)

    def test_chart_api_keeps_any_template_extension(self):
        config.set_values({"save_dir": self.tmp})
        body = web.ChartSaveBody(
            path="jira-mini",
            chart="apiVersion: v2\nname: jira-mini\nversion: 0.1.0\n",
            values="replicaCount: 1\n",
            templates={"statefulset.tpl":
                       "apiVersion: apps/v1\nkind: StatefulSet\nmetadata:\n  name: jira\n"})
        saved = _json(web.api_save_chart(body))
        self.assertTrue(saved["ok"])
        read = _json(web.api_read_chart("jira-mini"))
        names = [t["path"] for t in read["templates"]]
        self.assertIn("statefulset.tpl", names)
        rendered = _json(web.api_render_chart(web.ChartRenderBody(
            chart=body.chart, values=body.values,
            templates=body.templates, tpl_files={})))
        self.assertEqual(rendered["items"][0]["kind"], "StatefulSet")
        self.assertEqual(rendered["items"][0]["name"], "jira")

    def test_section_filter_annotations_and_nav(self):
        data = _json(web.api_kinds("", section="CloudNativePG"))
        self.assertTrue(data["kinds"])
        self.assertTrue(all(k["section"] == "CloudNativePG"
                            for k in data["kinds"]))
        anns = _json(web.api_annotations())
        self.assertTrue(any(i["key"] == "argocd.argoproj.io/sync-wave"
                            for i in anns["annotations"]))
        self.assertTrue(any(i["key"] == "app.kubernetes.io/name"
                            for i in anns["labels"]))
        nav = _json(web.api_nav())
        self.assertEqual(nav["role"], "all")
        self.assertTrue(nav["sections"])
        self.assertTrue(nav["entries"]["helm"])
        self.assertIn("kubectl", nav["tools"])
        resolved = _json(web.api_schema_resolve("apps/v1", "Deployment"))
        self.assertEqual(resolved["kind"], "Deployment")
        self.assertTrue(resolved["key"])
        missing = web.api_schema_resolve("apps/v1", "StatefulSet")
        self.assertEqual(missing.status_code, 404)

    def test_helm_autocomplete_endpoint(self):
        body = web.HelmAutocompleteBody(
            template="{{ .Val", cursor=7, values="name: web\nimage:\n  tag: 1\n",
            release={"Name": "r", "Namespace": "ns"})
        data = _json(web.api_helm_autocomplete(body))
        labels = [c["label"] for c in data["candidates"]]
        self.assertTrue(data["inside"])
        self.assertEqual(data["token"], ".Val")
        self.assertIn(".Values.name", labels)
        self.assertIn(".Values.image.tag", labels)
        self.assertTrue(all(c["detail"] for c in data["candidates"]))
        open_tpl = "{{ if .Values.name }}\n  name: x\n{{ "
        fn = _json(web.api_helm_autocomplete(web.HelmAutocompleteBody(
            template=open_tpl, cursor=len(open_tpl), values="name: web\n")))
        fn_labels = [c["label"] for c in fn["candidates"]]
        self.assertIn("end", fn_labels)
        self.assertIn("else", fn_labels)
        fn2 = _json(web.api_helm_autocomplete(web.HelmAutocompleteBody(
            template="{{ if .Values.name }}\n  name: x\n{{ en",
            cursor=38, values="name: web\n")))
        self.assertIn("end", [c["label"] for c in fn2["candidates"]])
        outside = _json(web.api_helm_autocomplete(web.HelmAutocompleteBody(
            template="kind: ConfigMap\n", cursor=5)))
        self.assertFalse(outside["inside"])


class _SessionReq:
    def __init__(self, token=None):
        self.cookies = {web.SESSION_COOKIE: token} if token else {}
        self.headers = {}


class WebSectionsTests(BaseCase):
    def test_nav_lists_every_tui_section_and_respects_role(self):
        nav = _json(web.api_nav())
        for key in ("library", "import", "cluster", "resources", "events",
                    "logs", "security", "nodes", "ingress", "storage",
                    "rbac", "netpol", "finalizers", "quota", "cli",
                    "contexts", "portforwards", "history", "changelog",
                    "imagepull", "stacks", "drift", "backups", "diagram",
                    "plugins", "profiles", "services"):
            self.assertTrue(nav["entries"][key], key)
        auth.add_user("dev1", "pw", role="developer")
        req = _SessionReq(auth.create_session("dev1"))
        dnav = _json(web.api_nav(req))
        self.assertEqual(dnav["role"], "developer")
        self.assertTrue(dnav["entries"]["cli"])
        self.assertTrue(dnav["entries"]["library"])
        self.assertFalse(dnav["entries"]["cluster"])
        self.assertFalse(dnav["entries"]["backups"])
        self.assertFalse(dnav["entries"]["diagram"])
        self.assertNotIn("cilium", dnav["tools"])
        with self.assertRaises(Exception):
            web.api_cluster_overview(request=req)
        with self.assertRaises(Exception):
            web.api_imagepull_get(request=req)

    def test_library_list_versions_restore_and_delete(self):
        config.set_values({"save_dir": os.path.join(self.tmp, "manifests")})
        root = os.path.join(self.tmp, "manifests")
        os.makedirs(root)
        path = os.path.join(root, "demo.yaml")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("apiVersion: v1\nkind: ConfigMap\nmetadata:\n  name: one\n")
        listed = _json(web.api_library())
        self.assertEqual([f["path"] for f in listed["files"]], ["demo.yaml"])
        vroot = manifestlib.versions_root_for_config(config.config_path())
        self.assertTrue(manifestlib.snapshot_file(path, vroot))
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("apiVersion: v1\nkind: ConfigMap\nmetadata:\n  name: two\n")
        vers = _json(web.api_library_versions("demo.yaml"))
        self.assertEqual(len(vers["versions"]), 1)
        restored = _json(web.api_library_restore(web.LibraryRestoreBody(
            path="demo.yaml", version=vers["versions"][0]["name"])))
        self.assertTrue(restored["ok"])
        with open(path, encoding="utf-8") as fh:
            self.assertIn("name: one", fh.read())
        deleted = _json(web.api_library_delete("demo.yaml"))
        self.assertTrue(deleted["ok"])
        self.assertFalse(os.path.exists(path))

    def test_import_live_cleans_object(self):
        text = ("apiVersion: v1\nkind: Pod\nmetadata:\n  name: web\n"
                "  resourceVersion: '12'\nstatus:\n  phase: Running\n")
        res = cluster.RunResult(True, text, "")
        with mock.patch.object(web.cluster, "get_object", return_value=res) as get:
            data = _json(web.api_import_live(web.ImportLiveBody(
                kind="pod", name="web", namespace="prod")))
        get.assert_called_once()
        self.assertEqual(data["filename"], "pod-web.yaml")
        self.assertNotIn("resourceVersion", data["text"])
        self.assertNotIn("status:", data["text"])

    def test_cluster_routes_are_wired(self):
        overview = {"ok": True, "context": "ctx", "version": "v1.30",
                    "nodes": [], "pods": {}, "workloads": {}, "summary": {}}
        with mock.patch.object(web.cluster, "cluster_overview", return_value=overview) as ov:
            self.assertEqual(_json(web.api_cluster_overview(context="ctx"))["version"], "v1.30")
        self.assertEqual(ov.call_args[0][0], "ctx")
        with mock.patch.object(web.cluster, "list_resources",
                               return_value={"rows": [{"name": "web"}], "error": None}) as lr, \
             mock.patch.object(web.cluster, "list_namespaces",
                               return_value={"namespaces": ["default"]}):
            data = _json(web.api_cluster_resources(kind="pods", namespace="default"))
        self.assertEqual(data["rows"][0]["name"], "web")
        self.assertEqual(lr.call_args[0][1], "pods")
        with mock.patch.object(web.cluster, "get_events",
                               return_value={"events": [{"reason": "Started"}], "error": None}):
            self.assertEqual(_json(web.api_cluster_events())["events"][0]["reason"], "Started")
        with mock.patch.object(web.cluster, "list_pods",
                               return_value={"pods": [{"name": "web", "namespace": "default"}], "error": None}):
            self.assertEqual(_json(web.api_cluster_log_pods())["pods"][0]["name"], "web")
        logres = cluster.RunResult(True, "line one\nerror here\n", "")
        with mock.patch.object(web.cluster, "pod_logs", return_value=logres):
            logs = _json(web.api_cluster_logs(pod="web", namespace="default"))
        self.assertEqual(logs["metrics"]["errors"], 1)
        with mock.patch.object(web.cluster, "node_health",
                               return_value={"nodes": [], "certs": [], "error": None, "summary": {}}):
            self.assertTrue(_json(web.api_cluster_nodes())["ok"])
        with mock.patch.object(web.cluster, "ingress_certificates",
                               return_value={"ingresses": [], "certificates": [], "tls_secrets": []}):
            self.assertTrue(_json(web.api_cluster_ingress())["ok"])
        with mock.patch.object(web.cluster, "storage_overview",
                               return_value={"pvcs": [], "classes": [], "volumes": []}):
            self.assertTrue(_json(web.api_cluster_storage())["ok"])
        with mock.patch.object(web.cluster, "rbac_overview",
                               return_value={"bindings": [], "findings": [], "summary": {}, "error": None}):
            self.assertTrue(_json(web.api_cluster_rbac())["ok"])
        with mock.patch.object(web.cluster, "list_finalizers",
                               return_value={"rows": [{"name": "pvc1"}], "error": None, "kind": "pvc"}):
            self.assertEqual(_json(web.api_cluster_finalizers())["rows"][0]["name"], "pvc1")
        with mock.patch.object(web.cluster, "quota_overview",
                               return_value={"rows": [{"name": "q1"}], "error": None}):
            self.assertEqual(_json(web.api_cluster_quota())["rows"][0]["name"], "q1")
        with mock.patch.object(web.cluster, "list_contexts",
                               return_value={"contexts": ["ctx"], "current": "ctx", "error": None}):
            self.assertEqual(_json(web.api_contexts())["current"], "ctx")
        with self.assertRaises(Exception):
            web.api_cluster_node_action(web.NodeActionBody(name="n1", action="bad"))

    def test_security_scan_and_export(self):
        report = {"findings": [{"severity": "high", "target": "Pod/x",
                                 "message": "root", "hint": "fix", "code": "c"}],
                  "counts": {"high": 1}, "score": 80, "total": 1}
        with mock.patch.object(web.security, "scan_manifest", return_value=report):
            data = _json(web.api_cluster_security_scan(web.SecurityScanBody(
                mode="manifest", text="apiVersion: v1\nkind: Pod\n")))
        self.assertEqual(data["report"]["score"], 80)
        self.assertEqual(data["report"]["findings"][0]["severity"], "high")
        with mock.patch.object(web.report_mod, "build_report_data",
                               return_value={"ok": True}), \
             mock.patch.object(web.report_mod, "markdown", return_value="# report\n"):
            out = _json(web.api_cluster_security_export(web.SecurityExportBody(fmt="md")))
        self.assertIn("#", out["text"])
        self.assertEqual(out["filename"], "cluster-report.md")

    def test_netpol_preview_and_save(self):
        config.set_values({"save_dir": os.path.join(self.tmp, "manifests")})
        fields = _json(web.api_netpol_fields())["fields"]
        self.assertEqual(fields[0]["id"], "name")
        values = {"name": "web-deny", "namespace": "prod", "pod_selector": "app=web",
                  "policy_types": "Ingress", "allow_ingress": "pod=app=api"}
        prev = _json(web.api_netpol_preview(web.NetpolPreviewBody(values=values)))
        self.assertIn("kind: NetworkPolicy", prev["yaml"])
        saved = _json(web.api_netpol_save(web.NetpolSaveBody(values=values)))
        self.assertEqual(saved["path"], "netpol-web-deny.yaml")
        read = _json(web.api_read_manifest(path=saved["path"]))
        self.assertIn("NetworkPolicy", read["text"])

    def test_cli_tool_catalog_and_command_builder(self):
        data = _json(web.api_cli_tools())
        keys = [t["key"] for t in data["tools"]]
        self.assertIn("kubectl", keys)
        self.assertIn("cilium", keys)
        tool = _json(web.api_cli_tool("kubectl", "get"))
        self.assertEqual(tool["action"], "get")
        self.assertIn("output", [f["id"] for f in tool["flags"]])
        body = web.CliCommandBody(tool="kubectl", action="get", kind="pods",
                                  namespace="prod", flags={"output": "wide"})
        built = _json(web.api_cli_command(body))
        self.assertEqual(built["command"], "kubectl get pods -n prod -o wide")
        self.assertEqual(built["warnings"], [])
        bad = _json(web.api_cli_tool("kubectl", "nope"))
        self.assertTrue(bad["actions"])
        fake = mock.Mock(stdout="ok", stderr="", returncode=0)
        with mock.patch.object(web.subprocess, "run", return_value=fake) as run:
            ran = _json(web.api_cli_run(web.CliRunBody(
                command="kubectl get pods", context="ctx")))
        self.assertTrue(ran["ok"])
        self.assertEqual(run.call_args[0][0],
                         ["kubectl", "--context", "ctx", "get", "pods"])

    def test_history_changelog_profiles_plugins(self):
        web.api_history_add(web.HistoryAddBody(command="kubectl get pods"))
        hist = _json(web.api_history())
        self.assertEqual(hist["commands"][0], "kubectl get pods")
        web.api_history_delete("kubectl get pods")
        self.assertEqual(_json(web.api_history())["commands"], [])
        web.changelog_mod.add({"action": "apply", "summary": "ok"})
        cl = _json(web.api_changelog())
        self.assertEqual(cl["entries"][0]["summary"], "ok")
        web.api_changelog_delete(0)
        self.assertEqual(_json(web.api_changelog())["entries"], [])
        config.set_values({"indent": 4, "profile_dir": os.path.join(self.tmp, "profiles")})
        saved = _json(web.api_profiles_action(web.ProfileBody(action="save", name="work")))
        self.assertTrue(saved["ok"])
        self.assertEqual(len(_json(web.api_profiles())["profiles"]), 1)
        config.set_values({"indent": 8})
        applied = _json(web.api_profiles_action(web.ProfileBody(action="apply", name="work.yaml")))
        self.assertEqual(applied["name"], "work.yaml")
        self.assertEqual(config.get("indent"), 4)
        web.api_profiles_delete(web.ProfileDeleteBody(name="work.yaml"))
        self.assertEqual(_json(web.api_profiles())["profiles"], [])
        pdir = os.path.join(self.tmp, "plugins")
        os.makedirs(pdir)
        with open(os.path.join(pdir, "a.yaml"), "w", encoding="utf-8") as fh:
            fh.write("actions:\n  - name: hello\n    command: echo hi\n    description: test\n")
        config.set_values({"plugin_dir": pdir})
        plug = _json(web.api_plugins())
        self.assertEqual(plug["actions"][0]["name"], "hello")

    def test_stacks_imagepull_drift_and_backups(self):
        config.set_values({"save_dir": os.path.join(self.tmp, "manifests"),
                           "backup_dir": os.path.join(self.tmp, "backups")})
        root = os.path.join(self.tmp, "manifests")
        os.makedirs(root)
        self.write("manifests/app.yaml", "apiVersion: v1\nkind: ConfigMap\nmetadata:\n  name: app\n")
        created = _json(web.api_stacks_action(web.StackBody(action="create", name="stack1")))
        self.assertEqual(created["stacks"][0]["name"], "stack1")
        added = _json(web.api_stacks_action(web.StackBody(action="add", name="stack1", path="app.yaml")))
        self.assertTrue(added["stacks"][0]["items"][0]["exists"])
        res = cluster.RunResult(True, "configured", "")
        with mock.patch.object(web.cluster, "dry_run_manifest", return_value=res):
            ran = _json(web.api_stacks_run(web.StackRunBody(name="stack1", dry_run=True)))
        self.assertTrue(ran["ok"])
        web.api_stacks_action(web.StackBody(action="delete", name="stack1"))
        self.assertEqual(_json(web.api_stacks())["stacks"], [])
        img = _json(web.api_imagepull_post(web.ImagePullBody(
            images=["registry.k8s.io/pause:3.10"], mirrors=["mirror.local"], nodes=["node1"])))
        self.assertTrue(img["entries"])
        self.assertIn("pull_retag", img["script"])
        self.assertIn("node1", img["ssh_script"])
        with mock.patch.object(web.drift, "scan", return_value={"rows": [{"name": "app.yaml", "status": "in-sync"}], "counts": {"in-sync": 1}, "changed": 0}):
            drift = _json(web.api_drift())
        self.assertEqual(drift["rows"][0]["status"], "in-sync")
        created_b = _json(web.api_backups_create(web.BackupCreateBody()))
        archive = created_b["result"]["path"]
        self.assertTrue(os.path.isfile(archive))
        tested = _json(web.api_backups_test(web.BackupPathBody(path=archive)))
        self.assertTrue(tested["ok"])
        restored = _json(web.api_backups_restore(web.BackupPathBody(path=archive)))
        self.assertTrue(restored["ok"])
        web.api_backups_delete(archive)
        self.assertEqual(_json(web.api_backups())["backups"], [])

    def test_diagram_services_and_portforwards(self):
        yaml_text = ("apiVersion: apps/v1\nkind: Deployment\nmetadata:\n  name: web\n"
                     "spec:\n  template:\n    spec:\n      containers:\n"
                     "      - name: web\n        image: nginx:1\n---\n"
                     "apiVersion: v1\nkind: Service\nmetadata:\n  name: web\nspec:\n"
                     "  selector:\n    app: web\n  ports:\n  - port: 80\n")
        config.set_values({"diagram_dir": os.path.join(self.tmp, "diagrams")})
        data = _json(web.api_diagram(web.DiagramBody(text=yaml_text, context="ctx")))
        self.assertIn("Deployment", data["boxes"])
        self.assertTrue("flowchart" in data["mermaid"].lower()
                        or "graph" in data["mermaid"].lower())
        saved = _json(web.api_diagram_save(web.DiagramBody(text=yaml_text, prefix="p")))
        self.assertTrue(os.path.isfile(saved["png"]))
        img = web.api_diagram_image(name=saved["png_name"])
        self.assertTrue(str(img.path).endswith(".png"))
        with mock.patch.object(web.services, "status", return_value=[{"name": "git", "ready": True, "detail": "ok"}]), \
             mock.patch.object(web.services, "gitops_bundle", return_value={"ok": True, "directory": self.tmp, "files": ["app.yaml"], "redacted": True}):
            self.assertTrue(_json(web.api_services())["rows"])
            gitops = _json(web.api_services_gitops(web.ServiceGitopsBody()))
        self.assertTrue(gitops["ok"])
        entries = [{"pid": 42, "kind": "pod", "name": "web", "namespace": "default",
                    "local": 8080, "remote": 80, "command": "kubectl port-forward pod/web 8080:80", "alive": True}]
        with mock.patch.object(web.portforward, "list_entries", return_value=entries), \
             mock.patch.object(web.portforward, "stop", return_value=(True, None)), \
             mock.patch.object(web.portforward, "clear_dead", return_value=[]):
            self.assertEqual(_json(web.api_portforwards())["entries"][0]["pid"], 42)
            self.assertTrue(_json(web.api_portforward_stop(web.PortForwardStopBody(pid=42)))["ok"])
            self.assertEqual(_json(web.api_portforward_clear_dead())["kept"], 0)

    def test_editor_has_all_section_panels(self):
        with open(web.editor_page().path, encoding="utf-8") as fh:
            html = fh.read()
        for needle in ("view-panel", "panelLibrary", "panelImport", "panelCluster",
                       "panelResources", "panelEvents", "panelLogs", "panelSecurity",
                       "panelNodes", "panelIngress", "panelStorage", "panelRbac",
                       "panelNetpol", "panelFinalizers", "panelQuota", "panelCli",
                       "panelContexts", "panelPortforwards", "panelHistory",
                       "panelChangelog", "panelImagepull", "panelStacks",
                       "panelDrift", "panelBackups", "panelDiagram", "panelPlugins",
                       "panelProfiles", "panelServices", "\"manifest library\"",
                       "\"diagram\"", "\"backups\"", "\"services\""):
            self.assertIn(needle.lower() if needle.startswith('"') else needle,
                          html.lower() if needle.startswith('"') else html)


if __name__ == "__main__":
    unittest.main()
