"""Unit tests for crdforge_py.config."""
from __future__ import annotations

import os
import unittest

from crdforge_py import config, emit

from tests.base import BaseCase


class ConfigTests(BaseCase):
    def test_defaults_match_docs(self):
        self.assertEqual(set(config.DEFAULTS), set(config.DOCS))
        self.assertEqual(config.DEFAULTS["indent"], 2)
        self.assertEqual(config.DEFAULTS["web_port"], 8999)
        self.assertTrue(config.DEFAULTS["line_numbers"])
        self.assertIn("line_numbers", config.DOCS)

    def test_line_numbers_config_and_env(self):
        self.write("config.toml", "line_numbers = false\n")
        self.assertFalse(config.load()["line_numbers"])
        old = os.environ.get("CRDFORGE_LINE_NUMBERS")
        try:
            os.environ["CRDFORGE_LINE_NUMBERS"] = "false"
            self.write("config.toml", "line_numbers = true\n")
            self.assertFalse(config.load()["line_numbers"])
            os.environ["CRDFORGE_LINE_NUMBERS"] = "1"
            self.assertTrue(config.load()["line_numbers"])
        finally:
            if old is None:
                os.environ.pop("CRDFORGE_LINE_NUMBERS", None)
            else:
                os.environ["CRDFORGE_LINE_NUMBERS"] = old
        text = config.dump()
        self.assertIn("line_numbers = ", text)

    def test_config_path_honors_env(self):
        self.assertEqual(config.config_path(), os.path.join(self.tmp, "config.toml"))

    def test_dump_has_all_keys_and_values(self):
        text = config.dump({"indent": 4, "comments": False})
        self.assertIn("indent = 4", text)
        self.assertIn("comments = false", text)
        self.assertIn("save_dir = \".\"", text)

    def test_load_missing_file_returns_defaults(self):
        cfg = config.load()
        self.assertEqual(cfg, config.DEFAULTS)
        self.assertIsNot(config.load(), config.DEFAULTS)

    def test_load_applies_and_clamps(self):
        self.write("config.toml",
                   'indent = 99\ncomments = false\nsave_dir = "out"\n'
                   'wrap = 5\nweb_port = 1\nunknown = "x"\n')
        cfg = config.load()
        self.assertEqual(cfg["indent"], 16)
        self.assertEqual(cfg["wrap"], 20)
        self.assertEqual(cfg["web_port"], 1024)
        self.assertEqual(cfg["comments"], False)
        self.assertEqual(cfg["save_dir"], "out")
        self.assertEqual(emit.INDENT, 16)
        self.assertEqual(emit.WRAP, 20)

    def test_load_ignores_wrong_types_and_empty_strings(self):
        self.write("config.toml", 'indent = "4"\nhelm_dir = ""\ncomments = "no"\n')
        cfg = config.load()
        self.assertEqual(cfg["indent"], 2)
        self.assertEqual(cfg["helm_dir"], "helm-chart")
        self.assertEqual(cfg["comments"], True)

    def test_load_safe_on_broken_toml(self):
        self.write("config.toml", "indent = = 2\n")
        cfg = config.load_safe()
        self.assertEqual(cfg["indent"], 2)

    def test_ensure_file_creates_defaults(self):
        path = config.ensure_file()
        self.assertTrue(os.path.exists(path))
        self.assertIn("indent = 2", self.read(path))
        first = self.read(path)
        config.ensure_file()
        self.assertEqual(self.read(path), first)

    def test_mini_parse_fallback(self):
        parsed = config._mini_parse(
            '# c\nindent = 4\ncomments = false\nsave_dir = "a"\n')
        self.assertEqual(parsed, {"indent": 4, "comments": False, "save_dir": "a"})

    def test_get_returns_current_or_default(self):
        config.load()
        self.assertEqual(config.get("indent"), 2)
        self.assertEqual(config.get("web_port"), 8999)


if __name__ == "__main__":
    unittest.main()
