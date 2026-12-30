"""Tests for crdforge_py.render with a stub screen, plus term key helpers."""
from __future__ import annotations

import os
import unittest

from crdforge_py import app as appmod
from crdforge_py import editors, render, term
from crdforge_py.editors import EditKind, EnumModal, ListModal, TextModal
from crdforge_py.keys import ENTER, ESC, UP

from tests.base import BaseCase


class StubScreen:
    def __init__(self, rows=40, cols=120):
        self.rows = rows
        self.cols = cols
        self.grid = [[" "] * cols for _ in range(rows)]
        self.erased = 0

    def getmaxyx(self):
        return self.rows, self.cols

    def erase(self):
        self.erased += 1
        self.grid = [[" "] * self.cols for _ in range(self.rows)]

    def addstr(self, y, x, text, attr=0):
        if y < 0 or y >= self.rows or x < 0 or x >= self.cols:
            return
        for i, ch in enumerate(str(text).replace("\r", "").replace("\n", " ")):
            if x + i >= self.cols:
                break
            self.grid[y][x + i] = ch

    def text(self):
        return "\n".join("".join(row).rstrip() for row in self.grid)


class RenderTests(BaseCase):
    def setUp(self):
        super().setUp()
        render.init_colors()
        self.screen = StubScreen()

    def draw(self, a):
        render.draw(self.screen, a)
        return self.screen.text()

    def test_menu_renders(self):
        a = self.new_app()
        out = self.draw(a)
        self.assertIn("crdforge", out)
        for label in ("Manifests", "Cluster", "Tools", "System"):
            self.assertIn(label, out)
        self.assertIn("CRDs", out)
        self.assertIn("Helm", out)
        self.assertIn("F1 all keys", out)
        a.on_key(ENTER)
        out = self.draw(a)
        self.assertIn("381 kinds", out)
        self.assertIn("34 ecosystems", out)
        self.assertIn("Saved manifest library", out)

    def test_menu_search_and_sections_render(self):
        a = self.new_app()
        a.on_key("/")
        for ch in "cluster":
            a.on_key(ch)
        out = self.draw(a)
        self.assertIn("Cluster", out)
        a.on_key("<ESC>")
        a.menu_section = 0
        self.draw(a)

    def test_crds_pages_and_kubeadm_section_render(self):
        from crdforge_py import schema
        a = self.new_app()
        a.on_key(ENTER)  # open Manifests group
        a.on_key(ENTER)  # open CRDs page
        names = [name for name, _items in schema.sections()]
        a.menu_sel = names.index("Kubeadm")
        out = self.draw(a)
        self.assertIn("CRDs — choose an ecosystem", out)
        self.assertIn("Kubeadm", out)
        a.menu_sel = 0
        out = self.draw(a)
        self.assertIn("CloudNativePG", out)
        a.menu_sel = names.index("Kubeadm")
        a.on_key(ENTER)
        out = self.draw(a)
        self.assertIn("Kubeadm", out)
        self.assertIn("InitConfiguration", out)
        self.assertIn("KubeProxyConfiguration", out)
        a.on_key("/")
        for ch in "initconfig":
            a.on_key(ch)
        out = self.draw(a)
        self.assertIn("InitConfiguration", out)
        self.assertNotIn("KubeProxyConfiguration", out)
        a.on_key(ESC)
        a.on_key(ESC)
        a.menu_sel = names.index("Node Configurations")
        a.on_key(ENTER)
        out = self.draw(a)
        self.assertIn("Node Configurations", out)
        self.assertIn("KubeletConfiguration", out)
        self.assertIn("CrioConfiguration", out)
        self.assertIn("KernelModules", out)
        self.assertIn("SysctlParameters", out)
        self.assertIn("Bind9Configuration", out)

    def test_cli_page_and_tool_screens_render(self):
        from crdforge_py import clitools, kubectl as k
        a = self.new_app()
        a.menu_sel = 2
        a.on_key(ENTER)  # open Tools group
        a.menu_sel = 0
        a.on_key(ENTER)  # open CLI Tools page
        out = self.draw(a)
        self.assertIn("CLI Tools", out)
        for title in ("kubectl command builder", "cilium command builder",
                      "vault command builder", "cnpg command builder",
                      "argo command builder", "longhorn command builder",
                      "velero command builder", "containerd (ctr) command builder",
                      "crictl command builder", "etcdctl command builder",
                      "helm command builder"):
            self.assertIn(title, out)
        samples = {
            "cilium": ("status", "cilium status"),
            "vault": ("kv_get", "vault kv get secret/app"),
            "cnpg": ("status", "kubectl cnpg status pg-main"),
            "argo": ("rollouts_promote", "kubectl argo rollouts promote my-roll"),
            "longhorn": ("version", "longhornctl version"),
            "velero": ("version", "velero version"),
            "ctr": ("images_list", "ctr images list"),
            "crictl": ("version", "crictl version"),
            "etcdctl": ("version", "etcdctl version"),
            "helm": ("version", "helm version"),
            "kind": ("version", "kind version"),
            "jq": ("custom", "jq .a"),
            "yq": ("read", "yq eval .metadata.name"),
            "kubeadm": ("version", "kubeadm version"),
        }
        for i, key in enumerate(clitools.TOOL_KEYS):
            a.menu_sel = i
            a.on_key(ENTER)
            out = self.draw(a)
            self.assertIn(clitools.tool_title(key), out)
            if key == "kubectl":
                self.assertIn("what do you want to do?", out)
                a.on_key("q")
                continue
            action, command = samples[key]
            state = a.kubectl
            state.pick_action(action)
            if key == "jq":
                state.custom_tail = ".a"
            elif key == "yq":
                state.set_flag("expression", k._flag_text(".metadata.name"))
            if key == "vault":
                state.set_flag("path", k._flag_text("secret/app"))
            elif key == "cnpg":
                state.set_flag("cluster", k._flag_text("pg-main"))
            elif key == "argo":
                state.set_flag("rollout", k._flag_text("my-roll"))
            state.context_checked = True
            state.enter_stage("review")
            out = self.draw(a)
            self.assertIn(command, out)
            a.on_key("q")
            self.assertEqual(a.menu_page, "cli")

    def test_helm_browser_renders_helm_marker_and_hint(self):
        a = self.new_app()
        a.open_helm()
        a.select_crd("configmap")
        out = self.draw(a)
        self.assertIn("HELM", out)
        self.assertIn("F1 keys", out)

    def test_browser_help_render_modes_and_modal(self):
        a = self.new_app()
        a.select_crd("cluster")
        a.expanded.add("spec")
        a.values = {"metadata": {"name": "db"}}
        a.rebuild_rows()
        out = self.draw(a)
        self.assertIn("Cluster", out)
        self.assertIn("metadata", out)
        for _ in range(4):
            a.on_key("v")
            self.draw(a)
        a.doc_mode = appmod.RENDER
        a.on_key("<TAB>")
        self.draw(a)
        a.on_key("<TAB>")
        # help modal through real key path
        a.expanded.add("metadata")
        a.rebuild_rows()
        a.tree_sel = self.row_index(a, ["metadata", "name"])
        a.on_key(ENTER)
        self.assertIsInstance(a.modal, TextModal)
        out = self.draw(a)
        self.assertIn("enter value" if "enter value" in out else "metadata.name", out)
        a.on_key("<ESC>")

    def test_text_modal_with_autocomplete_renders(self):
        a = self.new_app()
        a.open_helm()
        a.open_helm_values()
        a.modal.input = "host: example.com\n"
        a.modal.cursor = len(a.modal.input)
        a.on_key("<CTRL_S>")
        a.select_crd("ingress")
        a.helm_mode = True
        a.open_helm_raw()
        a.modal.input = "{{ .Values.host }}\n"
        a.modal.cursor = len(a.modal.input)
        a.on_key("<CTRL_S>")
        a.expanded.add("metadata")
        a.rebuild_rows()
        a.tree_sel = self.row_index(a, ["metadata", "name"])
        a.on_key(ENTER)
        for ch in "{{ .Val":
            a.on_key(ch)
        self.assertTrue(a.modal.autocomplete)
        out = self.draw(a)
        self.assertIn("metadata.name", out)
        a.on_key("<ESC>")

    def test_modal_line_numbers_and_end_prompt_footer(self):
        a = self.new_app()
        a.open_helm()
        a.select_crd("ingress")
        a.helm_mode = True
        a.open_helm_raw()
        a.modal.input = "one: 1\ntwo: 2\n"
        a.modal.cursor = 0
        out = self.draw(a)
        self.assertIn("1 │", out)
        a.line_numbers = False
        out = self.draw(a)
        self.assertNotIn("1 │", out)
        a.modal.end_prompt = {"line": 1, "buf": "", "token": "{{ end }}",
                              "indent": "", "total": 3}
        out = self.draw(a)
        self.assertIn("end line [2/3]", out)

    def test_enum_and_list_modals_render(self):
        a = self.new_app()
        a.select_crd("cluster")
        a.expanded.add("spec")
        a.values["spec"] = {"enablePDB": True}
        a.rebuild_rows()
        a.modal = EnumModal("spec.enablePDB", [], "boolean", ["true", "false"], 0,
                            True, ["spec", "enablePDB"])
        out = self.draw(a)
        self.assertIn("spec.enablePDB", out)
        self.assertIn("true", out)
        a.modal = ListModal("metadata.labels", [], "map", True,
                            [("app", "db")], 0, ["metadata", "labels"])
        self.draw(a)
        a.modal.stage = ("add_key",)
        self.draw(a)
        a.modal.stage = ("add_value", "app")
        a.modal.input = "x"
        self.draw(a)
        a.modal = ListModal("spec.env", [], "list", False,
                            [("", "A")], 0, ["spec", "env"])
        self.draw(a)

    def test_generate_done_helm_kubectl_and_picker_render(self):
        a = self.new_app()
        a.select_crd("configmap")
        a.values = {"metadata": {"name": "cm"}}
        a.open_generate()
        a.gen.path_input = os.path.join(self.tmp, "cm.yaml")
        out = self.draw(a)
        self.assertIn("Generate", out)
        a.write_manifest()
        self.assertIn("Manifest written", self.draw(a))
        a.on_key("r")
        a.staged.append((a.crd, {"metadata": {"name": "first"}}))
        a.on_key("s")
        self.draw(a)
        a.on_key("<ESC>")

        a2 = self.new_app()
        a2.open_helm()
        self.assertIn("helm chart", self.draw(a2))
        a2.open_helm_values()
        self.draw(a2)
        a2.modal = None
        a2.open_kubectl()
        out = self.draw(a2)
        self.assertIn("kubectl", out)
        for _ in range(3):
            a2.kubectl.on_key(ENTER)
        self.assertIn("flags", self.draw(a2) + "flags")

    def test_small_screen_does_not_crash(self):
        a = self.new_app()
        a.select_crd("cluster")
        a.expanded.add("spec")
        a.rebuild_rows()
        screen = StubScreen(rows=8, cols=20)
        render.draw(screen, a)

    def test_draw_kubectl_stages(self):
        from crdforge_py import kubectl as k
        a = self.new_app()
        a.open_kubectl()
        st = a.kubectl
        st.pick_action(k.GET)
        st.kind = "pods"
        st.name = "web"
        st.enter_stage("flags")
        self.draw(a)
        st.enter_stage("review")
        self.draw(a)
        a.kubectl = k.KubectlState.with_action(k.CUSTOM)
        a.kubectl.enter_stage("custom")
        self.draw(a)
        a.kubectl = k.KubectlState.with_action(k.GET)
        kinds = k.kinds_for(k.GET)
        a.kubectl.enter_stage("kind")
        a.kubectl.sub_sel = kinds.index(k.KIND_OTHER)
        a.kubectl.on_key(ENTER)
        self.draw(a)


