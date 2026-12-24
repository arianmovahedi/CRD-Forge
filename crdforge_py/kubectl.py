"""Interactive kubectl command builder (wizard state and command assembly).

Python port of src/tui/kubectl.rs.
"""
from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass, field
from typing import List, Optional

from .editors import move_cursor_line
from .keys import (BACKSPACE, DELETE, DOWN, END, ENTER, ESC, HOME, LEFT,
                   PAGEDOWN, PAGEUP, RIGHT, TAB, UP)

# ---- actions --------------------------------------------------------------

GET = "get"
DESCRIBE = "describe"
LOGS = "logs"
EXEC = "exec"
APPLY = "apply"
DELETE_ACTION = "delete"
EDIT = "edit"
TOP = "top"
PORT_FORWARD = "port-forward"
SCALE = "scale"
ROLLOUT_STATUS = "rollout status"
ROLLOUT_RESTART = "rollout restart"
ROLLOUT_HISTORY = "rollout history"
PATCH = "patch"
CUSTOM = "custom"


@dataclass
class ActionDef:
    action: str
    label: str
    blurb: str
    word: str
    binary: str = ""


ACTIONS = [
    ActionDef(GET, "get", "list resources, one line each or in a chosen format", "get"),
    ActionDef(DESCRIBE, "describe", "detailed view of one resource", "describe"),
    ActionDef(LOGS, "logs", "print a pod's container logs", "logs"),
    ActionDef(EXEC, "exec", "run a command inside a pod's container (added after --)", "exec"),
    ActionDef(APPLY, "apply", "create or update resources from a manifest file", "apply"),
    ActionDef(DELETE_ACTION, "delete", "delete resources (all matching, or one by name)", "delete"),
    ActionDef(EDIT, "edit", "edit a resource live in your $EDITOR", "edit"),
    ActionDef(TOP, "top", "live CPU / memory usage of pods or nodes", "top"),
    ActionDef(PORT_FORWARD, "port-forward", "forward a local port to a pod or service", "port-forward"),
    ActionDef(SCALE, "scale", "set the replica count of a workload", "scale"),
    ActionDef(ROLLOUT_STATUS, "rollout status", "watch a rollout until it completes", "rollout status"),
    ActionDef(ROLLOUT_RESTART, "rollout restart", "rolling restart of a workload's pods", "rollout restart"),
    ActionDef(ROLLOUT_HISTORY, "rollout history", "revision history of a workload", "rollout history"),
    ActionDef(PATCH, "patch", "apply a strategic / merge / JSON patch", "patch"),
    ActionDef(CUSTOM, "custom", "type the full command tail yourself", ""),
]

ACTION_WORD = {a.action: a.word for a in ACTIONS}
ACTION_BY_LABEL = {a.action: a for a in ACTIONS}

KIND_OTHER = "other…"

_KINDS_COMMON = [
    "pods", "deployments", "statefulsets", "daemonsets", "services",
    "configmaps", "secrets", "jobs", "cronjobs", "pvc", "nodes",
    "namespaces", KIND_OTHER,
]


def kinds_for(a):
    if a in (GET, DESCRIBE, DELETE_ACTION, EDIT, PATCH):
        return _KINDS_COMMON
    if a in (LOGS, EXEC):
        return ["pods", KIND_OTHER]
    if a == TOP:
        return ["pods", "nodes"]
    if a == PORT_FORWARD:
        return ["pods", "services", KIND_OTHER]
    if a == SCALE:
        return ["deployments", "statefulsets", "replicasets", KIND_OTHER]
    if a in (ROLLOUT_STATUS, ROLLOUT_RESTART, ROLLOUT_HISTORY):
        return ["deployments", "statefulsets", "daemonsets", KIND_OTHER]
    return []


def name_required(a):
    return a in (LOGS, EXEC, EDIT, PORT_FORWARD, SCALE, ROLLOUT_STATUS,
                 ROLLOUT_RESTART, ROLLOUT_HISTORY, PATCH)


# ---- flags ----------------------------------------------------------------

@dataclass
class FlagKind:
    ty: str  # toggle | text | choice
    multiline: bool = False
    values: Optional[List[str]] = None


@dataclass
class FlagDef:
    id: str
    label: str
    help: str
    kind: FlagKind
    equals: bool = False
    positional: bool = False
    default_on: bool = False
    required: bool = False
    tokens: bool = False


@dataclass
class ToolSpec:
    """Description of one CLI tool plugged into the command wizard.

    ``kubectl`` is the built-in default when a state has no spec. Other tools
    (cilium, vault, cnpg, argo) provide a spec with their own actions, flags,
    pipeline and warning rules.
    """

    key: str
    title: str
    binary: str
    actions: List[ActionDef]
    flags_by_action: dict
    pipeline_for: object
    kinds_for: object = None
    name_required_for: object = None
    warnings_for: object = None
    summary: str = ""
    blurb: str = ""
    command: str = ""


