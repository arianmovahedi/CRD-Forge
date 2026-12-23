"""Unit tests for crdforge_py.cli using Click's CliRunner."""
from __future__ import annotations

import os
import unittest
from unittest import mock

from click.testing import CliRunner

from crdforge_py import cli, config, tui

from tests.base import BaseCase


class CliTests(BaseCase):
    def setUp(self):
        super().setUp()
        self.runner = CliRunner()

    def invoke(self, *args, **kwargs):
        return self.runner.invoke(cli.cli, list(args), **kwargs)

    def test_help_and_version(self):
        res = self.invoke("--help")
        self.assertEqual(res.exit_code, 0)
        self.assertIn("edit", res.output)
        self.assertIn("helm", res.output)
        res = self.invoke("--version")
        self.assertEqual(res.exit_code, 0)
        self.assertIn("crdforge 0.1.0", res.output)

    def test_config_output(self):
        res = self.invoke("config")
        self.assertEqual(res.exit_code, 0)
        self.assertIn("# config file:", res.output)
        self.assertIn("indent = 2", res.output)
        self.assertIn("file does not exist yet", res.output)

    def test_config_existing_file(self):
        self.write("config.toml", "indent = 4\n")
        res = self.invoke("config")
        self.assertEqual(res.exit_code, 0)
        self.assertIn("indent = 4", res.output)
        self.assertNotIn("does not exist", res.output)

    def test_config_edit_success_and_error(self):
        with mock.patch.object(config, "edit") as edit:
            res = self.invoke("config", "edit")
        self.assertEqual(res.exit_code, 0)
        edit.assert_called_once()
        self.assertIn("saved", res.output)
        with mock.patch.object(config, "edit",
                                side_effect=config.ConfigError("bad")):
            res = self.invoke("config", "edit")
        self.assertNotEqual(res.exit_code, 0)
        self.assertIn("bad", res.output)

    def test_doc_list_and_page(self):
        res = self.invoke("doc", "--list")
        self.assertEqual(res.exit_code, 0)
        self.assertIn("overview", res.output)
        self.assertIn("cmd-edit", res.output)
        res = self.invoke("doc", "--page", "overview")
        self.assertEqual(res.exit_code, 0)
        self.assertIn("crdforge", res.output)
        res = self.invoke("doc", "--page", "unknown-page-xyz")
        self.assertEqual(res.exit_code, 1)
        self.assertIn("unknown page", res.output)

    def test_helm_init(self):
        res = self.invoke("helm", "init", self.tmp, "--name", "demo")
        self.assertEqual(res.exit_code, 0)
        self.assertIn("created", res.output)
        self.assertTrue(os.path.exists(os.path.join(self.tmp, "demo", "Chart.yaml")))

    def test_edit_dispatch(self):
        with mock.patch.object(tui, "run_with_file") as run_file:
            res = self.invoke("edit", "a.yaml")
        self.assertEqual(res.exit_code, 0)
        run_file.assert_called_once_with("a.yaml")
        with mock.patch.object(tui, "run_with_chart") as run_chart:
            res = self.invoke("edit", "chart", "mychart")
        self.assertEqual(res.exit_code, 0)
        run_chart.assert_called_once_with("mychart")

    def test_edit_usage_errors(self):
        res = self.invoke("edit")
        self.assertEqual(res.exit_code, 2)
        self.assertIn("usage", res.output.lower())
        res = self.invoke("edit", "a", "b")
        self.assertEqual(res.exit_code, 2)

    def test_default_tui_dispatch(self):
        with mock.patch.object(tui, "run") as run:
            res = self.invoke()
        self.assertEqual(res.exit_code, 0)
        run.assert_called_once()

    def test_edit_help(self):
        res = self.invoke("edit", "--help")
        self.assertEqual(res.exit_code, 0)
        self.assertIn("chart", res.output)


if __name__ == "__main__":
    unittest.main()
