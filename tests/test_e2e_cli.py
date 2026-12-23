"""End-to-end tests that run the real CLI as a subprocess."""
from __future__ import annotations

import os
import subprocess
import sys
import unittest

import yaml

from tests.base import BaseCase


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class CliSubprocessTests(BaseCase):
    def run_cli(self, *args, cwd=None):
        env = dict(os.environ)
        env["CRDFORGE_CONFIG"] = os.path.join(self.tmp, "config.toml")
        env["PYTHONPATH"] = ROOT + os.pathsep + env.get("PYTHONPATH", "")
        return subprocess.run(
            [sys.executable, "-m", "crdforge_py", *args],
            cwd=cwd or ROOT,
            env=env,
            capture_output=True,
            text=True,
            timeout=30,
        )

    def test_help_and_version(self):
        res = self.run_cli("--help")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("Usage:", res.stdout)
        self.assertIn("edit", res.stdout)
        res = self.run_cli("--version")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("crdforge 0.1.0", res.stdout)

    def test_helm_init_creates_chart(self):
        out = os.path.join(self.tmp, "charts")
        res = self.run_cli("helm", "init", out, "--name", "web")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("created", res.stdout)
        root = os.path.join(out, "web")
        chart = yaml.safe_load(self.read(os.path.join(root, "Chart.yaml")))
        self.assertEqual(chart["name"], "web")
        self.assertTrue(os.path.exists(os.path.join(root, "templates", "NOTES.txt")))
        self.assertTrue(os.path.exists(
            os.path.join(root, "templates", "tests", "test-connection.yaml")))

    def test_config_command_with_file(self):
        self.write("config.toml", "indent = 4\ncomments = false\n")
        res = self.run_cli("config")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("indent = 4", res.stdout)
        self.assertIn("comments = false", res.stdout)
        self.assertIn(os.path.join(self.tmp, "config.toml"), res.stdout)

    def test_doc_list_and_plain_page(self):
        res = self.run_cli("doc", "--list")
        self.assertEqual(res.returncode, 0, res.stderr)
        lines = [ln for ln in res.stdout.splitlines() if ln.strip()]
        self.assertGreater(len(lines), 30)
        self.assertTrue(any(ln.startswith("overview") for ln in lines))
        res = self.run_cli("doc", "--page", "overview")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("crdforge", res.stdout)
        res = self.run_cli("doc", "--page", "nope")
        self.assertEqual(res.returncode, 1)
        self.assertIn("unknown page", res.stderr)

    def test_edit_usage_error(self):
        res = self.run_cli("edit")
        self.assertEqual(res.returncode, 2)
        self.assertIn("usage", (res.stdout + res.stderr).lower())

    def test_package_module_compile(self):
        res = subprocess.run(
            [sys.executable, "-m", "compileall", "-q",
             os.path.join(ROOT, "crdforge_py")],
            capture_output=True, text=True, timeout=60,
        )
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)


if __name__ == "__main__":
    unittest.main()
