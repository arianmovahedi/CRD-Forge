"""Unit tests for crdforge_py.helm."""
from __future__ import annotations

import os
import unittest

import yaml

from crdforge_py import helm, schema

from tests.base import BaseCase


class ScaffoldTests(BaseCase):
    def test_init_chart_layout(self):
        root = helm.init_chart(self.tmp, "demo")
        self.assertEqual(root, os.path.join(self.tmp, "demo"))
        for rel in ("Chart.yaml", "values.yaml", ".helmignore",
                    "templates/NOTES.txt", "templates/_helpers.tpl",
                    "templates/tests/test-connection.yaml"):
            self.assertTrue(os.path.exists(os.path.join(root, rel)), rel)
        self.assertTrue(os.path.isdir(os.path.join(root, "charts")))
        chart = yaml.safe_load(self.read(os.path.join(root, "Chart.yaml")))
        self.assertEqual(chart["name"], "demo")

    def test_scaffold_does_not_overwrite(self):
        root = helm.scaffold_chart(os.path.join(self.tmp, "c"), "c")
        path = os.path.join(root, "values.yaml")
        self.write("c/values.yaml", "keep: true\n")
        helm.scaffold_chart(root, "c")
        self.assertEqual(self.read(path), "keep: true\n")

    def test_load_tpl_files(self):
        root = helm.init_chart(self.tmp, "demo")
        self.write("demo/templates/extra.tpl", "{{- define \"x\" -}}x{{- end -}}\n")
        self.write("demo/templates/not_tpl.yaml", "a: 1\n")
        files = helm.load_tpl_files(root)
        self.assertIn("_helpers.tpl", files)
        self.assertIn("extra.tpl", files)
        self.assertNotIn("not_tpl.yaml", files)

    def test_read_chart(self):
        root = helm.init_chart(self.tmp, "demo")
        self.write("demo/templates/deploy.yaml", "apiVersion: v1\nkind: ConfigMap\n")
        # Real manifests can use any extension and are not hidden by a _ prefix.
        self.write("demo/templates/statefulset.tpl",
                   "apiVersion: apps/v1\nkind: StatefulSet\nmetadata:\n  name: db\n")
        self.write("demo/templates/plain",
                   "apiVersion: v1\nkind: Secret\nmetadata:\n  name: s\n")
        info = helm.read_chart(root)
        self.assertEqual(info["root"], os.path.abspath(root))
        self.assertIn("name: demo", info["chart_text"])
        self.assertIn("_helpers.tpl", info["tpl_files"])
        names = [n for n, _t in info["templates"]]
        self.assertIn("deploy.yaml", names)
        self.assertIn("statefulset.tpl", names)
        self.assertIn("plain", names)
        self.assertIn("tests/test-connection.yaml", names)
        # Partials and NOTES.txt are not loaded as manifests.
        self.assertNotIn("_helpers.tpl", names)
        self.assertNotIn("NOTES.txt", names)

    def test_autocomplete_helpers_and_variables(self):
        tpl = "{{ $root := . }}\n{{ range .Values.items }}\n{{ "
        res = helm.helm_autocomplete(
            tpl, cursor=len(tpl),
            values_text="items:\n  - name: one\n    port: 80\n")
        labels = [c["label"] for c in res["candidates"]]
        self.assertIn(".name", labels)
        self.assertIn(".port", labels)
        self.assertIn("$root", labels)
        res = helm.helm_autocomplete(
            "{{ range .Values.items }}{{ .na", cursor=32,
            values_text="items:\n  - name: one\n    port: 80\n")
        labels = [c["label"] for c in res["candidates"]]
        self.assertIn(".name", labels)
        self.assertNotIn("$root", labels)
        res = helm.helm_autocomplete(
            "{{ .Values.name | def", cursor=21, values_text="name: web\n")
        labels = [c["label"] for c in res["candidates"]]
        self.assertIn("default", labels)
        item = next(c for c in res["candidates"] if c["label"] == "default")
        self.assertIn("fallback", item["detail"])

    def test_read_chart_errors(self):
        with self.assertRaises(ValueError):
            helm.read_chart(os.path.join(self.tmp, "missing"))
        os.makedirs(os.path.join(self.tmp, "empty"))
        with self.assertRaises(ValueError):
            helm.read_chart(os.path.join(self.tmp, "empty"))


