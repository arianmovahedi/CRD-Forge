"""Unit tests for crdforge_py.app: browser, modals, generate, Helm, and autocomplete."""
from __future__ import annotations

import os
import unittest

import yaml

from crdforge_py import app as appmod
from crdforge_py import emit, helm, schema
from crdforge_py.editors import EditKind, EnumModal, ListModal, TextModal
from crdforge_py.keys import (CTRL_C, CTRL_S, DOWN, ENTER, ESC, LEFT, RIGHT,
                              TAB, UP)

from tests.base import BaseCase


class AppBasicsTests(BaseCase):
    def test_initial_state(self):
        a = self.new_app()
        self.assertEqual(a.screen, appmod.SCREEN_MENU)
        self.assertIsNone(a.crd)
        self.assertFalse(a.helm_mode)
        self.assertIn("Name", a.helm_release)

    def test_menu_entries_and_navigation(self):
        a = self.new_app()
        entries = a.menu_entries()
        self.assertEqual(entries, [("group", "manifests"), ("group", "cluster"),
                                   ("group", "tools"), ("group", "system")])
        a.on_key(ENTER)
        self.assertEqual(a.menu_page, "manifests")
        self.assertEqual(a.menu_entries(), [("area", "crds"), ("helm",),
                                            ("library",), ("import",)])
        a.on_key(ESC)
        self.assertEqual(a.menu_page, "root")
        a.on_key("/")
        for ch in "cluster":
            a.on_key(ch)
        self.assertTrue(any(e[0] == "kind" for e in a.menu_entries()))
        a.on_key(ESC)
        self.assertIsNone(a.menu_search)
        a.on_key("q")
        self.assertTrue(a.quit)

    def test_menu_enter_opens_section_kind_tools(self):
        a = self.new_app()
        a.on_key(ENTER)  # Manifests group
        self.assertEqual(a.menu_page, "manifests")
        a.on_key(ENTER)  # CRDs area
        self.assertEqual(a.menu_page, "crds")
        self.assertEqual(len(a.menu_entries()), len(schema.sections()))
        a.on_key(ENTER)  # first ecosystem
        self.assertEqual(a.menu_page, "section")
        self.assertIsNotNone(a.menu_section)
        self.assertTrue(all(e[0] == "kind" for e in a.menu_entries()))
        a.on_key(ENTER)
        self.assertEqual(a.screen, appmod.SCREEN_BROWSER)
        self.assertIsNotNone(a.crd)
        a = self.new_app()
        a.on_key(ENTER)  # Manifests
        a.menu_sel = 1
        a.on_key(ENTER)
        self.assertEqual(a.screen, appmod.SCREEN_HELM)

    def test_menu_escape_hierarchy_and_cli_area(self):
        a = self.new_app()
        a.on_key(ENTER)  # Manifests group
        a.on_key(ENTER)  # CRDs page
        a.on_key(ENTER)  # first section
        a.on_key(ESC)
        self.assertEqual(a.menu_page, "crds")
        self.assertIsNone(a.menu_section)
        self.assertEqual(a.menu_sel, 0)
        a.on_key(ESC)
        self.assertEqual(a.menu_page, "manifests")
        self.assertEqual(a.menu_sel, 0)
        a.on_key(ESC)
        self.assertEqual(a.menu_page, "root")
        a.on_key(UP)  # wraps to the last root group (System)
        self.assertEqual(a.menu_sel, 3)
        a.on_key(DOWN)  # wraps back to Manifests
        self.assertEqual(a.menu_sel, 0)
        a.menu_sel = 2  # Tools group
        a.on_key(ENTER)
        self.assertEqual(a.menu_page, "tools")
        a.menu_sel = 0
        a.on_key(ENTER)  # CLI Tools
        self.assertEqual(a.menu_page, "cli")
        from crdforge_py import clitools
        self.assertEqual([e[0] for e in a.menu_entries()], ["tool"] * len(clitools.TOOL_KEYS))
        a.on_key(ESC)
        self.assertEqual(a.menu_page, "tools")
        self.assertEqual(a.menu_sel, 0)
        a.on_key(ESC)
        self.assertEqual(a.menu_page, "root")
        self.assertEqual(a.menu_sel, 2)
        a.on_key(ESC)
        self.assertTrue(a.quit)

    def test_menu_search_covers_kinds_tools_and_areas(self):
        a = self.new_app()
        a.on_key("/")
        for ch in "cilium":
            a.on_key(ch)
        entries = a.menu_entries()
        keys = {schema.BUNDLED[e[1]].key for e in entries if e[0] == "kind"}
        self.assertIn("ciliumpodippool", keys)
        self.assertIn(("tool", "cilium"), entries)
        a.on_key(ESC)
        a.on_key("/")
        for ch in "helm":
            a.on_key(ch)
        self.assertIn(("helm",), a.menu_entries())
        a.on_key(ESC)
        a.on_key("/")
        for ch in "ecosystem":
            a.on_key(ch)
        self.assertIn(("area", "crds"), a.menu_entries())
        a.on_key(ESC)
        # Search inside a section only returns kinds from that section.
        names = [n for n, _items in schema.sections()]
        a.menu_page = "section"
        a.menu_section = names.index("Kubeadm")
        a.on_key("/")
        for ch in "initconfig":
            a.on_key(ch)
        entries = a.menu_entries()
        self.assertEqual(len(entries), 1)
        self.assertEqual(schema.BUNDLED[entries[0][1]].key, "initconfiguration")
        a.on_key(ESC)
        self.assertEqual(len(a.menu_entries()), 9)

    def test_menu_search_enter_unknown(self):
        a = self.new_app()
        a.on_key("/")
        for ch in "zzzzz":
            a.on_key(ch)
        a.on_key(ENTER)
        self.assertEqual(a.screen, appmod.SCREEN_MENU)
        self.assertIsNone(a.crd)

    def test_select_crd_and_rows(self):
        a = self.new_app()
        a.select_crd("cluster")
        self.assertEqual(a.screen, appmod.SCREEN_BROWSER)
        labels = [r.label for r in a.rows]
        self.assertEqual(labels[:2], ["metadata", "spec"])
        self.assertIn("kind: Cluster", a.render_text)
        a.expanded.add("metadata")
        a.rebuild_rows()
        self.assertIn("name", [r.label for r in a.rows])

    def test_set_remove_prune(self):
        a = self.new_app()
        a.select_crd("cluster")
        a.set_value(["metadata", "name"], "db")
        a.set_value(["spec", "instances"], 3)
        self.assertEqual(a.value_at(["spec", "instances"]), 3)
        self.assertEqual(a.value_at(["missing"]), None)
        a.set_value(["metadata", "labels"], {"app": "db"})
        a.remove_value(["metadata", "labels"])
        self.assertNotIn("labels", a.values["metadata"])
        a.set_value(["spec", "nested"], {})
        a.prune()
        self.assertNotIn("nested", a.values.get("spec", {}))
        a.remove_value(["metadata"])
        self.assertNotIn("metadata", a.values)

    def test_remove_array_item(self):
        a = self.new_app()
        a.select_crd("ingress")
        a.values["spec"] = {"rules": [{"host": "a"}, {"host": "b"}]}
        a.remove_value(["spec", "rules", 0])
        self.assertEqual(a.values["spec"]["rules"], [{"host": "b"}])