NAMESPACE = FlagDef("namespace", "-n", "namespace (defaults to the current one)", FlagKind("text"))

JSONPATH_CHOICE = "jsonpath…"
CUSTOM_CHOICE = "custom…"

OUTPUT_FORMATS = ["yaml", "json", "wide", "name", JSONPATH_CHOICE, CUSTOM_CHOICE]
DRY_RUN_MODES = ["server", "client"]
PATCH_TYPES = ["strategic", "merge", "json"]


def _text(id, label, help, multiline=False):
    return FlagDef(id, label, help, FlagKind("text", multiline=multiline))


def _toggle(id, label, help, default_on=False):
    return FlagDef(id, label, help, FlagKind("toggle"), default_on=default_on)


def _choice(id, label, help, values, equals=False):
    return FlagDef(id, label, help, FlagKind("choice", values=values), equals=equals)


def _equals(id, label, help):
    return FlagDef(id, label, help, FlagKind("text"), equals=True)


def _positional(id, label, help):
    return FlagDef(id, label, help, FlagKind("text"), positional=True)


GET_FLAGS = [
    NAMESPACE,
    _toggle("all_namespaces", "-A", "all namespaces (overrides -n)"),
    _choice("output", "-o", "output format", OUTPUT_FORMATS),
    _text("selector", "-l", "label selector, e.g. app=nginx"),
    _toggle("watch", "--watch", "keep watching for changes"),
    _text("sort_by", "--sort-by", "sort by a JSONPath field, e.g. .metadata.creationTimestamp"),
]
DESCRIBE_FLAGS = [NAMESPACE]
LOGS_FLAGS = [
    NAMESPACE,
    _text("container", "-c", "container (default: the first one)"),
    _toggle("follow", "-f", "follow the log stream"),
    _text("tail", "--tail", "only the last N lines, e.g. 100"),
    _text("since", "--since", "only newer than this, e.g. 5m"),
    _toggle("previous", "--previous", "the previous (crashed) instance"),
]
EXEC_FLAGS = [
    NAMESPACE,
    _text("container", "-c", "container (default: the first one)"),
    _toggle("interactive", "-it", "interactive TTY (recommended)", default_on=True),
]
APPLY_FLAGS = [
    NAMESPACE,
    _text("file", "-f", "manifest file (prefilled with your editor output)"),
    _choice("dry_run", "--dry-run", "try it without changing anything", DRY_RUN_MODES, equals=True),
]
DELETE_FLAGS = [
    NAMESPACE,
    _toggle("delete_all", "--all", "delete every matching object in the namespace"),
    _equals("grace_period", "--grace-period", "seconds before force-deleting, 0 = immediate"),
]
EDIT_FLAGS = [NAMESPACE]
TOP_FLAGS = [
    NAMESPACE,
    _toggle("show_containers", "--containers", "show per-container usage"),
]
PORT_FORWARD_FLAGS = [
    NAMESPACE,
    _positional("ports", "ports", "local:remote, e.g. 8080:80"),
]
SCALE_FLAGS = [
    NAMESPACE,
    _equals("replicas", "--replicas", "target replica count"),
]
ROLLOUT_STATUS_FLAGS = [
    NAMESPACE,
    _equals("timeout", "--timeout", "give up after this long, e.g. 5m"),
]
ROLLOUT_RESTART_FLAGS = [NAMESPACE]
ROLLOUT_HISTORY_FLAGS = [
    NAMESPACE,
    _equals("revision", "--revision", "show the details of one revision"),
]
PATCH_FLAGS = [
    NAMESPACE,
    _text("patch_body", "-p", "patch body (JSON or YAML; | starts a multi-line block)", multiline=True),
    _choice("patch_type", "--type", "patch strategy", PATCH_TYPES, equals=True),
]


def flags_for(a):
    return {
        GET: GET_FLAGS,
        DESCRIBE: DESCRIBE_FLAGS,
        LOGS: LOGS_FLAGS,
        EXEC: EXEC_FLAGS,
        APPLY: APPLY_FLAGS,
        DELETE_ACTION: DELETE_FLAGS,
        EDIT: EDIT_FLAGS,
        TOP: TOP_FLAGS,
        PORT_FORWARD: PORT_FORWARD_FLAGS,
        SCALE: SCALE_FLAGS,
        ROLLOUT_STATUS: ROLLOUT_STATUS_FLAGS,
        ROLLOUT_RESTART: ROLLOUT_RESTART_FLAGS,
        ROLLOUT_HISTORY: ROLLOUT_HISTORY_FLAGS,
        PATCH: PATCH_FLAGS,
        CUSTOM: [],
    }[a]


