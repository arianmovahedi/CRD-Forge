"""Unit tests for crdforge_py.kubectl."""
from __future__ import annotations

import unittest
from unittest import mock

from crdforge_py import kubectl as k
from crdforge_py.keys import (DOWN, ENTER, ESC, TAB, UP)

from tests.base import BaseCase


class ActionTests(unittest.TestCase):
    def test_actions_and_flags_defined(self):
        actions = [a.action for a in k.ACTIONS]
        self.assertIn(k.GET, actions)
        self.assertIn(k.CUSTOM, actions)
        for a in actions:
            self.assertEqual(k.pipeline(a)[0], "action")
            self.assertEqual(k.pipeline(a)[-1], "review")
            k.flags_for(a)

    def test_kinds_and_name_required(self):
        self.assertIn("pods", k.kinds_for(k.GET))
        self.assertEqual(k.kinds_for(k.LOGS), ["pods", k.KIND_OTHER])
        self.assertEqual(k.kinds_for(k.TOP), ["pods", "nodes"])
        self.assertEqual(k.kinds_for(k.CUSTOM), [])
        self.assertTrue(k.name_required(k.LOGS))
        self.assertFalse(k.name_required(k.GET))

    def test_apply_and_custom_pipeline(self):
        self.assertEqual(k.pipeline(k.APPLY), ["action", "flags", "extra", "review"])
        self.assertEqual(k.pipeline(k.CUSTOM), ["action", "custom", "review"])
        self.assertEqual(k.pipeline(k.EXEC)[-2:], ["exec", "review"])


class CommandTests(unittest.TestCase):
    def test_simple_get(self):
        s = k.KubectlState.with_action(k.GET)
        s.kind = "pods"
        s.set_flag("namespace", k._flag_text("prod"))
        s.set_flag("output", k._choice_val("wide"))
        self.assertEqual(k.command_text(s), "kubectl get pods -n prod -o wide")

    def test_all_namespaces_drops_namespace(self):
        s = k.KubectlState.with_action(k.GET)
        s.kind = "pods"
        s.set_flag("namespace", k._flag_text("prod"))
        s.set_flag("all_namespaces", k._bool(True))
        self.assertEqual(k.command_text(s), "kubectl get pods -A")

    def test_delete_quote_and_grace_period(self):
        s = k.KubectlState.with_action(k.DELETE_ACTION)
        s.kind = "pods"
        s.name = "my pod"
        s.set_flag("grace_period", k._flag_text("0"))
        self.assertEqual(k.command_text(s), "kubectl delete pods 'my pod' --grace-period=0")

    def test_apply_prefills_file_and_equals_flag(self):
        s = k.KubectlState.blank()
        s.apply_file_hint = "db.yaml"
        s.pick_action(k.APPLY)
        s.set_flag("dry_run", k._choice_val("server"))
        self.assertEqual(k.command_text(s), "kubectl apply -f db.yaml --dry-run=server")

    def test_exec_command_after_dashes(self):
        s = k.KubectlState.with_action(k.EXEC)
        s.kind = "pods"
        s.name = "web-0"
        s.exec_cmd = "sh -c 'echo hi'"
        self.assertEqual(
            k.command_text(s),
            "kubectl exec pods web-0 -it -- sh -c 'echo hi'",
        )

    def test_jsonpath_choice(self):
        s = k.KubectlState.with_action(k.GET)
        s.kind = "pods"
        s.set_flag("output", k._jsonpath_val(".metadata.name"))
        self.assertEqual(
            k.command_text(s),
            "kubectl get pods -o jsonpath='.metadata.name'",
        )

    def test_positional_ports(self):
        s = k.KubectlState.with_action(k.PORT_FORWARD)
        s.kind = "pods"
        s.name = "web-0"
        s.set_flag("ports", k._flag_text("8080:80"))
        self.assertEqual(k.command_text(s), "kubectl port-forward pods web-0 8080:80")

    def test_custom_action(self):
        s = k.KubectlState.with_action(k.CUSTOM)
        s.custom_tail = "get pods"
        self.assertEqual(k.command_text(s), "kubectl get pods")
        self.assertIsNone(k.command_text(k.KubectlState.blank()))

    def test_quote_and_split_words_and_escape(self):
        self.assertEqual(k.quote("plain-name"), "plain-name")
        self.assertEqual(k.quote("a b"), "'a b'")
        self.assertEqual(k.quote("it's"), "'it'\\''s'")
        self.assertEqual(k.split_words("a 'b c' \"d\""), ["a", "b c", "d"])
        self.assertEqual(k.escape_single("a'b"), "a'\\''b")

    def test_warnings(self):
        s = k.KubectlState.with_action(k.DELETE_ACTION)
        self.assertTrue(any("no name" in w for w in k.warnings(s)))
        s = k.KubectlState.with_action(k.APPLY)
        self.assertTrue(any("-f file" in w for w in k.warnings(s)))
        s = k.KubectlState.with_action(k.EXEC)
        self.assertTrue(any("no command" in w for w in k.warnings(s)))
        s = k.KubectlState.with_action(k.SCALE)
        self.assertTrue(any("--replicas" in w for w in k.warnings(s)))
        s = k.KubectlState.with_action(k.PATCH)
        self.assertTrue(any("patch body" in w for w in k.warnings(s)))
        s = k.KubectlState.with_action(k.PORT_FORWARD)
        self.assertTrue(any("ports" in w for w in k.warnings(s)))

    def test_command_text_live_includes_current_input(self):
        s = k.KubectlState.with_action(k.GET)
        s.kind = "pods"
        s.enter_stage("name")
        s.on_key("w")
        s.on_key("e")
        s.on_key("b")
        self.assertEqual(k.command_text_live(s), "kubectl get pods web")
        s = k.KubectlState.with_action(k.SCALE)
        s.kind = "deployments"
        s.name = "web"
        s.enter_stage("flags")
        s.flag_sel = 1
        s.on_key(ENTER)
        self.assertEqual(s.stage, ("flag_value", 1))
        s.on_key("2")
        self.assertIn("--replicas", k.command_text_live(s))


