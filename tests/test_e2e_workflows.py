"""End-to-end workflows driven through App keys and real files.

These exercise the full path from the menu/browser keys to written files:
manifest creation, editing an existing manifest, and editing/writing a chart.
"""
from __future__ import annotations

import os
import unittest

import yaml

from crdforge_py import app as appmod
from crdforge_py import helm
from crdforge_py.editors import ListModal, TextModal
from crdforge_py.keys import BACKSPACE, DOWN, ENTER, ESC, TAB

from tests.base import BaseCase


class ManifestE2ETests(BaseCase):
    def test_keyboard_manifest_from_menu_to_file(self):
        a = self.new_app()
        # Search from the menu for ConfigMap and open it.
        a.on_key("/")
        for ch in "configmap":
            a.on_key(ch)
        a.on_key(ENTER)
        self.assertEqual(a.screen, appmod.SCREEN_BROWSER)
        self.assertEqual(a.crd.kind, "ConfigMap")

        # Expand metadata and the data map, edit metadata.name.
        a.expanded |= {"", "metadata", "data"}
        a.rebuild_rows()
        self.select_row(a, ["metadata", "name"])
        a.on_key(ENTER)
        self.assertIsInstance(a.modal, TextModal)
        for ch in "my-config":
            a.on_key(ch)
        a.on_key(ENTER)
        self.assertEqual(a.values["metadata"]["name"], "my-config")

        # Use the map editor to add a data key/value pair.
        self.select_row(a, ["data"])
        a.on_key(ENTER)
        self.assertIsInstance(a.modal, ListModal)
        self.assertTrue(a.modal.kv)
        a.on_key("a")
        for ch in "app":
            a.on_key(ch)
        a.on_key(ENTER)
        for ch in "demo":
            a.on_key(ch)
        a.on_key(ENTER)
        a.on_key(ESC)
        self.assertEqual(a.values["data"], {"app": "demo"})

        # Generate and save to a temp path.
        a.on_key("g")
        self.assertEqual(a.screen, appmod.SCREEN_GENERATE)
        target = os.path.join(self.tmp, "manifest.yaml")
        a.gen.path_input = target
        a.gen.cursor = len(target)
        a.on_key(ENTER)
        self.assertEqual(a.screen, appmod.SCREEN_DONE)
        self.assertEqual(a.written, target)
        doc = yaml.safe_load(self.read(target))
        self.assertEqual(doc["apiVersion"], "v1")
        self.assertEqual(doc["kind"], "ConfigMap")
        self.assertEqual(doc["metadata"]["name"], "my-config")
        self.assertEqual(doc["data"], {"app": "demo"})

    def test_multi_document_generate_and_edit_round_trip(self):
        a = self.new_app()
        a.select_crd("configmap")
        a.values = {"metadata": {"name": "first"}, "data": {"a": "1"}}
        a.on_key("o")  # queue and return to menu
        a.select_crd("secret")
        a.values = {"metadata": {"name": "second"}}
        a.on_key("s")
        a.on_key(ENTER)  # switch to the queued ConfigMap
        self.assertEqual(a.values["metadata"]["name"], "first")
        a.open_generate()
        self.assertTrue(a.gen.path_input.endswith("manifest.yaml"))
        target = os.path.join(self.tmp, "all.yaml")
        a.gen.path_input = target
        a.gen.cursor = len(target)
        a.on_key(ENTER)
        docs = list(yaml.safe_load_all(self.read(target)))
        self.assertEqual({d["kind"] for d in docs}, {"ConfigMap", "Secret"})

        # Edit the multi-document file again; earlier docs are queued.
        b = self.new_app()
        b.edit_file(target)
        self.assertEqual(len(b.staged), 1)
        self.assertEqual(b.values, {"metadata": {"name": "first"}, "data": {"a": "1"}})

    def test_edit_existing_manifest_keeps_unknown_fields(self):
        path = self.write("cluster.yaml",
                          "apiVersion: postgresql.cnpg.io/v1\nkind: Cluster\n"
                          "metadata:\n  name: db\nspec:\n  instances: 1\n"
                          "  customField: keep-me\nstatus:\n  phase: healthy\n")
        a = self.new_app()
        a.edit_file(path)
        a.expanded.add("spec")
        a.rebuild_rows()
        self.select_row(a, ["spec", "instances"])
        a.on_key(ENTER)
        a.on_key(BACKSPACE)
        for ch in "3":
            a.on_key(ch)
        a.on_key(ENTER)
        a.open_generate()
        a.on_key(ENTER)
        doc = yaml.safe_load(self.read(path))
        self.assertNotIn("status", doc)
        self.assertEqual(doc["spec"]["instances"], 3)
        self.assertEqual(doc["spec"]["customField"], "keep-me")