# ---- state ----------------------------------------------------------------

@dataclass
class FlagValue:
    ty: str  # off | bool | text | choice | jsonpath
    value: object = None


def _off():
    return FlagValue("off")


def _bool(v):
    return FlagValue("bool", v)


def _flag_text(v):
    return FlagValue("text", v)


def _choice_val(v):
    return FlagValue("choice", v)


def _jsonpath_val(v):
    return FlagValue("jsonpath", v)


def pipeline(a):
    if a == CUSTOM:
        return ["action", "custom", "review"]
    if a == APPLY:
        return ["action", "flags", "extra", "review"]
    if a == EXEC:
        return ["action", "kind", "name", "flags", "exec", "review"]
    return ["action", "kind", "name", "flags", "extra", "review"]


def stage_base(stage):
    if stage == "kind_other":
        return "kind"
    if isinstance(stage, tuple):
        return "flags" if stage[0] in ("flag_value", "flag_enum", "jsonpath") else stage[0]
    return stage


@dataclass
class KubectlState:
    stage: object = "action"
    action: Optional[str] = None
    kind: str = ""
    name: str = ""
    exec_cmd: str = ""
    extra_args: str = ""
    custom_tail: str = ""
    flag_values: List[FlagValue] = field(default_factory=list)
    flag_sel: int = 0
    sub_sel: int = 0
    input: str = ""
    cursor: int = 0
    multiline: bool = False
    review_scroll: int = 0
    apply_file_hint: str = ""
    preferred_context: Optional[str] = None
    context: Optional[str] = None
    context_checked: bool = False
    kubectl_missing: bool = False
    error: Optional[str] = None
    spec: Optional[ToolSpec] = None

    @classmethod
    def blank(cls, spec=None):
        return cls(spec=spec)

    @classmethod
    def with_action(cls, a, spec=None):
        s = cls.blank(spec)
        s.pick_action(a)
        return s

    # ---- tool/spec helpers (defaults to the kubectl builder) ----
    def actions(self):
        return self.spec.actions if self.spec is not None else ACTIONS

    def action_def(self, a):
        for d in self.actions():
            if d.action == a:
                return d
        return None

    def action_word(self, a):
        d = self.action_def(a) if a else None
        if d is not None:
            return d.word
        return ACTION_WORD.get(a, "")

    def binary_for(self, a):
        d = self.action_def(a) if a else None
        if d is not None and d.binary:
            return d.binary
        if self.spec is not None:
            return self.spec.binary
        return "kubectl"

    def tool_title(self):
        if self.spec is not None:
            return self.spec.title
        return "kubectl command builder"

    def flags_for_action(self, a=None):
        a = a if a is not None else self.action
        if self.spec is not None:
            return self.spec.flags_by_action.get(a, [])
        return flags_for(a)

    def pipeline_for_action(self, a=None):
        a = a if a is not None else (self.action or GET)
        if self.spec is not None:
            return self.spec.pipeline_for(a)
        return pipeline(a)

    def kinds_for_action(self, a=None):
        a = a if a is not None else self.action
        if self.spec is not None:
            if self.spec.kinds_for is None:
                return []
            return self.spec.kinds_for(a)
        return kinds_for(a)

    def name_required_action(self, a=None):
        a = a if a is not None else self.action
        if self.spec is not None:
            if self.spec.name_required_for is None:
                return False
            return bool(self.spec.name_required_for(a))
        return name_required(a)

    def pick_action(self, a):
        self.action = a
        defs = self.flags_for_action(a)
        self.flag_values = [_bool(True) if d.default_on else _off() for d in defs]
        if a == APPLY and self.apply_file_hint:
            for ix, d in enumerate(defs):
                if d.id == "file":
                    self.flag_values[ix] = _flag_text(self.apply_file_hint)
                    break
        self.flag_sel = 0
        kinds = self.kinds_for_action(a)
        self.sub_sel = kinds.index(self.kind) if self.kind in kinds else 0
        self.stage = self.pipeline_for_action(a)[1]

    def set_flag(self, id, v):
        if not self.action:
            return
        for ix, d in enumerate(self.flags_for_action(self.action)):
            if d.id == id:
                self.flag_values[ix] = v
                break

    def linear_ix(self):
        a = self.action or GET
        target = stage_base(self.stage)
        p = self.pipeline_for_action(a)
        try:
            return p.index(target)
        except ValueError:
            return 0

    def enter_stage(self, s):
        if s == "kind":
            if self.action:
                kinds = self.kinds_for_action(self.action)
                self.sub_sel = kinds.index(self.kind) if self.kind in kinds else 0
        elif s == "kind_other":
            self.input = self.kind
            self.cursor = len(self.input)
            self.multiline = False
        elif s == "name":
            self.input = self.name
            self.cursor = len(self.input)
            self.multiline = False
        elif s == "exec":
            self.input = self.exec_cmd
            self.cursor = len(self.input)
            self.multiline = "\n" in self.input
        elif s == "extra":
            self.input = self.extra_args
            self.cursor = len(self.input)
            self.multiline = False
        elif s == "custom":
            self.input = self.custom_tail
            self.cursor = len(self.input)
            self.multiline = False
        elif s == "flags":
            n = len(self.flag_values)
            self.flag_sel = min(self.flag_sel, max(0, n - 1))
        elif s == "review":
            self.review_scroll = 0
            if not self.context_checked:
                self.fetch_context()
        self.error = None
        self.stage = s

    def next_stage(self):
        a = self.action or GET
        p = self.pipeline_for_action(a)
        ix = self.linear_ix()
        if ix + 1 < len(p):
            self.enter_stage(p[ix + 1])

    def prev_stage(self):
        a = self.action or GET
        p = self.pipeline_for_action(a)
        ix = self.linear_ix()
        if ix > 0:
            self.enter_stage(p[ix - 1])

    def fetch_context(self):
        self.context_checked = True
        self.context = None
        if self.preferred_context:
            if self.binary_for(self.action) == "kubectl" and shutil.which("kubectl") is None:
                self.kubectl_missing = True
            else:
                self.kubectl_missing = False
            self.context = self.preferred_context
            return
        binary = self.binary_for(self.action)
        if binary == "kubectl":
            try:
                out = subprocess.run(
                    ["kubectl", "config", "current-context"],
                    capture_output=True, text=True,
                )
                if out.returncode == 0:
                    self.context = out.stdout.strip()
            except FileNotFoundError:
                self.kubectl_missing = True
        else:
            if shutil.which(binary) is None:
                self.kubectl_missing = True
            else:
                self.kubectl_missing = False

    def open_flag_value(self, i):
        if not self.action:
            return
        defs = self.flags_for_action(self.action)
        if i >= len(defs):
            return
        d = defs[i]
        current = self.flag_values[i] if i < len(self.flag_values) else _off()
        if current.ty in ("text", "choice", "jsonpath"):
            inp = current.value or ""
        else:
            inp = ""
        multiline = d.kind.multiline or "\n" in inp
        self.input = inp
        self.cursor = len(self.input)
        self.multiline = multiline
        self.stage = ("flag_value", i)

    def open_flag_enum(self, i):
        if not self.action:
            return
        defs = self.flags_for_action(self.action)
        if i >= len(defs):
            return
        d = defs[i]
        if d.kind.ty != "choice":
            return
        current = self.flag_values[i] if i < len(self.flag_values) else _off()
        if current.ty == "choice":
            cur_word = current.value
        elif current.ty == "jsonpath":
            cur_word = JSONPATH_CHOICE
        elif current.ty == "text":
            cur_word = CUSTOM_CHOICE
        else:
            cur_word = ""
        values = d.kind.values
        self.sub_sel = min(values.index(cur_word) if cur_word in values else 0, max(0, len(values) - 1))
        self.stage = ("flag_enum", i)

    def commit_flag_value(self, i):
        v = self.input.rstrip() if self.multiline else self.input.strip()
        self.flag_values[i] = _off() if not v else _flag_text(v)
        self.multiline = False
        self.input = ""
        self.cursor = 0
        self.stage = "flags"

    def commit_input(self):
        v = self.input.rstrip() if self.multiline else self.input.strip()
        if self.stage == "kind_other":
            if not v:
                self.error = "type the resource kind, e.g. cronjobs or clusters.postgresql.cnpg.io"
                return False
            self.kind = v
        elif self.stage == "name":
            if not self.action:
                return False
            if not v and self.name_required_action(self.action):
                self.error = f"'{self.action_word(self.action)}' needs a resource name — e.g. pod web-0"
                return False
            self.name = v
        elif self.stage == "exec":
            self.exec_cmd = v if v else ""
        elif self.stage == "extra":
            self.extra_args = v
        elif self.stage == "custom":
            if not v:
                prefix = " ".join(x for x in (self.binary_for(self.action),
                                              self.action_word(self.action)) if x)
                self.error = f"type the command tail after {prefix}"
                return False
            self.custom_tail = v
        else:
            return False
        self.next_stage()
        return True

    # -------------------------------------------------------------- keys

    def on_key(self, key):
        stage = self.stage
        if stage == "action":
            actions = self.actions()
            if key in (ESC, "q"):
                return ("menu",)
            if not actions:
                return ("none",)
            if key == UP:
                self.sub_sel = (self.sub_sel + len(actions) - 1) % len(actions)
                return ("none",)
            if key == DOWN:
                self.sub_sel = (self.sub_sel + 1) % len(actions)
                return ("none",)
            if key == ENTER:
                a = actions[min(self.sub_sel, len(actions) - 1)].action
                self.pick_action(a)
                return ("none",)
            return ("none",)

        if stage == "kind":
            if not self.action:
                return ("menu",)
            kinds = self.kinds_for_action(self.action)
            n = max(len(kinds), 1)
            if key == "q":
                return ("menu",)
            if key == ESC:
                self.enter_stage("action")
                return ("none",)
            if key == UP:
                self.sub_sel = (self.sub_sel + n - 1) % n
                return ("none",)
            if key == DOWN:
                self.sub_sel = (self.sub_sel + 1) % n
                return ("none",)
            if key == ENTER:
                sel = kinds[min(self.sub_sel, n - 1)] if kinds else None
                if sel == KIND_OTHER:
                    self.enter_stage("kind_other")
                elif sel is not None:
                    self.kind = sel
                    self.next_stage()
                return ("none",)
            return ("none",)

        if stage in ("kind_other", "name", "exec", "extra", "custom"):
            if key == ESC:
                self.prev_stage()
                return ("none",)
            if key == TAB and self.multiline:
                self.commit_input()
                return ("none",)
            if key == ENTER and not self.multiline:
                self.commit_input()
                return ("none",)
            self.edit_text(key)
            return ("none",)

        if stage == "flags":
            return self.flags_key(key)

        if isinstance(stage, tuple) and stage[0] == "flag_value":
            i = min(stage[1], max(0, len(self.flag_values) - 1))
            if key == ESC:
                self.multiline = False
                self.input = ""
                self.cursor = 0
                self.stage = "flags"
                return ("none",)
            if key == TAB and self.multiline:
                self.commit_flag_value(i)
                return ("none",)
            if key == ENTER and not self.multiline:
                self.commit_flag_value(i)
                return ("none",)
            self.edit_text(key)
            return ("none",)

        if isinstance(stage, tuple) and stage[0] == "flag_enum":
            i = min(stage[1], max(0, len(self.flag_values) - 1))
            if not self.action:
                return ("menu",)
            defs = self.flags_for_action(self.action)
            if i >= len(defs) or defs[i].kind.ty != "choice":
                return ("none",)
            values = defs[i].kind.values
            n = max(len(values), 1)
            if key == "q":
                return ("menu",)
            if key == ESC:
                self.stage = "flags"
                return ("none",)
            if key == UP:
                self.sub_sel = (self.sub_sel + n - 1) % n
                return ("none",)
            if key == DOWN:
                self.sub_sel = (self.sub_sel + 1) % n
                return ("none",)
            if key == ENTER:
                word = values[min(self.sub_sel, n - 1)] if values else None
                if word == JSONPATH_CHOICE:
                    cur = self.flag_values[i] if i < len(self.flag_values) else _off()
                    self.input = cur.value if cur.ty == "jsonpath" else ""
                    self.cursor = len(self.input)
                    self.multiline = False
                    self.sub_sel = 0
                    self.stage = ("jsonpath", i)
                elif word == CUSTOM_CHOICE:
                    self.input = ""
                    self.cursor = 0
                    self.multiline = False
                    self.stage = ("flag_value", i)
                elif word is not None:
                    self.flag_values[i] = _choice_val(word)
                    self.stage = "flags"
                return ("none",)
            return ("none",)

        if isinstance(stage, tuple) and stage[0] == "jsonpath":
            i = min(stage[1], max(0, len(self.flag_values) - 1))
            n = max(len(JSONPATH_TEMPLATES), 1)
            if key == "q":
                return ("menu",)
            if key == ESC:
                self.multiline = False
                self.input = ""
                self.cursor = 0
                self.stage = "flags"
                return ("none",)
            if key == UP:
                self.sub_sel = (self.sub_sel + n - 1) % n
                return ("none",)
            if key == DOWN:
                self.sub_sel = (self.sub_sel + 1) % n
                return ("none",)
            if key in (ENTER, "t"):
                expr = JSONPATH_TEMPLATES[min(self.sub_sel, n - 1)][2]
                self.input = self.input[:self.cursor] + expr + self.input[self.cursor:]
                self.cursor += len(expr)
                return ("none",)
            if key == TAB:
                v = self.input.strip()
                self.flag_values[i] = _off() if not v else _jsonpath_val(v)
                self.input = ""
                self.cursor = 0
                self.stage = "flags"
                return ("none",)
            self.edit_text(key)
            return ("none",)

        if stage == "review":
            if key == "q":
                return ("menu",)
            if key == ESC:
                self.prev_stage()
                return ("none",)
            if key == UP:
                self.review_scroll = max(0, self.review_scroll - 1)
                return ("none",)
            if key == DOWN:
                self.review_scroll += 1
                return ("none",)
            if key == PAGEUP:
                self.review_scroll = max(0, self.review_scroll - 10)
                return ("none",)
            if key == PAGEDOWN:
                self.review_scroll += 10
                return ("none",)
            if key == "e":
                if self.action and self.flags_for_action(self.action):
                    self.enter_stage("flags")
                    return ("none",)
                self.prev_stage()
                return ("none",)
            if key in ("c", ENTER):
                cmd = command_text(self)
                return ("copy", cmd) if cmd is not None else ("none",)
            if key == "r":
                cmd = command_text(self)
                return ("run", cmd) if cmd is not None else ("none",)
            return ("none",)
        return ("none",)

    def flags_key(self, key):
        if not self.action:
            return ("menu",)
        n = max(len(self.flag_values), 1)
        if key == "q":
            return ("menu",)
        if key == ESC:
            self.prev_stage()
            return ("none",)
        if key == UP:
            self.flag_sel = (self.flag_sel + n - 1) % n
            return ("none",)
        if key == DOWN:
            self.flag_sel = (self.flag_sel + 1) % n
            return ("none",)
        if key in (TAB, RIGHT):
            self.next_stage()
            return ("none",)
        if key in ("d", "x"):
            i = min(self.flag_sel, n - 1)
            if i < len(self.flag_values):
                self.flag_values[i] = _off()
            return ("none",)
        if key in (ENTER, "e"):
            i = min(self.flag_sel, n - 1)
            defs = self.flags_for_action(self.action)
            if i < len(defs):
                dkind = defs[i].kind
                if dkind.ty == "toggle":
                    cur = self.flag_values[i]
                    if cur.ty == "bool":
                        cur.value = not cur.value
                    else:
                        self.flag_values[i] = _bool(True)
                elif dkind.ty == "choice":
                    self.open_flag_enum(i)
                elif dkind.ty == "text":
                    self.open_flag_value(i)
            return ("none",)
        return ("none",)

    def edit_text(self, key):
        multiline_capable = self.stage == "exec" or (
            isinstance(self.stage, tuple) and self.stage[0] == "flag_value"
        )
        if key == LEFT:
            self.cursor = max(0, self.cursor - 1)
        elif key == RIGHT:
            if self.cursor < len(self.input):
                self.cursor += 1
        elif key == HOME:
            self.cursor = 0
        elif key == END:
            self.cursor = len(self.input)
        elif key == BACKSPACE:
            if self.cursor > 0:
                self.input = self.input[:self.cursor - 1] + self.input[self.cursor:]
                self.cursor -= 1
        elif key == DELETE:
            if self.cursor < len(self.input):
                self.input = self.input[:self.cursor] + self.input[self.cursor + 1:]
        elif key == ENTER and self.multiline:
            self.input = self.input[:self.cursor] + "\n" + self.input[self.cursor:]
            self.cursor += 1
        elif key == UP and self.multiline:
            self.cursor = move_cursor_line(self.input, self.cursor, True)
        elif key == DOWN and self.multiline:
            self.cursor = move_cursor_line(self.input, self.cursor, False)
        elif key == "|" and not self.multiline and multiline_capable and not self.input:
            self.multiline = True
        elif isinstance(key, str) and len(key) == 1:
            self.input = self.input[:self.cursor] + key + self.input[self.cursor:]
            self.cursor += 1

    def stage_hint(self):
        stage = self.stage
        if stage == "action":
            return "↑↓ pick the action · Enter: choose · q: back to menu"
        if stage == "kind":
            return "↑↓ pick the resource kind · Enter: choose · Esc: back · q: menu"
        if stage == "kind_other":
            return "type the resource kind (e.g. cronjobs) · Enter: continue · Esc: back"
        if stage == "name":
            return "type the resource name (empty lists all, where kubectl allows it) · Esc: back"
        if stage == "flags":
            return "↑↓ select · Enter/e: set or toggle · d: clear · Tab: next · Esc: back · q: menu"
        if isinstance(stage, tuple) and stage[0] == "flag_value":
            return "type the value · Enter: save (empty clears) · Esc: discard · |: multi-line"
        if isinstance(stage, tuple) and stage[0] == "flag_enum":
            return "↑↓ pick · Enter: choose (jsonpath… opens the helper) · Esc: back"
        if isinstance(stage, tuple) and stage[0] == "jsonpath":
            return "↑↓/Enter/t: insert template · Tab: save · Esc: discard · type to edit"
        if stage == "exec":
            return "the command runs inside the pod, added after -- · Enter: continue · Esc: back · |: multi-line"
        if stage == "extra":
            return "extra arguments appended verbatim (empty skips) · Enter: review · Esc: back"
        if stage == "custom":
            prefix = " ".join(x for x in (self.binary_for(self.action),
                                          self.action_word(self.action)) if x)
            return f"type the full command after {prefix or 'the tool'} · Enter: review · Esc: back"
        if stage == "review":
            return "showing the command — c/Enter: copy · r: run on the current context · e: edit flags · Esc: back · q: menu"
        return ""


