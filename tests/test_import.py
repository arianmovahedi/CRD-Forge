"""Unit tests for crdforge_py.import."""
from __future__ import annotations

import unittest

import importlib

imp = importlib.import_module("crdforge_py.import")

from tests.base import BaseCase


class ImportTests(BaseCase):
    def test_import_single_manifest(self):
        docs = imp.import_str(
            "apiVersion: postgresql.cnpg.io/v1\nkind: Cluster\n"
            "metadata:\n  name: db\nspec:\n  instances: 3\nstatus:\n  x: 1\n")
        self.assertEqual(len(docs), 1)
        self.assertEqual(docs[0].crd_key, "cluster")
        self.assertEqual(docs[0].values,
                         {"metadata": {"name": "db"}, "spec": {"instances": 3}})

    def test_import_multi_document(self):
        text = (
            "apiVersion: v1\nkind: ConfigMap\nmetadata:\n  name: a\n---\n"
            "apiVersion: apps/v1\nkind: Deployment\nmetadata:\n  name: b\n"
        )
        docs = imp.import_str(text)
        self.assertEqual([d.crd_key for d in docs], ["configmap", "deployment"])

    def test_import_file(self):
        path = self.write("m.yaml", "apiVersion: v1\nkind: ConfigMap\nmetadata:\n  name: a\n")
        docs = imp.import_file(path)
        self.assertEqual(docs[0].crd_key, "configmap")

    def test_import_errors(self):
        cases = [
            ("- a\n- b\n", "not a YAML mapping"),
            ("foo: bar\n", "no apiVersion/kind"),
            ("apiVersion: other/v1\nkind: Unknown\n", "unsupported resource"),
            ("", "no YAML documents"),
        ]
        for text, needle in cases:
            with self.subTest(text=text):
                with self.assertRaises(ValueError) as cm:
                    imp.import_str(text)
                self.assertIn(needle, str(cm.exception))

    def test_import_bad_later_document(self):
        text = ("apiVersion: v1\nkind: ConfigMap\nmetadata: {name: a}\n---\n"
                "apiVersion: apps/v1\nkind: Deployment\nmetadata: {name: b}\n---\n"
                "foo: bar\n")
        with self.assertRaises(ValueError) as cm:
            imp.import_str(text)
        self.assertIn("document 3", str(cm.exception))

    def test_import_invalid_yaml(self):
        with self.assertRaises(ValueError):
            imp.import_str("apiVersion: [unclosed\n")


if __name__ == "__main__":
    unittest.main()