class AppCliToolsTests(BaseCase):
    def test_cli_menu_lists_tools_and_opens_each(self):
        from crdforge_py import clitools
        a = self.new_app()
        a.menu_sel = 2
        a.on_key(ENTER)
        a.menu_sel = 0
        a.on_key(ENTER)
        self.assertEqual(a.menu_page, "cli")
        self.assertEqual(a.menu_entries(),
                         [("tool", key) for key in clitools.TOOL_KEYS])
        for i, key in enumerate(clitools.TOOL_KEYS):
            a.menu_sel = i
            a.on_key(ENTER)
            self.assertEqual(a.screen, appmod.SCREEN_KUBECTL)
            self.assertEqual(a.cli_tool, key)
            self.assertEqual(a.kubectl.tool_title(), clitools.tool_title(key))
            if key != "kubectl":
                self.assertEqual(a.kubectl.actions(), clitools.SPECS[key].actions)
            else:
                self.assertEqual(a.cli_tool, "kubectl")
                self.assertTrue(a.kubectl.actions())
            a.on_key("q")
            self.assertEqual(a.screen, appmod.SCREEN_MENU)
            self.assertEqual(a.menu_page, "cli")
            self.assertEqual(a.menu_sel, i)
            self.assertIsNone(a.kubectl)
            self.assertIsNone(a.cli_tool)

    def test_cli_tool_escape_returns_to_cli_page(self):
        from crdforge_py import clitools
        a = self.new_app()
        a.menu_sel = 2
        a.on_key(ENTER)
        a.menu_sel = 0
        a.on_key(ENTER)
        a.menu_sel = clitools.TOOL_KEYS.index("argo")
        a.on_key(ENTER)
        self.assertEqual(a.cli_tool, "argo")
        a.on_key(ESC)
        self.assertEqual(a.screen, appmod.SCREEN_MENU)
        self.assertEqual(a.menu_page, "cli")
        self.assertEqual(a.menu_sel, clitools.TOOL_KEYS.index("argo"))


class AppKubeadmTests(BaseCase):
    def test_kubeadm_init_configuration_loads_edits_and_emits(self):
        a = self.new_app()
        names = [n for n, _items in schema.sections()]
        a.menu_page = "section"
        a.menu_section = names.index("Kubeadm")
        entries = a.menu_entries()
        init_idx = next(i for i, e in enumerate(entries)
                        if schema.BUNDLED[e[1]].key == "initconfiguration")
        a.menu_sel = init_idx
        a.on_key(ENTER)
        self.assertEqual(a.screen, appmod.SCREEN_BROWSER)
        self.assertEqual(a.crd.kind, "InitConfiguration")
        self.assertEqual(a.crd.api_version, "kubeadm.k8s.io/v1beta4")
        labels = [r.label for r in a.rows]
        self.assertIn("nodeRegistration", labels)
        self.assertIn("localAPIEndpoint", labels)
        a.expanded.add("nodeRegistration")
        a.rebuild_rows()
        self.select_row(a, ["nodeRegistration", "name"])
        a.on_key(ENTER)
        self.assertIsInstance(a.modal, TextModal)
        for ch in "node-1":
            a.on_key(ch)
        a.on_key(ENTER)
        self.assertEqual(a.values["nodeRegistration"]["name"], "node-1")
        a.open_generate()
        self.assertIn("apiVersion: kubeadm.k8s.io/v1beta4", a.gen.preview)
        self.assertIn("kind: InitConfiguration", a.gen.preview)
        self.assertIn("name: node-1", a.gen.preview)


class AppArrayAddTests(BaseCase):
    def test_add_array_item_creates_missing_object_and_empty_spec(self):
        a = self.new_app()
        a.select_crd("ingress")
        a.values = {}
        a.add_array_item_at(["spec", "rules"])
        self.assertEqual(a.values, {"spec": {"rules": [{}]}})
        self.assertIn("spec.rules", a.expanded)
        a.expanded.add("spec")
        a.rebuild_rows()
        self.assertIsNotNone(self.row_index(a, ["spec", "rules", 0]))

    def test_add_array_item_replaces_wrong_type_containers(self):
        a = self.new_app()
        a.select_crd("ingress")
        a.values = {"spec": []}
        a.add_array_item_at(["spec", "rules"])
        self.assertEqual(a.values, {"spec": {"rules": [{}]}})
        a.values = {"spec": {"rules": [{}]}}
        a.add_array_item_at(["spec", "rules", 0, "http", "paths"])
        self.assertEqual(a.values["spec"]["rules"][0]["http"]["paths"], [{}])

    def test_add_row_enter_adds_item(self):
        a = self.new_app()
        a.select_crd("ingress")
        a.values = {}
        a.expanded = {"", "spec", "spec.rules"}
        a.rebuild_rows()
        add_idx = next(i for i, r in enumerate(a.rows)
                       if r.is_add and r.path == ["spec", "rules"])
        a.tree_sel = add_idx
        a.on_key(ENTER)
        self.assertEqual(a.values["spec"]["rules"], [{}])
        self.assertIsNotNone(self.row_index(a, ["spec", "rules", 0]))

    def test_push_array_item(self):
        a = self.new_app()
        a.select_crd("ingress")
        a.values = {}
        a.push_array_item(["spec", "tls"])
        self.assertEqual(a.values, {"spec": {"tls": [{}]}})