# ---- command assembly -----------------------------------------------------

def command_text(s):
    a = s.action
    if not a:
        return None
    parts = [s.binary_for(a)]
    word = s.action_word(a)
    for w in word.split():
        parts.append(w)
    if "custom" in s.pipeline_for_action(a):
        t = s.custom_tail.strip()
        if t:
            parts.append(t)
        return " ".join(parts)
    if s.kind:
        parts.append(s.kind)
    if s.name:
        parts.append(quote(s.name))
    defs = s.flags_for_action(a)
    all_ns = False
    for i, d in enumerate(defs):
        if d.id == "all_namespaces" and i < len(s.flag_values):
            all_ns = s.flag_values[i].ty == "bool" and s.flag_values[i].value is True
    for i, d in enumerate(defs):
        if not d.positional:
            continue
        v = flag_plain_value(s.flag_values[i] if i < len(s.flag_values) else None)
        if v is not None:
            if d.tokens:
                for w in split_words(v):
                    parts.append(quote(w))
            else:
                parts.append(quote(v))
    for i, d in enumerate(defs):
        if d.positional:
            continue
        if d.id == "namespace" and all_ns:
            continue
        val = s.flag_values[i] if i < len(s.flag_values) else _off()
        if val.ty == "off" or (val.ty == "bool" and val.value is False):
            continue
        if val.ty == "bool" and val.value is True:
            parts.append(d.label)
            continue
        if val.ty == "jsonpath":
            expr = (val.value or "").strip()
            if not expr:
                continue
            parts.append(d.label)
            parts.append(f"jsonpath='{escape_single(expr)}'")
        elif val.ty in ("choice", "text"):
            x = (val.value or "").strip()
            if not x:
                continue
            if d.equals:
                if d.tokens:
                    ws = split_words(x)
                    if ws:
                        parts.append(f"{d.label}={quote(ws[0])}")
                        parts.extend(quote(w) for w in ws[1:])
                else:
                    parts.append(f"{d.label}={quote(x)}")
            else:
                parts.append(d.label)
                if d.tokens:
                    for w in split_words(x):
                        parts.append(quote(w))
                else:
                    parts.append(quote(x))
    extra = s.extra_args.strip()
    if extra:
        parts.append(extra)
    if a == EXEC:
        cmd = s.exec_cmd.strip()
        if cmd:
            parts.append("--")
            for w in split_words(cmd):
                parts.append(quote(w))
    return " ".join(parts)


