"""Modal editors: single-field text input, enum picker, and list/map editor.

Python port of src/tui/editors.rs.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional, Tuple

import yaml

from .keys import (BACKSPACE, DELETE, DOWN, END, ENTER, ESC, HOME, LEFT, PAGEDOWN,
                   PAGEUP, RIGHT, TAB, UP)

CEL_SNIPPETS = [
    "object.",
    "object.metadata.name",
    "object.metadata.namespace",
    "object.spec.",
    "has(object.spec.)",
    "oldObject.",
    "request.operation == 'CREATE'",
    "request.userInfo.username",
    "variables.",
    "params.",
    "size(object.spec.containers)",
    "object.spec.replicas >= 1",
]


@dataclass
class EditKind:
    ty: str  # text | int | number | quantity | freeform
    pattern: Optional[str] = None


@dataclass
class TextModal:
    title: str
    desc: List[str]
    info: str
    input: str
    cursor: int
    edit: EditKind
    path: list
    error: Optional[str] = None
    cel: bool = False
    snippet: int = 0
    multiline: bool = False
    autocomplete: List[str] = field(default_factory=list)
    ac_sel: int = 0
    helm_values: bool = False
    indent_tab: bool = False


@dataclass
class EnumModal:
    title: str
    desc: List[str]
    info: str
    values: List[str]
    selected: int
    bool_mode: bool
    path: list


@dataclass
class ListModal:
    title: str
    desc: List[str]
    info: str
    kv: bool
    items: List[Tuple[str, str]]
    selected: int
    path: list
    input: str = ""
    cursor: int = 0
    stage: tuple = ("idle",)
    item: EditKind = field(default_factory=lambda: EditKind("text"))
    multiline: bool = False
    suggestions: List[str] = field(default_factory=list)
    sug_sel: int = 0
    annotation_crd: object = None


class ModalNone:
    pass


MODAL_NONE = None  # we use None for Modal::None


def stage_label(m):
    stage = m.stage
    if stage[0] == "idle":
        return ""
    if stage[0] == "add_key":
        return "enter new key"
    if stage[0] == "add_value":
        return "enter value" if m.kv else "enter new item"
    if stage[0] == "edit_value":
        return "editing value — empty removes"
    return ""


def move_cursor_line(text, cursor, up):
    n = len(text)
    c = min(cursor, n)
    line_start = text.rfind("\n", 0, c)
    line_start = line_start + 1 if line_start >= 0 else 0
    col = c - line_start
    if up:
        if line_start == 0:
            return cursor
        prev_end = line_start - 1
        prev_start = text.rfind("\n", 0, prev_end)
        prev_start = prev_start + 1 if prev_start >= 0 else 0
        return min(prev_start + col, prev_end)
    line_end = text.find("\n", line_start)
    if line_end < 0:
        return cursor
    next_start = line_end + 1
    next_end = text.find("\n", next_start)
    if next_end < 0:
        next_end = n
    return min(next_start + col, next_end)


def commit_text(app, m):
    inp = m.input.rstrip()
    if m.multiline:
        if not inp:
            app.remove_value(m.path)
        else:
            app.set_value(m.path, inp)
        return True
    if "{{" in inp:
        value, error = inp, None
    else:
        value, error = validate_input(m.edit, inp)
    if error is not None:
        m.error = error
        return False
    if value is None:
        app.remove_value(m.path)
    else:
        app.set_value(m.path, value)
    return True


def validate_input(edit, s):
    """Returns (value, error). value None with no error means unset."""
    if s == "":
        return None, None
    if "{{" in s:
        return s, None
    if edit.ty == "text":
        if edit.pattern:
            try:
                import re
                if not re.search(edit.pattern, s):
                    return None, f"value does not match the documented pattern: {edit.pattern}"
            except re.error:
                pass
        return s, None
    if edit.ty == "int":
        try:
            return int(s), None
        except ValueError:
            return None, f"'{s}' is not an integer"
    if edit.ty == "number":
        try:
            float(s)
            return int(s) if s.lstrip("+-").isdigit() else float(s), None
        except ValueError:
            return None, f"'{s}' is not a number"
    if edit.ty == "quantity":
        return s, None
    if edit.ty == "freeform":
        try:
            return yaml.safe_load(s), None
        except yaml.YAMLError as e:
            return None, f"invalid YAML fragment: {e}"
    return s, None


def _insert(m, c):
    m.input = m.input[:m.cursor] + c + m.input[m.cursor:]
    m.cursor += 1


def _backspace(m):
    if m.cursor > 0:
        m.input = m.input[:m.cursor - 1] + m.input[m.cursor:]
        m.cursor -= 1


def _delete(m):
    if m.cursor < len(m.input):
        m.input = m.input[:m.cursor] + m.input[m.cursor + 1:]


def modal_key(app, key):
    modal = app.modal
    app.modal = None
    if modal is None:
        return
    if isinstance(modal, TextModal):
        nxt, changed = text_key(app, modal, key)
    elif isinstance(modal, EnumModal):
        nxt, changed = enum_key(app, modal, key)
    elif isinstance(modal, ListModal):
        nxt, changed = list_key(app, modal, key)
    else:
        nxt, changed = None, False
    app.modal = nxt
    if changed:
        app.rebuild_rows()


def text_key(app, m, key):
    if key == ESC:
        return None, False
    if key == ENTER and m.multiline:
        if getattr(m, "indent_tab", False):
            line_start = m.input.rfind("\n", 0, m.cursor) + 1
            line = m.input[line_start:m.cursor]
            indent = line[:len(line) - len(line.lstrip(" \t"))]
            stripped = line.rstrip()
            from . import config as config_mod
            extra = (" " * config_mod.get("indent")) if stripped.endswith(":") else ""
            ins = "\n" + indent + extra
            m.input = m.input[:m.cursor] + ins + m.input[m.cursor:]
            m.cursor += len(ins)
            return m, False
        _insert(m, "\n")
        return m, False
    if key == ENTER:
        if commit_text(app, m):
            return None, True
        return m, False
    if key == TAB and not m.cel and m.multiline:
        if commit_text(app, m):
            return None, True
        return m, False
    if key == UP and m.multiline:
        m.cursor = move_cursor_line(m.input, m.cursor, True)
        return m, False
    if key == DOWN and m.multiline:
        m.cursor = move_cursor_line(m.input, m.cursor, False)
        return m, False
    if key == BACKSPACE:
        _backspace(m)
        return m, False
    if key == DELETE:
        _delete(m)
        return m, False
    if key == LEFT:
        m.cursor = max(0, m.cursor - 1)
        return m, False
    if key == RIGHT:
        if m.cursor < len(m.input):
            m.cursor += 1
        return m, False
    if key == HOME:
        m.cursor = 0
        return m, False
    if key == END:
        m.cursor = len(m.input)
        return m, False
    if key == TAB and m.cel:
        s = CEL_SNIPPETS[m.snippet % len(CEL_SNIPPETS)]
        m.snippet += 1
        m.input = m.input[:m.cursor] + s + m.input[m.cursor:]
        m.cursor += len(s)
        return m, False
    if (key == "|" and not m.cel and not m.multiline and not m.input
            and m.edit.ty in ("text", "quantity", "freeform")):
        m.multiline = True
        m.error = None
        return m, False
    if isinstance(key, str) and len(key) == 1:
        _insert(m, key)
        return m, False
    return m, False


def enum_key(app, m, key):
    n = max(len(m.values), 1)
    if key == ESC:
        return None, False
    if key == UP:
        m.selected = (m.selected + n - 1) % n
        return m, False
    if key == DOWN:
        m.selected = (m.selected + 1) % n
        return m, False
    if key in ("t", "T"):
        cur = app.value_at(m.path) if hasattr(app, "value_at") else None
        inp = cur if isinstance(cur, str) else ""
        tm = TextModal(
            title=m.title, desc=m.desc,
            info="template / custom value — type a string or {{ .Values... }}",
            input=inp, cursor=len(inp), edit=EditKind("text"),
            path=list(m.path), error=None, cel=False, snippet=0,
            multiline=False,
        )
        return tm, False
    if key == ENTER:
        v = m.values[m.selected]
        value = (v == "true") if m.bool_mode else v
        app.set_value(m.path, value)
        return None, True
    return m, False


def list_key(app, m, key):
    stage = m.stage
    if stage[0] == "idle":
        if key == ESC:
            app.commit_list(m)
            return None, True
        if key == UP:
            n = max(len(m.items), 1)
            m.selected = (m.selected + n - 1) % n
            return m, False
        if key == DOWN:
            n = max(len(m.items), 1)
            m.selected = (m.selected + 1) % n
            return m, False
        if key == "a":
            m.input = ""
            m.cursor = 0
            m.multiline = False
            m.stage = ("add_key",) if m.kv else ("add_value", "")
            return m, False
        if key == "e":
            if m.items:
                _, v = m.items[m.selected]
                m.multiline = "\n" in v
                m.input = v
                m.cursor = len(m.input)
                m.stage = ("edit_value", m.selected)
            return m, False
        if key == "d":
            if m.items:
                m.items.pop(m.selected)
                m.selected = max(0, m.selected - 1)
            return m, False
        return m, False

    # input sub-stage
    if key == ESC:
        m.stage = ("idle",)
        m.input = ""
        m.cursor = 0
        m.multiline = False
        m.suggestions = []
        return m, False
    if key == TAB and not m.multiline and getattr(m, "suggestions", None):
        cand = m.suggestions[m.sug_sel]
        m.input = cand
        m.cursor = len(cand)
        return m, False
    if key in (UP, DOWN, PAGEUP, PAGEDOWN, HOME, END) and not m.multiline and getattr(m, "suggestions", None):
        n = len(m.suggestions)
        if n:
            if key == UP:
                m.sug_sel = max(0, m.sug_sel - 1)
            elif key == DOWN:
                m.sug_sel = min(n - 1, m.sug_sel + 1)
            elif key == PAGEUP:
                m.sug_sel = max(0, m.sug_sel - 6)
            elif key == PAGEDOWN:
                m.sug_sel = min(n - 1, m.sug_sel + 6)
            elif key == HOME:
                m.sug_sel = 0
            else:
                m.sug_sel = n - 1
        return m, False
    if key == ENTER and m.multiline:
        _insert(m, "\n")
        return m, False
    if key == UP and m.multiline:
        m.cursor = move_cursor_line(m.input, m.cursor, True)
        return m, False
    if key == DOWN and m.multiline:
        m.cursor = move_cursor_line(m.input, m.cursor, False)
        return m, False
    if key == TAB and m.multiline:
        inp = m.input.rstrip()
        if stage[0] == "add_value":
            if inp:
                m.items.append((stage[1], inp))
                m.selected = len(m.items) - 1
        elif stage[0] == "edit_value":
            i = stage[1]
            if not inp:
                m.items.pop(i)
                m.selected = max(0, m.selected - 1)
            else:
                m.items[i] = (m.items[i][0], inp)
        m.stage = ("idle",)
        m.input = ""
        m.cursor = 0
        m.multiline = False
        return m, False
    if key == "|" and not m.multiline and not m.input and stage[0] != "add_key":
        m.multiline = True
        return m, False
    if key == BACKSPACE:
        _backspace(m)
        return m, False
    if key == LEFT:
        m.cursor = max(0, m.cursor - 1)
        return m, False
    if key == RIGHT:
        if m.cursor < len(m.input):
            m.cursor += 1
        return m, False
    if key == ENTER:
        inp = m.input.rstrip()
        if stage[0] == "add_key":
            m.stage = ("add_value", inp)
            m.input = ""
            m.cursor = 0
        elif stage[0] == "add_value":
            value, error = validate_input(m.item, inp)
            if error is None and value is not None:
                scalar = value if isinstance(value, str) else _scalar_str(value)
                if scalar is None:
                    scalar = inp
                if scalar != "":
                    m.items.append((stage[1], scalar))
                    m.selected = len(m.items) - 1
            m.stage = ("idle",)
            m.input = ""
            m.cursor = 0
        elif stage[0] == "edit_value":
            i = stage[1]
            if not inp:
                m.items.pop(i)
                m.selected = max(0, m.selected - 1)
            else:
                value, error = validate_input(m.item, inp)
                if error is None and value is not None:
                    scalar = value if isinstance(value, str) else _scalar_str(value)
                    if scalar is None:
                        scalar = inp
                    m.items[i] = (m.items[i][0], scalar)
            m.stage = ("idle",)
            m.input = ""
            m.cursor = 0
        return m, False
    if isinstance(key, str) and len(key) == 1:
        _insert(m, key)
        return m, False
    return m, False


def _scalar_str(v):
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return str(v)
    if isinstance(v, str):
        return v
    return None


def _commit_list(app, m):
    if not m.items:
        app.remove_value(m.path)
        return
    if m.kv:
        app.set_value(m.path, {k: v for k, v in m.items})
    else:
        arr = []
        for _, s in m.items:
            if s == "":
                continue
            value, error = validate_input(m.item, s)
            if error is None and value is not None:
                arr.append(value)
            else:
                arr.append(s)
        if not arr:
            app.remove_value(m.path)
        else:
            app.set_value(m.path, arr)


# Attach commit_list onto App-like object helper
def _attach():
    pass


def commit_list(app, m):
    _commit_list(app, m)
