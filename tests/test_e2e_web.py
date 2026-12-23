"""End-to-end tests for the real FastAPI docs server."""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time
import unittest
import urllib.error
import urllib.request

from tests.base import BaseCase


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class WebServerE2ETests(BaseCase):
    @classmethod
    def setUpClass(cls):
        # Shared server for this class; created once to keep the suite fast.
        cls._tmp = __import__("tempfile").TemporaryDirectory(
            prefix="crdforge-web-test-")
        cls.port = _free_port()
        env = dict(os.environ)
        env["CRDFORGE_CONFIG"] = os.path.join(cls._tmp.name, "config.toml")
        env["PYTHONPATH"] = ROOT + os.pathsep + env.get("PYTHONPATH", "")
        cls.base = f"http://127.0.0.1:{cls.port}"
        cls.proc = subprocess.Popen(
            [sys.executable, "-m", "crdforge_py", "doc", "--web",
             "--no-open", "--host", "127.0.0.1", "--port", str(cls.port)],
            cwd=ROOT, env=env,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        deadline = time.monotonic() + 15
        last_err = None
        while time.monotonic() < deadline:
            if cls.proc.poll() is not None:
                raise RuntimeError("docs server exited early: %s" % cls.proc.returncode)
            try:
                with urllib.request.urlopen(cls.base + "/api/pages", timeout=1) as resp:
                    if resp.status == 200:
                        return
            except Exception as exc:  # server may still be starting
                last_err = exc
                time.sleep(0.1)
        cls.proc.terminate()
        raise RuntimeError("docs server did not start: %s" % last_err)

    @classmethod
    def tearDownClass(cls):
        try:
            cls.proc.terminate()
            try:
                cls.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                cls.proc.kill()
                cls.proc.wait(timeout=5)
        finally:
            cls._tmp.cleanup()

    def get(self, path):
        with urllib.request.urlopen(self.base + path, timeout=5) as resp:
            return resp.status, resp.read().decode("utf-8")

    def post(self, path, payload):
        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            self.base + path, data=data,
            headers={"Content-Type": "application/json"}, method="POST",
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))

    def test_static_pages(self):
        for path, needle in (("/", "<html"), ("/app.css", ""), ("/app.js", "")):
            status, body = self.get(path)
            self.assertEqual(status, 200)
            self.assertTrue(body)
            if needle:
                self.assertIn(needle, body.lower())

    def test_pages_api(self):
        status, body = self.get("/api/pages")
        self.assertEqual(status, 200)
        data = json.loads(body)
        self.assertIn("categories", data)
        self.assertIn("pages", data)
        self.assertTrue(data["pages"])

    def test_kinds_and_schema_api(self):
        status, body = self.get("/api/kinds?q=cluster")
        self.assertEqual(status, 200)
        data = json.loads(body)
        self.assertTrue(any(k["key"] == "cluster" for k in data["kinds"]))
        status, body = self.get("/api/schema/cluster")
        self.assertEqual(status, 200)
        schema = json.loads(body)
        self.assertEqual(schema["kind"], "Cluster")
        with self.assertRaises(urllib.error.HTTPError) as cm:
            self.get("/api/schema/nope")
        self.assertEqual(cm.exception.code, 404)
        cm.exception.close()

    def test_emit_and_template_and_path_api(self):
        status, data = self.post("/api/emit", {
            "key": "cluster",
            "values": {"metadata": {"name": "db"}, "spec": {"instances": 2}},
            "comments": False,
            "indent": 2,
            "wrap": 78,
        })
        self.assertEqual(status, 200)
        self.assertIn("instances: 2", data["yaml"])
        self.assertEqual(data["warnings"], [])
        status, data = self.post("/api/render-template", {
            "template": "{{ .Values.name | upper }}",
            "values": "name: web\n",
        })
        self.assertEqual(status, 200)
        self.assertEqual(data["output"], "WEB")
        status, data = self.post("/api/path", {"save_dir": "out", "name": "db"})
        self.assertEqual(status, 200)
        self.assertEqual(data["path"], os.path.join("out", "db.yaml"))

    def test_config_api(self):
        status, body = self.get("/api/config")
        self.assertEqual(status, 200)
        data = json.loads(body)
        self.assertIn("config", data)
        self.assertIn("toml", data)

    def test_server_still_running(self):
        self.assertIsNone(self.proc.poll())


if __name__ == "__main__":
    unittest.main()