class MergeTests(unittest.TestCase):
    def test_merge_keeps_raw_template_and_adds_new_field(self):
        old = "apiVersion: v1\nkind: ConfigMap\nmetadata:\n  name: a\n"
        raw = ("apiVersion: v1\nkind: ConfigMap\nmetadata:\n"
               "  name: {{ .Values.name }}\n")
        new = ("apiVersion: v1\nkind: ConfigMap\nmetadata:\n  name: a\n"
               "data:\n  key: value\n")
        out = helm.merge_raw_template(old, raw, new)
        self.assertIn("{{ .Values.name }}", out)
        self.assertIn("key: value", out)

    def test_merge_noop_cases(self):
        base = "a: 1\n"
        raw = "a: 2\n"
        self.assertEqual(helm.merge_raw_template(base, raw, base), raw)
        self.assertEqual(helm.merge_raw_template(base, base, "a: 3\n"), "a: 3\n")

    def test_merge_changes_value_in_edited_line(self):
        old = "metadata:\n  name: a\n"
        raw = "metadata:\n  name: {{ .Values.name }}\n"
        new = "metadata:\n  name: b\n"
        out = helm.merge_raw_template(old, raw, new)
        self.assertEqual(out, raw)

    def test_merge_appends_when_context_missing(self):
        old = "a: 1\n"
        raw = "a: {{ .Values.a }}\n"
        new = "a: 1\nb: 2\n"
        out = helm.merge_raw_template(old, raw, new)
        self.assertIn("{{ .Values.a }}", out)
        self.assertIn("b: 2", out)

    def test_merge_keeps_user_block_after_added_label(self):
        old = ("apiVersion: v1\nkind: Vault\nmetadata:\n"
               "  labels:\n    app.kubernetes.io/name: app\n")
        new = ("apiVersion: v1\nkind: Vault\nmetadata:\n"
               "  labels:\n    app.kubernetes.io/name: app\n"
               "    app.kubernetes.io/component: database\n")
        raw = ("apiVersion: vault.banzaicloud.com/v1alpha1\nkind: Vault\n"
               "metadata:\n  labels:\n    app.kubernetes.io/name: app\n"
               "  labels:\n"
               "    {{- toYaml .Values.vault.labels | nindent 4 -}}\n"
               "{{ end }}\n")
        out = helm.merge_raw_template(old, raw, new)
        self.assertIn(
            "  labels:\n"
            "    app.kubernetes.io/name: app\n"
            "    app.kubernetes.io/component: database\n"
            "  labels:\n", out)
        self.assertTrue(out.rstrip().endswith("{{ end }}"))

    def test_merge_adds_annotation_into_existing_template_block(self):
        old = ("apiVersion: v1\nkind: ConfigMap\nmetadata:\n  name: a\n"
               "  annotations:\n    x: y\n")
        new = ("apiVersion: v1\nkind: ConfigMap\nmetadata:\n  name: a\n"
               "  annotations:\n    x: y\n"
               "    example.com/owner: team-a\n")
        raw = ("apiVersion: v1\nkind: ConfigMap\nmetadata:\n"
               "  name: {{ .Release.Name }}\n"
               "{{- if .Values.annotations }}\n  annotations:\n"
               "    {{- toYaml .Values.annotations | nindent 4 }}\n"
               "{{- end }}\ndata:\n  k: v\n")
        out = helm.merge_raw_template(old, raw, new)
        self.assertIn(
            "  annotations:\n"
            "    example.com/owner: team-a\n"
            "    {{- toYaml .Values.annotations | nindent 4 }}\n", out)
        self.assertTrue(out.startswith(raw.split("  annotations:")[0]))
        self.assertIn("{{- end }}\ndata:\n  k: v", out)

    def test_merge_adds_new_nested_map_under_existing_parent(self):
        old = ("apiVersion: v1\nkind: ConfigMap\nmetadata:\n  name: a\n")
        new = ("apiVersion: v1\nkind: ConfigMap\nmetadata:\n  name: a\n"
               "  annotations:\n    example.com/owner: team-a\n")
        raw = ("apiVersion: v1\nkind: ConfigMap\nmetadata:\n"
               "  name: {{ .Release.Name }}\n")
        out = helm.merge_raw_template(old, raw, new)
        self.assertIn(
            "  name: {{ .Release.Name }}\n"
            "  annotations:\n"
            "    example.com/owner: team-a\n", out)

    def test_merge_updates_any_field_and_adds_list_item(self):
        old = ("apiVersion: apps/v1\nkind: Deployment\nmetadata:\n  name: a\n"
               "spec:\n  replicas: 1\n  template:\n    spec:\n"
               "      containers:\n        - name: app\n")
        new = ("apiVersion: apps/v1\nkind: Deployment\nmetadata:\n  name: a\n"
               "spec:\n  replicas: 3\n  template:\n    spec:\n"
               "      containers:\n        - name: app\n"
               "        - name: sidecar\n")
        raw = ("apiVersion: apps/v1\nkind: Deployment\nmetadata:\n"
               "  name: {{ include \"chart.fullname\" . }}\n"
               "spec:\n  replicas: 1\n"
               "{{- with .Values.containers }}\n"
               "  template:\n    spec:\n      containers:\n"
               "        - name: {{ .name }}\n"
               "{{- end }}\n")
        out = helm.merge_raw_template(old, raw, new)
        self.assertIn("spec:\n  replicas: 3\n", out)
        self.assertIn("        - name: sidecar\n", out)
        self.assertIn("{{- end }}", out)

    def test_merge_updates_existing_raw_key_without_duplicating(self):
        old = "metadata:\n  labels:\n    a: one\n"
        new = "metadata:\n  labels:\n    a: two\n    b: three\n"
        raw = ("metadata:\n  labels:\n    a: one\n"
               "    {{- toYaml .Values.extra | nindent 4 }}\n")
        out = helm.merge_raw_template(old, raw, new)
        self.assertIn("    a: two\n", out)
        self.assertIn("    b: three\n", out)
        self.assertEqual(out.count("    a:"), 1)
        self.assertIn("{{- toYaml .Values.extra | nindent 4 }}", out)


