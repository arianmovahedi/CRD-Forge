"""Unit tests for crdforge_py.refresh offline helpers."""
from __future__ import annotations

import contextlib
import io
import json
import os
import unittest

import yaml

from crdforge_py import refresh

from tests.base import BaseCase


class RefreshTests(BaseCase):
    def test_bundled_filename(self):
        self.assertEqual(refresh.bundled_filename("pod"), "native_pod.yaml")

    def test_split_bundle(self):
        text = (
            "apiVersion: apiextensions.k8s.io/v1\n"
            "kind: CustomResourceDefinition\n"
            "metadata:\n  name: widgets.example.io\n"
            "spec: {}\n"
            "---\n"
            "not: a crd\n"
            "---\n"
            "apiVersion: v1\nkind: ConfigMap\nmetadata: {name: x}\n"
        )
        out = os.path.join(self.tmp, "out")
        os.makedirs(out)
        with contextlib.redirect_stdout(io.StringIO()):
            written = refresh.split_bundle(text, out)
        self.assertEqual(written, 1)
        path = os.path.join(out, "example.io_widgets.yaml")
        self.assertTrue(os.path.exists(path))
        doc = yaml.safe_load(self.read(path))
        self.assertEqual(doc["spec"], {})

    def test_inline_refs_and_int_or_string(self):
        defs = {
            "A": {"type": "object", "properties": {
                "b": {"$ref": "#/definitions/B"},
                "q": {"format": "int-or-string", "description": "quantity"},
                "any": {"anyOf": [{"type": "integer"}, {"type": "string"}]},
            }},
            "B": {"type": "object", "properties": {"x": {"type": "string"}}},
        }
        out = refresh._inline({"$ref": "#/definitions/A"}, defs, [])
        props = out["properties"]
        self.assertEqual(props["b"]["properties"]["x"]["type"], "string")
        self.assertTrue(props["q"]["x-kubernetes-int-or-string"])
        self.assertTrue(props["any"]["x-kubernetes-int-or-string"])

    def test_inline_cycle_and_unknown(self):
        defs = {"A": {"type": "object", "properties": {
            "self": {"$ref": "#/definitions/A"}}}}
        out = refresh._inline({"$ref": "#/definitions/A"}, defs, [])
        self.assertEqual(out["properties"]["self"], {})
        with self.assertRaises(ValueError):
            refresh._inline({"$ref": "#/definitions/Missing"}, defs, [])

    def test_extract_generates_native_crds(self):
        defs = {}
        for item in refresh.NATIVE:
            defs[item["definition"]] = {
                "type": "object",
                "properties": {
                    "apiVersion": {"type": "string"},
                    "kind": {"type": "string"},
                    "metadata": {"type": "object"},
                    "status": {"type": "object"},
                    "spec": {"type": "object", "properties": {
                        "value": {"type": "string", "description": "A value."},
                    }},
                },
            }
        out = os.path.join(self.tmp, "native")
        os.makedirs(out)
        with contextlib.redirect_stdout(io.StringIO()):
            refresh.extract(json.dumps({"definitions": defs}), out)
        for item in refresh.NATIVE:
            path = os.path.join(out, refresh.bundled_filename(item["key"]))
            self.assertTrue(os.path.exists(path), item["key"])
        pod = yaml.safe_load(self.read(os.path.join(out, "native_pod.yaml")))
        self.assertEqual(pod["spec"]["names"]["kind"], "Pod")
        self.assertEqual(pod["spec"]["group"], "")
        props = pod["spec"]["versions"][0]["schema"]["openAPIV3Schema"]["properties"]
        self.assertIn("spec", props)
        self.assertNotIn("status", props)

    def test_extract_missing_definitions(self):
        with self.assertRaises(ValueError):
            refresh.extract(json.dumps({"definitions": {}}), self.tmp)


if __name__ == "__main__":
    unittest.main()
