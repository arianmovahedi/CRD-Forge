"""Unit tests for crdforge_py.editors."""
from __future__ import annotations

import unittest

from crdforge_py import app as appmod
from crdforge_py import editors
from crdforge_py.editors import (EditKind, EnumModal, ListModal, TextModal,
                                 commit_text, enum_key, list_key, modal_key,
                                 move_cursor_line, stage_label, text_key,
                                 validate_input)
from crdforge_py.keys import (BACKSPACE, DELETE, DOWN, END, ENTER, ESC, HOME,
                              LEFT, RIGHT, TAB, UP)

from tests.base import BaseCase


class FakeApp:
    def __init__(self):
        self.values = {"a": 1}
        self.modal = None
        self.rebuilds = 0
        self.removed = []
        self.set_calls = []

    def set_value(self, path, value):
        self.set_calls.append((list(path), value))
        cur = self.values
        for seg in path[:-1]:
            cur = cur.setdefault(seg, {})
        cur[path[-1]] = value

    def remove_value(self, path):
        self.removed.append(list(path))

    def value_at(self, path):
        cur = self.values
        for seg in path:
            if not isinstance(cur, dict) or seg not in cur:
                return None
            cur = cur[seg]
        return cur

    def rebuild_rows(self):
        self.rebuilds += 1

    def commit_list(self, m):
        editors._commit_list(self, m)


class ValidateTests(BaseCase):
    def test_text_and_pattern(self):
        self.assertEqual(validate_input(EditKind("text"), "abc"), ("abc", None))
        self.assertEqual(validate_input(EditKind("text", "^[a-z]+$"), "abc"), ("abc", None))
        value, err = validate_input(EditKind("text", "^[a-z]+$"), "ABC")
        self.assertIsNone(value)
        self.assertIn("pattern", err)

    def test_empty_means_unset(self):
        self.assertEqual(validate_input(EditKind("int"), ""), (None, None))

    def test_int_number_quantity(self):
        self.assertEqual(validate_input(EditKind("int"), "3"), (3, None))
        self.assertIn("integer", validate_input(EditKind("int"), "x")[1])
        self.assertEqual(validate_input(EditKind("number"), "1.5"), (1.5, None))
        self.assertEqual(validate_input(EditKind("number"), "2"), (2, None))
        self.assertIn("number", validate_input(EditKind("number"), "x")[1])
        self.assertEqual(validate_input(EditKind("quantity"), "10Gi"), ("10Gi", None))

    def test_freeform_yaml(self):
        value, err = validate_input(EditKind("freeform"), "{a: 1}")
        self.assertIsNone(err)
        self.assertEqual(value, {"a": 1})
        self.assertIn("invalid YAML", validate_input(EditKind("freeform"), "[")[1])

    def test_template_value_bypasses_validation(self):
        self.assertEqual(validate_input(EditKind("int"), "{{ .Values.n }}"),
                         ("{{ .Values.n }}", None))