class CandidateTests(unittest.TestCase):
    def test_candidates_include_values_paths_and_funcs(self):
        cands = helm.helm_candidates("image:\n  repository: nginx\ningress:\n  enabled: true\n")
        self.assertIn(".Values.image", cands)
        self.assertIn(".Values.image.repository", cands)
        self.assertIn(".Values.ingress.enabled", cands)
        self.assertIn("quote", cands)
        self.assertIn("end", cands)
        self.assertIn(".Values.", cands)

    def test_candidates_on_bad_yaml(self):
        cands = helm.helm_candidates("a: [broken\n")
        self.assertIn("quote", cands)


class RenderTests(unittest.TestCase):
    def render(self, text, values="", release=None, chart=None, tpl=None):
        return helm.expand_helm(text, values, release or {}, chart, tpl)

    def test_values_release_chart(self):
        chart = "name: demo\nversion: 1.2.3\nappVersion: \"4.5\"\n"
        out = self.render(
            "{{ .Values.name }} {{ .Release.Name }} {{ .Chart.Name }} "
            "{{ .Chart.Version }} {{ .Chart.AppVersion }}",
            "name: web\n",
            {"Name": "rel"},
            chart,
        )
        self.assertEqual(out, "web rel demo 1.2.3 4.5")

    def test_pipeline_functions(self):
        out = self.render(
            "{{ .Values.x | default \"fallback\" | upper }} "
            "{{ .Values.y | quote }} {{ len .Values.list }} "
            "{{ printf \"%s-%s\" .Values.a .Values.b }}",
            "x: \"\"\ny: hi\nlist: [1, 2]\na: one\nb: two\n",
        )
        self.assertEqual(out, "FALLBACK \"hi\" 2 one-two")

    def test_trim_comment_and_if_else(self):
        text = ("A\n{{- /* hidden */ -}}\n{{- if .Values.enabled }}yes{{ else }}no{{ end }}")
        self.assertEqual(self.render(text, "enabled: true\n"), "Ayes")
        self.assertEqual(self.render(text, "enabled: false\n"), "Ano")

    def test_else_if(self):
        text = ("{{- if eq .Values.mode \"a\" }}A"
                "{{- else if eq .Values.mode \"b\" }}B"
                "{{- else }}C{{- end }}")
        self.assertEqual(self.render(text, "mode: a\n"), "A")
        self.assertEqual(self.render(text, "mode: b\n"), "B")
        self.assertEqual(self.render(text, "mode: c\n"), "C")

    def test_with_and_range(self):
        vals = ("items:\n  - name: a\n    n: 1\n  - name: b\n    n: 2\n"
                "cfg:\n  host: example.com\n")
        text = ("{{- with .Values.cfg }}[{{ .host }}]{{- end }}"
                "{{- range .Values.items }}<{{ .name }}:{{ .n }}>{{- end }}")
        self.assertEqual(self.render(text, vals), "[example.com]<a:1><b:2>")

    def test_range_with_variables_and_root(self):
        vals = "servers:\n  a: 1\n  b: 2\nname: rel\n"
        text = ("{{- range $k, $v := .Values.servers }}"
                "{{ $k }}={{ $v }}@{{ $.Values.name }};{{- end }}")
        self.assertEqual(self.render(text, vals), "a=1@rel;b=2@rel;")

    def test_variable_assignment_and_reassign(self):
        text = ("{{- $x := .Values.a -}}{{ $x }}-"
                "{{- $x = .Values.b -}}{{ $x }}")
        self.assertEqual(self.render(text, "a: one\nb: two\n"), "one-two")

    def test_define_include_and_template(self):
        tpl = {"_helpers.tpl": '{{- define "demo.name" -}}x-{{ .Release.Name }}{{- end -}}\n'}
        out = self.render('{{ include "demo.name" . }}/{{ template "demo.name" . }}',
                          "", {"Name": "r"}, None, tpl)
        self.assertEqual(out, "x-r/x-r")

    def test_tpl_function_if_nested(self):
        out = self.render('{{ .Values.inner | tpl . }}',
                          'inner: "{{ .Values.x }}"\nx: 7\n')
        self.assertEqual(out, "7")

    def test_nested_quotes_in_tokens(self):
        out = self.render('{{ default "a b" .Values.missing }}', "")
        self.assertEqual(out, "a b")

    def test_unknown_function_name_is_literal(self):
        self.assertEqual(self.render("a{{ nope .Values.x }}b", "x: 1\n"), "anopeb")

    def test_Boolean_and_comparison_helpers(self):
        text = ('{{ if and .Values.a (not .Values.b) }}Y{{ end }}'
                '{{ if or .Values.b .Values.a }}O{{ end }}'
                '{{ if ne .Values.x "y" }}N{{ end }}')
        self.assertEqual(self.render(text, "a: true\nb: false\nx: z\n"), "YON")

    def test_toYaml_indent_nindent(self):
        out = self.render("x:{{ .Values.map | toYaml | nindent 2 }}",
                          "map:\n  a: 1\n  b: 2\n")
        doc = yaml.safe_load(out)
        self.assertEqual(doc["x"]["a"], 1)
        out2 = self.render("{{ .Values.s | indent 2 }}", 's: "l1\\nl2"\n')
        self.assertTrue(out2.startswith("  l1"))

    def test_truthy_helper(self):
        self.assertFalse(helm._truthy(None))
        self.assertFalse(helm._truthy(""))
        self.assertFalse(helm._truthy([]))
        self.assertFalse(helm._truthy(0))
        self.assertTrue(helm._truthy("x"))

    def test_width_trim_markers(self):
        out = self.render("a {{- .Values.x -}} b", "x: X\n")
        self.assertEqual(out, "aXb")


