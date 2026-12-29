"""Tests for loading all Helm chart templates and CLI chart edit aliases."""
from __future__ import annotations

import os
import unittest
from unittest import mock

from click.testing import CliRunner

from crdforge_py import app as appmod, diagram
from crdforge_py.cli import cli
from tests.base import BaseCase


class HelmLoadAllTests(BaseCase):
    def _make_chart(self, count=40):
        root = os.path.join(self.tmp, "big-chart")
        self.write("big-chart/Chart.yaml",
                   "apiVersion: v2\nname: big-chart\nversion: 0.1.0\n")
        self.write("big-chart/values.yaml", "name: demo\n")
        self.write("big-chart/templates/tests/test.yaml",
                   "apiVersion: v1\nkind: ConfigMap\nmetadata:\n  name: test\n")
        written = 0
        for i in range(count):
            name = f"t{i:02d}.yaml"
            if i % 3 == 0:
                text = ("apiVersion: v1\nkind: ConfigMap\nmetadata:\n"
                        f"  name: {{{{ .Values.name }}}}-{i}\n")
            elif i % 3 == 1:
                # StatefulSet is not in the bundled registry; it must still load.
                text = ("apiVersion: apps/v1\nkind: StatefulSet\nmetadata:\n"
                        f"  name: db-{i}\n")
            else:
                # Unknown function forces the placeholder fallback.
                text = ("apiVersion: example.com/v1\nkind: CustomThing\nmetadata:\n"
                        f"  name: {{{{ customFn .Values.name }}}}-{i}\n")
            self.write(os.path.join("big-chart", "templates", name), text)
            written += 1
        # One file with two documents must keep both documents.
        self.write("big-chart/templates/multi.yaml",
                   "apiVersion: v1\nkind: ConfigMap\nmetadata:\n  name: multi-a\n"
                   "---\napiVersion: v1\nkind: ConfigMap\nmetadata:\n  name: multi-b\n")
        return root, count + 2

    def test_chart_loads_all_templates_generic_kinds_and_diagram(self):
        root, expected = self._make_chart(38)
        a = self.new_app()
        a.edit_chart(root)
        self.assertEqual(a.screen, appmod.SCREEN_HELM)
        self.assertEqual(len(a.staged), expected)
        self.assertIn(f"{expected} template(s)", a.message)
        kinds = [crd.kind for crd, _values in a.staged]
        self.assertIn("StatefulSet", kinds)
        self.assertIn("CustomThing", kinds)
        self.assertEqual(kinds.count("ConfigMap"), 15)
        # Diagram model sees every loaded document.
        model = diagram.build_model(a.all_docs())
        self.assertEqual(model["item_count"], expected)
        # Write the chart back: every file name stays, multi docs are combined.
        a.generate_helm(root)
        multi = self.read(os.path.join(root, "templates", "multi.yaml"))
        self.assertIn("multi-a", multi)
        self.assertIn("multi-b", multi)
        self.assertIn("---", multi)
        self.assertTrue(os.path.isfile(os.path.join(root, "templates", "t31.yaml")))
        self.assertIn("{{ .Values.name }}",
                      self.read(os.path.join(root, "templates", "t00.yaml")))
        self.assertIn("customFn",
                      self.read(os.path.join(root, "templates", "t02.yaml")))

    def test_helm_edit_and_edit_helm_cli_aliases(self):
        runner = CliRunner()
        with mock.patch("crdforge_py.tui.run_with_chart") as run:
            res = runner.invoke(cli, ["helm", "edit", "/tmp/chart-a"])
            self.assertEqual(res.exit_code, 0, res.output)
            run.assert_called_once_with("/tmp/chart-a")
        with mock.patch("crdforge_py.tui.run_with_chart") as run:
            res = runner.invoke(cli, ["edit", "helm", "/tmp/chart-b"])
            self.assertEqual(res.exit_code, 0, res.output)
            run.assert_called_once_with("/tmp/chart-b")
        with mock.patch("crdforge_py.tui.run_with_chart") as run:
            res = runner.invoke(cli, ["edit", "chart", "/tmp/chart-c"])
            self.assertEqual(res.exit_code, 0, res.output)
            run.assert_called_once_with("/tmp/chart-c")


if __name__ == "__main__":
    unittest.main()