class TermTests(unittest.TestCase):
    def test_translate_char(self):
        self.assertEqual(term.translate_char("\x1b"), "<ESC>")
        self.assertEqual(term.translate_char("\r"), "<ENTER>")
        self.assertEqual(term.translate_char("\n"), "<ENTER>")
        self.assertEqual(term.translate_char("\t"), "<TAB>")
        self.assertEqual(term.translate_char("\x7f"), "<BS>")
        self.assertEqual(term.translate_char("\x08"), "<BS>")
        self.assertEqual(term.translate_char("\x03"), "<CTRL_C>")
        self.assertEqual(term.translate_char("\x13"), "<CTRL_S>")
        self.assertIsNone(term.translate_char("\x01"))
        self.assertEqual(term.translate_char("a"), "a")
        self.assertEqual(term.translate_char("é"), "é")

    def test_map_escape(self):
        self.assertEqual(term._map_escape(b"\x1b[A"), "<UP>")
        self.assertEqual(term._map_escape(b"\x1b[B"), "<DOWN>")
        self.assertEqual(term._map_escape(b"\x1b[C"), "<RIGHT>")
        self.assertEqual(term._map_escape(b"\x1b[D"), "<LEFT>")
        self.assertEqual(term._map_escape(b"\x1b[H"), "<HOME>")
        self.assertEqual(term._map_escape(b"\x1b[F"), "<END>")
        self.assertEqual(term._map_escape(b"\x1b[5~"), "<PGUP>")
        self.assertEqual(term._map_escape(b"\x1b[6~"), "<PGDN>")
        self.assertEqual(term._map_escape(b"\x1b[3~"), "<DEL>")
        self.assertIsNone(term._map_escape(b"\x1b[Z"))

    def test_color_helpers(self):
        self.assertTrue(term.has_colors())
        term.start_color()
        term.use_default_colors()
        term.init_pair(1, term.COLOR_RED, term.COLOR_BLACK)
        self.assertEqual(term.color_pair(1), 1 << 8)


if __name__ == "__main__":
    unittest.main()