class TextModalTests(BaseCase):
    def test_commit_text_sets_and_removes(self):
        app = FakeApp()
        m = TextModal("t", [], "", "3", 1, EditKind("int"), ["a"])
        self.assertTrue(commit_text(app, m))
        self.assertEqual(app.values["a"], 3)
        m = TextModal("t", [], "", "", 0, EditKind("int"), ["a"])
        self.assertTrue(commit_text(app, m))
        self.assertEqual(app.removed, [["a"]])

    def test_commit_text_error_keeps_modal(self):
        app = FakeApp()
        m = TextModal("t", [], "", "abc", 3, EditKind("int"), ["a"])
        self.assertFalse(commit_text(app, m))
        self.assertIn("integer", m.error)

    def test_typing_navigation_and_delete(self):
        app = FakeApp()
        m = TextModal("t", [], "", "", 0, EditKind("text"), ["a"])
        for ch in "abc":
            m, changed = text_key(app, m, ch)
            self.assertFalse(changed)
        self.assertEqual(m.input, "abc")
        m, _ = text_key(app, m, LEFT)
        m, _ = text_key(app, m, BACKSPACE)
        self.assertEqual(m.input, "ac")
        m, _ = text_key(app, m, HOME)
        m, _ = text_key(app, m, DELETE)
        self.assertEqual(m.input, "c")
        m, _ = text_key(app, m, END)
        self.assertEqual(m.cursor, 1)
        m, _ = text_key(app, m, RIGHT)
        self.assertEqual(m.cursor, 1)

    def test_enter_saves_and_esc_cancels(self):
        app = FakeApp()
        m = TextModal("t", [], "", "5", 1, EditKind("int"), ["a"])
        nxt, changed = text_key(app, m, ENTER)
        self.assertIsNone(nxt)
        self.assertTrue(changed)
        self.assertEqual(app.values["a"], 5)
        m = TextModal("t", [], "", "9", 1, EditKind("int"), ["a"])
        nxt, changed = text_key(app, m, ESC)
        self.assertIsNone(nxt)
        self.assertFalse(changed)

    def test_multiline_enter_and_cursor_moves(self):
        app = FakeApp()
        m = TextModal("t", [], "", "a", 1, EditKind("text"), ["a"], multiline=True)
        m, changed = text_key(app, m, ENTER)
        self.assertFalse(changed)
        self.assertEqual(m.input, "a\n")
        m, _ = text_key(app, m, UP)
        self.assertEqual(m.cursor, 0)
        m, _ = text_key(app, m, DOWN)
        self.assertEqual(m.cursor, 2)

    def test_multiline_enter_auto_indents_after_colon(self):
        app = FakeApp()
        m = TextModal("t", [], "", "spec:", 5, EditKind("text"), [], multiline=True)
        m.indent_tab = True
        m, _ = text_key(app, m, ENTER)
        self.assertEqual(m.input, "spec:\n  ")

    def test_pipe_switches_to_multiline(self):
        app = FakeApp()
        m = TextModal("t", [], "", "", 0, EditKind("text"), [])
        m, _ = text_key(app, m, "|")
        self.assertTrue(m.multiline)

    def test_cel_snippets_with_tab(self):
        app = FakeApp()
        m = TextModal("t", [], "", "", 0, EditKind("text"), [], cel=True)
        m, _ = text_key(app, m, TAB)
        self.assertEqual(m.input, editors.CEL_SNIPPETS[0])
        self.assertEqual(m.snippet, 1)

    def test_move_cursor_line(self):
        text = "one\nthree"
        self.assertEqual(move_cursor_line(text, 2, False), 6)
        self.assertEqual(move_cursor_line(text, 8, True), 3)
        self.assertEqual(move_cursor_line(text, 0, True), 0)
        self.assertEqual(move_cursor_line("one", 2, False), 2)


class EnumModalTests(BaseCase):
    def test_bool_and_enum_save(self):
        app = FakeApp()
        m = EnumModal("t", [], "", ["true", "false"], 1, True, ["a"])
        nxt, changed = enum_key(app, m, ENTER)
        self.assertIsNone(nxt)
        self.assertTrue(changed)
        self.assertIs(app.values["a"], False)
        m = EnumModal("t", [], "", ["x", "y"], 0, False, ["a"])
        enum_key(app, m, DOWN)
        self.assertEqual(m.selected, 1)
        enum_key(app, m, ENTER)
        self.assertEqual(app.values["a"], "y")
        self.assertIsNone(enum_key(app, m, ESC)[0])

    def test_t_opens_custom_text_modal(self):
        app = FakeApp()
        app.values["a"] = "x"
        m = EnumModal("t", [], "", ["x", "y"], 0, False, ["a"])
        nxt, changed = enum_key(app, m, "t")
        self.assertIsInstance(nxt, TextModal)
        self.assertEqual(nxt.input, "x")
        self.assertFalse(changed)


