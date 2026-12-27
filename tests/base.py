"""Shared test case helpers: temp config, temp files, and App key driving."""
from __future__ import annotations

import os
import tempfile
import unittest

from crdforge_py import app as appmod
from crdforge_py import config, emit


class BaseCase(unittest.TestCase):
    """Isolate config and emitter globals and give each test a temp directory."""

    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory(prefix="crdforge-test-")
        self.addCleanup(self._tmpdir.cleanup)
        self.tmp = self._tmpdir.name
        self._old_config = os.environ.get("CRDFORGE_CONFIG")
        os.environ["CRDFORGE_CONFIG"] = os.path.join(self.tmp, "config.toml")
        config.load_safe()
        emit.set_format(2, 78)

    def tearDown(self):
        if self._old_config is None:
            os.environ.pop("CRDFORGE_CONFIG", None)
        else:
            os.environ["CRDFORGE_CONFIG"] = self._old_config
        config._current = dict(config.DEFAULTS)
        emit.set_format(2, 78)

    def write(self, relpath, text):
        path = os.path.join(self.tmp, relpath)
        os.makedirs(os.path.dirname(path) or self.tmp, exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
        return path

    def read(self, path):
        with open(path, encoding="utf-8") as fh:
            return fh.read()

    def new_app(self):
        return appmod.App(role="all")

    @staticmethod
    def press(a, *keys):
        for key in keys:
            a.on_key(key)

    @staticmethod
    def row_index(a, path):
        want = appmod.path_str(path)
        for i, row in enumerate(a.rows):
            if appmod.path_str(row.path) == want:
                return i
        return None

    @staticmethod
    def select_row(a, path):
        idx = BaseCase.row_index(a, path)
        if idx is None:
            raise AssertionError("row not found: %r" % (path,))
        a.tree_sel = idx
        return a.selected()