class AppBrowserTests(BaseCase):
    def _open_ingress(self):
        a = self.new_app()
        a.select_crd("ingress")
        a.expanded |= {"metadata", "spec", "spec.rules"}
        a.rebuild_rows()
        return a

    def test_edit_text_field_and_invalid_int(self):
        a = self._open_ingress()
        self.select_row(a, ["metadata", "name"])
        a.on_key(ENTER)
        self.assertIsInstance(a.modal, TextModal)
        for ch in "web":
            a.on_key(ch)
        a.on_key(ENTER)
        self.assertIsNone(a.modal)
        self.assertEqual(a.values["metadata"]["name"], "web")

        self.select_row(a, ["spec", "rules"])
        a.on_key(ENTER)
        # array of objects expands instead of opening a modal
        self.assertIsNone(a.modal)

        b = self.new_app()
        b.select_crd("cluster")
        b.expanded.add("spec")
        b.rebuild_rows()
        self.select_row(b, ["spec", "instances"])
        b.on_key(ENTER)
        for ch in "abc":
            b.on_key(ch)
        b.on_key(ENTER)
        self.assertIsNotNone(b.modal)
        self.assertIn("integer", b.modal.error)
        b.on_key(ESC)
        self.assertIsNone(b.modal)

    def test_bool_and_enum_edit(self):
        a = self.new_app()
        a.select_crd("cluster")
        a.expanded.add("spec")
        a.rebuild_rows()
        self.select_row(a, ["spec", "enablePDB"])
        a.on_key(ENTER)
        self.assertIsInstance(a.modal, EnumModal)
        a.on_key(ENTER)
        self.assertIs(a.values["spec"]["enablePDB"], True)
        self.select_row(a, ["spec", "logLevel"])
        a.on_key(ENTER)
        self.assertIsInstance(a.modal, EnumModal)
        if len(a.modal.values) > 1:
            a.on_key(DOWN)
        chosen = a.modal.values[a.modal.selected]
        a.on_key(ENTER)
        self.assertEqual(a.values["spec"]["logLevel"], chosen)

    def test_clear_delete_and_collapse(self):
        a = self._open_ingress()
        a.values = {"metadata": {"name": "web", "namespace": "default"},
                    "spec": {"rules": [{"host": "a"}, {"host": "b"}]}}
        a.expanded = {"", "metadata", "spec", "spec.rules"}
        a.rebuild_rows()
        self.select_row(a, ["metadata", "name"])
        a.on_key("x")
        self.assertNotIn("name", a.values["metadata"])
        self.select_row(a, ["spec", "rules", 0])
        a.on_key("d")
        self.assertEqual(a.values["spec"]["rules"], [{"host": "b"}])
        self.select_row(a, ["spec", "rules"])
        a.on_key(LEFT)
        self.assertNotIn("spec.rules", a.expanded)

    def test_search_and_next(self):
        a = self.new_app()
        a.select_crd("cluster")
        a.on_key("/")
        for ch in "instances":
            a.on_key(ch)
        a.on_key(ENTER)
        self.assertIsNotNone(a.selected())
        self.assertIn("instances", appmod.path_str(a.selected().path))
        a.on_key("n")
        self.assertIsNotNone(a.last_query)

    def test_schema_search_deep_field(self):
        a = self.new_app()
        a.select_crd("cluster")
        path = a.schema_search("instances")
        self.assertEqual(path, ["spec", "instances"])
        a.jump_to_match(".spec.instances")
        self.assertEqual(appmod.path_str(a.selected().path), "spec.instances")
        a.jump_to_match("zz-nothing")
        self.assertIn("no match", a.message or "")

    def test_comments_view_layout_and_quit(self):
        a = self.new_app()
        a.select_crd("configmap")
        old = a.comments
        a.on_key("c")
        self.assertNotEqual(a.comments, old)
        for _ in range(4):
            a.on_key("v")
        a.on_key("f")
        self.assertFalse(a.wide)
        a.on_key(CTRL_C)
        self.assertTrue(a.quit)

    def test_render_focus(self):
        a = self.new_app()
        a.select_crd("cluster")
        a.doc_mode = appmod.RENDER
        a.on_key(TAB)
        self.assertTrue(a.render_focus)
        a.on_key(DOWN)
        a.on_key("<PGDN>")
        a.on_key("<TAB>")
        self.assertFalse(a.render_focus)


