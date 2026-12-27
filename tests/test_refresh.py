"""Unit tests for crdforge_py.refresh offline helpers."""
from __future__ import annotations

import contextlib
import io
import json
import os
import unittest

import yaml

from crdforge_py import refresh, schema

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

    def test_source_lists_are_unique_and_include_new_ecosystems(self):
        names = [name for _url, name in refresh.FILES]
        self.assertEqual(len(names), len(set(names)))
        self.assertEqual(len(names), 201)
        self.assertEqual(len(refresh.BUNDLES), 3)
        bundles = "\n".join(refresh.BUNDLES)
        for needle in ("rook", "traefik", "istio"):
            self.assertIn(needle, bundles)
        for filename in (
            "cilium.io_ciliumpodippools.yaml",
            "secrets.hashicorp.com_csisecrets.yaml",
            "gateway.networking.k8s.io_tcproutes.yaml",
            "config.grafana.com_projectconfigs.yaml",
            "kafka.strimzi.io_kafkatopics.yaml",
            "metallb.io_ipaddresspools.yaml",
            "external-secrets.io_externalsecrets.yaml",
        ):
            self.assertIn(filename, set(names))

    def test_every_registry_file_is_downloaded_or_documented_as_manual(self):
        covered = {name for _url, name in refresh.FILES}
        manual_prefixes = (
            "native_",
            "ceph.rook.io_", "objectbucket.io_", "traefik.io_",
            "networking.istio.io_", "security.istio.io_",
            "telemetry.istio.io_", "extensions.istio.io_",
            "kubevirt.io_", "cdi.kubevirt.io_", "instancetype.kubevirt.io_",
            "snapshot.kubevirt.io_", "backup.kubevirt.io_",
            "clone.kubevirt.io_", "export.kubevirt.io_",
            "migrations.kubevirt.io_", "pool.kubevirt.io_",
            "kubeadm.k8s.io_", "kubelet.config.k8s.io_",
            "kubeproxy.config.k8s.io_", "kubescheduler.config.k8s.io_",
            "kubecontrollermanager.config.k8s.io_",
            "kind.x-k8s.io_", "containerd.config.k8s.io_",
            "crio.config.k8s.io_", "cni.config.k8s.io_",
            "nodeconfig.k8s.io_", "longhorn.io_",
            "systemd.config.k8s.io_", "chrony.config.k8s.io_",
            "etcd.config.k8s.io_", "haproxy.config.k8s.io_",
            "bind9.config.k8s.io_",
            "keycloak.org_", "bitnami.com_", "pxc.percona.com_",
            "psmdb.percona.com_", "pgv2.percona.com_",
            "databases.spotahome.com_", "clickhouse.altinity.com_",
            "clickhouse-keeper.altinity.com_", "clickhouse.com_",
            "redis.redis.opstreelabs.in_",
        )
        missing = [
            entry.file for entry in schema.BUNDLED
            if entry.file not in covered
            and not entry.file.startswith(manual_prefixes)
        ]
        self.assertEqual(missing, [])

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