class WriteChartTests(BaseCase):
    def _docs(self):
        crd = schema.load_crd("configmap")
        return [(crd, {"metadata": {"name": "one"}})]

    def test_write_chart_with_names_and_raw(self):
        out = os.path.join(self.tmp, "mychart")
        root = helm.write_chart(
            out,
            self._docs(),
            "replicas: 1\n",
            chart_text="apiVersion: v2\nname: mychart\nversion: 9.9.9\n",
            tpl_files={"_helpers.tpl": "{{- define \"x\" -}}x{{- end -}}\n",
                       "extra": "{{- define \"y\" -}}y{{- end -}}\n"},
            raw_texts=["{{ .Values.name }}\n"],
            doc_names=["sub/config.yaml"],
        )
        self.assertEqual(root, out)
        self.assertEqual(self.read(os.path.join(out, "values.yaml")), "replicas: 1\n")
        self.assertIn("9.9.9", self.read(os.path.join(out, "Chart.yaml")))
        self.assertEqual(self.read(os.path.join(out, "templates", "sub", "config.yaml")),
                         "{{ .Values.name }}\n")
        self.assertTrue(os.path.exists(os.path.join(out, "templates", "extra.tpl")))
        self.assertTrue(os.path.exists(os.path.join(out, "templates", "_helpers.tpl")))

    def test_write_chart_defaults_and_doc_name_safety(self):
        docs = self._docs() * 3
        out = os.path.join(self.tmp, "c")
        root = helm.write_chart(
            out, docs, "",
            raw_texts=None,
            doc_names=["../bad/name", "", "dir/"],
        )
        self.assertIn("kind: ConfigMap", self.read(
            os.path.join(root, "templates", "bad", "name.yaml")))
        self.assertTrue(os.path.exists(os.path.join(root, "templates", "configmap-1.yaml")))
        self.assertTrue(os.path.exists(os.path.join(root, "templates", "dir.yaml")))
        self.assertIn("# default values", self.read(os.path.join(root, "values.yaml")))

    def test_safe_doc_name(self):
        self.assertEqual(helm._safe_doc_name("", "fb.yaml"), "fb.yaml")
        self.assertEqual(helm._safe_doc_name("a/b", "fb.yaml"), os.path.join("a", "b.yaml"))
        self.assertEqual(helm._safe_doc_name("../../x.yaml", "fb"), "x.yaml")


if __name__ == "__main__":
    unittest.main()