class AppDocumentTests(BaseCase):
    def test_stage_and_switch_docs(self):
        a = self.new_app()
        a.select_crd("configmap")
        a.values = {"metadata": {"name": "first"}}
        a.on_key("o")
        self.assertEqual(a.screen, appmod.SCREEN_MENU)
        self.assertEqual(len(a.staged), 1)
        a.select_crd("deployment")
        a.values = {"metadata": {"name": "second"}}
        a.on_key("s")
        self.assertIsNotNone(a.docs_sel)
        a.on_key(ESC)
        self.assertIsNone(a.docs_sel)
        a.on_key("s")
        a.on_key(ENTER)
        self.assertEqual(a.screen, appmod.SCREEN_BROWSER)
        self.assertEqual(a.values["metadata"]["name"], "first")
        texts, _warns = emit.render_docs(a.all_docs(), False)
        self.assertIn("---", texts)

    def test_open_docs_picker_without_docs(self):
        a = self.new_app()
        a.on_key("s")
        self.assertIsNone(a.docs_sel)
        self.assertIn("no queued documents", a.message)

    def test_generate_edit_path_and_write(self):
        a = self.new_app()
        a.select_crd("configmap")
        a.values = {"metadata": {"name": "cfg"}}
        a.expanded.add("metadata")
        a.rebuild_rows()
        a.open_generate()
        self.assertTrue(a.gen.path_input.endswith("cfg.yaml"))
        target = os.path.join(self.tmp, "out.yaml")
        a.gen.path_input = target
        a.gen.cursor = len(target)
        a.on_key(ENTER)
        self.assertEqual(a.screen, appmod.SCREEN_DONE)
        doc = yaml.safe_load(self.read(target))
        self.assertEqual(doc["kind"], "ConfigMap")
        self.assertEqual(doc["metadata"]["name"], "cfg")
        a.on_key("r")
        self.assertEqual(a.screen, appmod.SCREEN_BROWSER)

    def test_generate_path_editing_and_write_error(self):
        a = self.new_app()
        a.select_crd("configmap")
        a.values = {"metadata": {"name": "x"}}
        a.open_generate()
        a.gen.path_input = ""
        a.gen.cursor = 0
        for ch in "a.c.yaml":
            a.on_key(ch)
        self.assertEqual(a.gen.path_input, "a.c.yaml")
        self.assertIn("#", a.gen.preview)
        a.gen.path_input = os.path.join(self.tmp, "missing-dir", "x.yaml")
        a.on_key(ENTER)
        self.assertEqual(a.screen, appmod.SCREEN_GENERATE)
        self.assertIsNotNone(a.gen.error)
        a.on_key(ESC)
        self.assertEqual(a.screen, appmod.SCREEN_BROWSER)

    def test_default_manifest_path_variants(self):
        a = self.new_app()
        a.select_crd("configmap")
        self.assertEqual(os.path.basename(a.default_manifest_path()), "configmap.yaml")
        a.values = {"metadata": {"name": "x"}}
        self.assertEqual(os.path.basename(a.default_manifest_path()), "x.yaml")
        a.staged.append((a.crd, {"metadata": {"name": "y"}}))
        self.assertEqual(os.path.basename(a.default_manifest_path()), "manifest.yaml")
        a.source_path = "somewhere/file.yaml"
        self.assertEqual(a.default_manifest_path(), "somewhere/file.yaml")

    def test_edit_file_and_write_back(self):
        path = self.write("db.yaml",
                          "apiVersion: postgresql.cnpg.io/v1\nkind: Cluster\n"
                          "metadata:\n  name: db\nspec:\n  instances: 2\n")
        a = self.new_app()
        a.edit_file(path)
        self.assertEqual(a.screen, appmod.SCREEN_BROWSER)
        self.assertEqual(a.source_path, path)
        self.assertEqual(a.values["spec"]["instances"], 2)
        a.set_value(["spec", "instances"], 4)
        a.open_generate()
        self.assertEqual(a.gen.path_input, path)
        a.on_key(ENTER)
        doc = yaml.safe_load(self.read(path))
        self.assertEqual(doc["spec"]["instances"], 4)

    def test_edit_multi_document_file(self):
        path = self.write("multi.yaml",
                          "apiVersion: v1\nkind: ConfigMap\nmetadata:\n  name: a\n---\n"
                          "apiVersion: v1\nkind: ConfigMap\nmetadata:\n  name: b\n")
        a = self.new_app()
        a.edit_file(path)
        self.assertEqual(len(a.staged), 1)
        self.assertEqual(a.values["metadata"]["name"], "b")
        self.assertIn("s switches", a.message)

    def test_expand_set_branches(self):
        a = self.new_app()
        a.select_crd("ingress")
        a.values = {"spec": {"rules": [{"host": "a"}]}}
        a.expand_set_branches()
        self.assertIn("spec", a.expanded)
        self.assertIn("spec.rules", a.expanded)

    def test_expire_message(self):
        a = self.new_app()
        a.say("hello")
        self.assertEqual(a.message, "hello")
        a.message_until = 0
        a.expire_message()
        self.assertIsNone(a.message)


class AppKubectlTests(BaseCase):
    def test_open_kubectl_and_flow(self):
        a = self.new_app()
        a.select_crd("configmap")
        a.values = {"metadata": {"name": "cm"}}
        a.open_kubectl()
        self.assertEqual(a.screen, appmod.SCREEN_KUBECTL)
        k = a.kubectl
        self.assertTrue(k.apply_file_hint.endswith("cm.yaml"))
        # pick GET via Enter on first action
        a.on_key(ENTER)
        self.assertEqual(k.stage, "kind")
        a.on_key(ENTER)
        self.assertEqual(k.stage, "name")
        a.on_key(ENTER)
        self.assertEqual(k.stage, "flags")
        a.on_key("q")
        self.assertEqual(a.screen, appmod.SCREEN_MENU)
        self.assertIsNone(a.kubectl)

    def test_kubectl_copy_success_and_run(self):
        a = self.new_app()
        a.open_kubectl()
        k = a.kubectl
        k.pick_action("get")
        k.kind = "pods"
        k.enter_stage("review")
        from unittest import mock
        with mock.patch("crdforge_py.kubectl.copy_to_clipboard", return_value=(True, None)):
            a.on_key("c")
        self.assertIn("copied", a.message)
        k.enter_stage("review")
        ran = []
        a.run_shell = lambda cmd: ran.append(cmd)
        a.on_key("r")
        self.assertEqual(ran, ["kubectl get pods"])
        self.assertTrue(a.needs_clear)

    def test_kubectl_escape_returns_to_menu(self):
        a = self.new_app()
        a.open_kubectl()
        a.on_key(ESC)
        self.assertEqual(a.screen, appmod.SCREEN_MENU)