def split_words(s):
    words = []
    cur = []
    quote_ch = None
    for c in s:
        if quote_ch is not None:
            if c == quote_ch:
                quote_ch = None
            else:
                cur.append(c)
        else:
            if c in ("'", '"'):
                quote_ch = c
            elif c.isspace():
                if cur:
                    words.append("".join(cur))
                    cur = []
            else:
                cur.append(c)
    if cur:
        words.append("".join(cur))
    return words


def command_text_live(s):
    import copy
    t = copy.deepcopy(s)
    inp = s.input
    stage = s.stage
    if stage == "kind_other":
        t.kind = inp
    elif stage == "name":
        t.name = inp.strip()
    elif stage == "exec":
        t.exec_cmd = inp
    elif stage == "extra":
        t.extra_args = inp
    elif stage == "custom":
        t.custom_tail = inp
    elif isinstance(stage, tuple) and stage[0] in ("flag_value", "jsonpath"):
        i = stage[1]
        if i < len(t.flag_values):
            if not inp.strip():
                t.flag_values[i] = _off()
            elif stage[0] == "jsonpath":
                t.flag_values[i] = _jsonpath_val(inp.strip())
            else:
                t.flag_values[i] = _flag_text(inp.rstrip())
    return command_text(t) or ""


def flag_text_set(s, a, id):
    defs = flags_for(a)
    for i, d in enumerate(defs):
        if d.id == id:
            if i < len(s.flag_values):
                v = s.flag_values[i]
                return v.ty == "text" and bool((v.value or "").strip())
            return False
    return False