class ChartE2ETests(BaseCase):
    def _make_chart(self):
        root = os.path.join(self.tmp, "web-chart")
        helm.init_chart(self.tmp, "web-chart")
        self.write("web-chart/values.yaml", "name: web\nhost: example.com\n")
        self.write(
            "web-chart/templates/ingress.yaml",
            "apiVersion: networking.k8s.io/v1\n"
            "kind: Ingress\n"
            "metadata:\n"
            "  name: {{ .Values.name }}\n"
            "spec:\n"
            "  rules:\n"
            "    - host: {{ .Values.host }}\n",
        )
        self.write(
            "web-chart/templates/tests/test.yaml",
            "apiVersion: v1\nkind: ConfigMap\nmetadata:\n  name: test\n",
        )
        return root

    def test_edit_chart_raw_template_and_add_field_round_trip(self):
        root = self._make_chart()
        a = self.new_app()
        a.edit_chart(root)
        self.assertEqual(a.screen, appmod.SCREEN_HELM)
        self.assertEqual(len(a.staged), 1)
        crd, values = a.staged[0]
        self.assertEqual(crd.kind, "Ingress")
        self.assertEqual(values["metadata"]["name"], "web")
        self.assertEqual(values["spec"]["rules"][0]["host"], "example.com")

        # Open the document and edit its raw template with `t`.
        a.open_helm_doc(0)
        a.on_key("t")
        self.assertIsInstance(a.modal, TextModal)
        raw = a.modal.input
        self.assertIn("{{ .Values.name }}", raw)
        a.modal.input = raw.replace("{{ .Values.name }}", "{{ .Values.name }}-ing")
        a.modal.cursor = len(a.modal.input)
        a.on_key("<CTRL_S>")
        self.assertIsNone(a.modal)

        # Add a new rules item after saving the raw template.
        a.add_array_item_at(["spec", "rules"])
        a.set_value(["spec", "rules", 1, "host"], "api.example.com")
        a.rebuild_rows()
        key = id(a.values)
        self.assertIn("{{ .Values.name }}-ing", a.helm_raw[key])
        self.assertIn("api.example.com", a.helm_raw[key])
        self.assertIn("web-ing", a.render_text)
        self.assertIn("api.example.com", a.render_text)

        # Return to Helm and write the chart back to the same directory.
        a.return_to_helm()
        a.generate_helm(root)
        written = self.read(os.path.join(root, "templates", "ingress.yaml"))
        self.assertIn("{{ .Values.name }}-ing", written)
        self.assertIn("api.example.com", written)
        # The generated test template under templates/tests/ was not touched
        # as an editable document, and the chart still has its scaffold.
        self.assertTrue(os.path.exists(os.path.join(root, "Chart.yaml")))
        self.assertTrue(os.path.exists(os.path.join(root, "templates", "_helpers.tpl")))

    def test_chart_generate_prompt_writes_to_target(self):
        a = self.new_app()
        a.open_helm()
        a.helm_values = "host: example.com\n"
        a.select_crd("ingress")
        a.helm_mode = True
        a.values = {"metadata": {"name": "web"}}
        a.rebuild_rows()
        a.open_helm_generate_prompt()
        target = os.path.join(self.tmp, "generated-chart")
        a.modal.input = target
        a.modal.cursor = len(target)
        a.on_key(ENTER)
        self.assertEqual(a.helm_dir, os.path.normpath(target))
        self.assertTrue(os.path.exists(os.path.join(target, "templates",
                                                    "ingress-0.yaml")))
        self.assertTrue(os.path.exists(os.path.join(target, "values.yaml")))
        chart = yaml.safe_load(self.read(os.path.join(target, "Chart.yaml")))
        self.assertTrue(chart["name"])

    def test_chart_doc_editing_writes_crd_changes(self):
        root = self._make_chart()
        a = self.new_app()
        a.edit_chart(root)
        a.open_helm_doc(0)
        a.expanded |= {"metadata", "spec", "spec.rules", "spec.rules[0]"}
        a.rebuild_rows()
        self.select_row(a, ["spec", "rules", 0, "host"])
        a.on_key(ENTER)
        for ch in "new.example.com":
            a.on_key(ch)
        a.on_key(ENTER)
        a.return_to_helm()
        a.generate_helm(root)
        written = self.read(os.path.join(root, "templates", "ingress.yaml"))
        self.assertIn("new.example.com", written)
        self.assertIn("{{ .Values.name }}", written)


if __name__ == "__main__":
    unittest.main()
