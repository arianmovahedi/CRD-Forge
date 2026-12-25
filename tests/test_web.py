"""Unit tests for crdforge_py.web endpoint functions."""
from __future__ import annotations

import json
import unittest

from crdforge_py import web

from tests.base import BaseCase


def _json(resp):
    return json.loads(resp.body.decode("utf-8"))


class WebEndpointTests(BaseCase):
    def test_pages_endpoint(self):
        data = _json(web.api_pages())
        self.assertIn("categories", data)
        self.assertIn("pages", data)
        self.assertIn("defaultConfig", data)
        self.assertIn("configDocs", data)
        self.assertIn("configPath", data)

    def test_config_endpoint(self):
        self.write("config.toml", "indent = 4\n")
        data = _json(web.api_config())
        self.assertEqual(data["config"]["indent"], 4)
        self.assertIn("indent = 4", data["toml"])
        self.assertTrue(data["path"].endswith("config.toml"))

    def test_kinds_endpoint_search(self):
        data = _json(web.api_kinds(""))
        self.assertEqual(data["total"], 361)
        self.assertTrue(data["kinds"])
        self.assertTrue(data["sections"])
        self.assertEqual(len(data["kinds"]), 80)
        self.assertEqual(len(data["sections"]), 28)
        for section in ("Cilium", "Traefik", "Istio", "Strimzi Kafka",
                        "KubeVirt", "MetalLB", "External Secrets Operator",
                        "Kubeadm", "Longhorn", "Node Configurations"):
            self.assertIn(section, data["sections"])
        pod = _json(web.api_kinds("pod"))
        self.assertTrue(any(k["key"] == "pod" for k in pod["kinds"]))
        self.assertLessEqual(len(pod["kinds"]), 80)
        kubeadm = _json(web.api_kinds("kubeadm"))
        self.assertTrue(any(k["key"] == "initconfiguration"
                            for k in kubeadm["kinds"]))
        self.assertEqual(kubeadm["total"], 361)
        self.assertEqual(kubeadm["sections"], data["sections"])

    def test_schema_endpoint(self):
        data = _json(web.api_schema("cluster"))
        self.assertEqual(data["kind"], "Cluster")
        self.assertEqual(data["api_version"], "postgresql.cnpg.io/v1")
        self.assertEqual(data["root"]["kind"]["ty"], "object")
        missing = web.api_schema("nope")
        self.assertEqual(missing.status_code, 404)
        self.assertIn("error", _json(missing))

    def test_emit_endpoint(self):
        body = web.EmitBody(key="cluster", values={"metadata": {"name": "db"},
                                                    "spec": {"instances": 2}},
                            comments=False, indent=4, wrap=60)
        data = _json(web.api_emit(body))
        self.assertIn("instances: 2", data["yaml"])
        self.assertIn("    name: db", data["yaml"])
        self.assertIn("warnings", data)
        bad = web.api_emit(web.EmitBody(key="nope", values={}))
        self.assertEqual(bad.status_code, 400)

    def test_emit_restores_format_after_call(self):
        from crdforge_py import emit
        emit.set_format(2, 78)
        web.api_emit(web.EmitBody(key="cluster", values={}, indent=8, wrap=40))
        self.assertEqual((emit.INDENT, emit.WRAP), (2, 78))

    def test_render_template_endpoint(self):
        body = web.RenderBody(template="{{ .Values.x | upper }}",
                              values="x: hello\n")
        data = _json(web.api_render_template(body))
        self.assertEqual(data["output"], "HELLO")

    def test_path_endpoint(self):
        self.assertEqual(_json(web.api_path(web.PathBody(save_dir=".", name="db")))["path"], "db.yaml")
        self.assertEqual(_json(web.api_path(web.PathBody(save_dir="out", name="db")))["path"],
                         "out/db.yaml")
        self.assertEqual(web.emit_path("", ""), "KIND.yaml")

    def test_static_files_exist(self):
        self.assertTrue(web.index().path.endswith("index.html"))
        self.assertTrue(web.app_css().path.endswith("app.css"))
        self.assertTrue(web.app_js().path.endswith("app.js"))


if __name__ == "__main__":
    unittest.main()