class StateFlowTests(BaseCase):
    def test_linear_flow_get(self):
        s = k.KubectlState.with_action(k.GET)
        self.assertEqual(s.stage, "kind")
        s.enter_stage("kind")
        s.sub_sel = 0
        s.on_key(ENTER)
        self.assertEqual(s.kind, "pods")
        self.assertEqual(s.stage, "name")
        s.on_key("p")
        s.on_key(ENTER)
        self.assertEqual(s.name, "p")
        self.assertEqual(s.stage, "flags")
        s.on_key(TAB)
        self.assertEqual(s.stage, "extra")
        s.on_key(ENTER)
        self.assertEqual(s.stage, "review")
        with mock.patch.object(k.KubectlState, "fetch_context") as fc:
            s.enter_stage("review")
            fc.assert_not_called()
        s.on_key("c")
        self.assertTrue(s.context_checked)

    def test_custom_kind_requires_value(self):
        s = k.KubectlState.with_action(k.GET)
        s.enter_stage("kind")
        kinds = k.kinds_for(k.GET)
        s.sub_sel = kinds.index(k.KIND_OTHER)
        s.on_key(ENTER)
        self.assertEqual(s.stage, "kind_other")
        s.on_key(ENTER)
        self.assertIn("type the resource kind", s.error)
        for ch in "cronjobs":
            s.on_key(ch)
        s.on_key(ENTER)
        self.assertEqual(s.kind, "cronjobs")
        self.assertEqual(s.stage, "name")

    def test_scale_requires_name_and_value(self):
        s = k.KubectlState.with_action(k.SCALE)
        s.enter_stage("kind")
        s.sub_sel = 0
        s.on_key(ENTER)
        self.assertEqual(s.kind, "deployments")
        s.on_key(ENTER)  # empty name is required
        self.assertIn("needs a resource name", s.error)
        for ch in "web":
            s.on_key(ch)
        s.on_key(ENTER)
        self.assertEqual(s.name, "web")
        self.assertEqual(s.stage, "flags")

    def test_flag_enum_and_jsonpath_helper(self):
        s = k.KubectlState.with_action(k.GET)
        s.kind = "pods"
        s.enter_stage("flags")
        defs = k.flags_for(k.GET)
        out_i = next(i for i, d in enumerate(defs) if d.id == "output")
        s.flag_sel = out_i
        s.on_key("e")
        self.assertEqual(s.stage, ("flag_enum", out_i))
        vals = defs[out_i].kind.values
        jp = vals.index(k.JSONPATH_CHOICE)
        s.sub_sel = jp
        s.on_key(ENTER)
        self.assertEqual(s.stage, ("jsonpath", out_i))
        s.sub_sel = 0
        s.on_key("t")
        self.assertTrue(s.input.startswith("{"))
        s.on_key(TAB)
        self.assertEqual(s.stage, "flags")
        self.assertEqual(s.flag_values[out_i].ty, "jsonpath")

    def test_toggle_and_clear_flags(self):
        s = k.KubectlState.with_action(k.GET)
        s.enter_stage("flags")
        defs = k.flags_for(k.GET)
        ns = next(i for i, d in enumerate(defs) if d.id == "namespace")
        s.flag_sel = ns
        s.on_key("e")
        self.assertEqual(s.stage, ("flag_value", ns))
        for ch in "prod":
            s.on_key(ch)
        s.on_key(ENTER)
        self.assertEqual(s.flag_values[ns].value, "prod")
        self.assertEqual(s.stage, "flags")
        s.flag_sel = ns
        s.on_key("d")
        self.assertEqual(s.flag_values[ns].ty, "off")

    def test_review_actions(self):
        s = k.KubectlState.with_action(k.GET)
        s.kind = "pods"
        s.enter_stage("review")
        self.assertEqual(s.on_key("c"), ("copy", "kubectl get pods"))
        self.assertEqual(s.on_key("r")[0], "run")
        self.assertEqual(s.on_key("q"), ("menu",))
        s.enter_stage("review")
        s.on_key("e")
        self.assertEqual(s.stage, "flags")
        s.on_key(ESC)
        self.assertEqual(s.stage, "name")

    def test_stage_base_hint(self):
        self.assertEqual(k.stage_base(("flag_value", 1)), "flags")
        self.assertEqual(k.stage_base("kind_other"), "kind")
        self.assertIn("action", k.KubectlState.blank().stage_hint())
        self.assertIn("value", k.KubectlState().stage_hint() if False
                      else k.KubectlState(stage=("flag_value", 0)).stage_hint())

    def test_copy_to_clipboard_fallback(self):
        with mock.patch("subprocess.run", side_effect=FileNotFoundError()):
            ok, err = k.copy_to_clipboard("x")
        self.assertFalse(ok)
        self.assertIn("no clipboard tool", err)


if __name__ == "__main__":
    unittest.main()
