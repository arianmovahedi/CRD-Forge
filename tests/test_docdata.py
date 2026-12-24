"""Unit tests for crdforge_py.docdata and the docs page data."""
from __future__ import annotations

import unittest

from crdforge_py import docdata

from tests.base import BaseCase


class DocsPageDataTests(unittest.TestCase):
    def test_ids_are_unique(self):
        ids = [p["id"] for p in docdata.PAGES]
        self.assertEqual(len(ids), len(set(ids)))

    def test_every_page_has_required_fields(self):
        for p in docdata.PAGES:
            with self.subTest(page=p.get("id")):
                self.assertTrue(p["id"])
                self.assertTrue(p["category"])
                self.assertTrue(p["title"])
                self.assertTrue(p["summary"])
                self.assertTrue(p["body"])
                self.assertIsInstance(p["demo"], dict)
                if p["demo"]:
                    self.assertIn("frames", p["demo"])

    def test_categories_built_from_pages(self):
        self.assertEqual(len(docdata.CATEGORIES), len(set(docdata.CATEGORIES)))
        for cat in docdata.CATEGORIES:
            self.assertTrue(docdata.in_category(cat))
        self.assertIn("Start here", docdata.CATEGORIES)
        self.assertIn("CLI commands", docdata.CATEGORIES)

    def test_cli_tools_and_kubeadm_pages(self):
        self.assertIn("CLI Tools", docdata.CATEGORIES)
        self.assertEqual(
            [p["id"] for p in docdata.in_category("CLI Tools")],
            ["cli-overview", "cli-cilium", "cli-vault", "cli-cnpg", "cli-argo"])
        self.assertIsNotNone(docdata.by_id("kubeadm-configs"))

    def test_by_id_known_and_unknown(self):
        page = docdata.by_id("overview")
        self.assertIsNotNone(page)
        self.assertEqual(page["title"], "Overview")
        self.assertIsNone(docdata.by_id("no-such-page"))

    def test_search(self):
        self.assertEqual(len(docdata.search("")), len(docdata.PAGES))
        hits = docdata.search("helm")
        self.assertTrue(hits)
        self.assertTrue(any("helm" in (p["title"] + p["body"]).lower() for p in hits))
        self.assertEqual(docdata.search("zzz-no-match-zzz"), [])

    def test_widget_helpers(self):
        self.assertEqual(docdata.tui()["type"], "tui")
        self.assertEqual(docdata.config_widget("indent"),
                         {"type": "config", "focus": "indent"})
        self.assertEqual(docdata.kubectl_widget()["type"], "kubectl")
        self.assertEqual(docdata.helm_widget()["type"], "helm")
        self.assertEqual(docdata.search_widget("pod")["query"], "pod")

    def test_demo_nested_frames(self):
        d = docdata.demo("t", [("a", ["x"])])
        self.assertEqual(d["frames"][0]["key"], "a")
        d2 = docdata.demo("t", ("a", ["x"]), ("b", ["y"]))
        self.assertEqual([f["key"] for f in d2["frames"]], ["a", "b"])


class MarkdownTests(unittest.TestCase):
    def test_markdown_styles(self):
        lines = docdata.render_markdown(
            "# Title\n\n## Sub\n\nText with `code` and **bold** and [link](u).\n\n"
            "- bullet\n\n> note\n\n```sh\necho hi\n```\n\n| a | b |\n| --- | --- |\n| 1 | 2 |\n"
        )
        styles = {s for _t, s in lines}
        text = "\n".join(t for t, _s in lines)
        self.assertIn("h1", styles)
        self.assertIn("h2", styles)
        self.assertIn("code", styles)
        self.assertIn("bullet", styles)
        self.assertIn("note", styles)
        self.assertIn("table", styles)
        self.assertIn("Title", text)
        self.assertIn("code", text)
        self.assertIn("bold", text)
        self.assertIn("link (u)", text)
        self.assertIn("echo hi", text)

    def test_wide_text_wraps(self):
        long = "word " * 60
        lines = docdata.render_markdown(long, width=30)
        self.assertTrue(lines)
        self.assertTrue(all(len(t) <= 32 for t, _s in lines))

    def test_inline_helpers(self):
        self.assertEqual(docdata._inline("`a` **b** [c](d)"), "a b c (d)")


if __name__ == "__main__":
    unittest.main()