def warnings(s):
    out = []
    a = s.action
    if not a:
        return out
    if getattr(s, "spec", None) is not None:
        if s.spec.warnings_for is not None:
            return s.spec.warnings_for(s)
        defs = s.flags_for_action(a)
        for i, d in enumerate(defs):
            if not d.required:
                continue
            v = s.flag_values[i] if i < len(s.flag_values) else None
            if flag_plain_value(v) is None:
                out.append(f"{d.label} is required")
        return out
    defs = flags_for(a)
    if a == DELETE_ACTION:
        all_v = False
        for i, d in enumerate(defs):
            if d.id == "delete_all" and i < len(s.flag_values):
                all_v = s.flag_values[i].ty == "bool" and s.flag_values[i].value is True
        if not s.name.strip() and not all_v:
            out.append("no name and no --all: kubectl will refuse to delete")
    elif a == EXEC:
        if not s.exec_cmd.strip():
            out.append("no command given after -- : kubectl will error out")
    elif a == PORT_FORWARD:
        has_ports = any(
            d.positional and flag_plain_value(s.flag_values[i] if i < len(s.flag_values) else None) is not None
            for i, d in enumerate(defs)
        )
        if not has_ports:
            out.append("no local:remote ports given (e.g. 8080:80)")
    elif a == SCALE:
        if not flag_text_set(s, a, "replicas"):
            out.append("--replicas is empty: kubectl will error out")
    elif a == PATCH:
        if not flag_text_set(s, a, "patch_body"):
            out.append("no patch body given (-p)")
    elif a == APPLY:
        if not flag_text_set(s, a, "file"):
            out.append("no -f file given: kubectl will wait for a manifest on stdin")
    return out