class AppHelmTests(BaseCase):
    def test_open_helm_entries_and_keys(self):
        a = self.new_app()
        a.helm_dir = helm.init_chart(self.tmp, "demo")
        a.open_helm()
        self.assertEqual(a.screen, appmod.SCREEN_HELM)
        ents = a.helm_entries()
        self.assertEqual([e[0] for e in ents[:3]],
                         ["values", "chart", "release"])
        names = [e[1] for e in ents if e[0] == "tpl"]
        self.assertIn("_helpers.tpl", names)
        self.assertIn(("newtpl", "+ new .tpl file"), ents)
        a.helm_key("n")
        self.assertIsInstance(a.modal, TextModal)
        name = a.modal.helm_tpl_name
        a.modal.input = "{{- define \"mine\" -}}x{{- end -}}\n"
        a.on_key(CTRL_S)
        self.assertIn(name, a.helm_tpl_files)
        a.rebuild_rows()
        # delete the tpl file
        idx = next(i for i, e in enumerate(a.helm_entries())
                   if e[0] == "tpl" and e[1] == name)
        a.helm_sel = idx
        a.helm_key("d")
        self.assertNotIn(name, a.helm_tpl_files)

    def test_values_and_chart_and_release_editing(self):
        a = self.new_app()
        a.open_helm()
        a.open_helm_values()
        a.modal.input = "replicas: 2\n"
        a.modal.cursor = len(a.modal.input)
        a.on_key(CTRL_S)
        self.assertEqual(a.helm_values, "replicas: 2\n")
        a.open_helm_chart()
        a.modal.input = "apiVersion: v2\nname: mine\nversion: 1.0.0\n"
        a.modal.cursor = len(a.modal.input)
        a.on_key(CTRL_S)
        self.assertIn("name: mine", a.helm_chart)
        a.open_helm_release()
        a.modal.input = "Name: prod\nNamespace: apps\n"
        a.modal.cursor = len(a.modal.input)
        a.on_key(CTRL_S)
        self.assertEqual(a.helm_release["Name"], "prod")
        a.on_key("g")
        self.assertIsInstance(a.modal, TextModal)
        self.assertTrue(a.modal.helm_generate_path)
        a.on_key(ESC)
        self.assertIsNone(a.modal)

    def test_values_tab_indent_and_escape(self):
        a = self.new_app()
        a.open_helm()
        a.open_helm_values()
        a.modal.input = ""
        a.modal.cursor = 0
        a.on_key("a")
        a.on_key(":")
        a.on_key(ENTER)
        self.assertEqual(a.modal.input, "a:\n  ")
        a.on_key(TAB)
        self.assertIn("  ", a.modal.input)
        a.on_key(ESC)
        self.assertIsNone(a.modal)

    def test_resolve_chart_dir(self):
        a = self.new_app()
        self.assertEqual(a.resolve_chart_dir("/tmp/x"), os.path.normpath("/tmp/x"))
        self.assertEqual(a.resolve_chart_dir("sub"),
                         os.path.join("helm-chart", "sub"))
        a.config = dict(a.config)
        a.config["helm_dir"] = "."
        self.assertEqual(a.resolve_chart_dir("sub"), "sub")

    def test_generate_helm_writes_chart_and_tpl(self):
        a = self.new_app()
        a.open_helm()
        a.helm_values = "host: example.com\n"
        a.select_crd("ingress")
        a.helm_mode = True
        a.values = {"metadata": {"name": "web"}}
        a.rebuild_rows()
        target = os.path.join(self.tmp, "chart")
        a.generate_helm(target)
        self.assertEqual(a.helm_dir, target)
        self.assertTrue(os.path.exists(os.path.join(target, "Chart.yaml")))
        self.assertTrue(os.path.exists(os.path.join(target, "templates", "ingress-0.yaml")))
        self.assertIn("chart written", a.message)
        self.assertIn("host: example.com", self.read(os.path.join(target, "values.yaml")))

    def test_edit_chart_loads_files_and_skips_tests(self):
        root = os.path.join(self.tmp, "existing")
        self.write("existing/Chart.yaml",
                   "apiVersion: v2\nname: existing\nversion: 2.0.0\n")
        self.write("existing/values.yaml", "host: example.com\nreplicas: 2\n")
        self.write("existing/templates/_helpers.tpl",
                   '{{- define "x.name" -}}x{{- end -}}\n')
        self.write("existing/templates/app.yaml",
                   "apiVersion: v1\nkind: ConfigMap\nmetadata:\n"
                   "  name: {{ .Values.host }}\ndata:\n  replicas: {{ .Values.replicas }}\n")
        self.write("existing/templates/tests/test.yaml",
                   "apiVersion: v1\nkind: ConfigMap\nmetadata:\n  name: test\n")
        self.write("existing/templates/unknown.yaml",
                   "apiVersion: other/v1\nkind: Other\nmetadata:\n  name: z\n")
        a = self.new_app()
        a.edit_chart(root)
        self.assertEqual(a.screen, appmod.SCREEN_HELM)
        self.assertTrue(a.helm_mode)
        self.assertEqual(a.helm_dir, root)
        self.assertIn("host: example.com", a.helm_values)
        self.assertIn("_helpers.tpl", a.helm_tpl_files)
        # the ConfigMap template renders through Helm because of {{ }}
        self.assertEqual(len(a.staged), 2)
        crd, values = a.staged[0]
        self.assertEqual(crd.kind, "ConfigMap")
        self.assertEqual(values["metadata"]["name"], "example.com")
        self.assertEqual(values["data"]["replicas"], 2)
        key = id(values)
        self.assertEqual(a.helm_doc_names[key], "app.yaml")
        self.assertIn("{{ .Values.host }}", a.helm_raw[key])
        self.assertIn("loaded chart", a.message)
        # tests/ is skipped, and unknown kinds are kept as generic resources
        self.assertEqual(a.staged[1][0].kind, "Other")
        self.assertTrue(a.helm_doc_names[id(a.staged[1][1])] == "unknown.yaml")

    def test_edit_chart_errors(self):
        a = self.new_app()
        with self.assertRaises(ValueError):
            a.edit_chart(os.path.join(self.tmp, "nope"))
        os.makedirs(os.path.join(self.tmp, "empty"))
        with self.assertRaises(ValueError):
            a.edit_chart(os.path.join(self.tmp, "empty"))

    def test_edit_chart_round_trip_keeps_names(self):
        root = os.path.join(self.tmp, "round")
        self.write("round/Chart.yaml", "apiVersion: v2\nname: round\nversion: 1.0.0\n")
        self.write("round/values.yaml", "name: web\n")
        self.write("round/templates/crd/web.yaml",
                   "apiVersion: v1\nkind: ConfigMap\nmetadata:\n"
                   "  name: {{ .Values.name }}\n")
        a = self.new_app()
        a.edit_chart(root)
        crd, values = a.staged[0]
        a.open_helm_doc(0)
        a.set_value(["data", "key"], "value")
        a.return_to_helm()
        a.generate_helm(root)
        written = self.read(os.path.join(root, "templates", "crd", "web.yaml"))
        self.assertIn("{{ .Values.name }}", written)
        self.assertIn("key: value", written)

    def test_open_helm_doc_and_return(self):
        a = self.new_app()
        a.open_helm()
        a.select_crd("configmap")
        a.helm_mode = True
        a.values = {"metadata": {"name": "x"}}
        a.rebuild_rows()
        a.return_to_helm()
        self.assertEqual(a.screen, appmod.SCREEN_HELM)
        self.assertEqual(len(a.staged), 1)
        a.open_helm_doc(0)
        self.assertEqual(a.screen, appmod.SCREEN_BROWSER)
        a.on_key("b")
        self.assertEqual(a.screen, appmod.SCREEN_HELM)

    def test_raw_template_sync_after_field_added(self):
        a = self.new_app()
        a.open_helm()
        a.helm_values = "host: example.com\n"
        a.select_crd("ingress")
        a.helm_mode = True
        a.values = {"metadata": {"name": "web"}}
        a.rebuild_rows()
        a.open_helm_raw()
        m = a.modal
        m.input = m.input.replace("name: web", "name: {{ .Values.host }}")
        m.cursor = len(m.input)
        a.on_key(CTRL_S)
        key = id(a.values)
        self.assertIn("{{ .Values.host }}", a.helm_raw[key])
        self.assertIn("raw template saved", a.message)
        a.add_array_item_at(["spec", "rules"])
        a.set_value(["spec", "rules", 0, "host"], "a.example.com")
        a.rebuild_rows()
        self.assertIn("name: example.com", a.render_text)
        self.assertIn("a.example.com", a.render_text)
        self.assertIn("{{ .Values.host }}", a.helm_raw[key])
        self.assertIn("a.example.com", a.helm_raw[key])
        target = os.path.join(self.tmp, "out")
        a.generate_helm(target)
        written = self.read(os.path.join(target, "templates", "ingress-0.yaml"))
        self.assertIn("{{ .Values.host }}", written)
        self.assertIn("a.example.com", written)

    def test_sync_helm_raw_without_raw_returns_none(self):
        a = self.new_app()
        a.select_crd("configmap")
        self.assertIsNone(a._sync_helm_raw(a.crd, a.values))
        self.assertIsNone(a._sync_helm_raw(None, a.values))

    def test_helm_screen_a_return_and_delete_doc(self):
        a = self.new_app()
        a.open_helm()
        a.select_crd("configmap")
        a.helm_mode = True
        a.values = {"metadata": {"name": "x"}}
        a.rebuild_rows()
        a.return_to_helm()
        idx = next(i for i, e in enumerate(a.helm_entries()) if e[0] == "doc")
        a.helm_sel = idx
        a.helm_key("d")
        self.assertEqual(a.staged, [])
        a.helm_key("a")
        self.assertEqual(a.screen, appmod.SCREEN_MENU)
        a2 = self.new_app()
        a2.open_helm()
        a2.on_key("q")
        self.assertEqual(a2.screen, appmod.SCREEN_MENU)

    def test_helm_add_flow_picks_from_crds_and_returns_with_o(self):
        a = self.new_app()
        a.open_helm()
        a.helm_key("a")
        self.assertEqual(a.screen, appmod.SCREEN_MENU)
        self.assertEqual(a.menu_page, "crds")
        self.assertIn("press o", a.message)
        names = [n for n, _items in schema.sections()]
        a.menu_sel = names.index("Kubeadm")
        a.on_key(ENTER)
        self.assertEqual(a.menu_page, "section")
        entries = a.menu_entries()
        idx = next(i for i, e in enumerate(entries)
                   if schema.BUNDLED[e[1]].key == "initconfiguration")
        a.menu_sel = idx
        a.on_key(ENTER)
        self.assertEqual(a.screen, appmod.SCREEN_BROWSER)
        self.assertTrue(a.helm_mode)
        self.assertEqual(a.crd.kind, "InitConfiguration")
        a.values = {"metadata": {"name": "node"}}
        a.on_key("o")
        self.assertEqual(a.screen, appmod.SCREEN_HELM)
        self.assertIsNone(a.crd)
        self.assertEqual(len(a.staged), 1)
        self.assertEqual(a.staged[0][0].kind, "InitConfiguration")
        self.assertTrue(any(e[0] == "doc" for e in a.helm_entries()))

    def test_helm_add_escape_returns_to_helm_and_browser_escape_stages(self):
        a = self.new_app()
        a.open_helm()
        a.helm_key("a")
        a.on_key(ESC)
        self.assertEqual(a.screen, appmod.SCREEN_HELM)
        self.assertTrue(a.helm_mode)
        self.assertEqual(a.staged, [])
        a.select_crd("configmap")
        a.values = {"metadata": {"name": "cfg"}}
        a.on_key(ESC)
        self.assertEqual(a.screen, appmod.SCREEN_HELM)
        self.assertEqual(len(a.staged), 1)
        self.assertEqual(a.staged[0][0].kind, "ConfigMap")

    def test_leaving_helm_clears_helm_mode_for_normal_browsing(self):
        a = self.new_app()
        a.open_helm()
        a.on_key("q")
        self.assertEqual(a.screen, appmod.SCREEN_MENU)
        self.assertEqual(a.menu_page, "manifests")
        self.assertEqual(a.menu_sel, 1)
        self.assertFalse(a.helm_mode)
        a.menu_sel = 0
        a.on_key(ENTER)
        a.on_key(ENTER)
        a.on_key(ENTER)
        self.assertEqual(a.screen, appmod.SCREEN_BROWSER)
        self.assertFalse(a.helm_mode)
        a.values = {"metadata": {"name": "x"}}
        a.on_key("o")
        self.assertEqual(a.menu_page, "crds")
        self.assertEqual(len(a.staged), 1)
        self.assertTrue(a.values == {})

    def test_helm_raw_requires_crd(self):
        a = self.new_app()
        a.open_helm()
        a.open_helm_raw()
        self.assertIsNone(a.modal)


