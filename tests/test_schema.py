"""Unit tests for crdforge_py.schema."""
from __future__ import annotations

import unittest

import yaml

from crdforge_py import schema

from tests.base import BaseCase


CRD_SOURCE = """
apiVersion: apiextensions.k8s.io/v1
kind: CustomResourceDefinition
metadata:
  name: widgets.example.io
spec:
  group: example.io
  names:
    kind: Widget
  versions:
    - name: v1
      storage: true
      schema:
        openAPIV3Schema:
          description: A test widget.
          required: [spec]
          properties:
            spec:
              type: object
              required: [size]
              properties:
                size:
                  type: integer
                  default: 2
                  description: Widget size.
                mode:
                  type: string
                  enum: [fast, slow]
                enabled:
                  type: boolean
                  default: true
                port:
                  x-kubernetes-int-or-string: true
                name:
                  type: string
                  pattern: "^[a-z]+$"
                labels:
                  type: object
                  additionalProperties:
                    type: string
                free:
                  type: object
                items:
                  type: array
                  items:
                    type: object
                    description: One item.
                    properties:
                      key:
                        type: string
                count:
                  type: number
            extra:
              type: string
"""


class FieldKindTests(unittest.TestCase):
    def test_type_names(self):
        cases = [
            (schema.FieldKind.Str(), "string"),
            (schema.FieldKind.Integer(), "integer"),
            (schema.FieldKind.Number(), "number"),
            (schema.FieldKind.Boolean(), "boolean"),
            (schema.FieldKind.Quantity(), "int-or-string"),
            (schema.FieldKind.Enum(["a"]), "string (enum)"),
            (schema.FieldKind.Map(schema.FieldKind.Str()), "map"),
            (schema.FieldKind.Array(schema.FieldKind.Str()), "array"),
            (schema.FieldKind.Object([]), "object"),
            (schema.FieldKind.FreeForm(), "object (free-form)"),
        ]
        for kind, expect in cases:
            self.assertEqual(kind.type_name(), expect)

    def test_object_children_only_for_object(self):
        children = [schema.Directive("a", "", schema.FieldKind.Str(), None, False)]
        self.assertEqual(schema.FieldKind.Object(children).object_children(), children)
        self.assertIsNone(schema.FieldKind.Str().object_children())
        self.assertIsNone(schema.FieldKind.Array(schema.FieldKind.Str()).object_children())

    def test_pattern_and_values_preserved(self):
        k = schema.FieldKind.Str("^a$")
        self.assertEqual(k.pattern, "^a$")
        e = schema.FieldKind.Enum(["x", "y"])
        self.assertEqual(e.values, ["x", "y"])


class RegistryTests(unittest.TestCase):
    def test_registry_has_bundled_entries(self):
        self.assertGreaterEqual(len(schema.BUNDLED), 100)
        keys = [b.key for b in schema.BUNDLED]
        self.assertEqual(len(keys), len(set(keys)))
        for b in schema.BUNDLED:
            self.assertTrue(b.key)
            self.assertTrue(b.label)
            self.assertTrue(b.api_version)
            self.assertTrue(b.file.endswith(".yaml"))

    def test_sections_cover_every_bundled_kind(self):
        covered = []
        for _name, items in schema.sections():
            covered.extend(items)
        self.assertEqual(sorted(covered), list(range(len(schema.BUNDLED))))

    def test_section_of_known_api_versions(self):
        self.assertEqual(schema.section("postgresql.cnpg.io/v1"), "CloudNativePG")
        self.assertEqual(schema.section("v1"), "Native Kubernetes")
        self.assertEqual(schema.section("ceph.rook.io/v1"), "Rook Ceph")
        self.assertEqual(schema.section("cilium.io/v2"), "Cilium")

    def test_section_override_for_argo_rollouts(self):
        b = schema.Bundled("rollout", "Rollout", "argoproj.io/v1alpha1", "", "")
        self.assertEqual(schema.section_of(b), "Argo Rollouts")

    def test_load_known_crd_and_cache(self):
        crd = schema.load_crd("cluster")
        self.assertEqual(crd.kind, "Cluster")
        self.assertEqual(crd.api_version, "postgresql.cnpg.io/v1")
        self.assertIs(schema.load_crd("cluster"), crd)

    def test_load_unknown_crd_raises(self):
        with self.assertRaises(ValueError):
            schema.load_crd("no-such-key")


class ParseTests(BaseCase):
    def test_parse_crd_tree(self):
        crd = schema.parse_crd("widget", CRD_SOURCE)
        self.assertEqual(crd.kind, "Widget")
        self.assertEqual(crd.api_version, "example.io/v1")
        self.assertEqual(crd.description, "A test widget.")
        names = [c.name for c in crd.root.kind.object_children()]
        self.assertEqual(names, ["metadata", "spec", "extra"])
        spec = crd.root.kind.object_children()[1]
        fields = {c.name: c for c in spec.kind.object_children()}
        self.assertEqual(fields["size"].kind.ty, "int")
        self.assertEqual(fields["size"].default, "2")
        self.assertTrue(fields["size"].required)
        self.assertEqual(fields["mode"].kind.ty, "enum")
        self.assertEqual(fields["mode"].kind.values, ["fast", "slow"])
        self.assertEqual(fields["enabled"].kind.ty, "bool")
        self.assertEqual(fields["enabled"].default, "true")
        self.assertEqual(fields["port"].kind.ty, "quantity")
        self.assertEqual(fields["name"].kind.pattern, "^[a-z]+$")
        self.assertEqual(fields["labels"].kind.ty, "map")
        self.assertEqual(fields["labels"].kind.value.ty, "str")
        self.assertEqual(fields["free"].kind.ty, "freeform")
        self.assertEqual(fields["items"].kind.ty, "array")
        self.assertEqual(fields["items"].kind.item_description, "One item.")
        self.assertEqual(fields["items"].kind.item.children[0].name, "key")
        self.assertEqual(fields["count"].kind.ty, "number")

    def test_parse_storage_version_is_selected(self):
        src = """
apiVersion: apiextensions.k8s.io/v1
kind: CustomResourceDefinition
spec:
  group: example.io
  names:
    kind: Widget
  versions:
    - name: v1beta1
      schema:
        openAPIV3Schema:
          properties:
            spec:
              type: string
    - name: v1
      storage: true
      schema:
        openAPIV3Schema:
          properties:
            spec:
              type: integer
"""
        crd = schema.parse_crd("widget", src)
        self.assertEqual(crd.api_version, "example.io/v1")
        spec = crd.root.kind.object_children()[1]
        self.assertEqual(spec.kind.ty, "int")

    def test_parse_invalid_inputs(self):
        with self.assertRaises(ValueError):
            schema.parse_crd("bad", "- a\n- b\n")
        with self.assertRaises(ValueError):
            schema.parse_crd("bad", "apiVersion: v1\nkind: CustomResourceDefinition\nspec: {}\n")

    def test_bundled_metadata_always_present(self):
        crd = schema.parse_crd("widget", CRD_SOURCE)
        meta = crd.root.kind.object_children()[0]
        self.assertEqual(meta.name, "metadata")
        self.assertEqual([c.name for c in meta.kind.children],
                         ["name", "namespace", "labels", "annotations"])


if __name__ == "__main__":
    unittest.main()