def flag_plain_value(v):
    if v is None:
        return None
    if v.ty in ("text", "choice"):
        x = (v.value or "").strip()
        return x if x else None
    if v.ty == "jsonpath":
        x = (v.value or "").strip()
        return f"jsonpath='{escape_single(x)}'" if x else None
    return None


_SAFE_CHARS = set("-_.:/=,+@%")


def quote(s):
    safe = bool(s) and all(c.isalnum() and c.isascii() or c in _SAFE_CHARS for c in s)
    if safe:
        return s
    return "'" + escape_single(s) + "'"


def escape_single(s):
    return s.replace("'", "'\\''")


# ---- JSONPath helper content ---------------------------------------------

JSONPATH_CHEATSHEET = [
    (".x.y", "one field; write {.x.y} inside templates"),
    ("..x", "recursive descent: x at any depth"),
    ("[0]  [-1]", "array index, negative counts from the end"),
    ("[0:2]", "array slice"),
    ("[*]", "all elements of an array"),
    ('[?(@.k=="v")]', 'filter: elements whose field k equals "v"'),
    ("{range .items[*]}…{end}", "loop: emit one line per element"),
    ('{"\\t"} / {"\\n"}', "literal tab / newline in the output"),
]

JSONPATH_TEMPLATES = [
    ("one", "this pod's IP", "{.status.podIP}"),
    ("one", "this pod's phase", "{.status.phase}"),
    ("list", "all names, one per line", '{range .items[*]}{.metadata.name}{"\\n"}{end}'),
    ("list", "name + IP table", '{range .items[*]}{.metadata.name}{"\\t"}{.status.podIP}{"\\n"}{end}'),
    ("list", "pods on one node (edit NODE)", '.items[?(@.spec.nodeName=="NODE")].metadata.name'),
    ("one", "container restart counts", '{range .status.containerStatuses[*]}{.name}{"\\t"}{.restartCount}{"\\n"}{end}'),
    ("one", "container images", ".spec.containers[*].image"),
    ("one", "node conditions", '{range .status.conditions[*]}{.type}{"="}{.status}{"\\n"}{end}'),
    ("one", "per-container resource requests", '{range .spec.containers[*]}{.name}{"\\t"}{.resources.requests}{"\\n"}{end}'),
    ("one", "per-container resource limits", '{range .spec.containers[*]}{.name}{"\\t"}{.resources.limits}{"\\n"}{end}'),
]


# ---- delivery: clipboard and running -------------------------------------

def copy_to_clipboard(text):
    attempts = [
        ("pbcopy", []),
        ("xclip", ["-selection", "clipboard"]),
        ("xsel", ["--clipboard", "--input"]),
    ]
    last = ""
    for prog, args in attempts:
        try:
            p = subprocess.run([prog] + args, input=text.encode("utf-8"),
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            if p.returncode == 0:
                return True, None
            last = f"{prog} exited with an error"
        except FileNotFoundError:
            last = f"{prog} not available"
        except OSError as e:
            last = f"{prog}: {e}"
    return False, (
        f"no clipboard tool found (tried pbcopy, xclip, xsel): {last} "
        "— copy the command from the screen instead"
    )