class AppAutocompleteTests(BaseCase):
    def _helm_app(self, values_text=None):
        a = self.new_app()
        a.open_helm()
        a.helm_values = values_text or (
            "ingress:\n  enabled: true\n  host: example.com\n"
            "servers:\n  a:\n    port: 80\n"
        )
        a.select_crd("ingress")
        a.helm_mode = True
        a.values = {"metadata": {"name": "web"}}
        a.rebuild_rows()
        return a

    def _raw_modal(self, a, text):
        a.open_helm_raw()
        m = a.modal
        m.input = text
        m.cursor = len(text)
        a._update_autocomplete(m)
        return m

    def test_with_block_context_first(self):
        a = self._helm_app()
        m = self._raw_modal(a, "{{ with .Values.ingress }}{{ .")
        self.assertEqual(m.autocomplete[:2], [".enabled", ".host"])
        self.assertIn(".Values.ingress.enabled", m.autocomplete)

    def test_with_block_nested_and_end(self):
        a = self._helm_app()
        m = self._raw_modal(a, "{{ with .Values.ingress }}{{ with . }}{{ .")
        self.assertEqual(m.autocomplete[:2], [".enabled", ".host"])
        m = self._raw_modal(a, "{{ with .Values.ingress }}{{ with . }}{{ ")
        self.assertIn("end", m.autocomplete)
        self.assertIn("else", m.autocomplete)

    def test_trim_markers_and_variables(self):
        a = self._helm_app()
        m = self._raw_modal(
            a, '{{- with .Values.ingress -}}{{- $i := .host -}}{{- $r := . -}}{{ $')
        self.assertEqual(m.autocomplete[0], "$i")
        self.assertIn("$r.enabled", m.autocomplete)
        self.assertIn("$r.host", m.autocomplete)
        m = self._raw_modal(
            a, '{{- with .Values.ingress -}}{{- $i := .host -}}{{- $r := . -}}{{ $r.')
        self.assertEqual(m.autocomplete[:2], ["$r.enabled", "$r.host"])

    def test_range_variables_and_item_context(self):
        a = self._helm_app()
        m = self._raw_modal(
            a, "{{ range $name, $s := .Values.servers }}{{ $s.")
        self.assertEqual(m.autocomplete[:1], ["$s.port"])
        m = self._raw_modal(
            a, "{{ range $name, $s := .Values.servers }}{{ $n")
        self.assertIn("$name", m.autocomplete)
        m = self._raw_modal(
            a, "{{ range $name, $s := .Values.servers }}{{ .")
        self.assertEqual([c for c in m.autocomplete if c.startswith(".")][0], ".port")

    def test_else_reverts_to_outer_context(self):
        a = self._helm_app()
        m = self._raw_modal(
            a, "{{ with .Values.ingress }}{{ else }}{{ .")
        self.assertNotIn(".enabled", m.autocomplete)
        self.assertIn(".Values", m.autocomplete)
        self.assertIn(".Release", m.autocomplete)

    def test_root_dollar_aliases(self):
        a = self._helm_app()
        m = self._raw_modal(a, "{{ with .Values.ingress }}{{ $.")
        for c in ("$.Values", "$.Release", "$.Chart"):
            self.assertIn(c, m.autocomplete)
        self.assertIn("$.Values.ingress.enabled", m.autocomplete)

    def test_tab_accepts_suggestion_and_moves_cursor(self):
        a = self._helm_app()
        a.open_helm_raw()
        m = a.modal
        m.input = "{{ with .Values.ingress }}{{ .en"
        m.cursor = len(m.input)
        a._update_autocomplete(m)
        self.assertTrue(m.autocomplete)
        first = m.autocomplete[0]
        a.on_key(TAB)
        self.assertEqual(a.modal.input, "{{ with .Values.ingress }}{{ " + first)
        self.assertEqual(a.modal.cursor, len(a.modal.input))

    def test_up_down_selection_in_autocomplete(self):
        a = self._helm_app()
        a.open_helm_raw()
        m = a.modal
        m.input = "{{ with .Values.ingress }}{{ ."
        m.cursor = len(m.input)
        a._update_autocomplete(m)
        self.assertGreaterEqual(len(m.autocomplete), 2)
        a.on_key(DOWN)
        self.assertEqual(m.ac_sel, 1)
        a.on_key(UP)
        self.assertEqual(m.ac_sel, 0)

    def test_no_autocomplete_outside_template(self):
        a = self._helm_app()
        m = self._raw_modal(a, "name: web")
        self.assertEqual(m.autocomplete, [])
        m = self._raw_modal(a, "{{ .Values.host }} plain")
        self.assertEqual(m.autocomplete, [])

    def test_field_modal_uses_enclosing_raw_block(self):
        a = self._helm_app()
        raw = (
            "{{ with .Values.ingress }}\n"
            "apiVersion: networking.k8s.io/v1\n"
            "kind: Ingress\n"
            "metadata:\n"
            "  name: {{ .host }}\n"
            "{{ end }}\n"
        )
        a.open_helm_raw()
        m = a.modal
        m.input = raw
        m.cursor = len(raw)
        a.on_key(CTRL_S)
        a.expanded.add("metadata")
        a.rebuild_rows()
        idx = self.row_index(a, ["metadata", "name"])
        a.tree_sel = idx
        a.on_key(ENTER)
        m = a.modal
        self.assertIsInstance(m, TextModal)
        m.input = "{{ ."
        m.cursor = len(m.input)
        a._update_autocomplete(m)
        self.assertEqual(m.autocomplete[:2], [".enabled", ".host"])

    def test_field_modal_regression_variable_without_field_in_raw(self):
        # $x is defined in the raw template, but metadata.name is not a line
        # in that template. The field input must still see $x and its keys.
        a = self._helm_app()
        raw = (
            "{{- if .Values.ingress.enabled -}}\n"
            "{{- $x := .Values.ingress -}}\n"
            "apiVersion: networking.k8s.io/v1\n"
            "kind: Ingress\n"
            "{{ end }}\n"
        )
        a.open_helm_raw()
        m = a.modal
        m.input = raw
        m.cursor = len(raw)
        a.on_key(CTRL_S)
        a.expanded.add("metadata")
        a.rebuild_rows()
        a.tree_sel = self.row_index(a, ["metadata", "name"])
        a.on_key(ENTER)
        for ch in "{{ $x.":
            a.on_key(ch)
        self.assertIn("$x.enabled", a.modal.autocomplete[:3])
        self.assertIn("$x.host", a.modal.autocomplete[:3])

    def test_field_modal_variable_keys_from_observed_raw_usage(self):
        a = self.new_app()
        a.open_helm()
        a.helm_values = "# default values\n"
        a.select_crd("ingress")
        a.helm_mode = True
        a.values = {}
        a.rebuild_rows()
        raw = (
            "{{- if .Values.ingress.enabled -}}\n"
            "{{- $x := .Values.ingress -}}\n"
            "apiVersion: networking.k8s.io/v1\n"
            "kind: Ingress\n"
            "metadata:\n"
            "  name: {{ $x.host }}\n"
            "{{ end }}\n"
        )
        a.open_helm_raw()
        m = a.modal
        m.input = raw
        m.cursor = len(raw)
        a.on_key(CTRL_S)
        a.expanded.add("metadata")
        a.rebuild_rows()
        a.tree_sel = self.row_index(a, ["metadata", "name"])
        a.on_key(ENTER)
        for ch in "{{ $x.":
            a.on_key(ch)
        self.assertEqual(a.modal.autocomplete[:1], ["$x.host"])

    def test_field_modal_outside_block_keeps_values_first(self):
        a = self._helm_app()
        raw = (
            "apiVersion: networking.k8s.io/v1\n"
            "kind: Ingress\n"
            "metadata:\n"
            "  name: web\n"
            "spec:\n"
            "  rules:\n"
            "    - host: example.com\n"
        )
        a.open_helm_raw()
        m = a.modal
        m.input = raw
        m.cursor = len(raw)
        a.on_key(CTRL_S)
        a.expanded.add("metadata")
        a.rebuild_rows()
        a.tree_sel = self.row_index(a, ["metadata", "name"])
        a.on_key(ENTER)
        m = a.modal
        m.input = "{{ .V"
        m.cursor = len(m.input)
        a._update_autocomplete(m)
        self.assertTrue(any(c.startswith(".Values") for c in m.autocomplete[:5]))

    def test_auto_close_blocks(self):
        a = self._helm_app()
        a.open_helm_raw()
        m = a.modal
        m.input = ""
        m.cursor = 0
        for ch in "{{ if .Values.ingress }}":
            a.on_key(ch)
        self.assertIn("{{ end }}", a.modal.input)
        self.assertEqual(a._block_balance(a.modal.input), 0)

    def test_auto_close_removes_orphan_end(self):
        a = self._helm_app()
        a.open_helm_raw()
        m = a.modal
        m.input = "{{ if .Values.x }}{{ end }}"
        m._auto_ends = 1
        m.cursor = 0
        # Delete the opener token; the auto-added end should go away.
        m.input = "{{ end }}"
        a._auto_close_blocks(m, "{{ if .Values.x }}{{ end }}", False)
        self.assertEqual(m.input, "")

    def test_auto_close_prompts_end_line_and_moves_it(self):
        a = self._helm_app()
        a.open_helm_raw()
        m = a.modal
        m.input = "top: 1\n  \nmid: 2\nend: 3\n"
        m.cursor = len("top: 1\n  ")
        for ch in "{{ if .Values.x }}":
            a.on_key(ch)
        m = a.modal
        self.assertTrue(getattr(m, "end_prompt", None))
        lines = m.input.split("\n")
        self.assertEqual(lines[1], "  {{ if .Values.x }}")
        self.assertEqual(lines[2], "  {{ end }}")
        # Line 4 puts the end after mid: 2 and pushes the rest down.
        for ch in "4":
            a.on_key(ch)
        lines = a.modal.input.split("\n")
        self.assertEqual(lines[2], "mid: 2")
        self.assertEqual(lines[3], "  {{ end }}")
        self.assertEqual(lines[4], "end: 3")
        # Arrow keys move the end line one step at a time.
        a.on_key(UP)
        lines = a.modal.input.split("\n")
        self.assertEqual(lines[2], "  {{ end }}")
        self.assertEqual(lines[3], "mid: 2")
        a.on_key(ENTER)
        self.assertIsNone(a.modal.end_prompt)
        self.assertEqual(a._block_balance(a.modal.input), 0)

    def test_auto_close_single_line_appends_end(self):
        a = self._helm_app()
        a.expanded.add("metadata")
        a.rebuild_rows()
        a.tree_sel = self.row_index(a, ["metadata", "name"])
        a.on_key(ENTER)
        m = a.modal
        m.input = "web"
        m.cursor = len(m.input)
        a.on_key("{")
        a.on_key("{")
        for ch in " if .Values.x }":
            a.on_key(ch)
        a.on_key("}")
        m = a.modal
        self.assertIn("{{ end }}", m.input)
        self.assertIsNone(getattr(m, "end_prompt", None))

    def test_line_numbers_toggle(self):
        from crdforge_py import config
        from crdforge_py import render as rendermod
        from tests.test_render_term import StubScreen
        self.assertTrue(config.DEFAULTS["line_numbers"])
        rendermod.init_colors()
        a = self._helm_app()
        a.open_helm_raw()
        a.modal.input = "a: 1\nb: 2\n"
        a.modal.cursor = 0
        screen = StubScreen(40, 120)
        rendermod.draw(screen, a)
        self.assertIn("1 │", screen.text())
        a.on_key("<F2>")
        self.assertFalse(a.line_numbers)
        screen = StubScreen(40, 120)
        rendermod.draw(screen, a)
        self.assertNotIn("1 │", screen.text())
        a.on_key("<F2>")
        self.assertTrue(a.line_numbers)

    def test_raw_template_label_add_stays_inside_block(self):
        a = self._helm_app()
        a.values["metadata"]["labels"] = {"app.kubernetes.io/name": "app"}
        a.rebuild_rows()
        a.open_helm_raw()
        raw = (
            "apiVersion: vault.banzaicloud.com/v1alpha1\n"
            "kind: Vault\n"
            "metadata:\n"
            "  name: \"{{ .Release.Name }}-vault\"\n"
            "  namespace: \"{{ .Release.Namespace }}\"\n"
            "  labels:\n"
            "    app.kubernetes.io/name: app\n"
            "  labels:\n"
            "    {{- toYaml .Values.vault.labels | nindent 4 -}}\n"
            "{{ end }}\n"
        )
        a.modal.input = raw
        a.modal.cursor = len(raw)
        a.on_key(CTRL_S)
        a.expanded.add("metadata")
        a.rebuild_rows()
        a.tree_sel = self.row_index(a, ["metadata", "labels"])
        a.on_key(ENTER)
        a.on_key("a")
        for ch in "app.kubernetes.io/component":
            a.on_key(ch)
        a.on_key(ENTER)
        for ch in "database":
            a.on_key(ch)
        a.on_key(ENTER)
        a.on_key(ESC)
        merged = a.helm_raw[id(a.values)]
        self.assertIn(
            "    app.kubernetes.io/name: app\n"
            "    app.kubernetes.io/component: database\n"
            "  labels:\n", merged)
        self.assertTrue(merged.rstrip().endswith("{{ end }}"))


if __name__ == "__main__":
    unittest.main()