class ListModalTests(BaseCase):
    def test_add_edit_delete_and_commit_list(self):
        app = FakeApp()
        m = ListModal("t", [], "", True, [], 0, ["a"])
        self.assertEqual(stage_label(m), "")
        m, _ = list_key(app, m, "a")
        self.assertEqual(m.stage, ("add_key",))
        self.assertEqual(stage_label(m), "enter new key")
        m, _ = list_key(app, m, "k")
        m, _ = list_key(app, m, ENTER)
        self.assertEqual(m.stage, ("add_value", "k"))
        m, _ = list_key(app, m, "v")
        m, _ = list_key(app, m, ENTER)
        self.assertEqual(m.items, [("k", "v")])
        m, _ = list_key(app, m, "e")
        self.assertEqual(m.stage, ("edit_value", 0))
        m, _ = list_key(app, m, "2")
        m, _ = list_key(app, m, ENTER)
        self.assertEqual(m.items, [("k", "v2")])
        nxt, changed = list_key(app, m, ESC)
        self.assertIsNone(nxt)
        self.assertTrue(changed)
        self.assertEqual(app.values["a"], {"k": "v2"})

    def test_scalar_list_add_and_delete(self):
        app = FakeApp()
        m = ListModal("t", [], "", False, [], 0, ["a"],
                      item=EditKind("int"))
        m, _ = list_key(app, m, "a")
        m, _ = list_key(app, m, "3")
        m, _ = list_key(app, m, ENTER)
        self.assertEqual(m.stage, ("idle",))
        self.assertEqual(m.items, [("", "3")])
        # invalid int item is skipped on Enter
        m, _ = list_key(app, m, "a")
        m, _ = list_key(app, m, "bad")
        m, _ = list_key(app, m, ENTER)
        self.assertEqual(len(m.items), 1)
        editors.commit_list(app, m)
        self.assertEqual(app.values["a"], [3])
        m, _ = list_key(app, m, "d")
        self.assertEqual(m.items, [])

    def test_empty_list_removes_value(self):
        app = FakeApp()
        m = ListModal("t", [], "", False, [], 0, ["a"])
        list_key(app, m, ESC)
        self.assertEqual(app.removed, [["a"]])

    def test_multiline_item_with_pipe(self):
        app = FakeApp()
        m = ListModal("t", [], "", False, [], 0, ["a"])
        list_key(app, m, "a")
        m, _ = list_key(app, m, "|")
        self.assertTrue(m.multiline)
        m, _ = list_key(app, m, "x")
        m, _ = list_key(app, m, ENTER)
        self.assertEqual(m.input, "x\n")
        m, _ = list_key(app, m, TAB)
        self.assertEqual(m.items, [("", "x")])

    def test_map_add_value_stage_label(self):
        m = ListModal("t", [], "", False, [], 0, ["a"])
        list_key(FakeApp(), m, "a")
        self.assertEqual(stage_label(m), "enter new item")
        m = ListModal("t", [], "", True, [("k", "v")], 0, ["a"])
        list_key(FakeApp(), m, "e")
        self.assertEqual(stage_label(m), "editing value — empty removes")


class ModalDispatchTests(BaseCase):
    def test_modal_key_dispatches_and_rebuilds(self):
        app = FakeApp()
        m = TextModal("t", [], "", "7", 1, EditKind("int"), ["a"])
        app.modal = m
        modal_key(app, ENTER)
        self.assertIsNone(app.modal)
        self.assertEqual(app.values["a"], 7)
        self.assertEqual(app.rebuilds, 1)


class AppModalIntegrationTests(BaseCase):
    def test_build_modal_kinds(self):
        a = self.new_app()
        a.select_crd("cluster")
        # bool -> EnumModal
        a.values["spec"] = {"enablePDB": False}
        a.expanded.add("spec")
        a.rebuild_rows()
        m = a.build_modal(["spec", "enablePDB"])
        self.assertIsInstance(m, EnumModal)
        self.assertEqual(m.selected, 1)
        # int -> TextModal prefilled
        a.values["spec"]["instances"] = 2
        m = a.build_modal(["spec", "instances"])
        self.assertIsInstance(m, TextModal)
        self.assertEqual(m.input, "2")
        # enum -> EnumModal
        m = a.build_modal(["spec", "logLevel"])
        self.assertIsInstance(m, EnumModal)
        # map -> ListModal kv
        m = a.build_modal(["metadata", "labels"])
        self.assertIsInstance(m, ListModal)
        self.assertTrue(m.kv)

    def test_select_crd_and_path_str(self):
        self.assertEqual(appmod.path_str(["spec", "rules", 0, "host"]),
                         "spec.rules[0].host")
        self.assertEqual(appmod.path_str([]), "")


if __name__ == "__main__":
    unittest.main()
