"""Application state: screens, the directive tree, and the value store.

Python port of src/tui/app.rs (with the App wiring from kubectl.rs).
"""
from __future__ import annotations

import copy
import os
import shlex
import time
from dataclasses import dataclass
from typing import List, Optional

import yaml

import importlib

from . import (annotations as ann_mod, applyops, backup, changelog, cluster,
               copyformats, diagram, drift, emit,
               helm as helmmod, history,
               imagepull, keyhelp, manifestlib, netpol, nodeconfig, plan,
               plugins, portforward, profiles, quota, report, roles, schema,
               secret, security, services, stacks, validate)
from . import config as config_mod
from . import helm as helmmod

crdimport = importlib.import_module(".import", __package__)
from .editors import (EditKind, EnumModal, ListModal, TextModal, commit_list,
                      modal_key, stage_label, validate_input)
from .keys import (BACKSPACE, CTRL_C, CTRL_S, CTRL_SPACE, DELETE, DOWN, END,
                   ENTER, ESC, F1, F2, HOME, LEFT, PAGEDOWN, PAGEUP, RIGHT, TAB, UP)
from .schema import Directive, FieldKind

MESSAGE_LIFETIME = 3.0


def path_str(path):
    s = ""
    for seg in path:
        if isinstance(seg, int):
            s += f"[{seg}]"
        else:
            if s:
                s += "."
            s += str(seg)
    return s


@dataclass
class Row:
    path: list
    depth: int
    label: str
    is_add: bool
    expandable: bool
    expanded: bool
    value_preview: Optional[str]
    required_missing: bool


SCREEN_MENU = "menu"
SCREEN_BROWSER = "browser"
SCREEN_GENERATE = "generate"
SCREEN_DONE = "done"
SCREEN_KUBECTL = "kubectl"
SCREEN_HELM = "helm"
SCREEN_CONTEXTS = "contexts"
SCREEN_CLUSTER = "cluster"
SCREEN_LOGS = "logs"
SCREEN_LIBRARY = "library"
SCREEN_RESOURCES = "resources"
SCREEN_EVENTS = "events"
SCREEN_SECRET = "secretview"
SCREEN_HISTORY = "history"
SCREEN_BACKUPS = "backups"
SCREEN_DIAGRAM = "diagram"
SCREEN_IMAGES = "imagepull"
SCREEN_SECURITY = "security"
SCREEN_NODES = "nodes"
SCREEN_INGRESS = "ingress"
SCREEN_STORAGE = "storage"
SCREEN_RBAC = "rbac"
SCREEN_HELMDIFF = "helmdiff"
SCREEN_APPLYPLAN = "applyplan"
SCREEN_VERSIONS = "versions"
SCREEN_CLUSTERDIFF = "clusterdiff"
SCREEN_PLUGINS = "plugins"
SCREEN_PROFILES = "profiles"
SCREEN_NETPOL = "netpol"
SCREEN_CHANGELOG = "changelog"
SCREEN_FINALIZERS = "finalizers"
SCREEN_WAITREADY = "waitready"
SCREEN_STACKS = "stacks"
SCREEN_QUOTA = "quota"
SCREEN_DRIFT = "drift"
SCREEN_DELETEIMPACT = "deleteimpact"
SCREEN_PORTFORWARDS = "portforwards"
SCREEN_SERVICES = "services"
SCREEN_ROLE = "role"
SCREEN_KEYS = "keys"

ROOT_MENU = [("group", "manifests"), ("group", "cluster"),
             ("group", "tools"), ("group", "system")]

MENU_GROUPS = {
    "manifests": ("Manifests", [
        ("area", "crds"), ("helm",), ("library",), ("import",),
    ]),
    "cluster": ("Cluster", [
        ("cluster",), ("resources",), ("events",), ("logs",),
        ("security",), ("nodes",), ("ingress",), ("storage",), ("rbac",),
        ("netpol",), ("finalizers",), ("quota",),
    ]),
    "tools": ("Tools", [
        ("area", "cli"), ("contexts",), ("portforwards",), ("history",),
        ("changelog",), ("imagepull",), ("stacks",), ("drift",),
    ]),
    "system": ("System", [
        ("backups",), ("diagram",), ("plugins",), ("profiles",),
        ("services",),
    ]),
}


def menu_location(entry):
    """Return ``(menu_page, menu_sel)`` for a root or group entry."""
    entry = (entry,) if isinstance(entry, str) else tuple(entry)
    for gi, e in enumerate(ROOT_MENU):
        if e == entry:
            return "root", gi
        if e[0] == "group":
            items = MENU_GROUPS[e[1]][1]
            if entry in items:
                return e[1], items.index(entry)
    return "root", 0

RESOURCE_KINDS = ["pods", "deployments", "statefulsets", "daemonsets",
                  "services", "configmaps", "secrets", "jobs", "cronjobs",
                  "ingresses", "nodes"]

# doc modes
HELP = "help"
RENDER = "render"
HOVER = "hover"
HIDDEN = "off"
_DOC_NEXT = {HELP: RENDER, RENDER: HOVER, HOVER: HIDDEN, HIDDEN: HELP}


@dataclass
class GenState:
    path_input: str
    cursor: int
    warnings: List[str]
    preview: str
    scroll: int = 0
    error: Optional[str] = None


@dataclass
class DocCursor:
    name: str
    description: str
    kind: FieldKind
    default: Optional[str]
    required: bool


class App:
    def __init__(self, role=None, show_role_prompt=True):
        self.config = config_mod.load_safe()
        try:
            from . import presets
            presets.load_into_roles(config=self.config)
        except Exception:
            pass
        self.crd = None
        self.values = {}
        preset = self.config.get("role") if isinstance(self.config, dict) else ""
        chosen = role if role in roles.ROLES else (
            preset if preset in roles.ROLES else None)
        self.role = chosen
        self.role_sel = roles.ROLE_ORDER.index(self.role) if self.role else 0
        self.screen = (SCREEN_ROLE if self.role is None and show_role_prompt
                       else SCREEN_MENU)
        self.menu_sel = 0
        self.menu_page = "root"
        self.menu_section = None
        self.menu_search = None
        self.rows = []
        self.tree_sel = 0
        self.expanded = set()
        self.modal = None
        self.doc_scroll = 0
        self.gen = None
        self.written = None
        self.message = None
        self.message_until = None
        self.source_path = None
        self.search = None
        self.last_query = None
        self.comments = self.config["comments"]
        self.line_numbers = bool(self.config.get("line_numbers", True))
        self.doc_mode = HELP
        self.render_focus = False
        self.render_scroll = 0
        self.render_text = ""
        self.staged = []
        self.docs_sel = None
        self.kubectl = None
        self.cli_tool = None
        self.needs_clear = False
        self.wide = True
        self.quit = False
        self.run_shell = None
        self.kube_context = self.config.get("kube_context", "") or ""
        self.contexts_info = None
        self.context_sel = 0
        self.cluster_data = None
        self.cluster_scroll = 0
        self.logs_state = None
        self.logs_back = SCREEN_MENU
        self.done_result = None
        self.done_back = SCREEN_BROWSER
        self.pending_apply = None
        self.pending_helm = False
        self.library_state = None
        self.resource_state = None
        self.events_state = None
        self.events_back = SCREEN_MENU
        self.secret_view = None
        self.history = []
        self.history_sel = 0
        self.backups_state = None
        self.diagram_state = None
        self.diagram_back = SCREEN_MENU
        self.images_state = None
        self.security_state = None
        self.nodes_state = None
        self.ingress_state = None
        self.storage_state = None
        self.rbac_state = None
        self.helm_ops = None
        self.apply_plan_state = None
        self.versions_state = None
        self.clusterdiff_state = None
        self.plugins_state = None
        self.profiles_state = None
        self.netpol_state = None
        self.changelog_state = None
        self.finalizers_state = None
        self.wait_state = None
        self.stacks_state = None
        self.quota_state = None
        self.drift_state = None
        self.delete_impact_state = None
        self.portforwards_state = None
        self.services_state = None
        self.watch = False
        self.watch_interval = 2.0
        self.watch_next = 0.0
        self.keyhelp = None
        self.keyhelp_back = SCREEN_MENU
        self.keyhelp_modal = None
        self.tree_clip = None
        self.undo_stack = []
        self.redo_stack = []
        self.helm_mode = False
        self.helm_values = "# default values\n"
        self.helm_chart = "apiVersion: v2\nname: crdforge-chart\ndescription: generated by crdforge\ntype: application\nversion: 0.1.0\nappVersion: \"1.0\"\n"
        self.helm_dir = self.config["helm_dir"]
        self.helm_view = 0
        self.helm_sel = 0
        self.helm_tpl_files = {}
        self.helm_raw = {}
        self.helm_raw_base = {}
        self.helm_doc_names = {}
        self.helm_release_text = "Name: my-release\nNamespace: default\nService: Helm\nRevision: 1\nIsUpgrade: false\nIsInstall: true\nchart_Name: crdforge-chart\nchart_Version: 0.1.0\nchart_AppVersion: \"1.0\"\n"
        self.helm_release = {"Name": "my-release", "Namespace": "default",
                            "Service": "Helm", "Revision": 1, "IsUpgrade": False,
                            "IsInstall": True,
                            "chart_Name": "crdforge-chart", "chart_Version": "0.1.0",
                            "chart_AppVersion": "1.0"}

    # ---- navigation / loading

    def select_crd(self, key):
        crd = schema.load_crd(key)
        self.crd = crd
        self.values = {}
        default_ns = str(self.config.get("default_namespace") or "").strip()
        if default_ns and getattr(crd, "scope", "Namespaced") == "Namespaced":
            self.values = {"metadata": {"namespace": default_ns}}
        self.expanded = {""}
        self.screen = SCREEN_BROWSER
        self.modal = None
        self.doc_scroll = 0
        self.gen = None
        self.source_path = None
        self.render_focus = False
        self.render_scroll = 0
        self.undo_stack = []
        self.redo_stack = []
        self.done_result = None
        self.rebuild_rows()
        self.tree_sel = 0

    def edit_chart(self, path):
        info = helmmod.read_chart(path)
        self.helm_mode = True
        self.helm_dir = info["root"]
        if info["chart_text"] is not None:
            self.helm_chart = info["chart_text"]
        self.helm_values = info["values_text"]
        self.helm_tpl_files = dict(info["tpl_files"])
        self.helm_raw = {}
        self.helm_raw_base = {}
        self.helm_doc_names = {}
        self.helm_skipped = []
        self.staged = []
        self.crd = None
        self.values = {}
        self.sync_helm_release()
        loaded = 0
        skipped = []
        for name, text in info["templates"]:
            if name.startswith("tests/"):
                continue
            docs = None
            try:
                docs = crdimport.import_str(text, allow_unknown=True)
            except Exception:
                try:
                    rendered = helmmod.expand_helm(
                        text, self.helm_values, self.helm_release,
                        self.helm_chart, self.helm_tpl_files,
                    )
                    docs = crdimport.import_str(rendered, allow_unknown=True)
                except Exception:
                    try:
                        safe = helmmod.placeholder_yaml(text)
                        docs = crdimport.import_str(safe, allow_unknown=True)
                    except Exception:
                        docs = self._fallback_chart_docs(text)
                        if not docs:
                            skipped.append(name)
                            continue
            for d in docs:
                if d.crd_key.startswith("generic:"):
                    crd = schema.generic_crd(d.api_version, d.kind, d.values)
                else:
                    crd = schema.load_crd(d.crd_key)
                values = d.values
                self.staged.append((crd, values))
                key = id(values)
                self.helm_raw[key] = text
                base, _ = emit.render_docs([(crd, values)], False)
                self.helm_raw_base[key] = base
                self.helm_doc_names[key] = name
                loaded += 1
        self.helm_skipped = skipped
        self.screen = SCREEN_HELM
        self.helm_sel = 0
        self.modal = None
        self.search = None
        self.docs_sel = None
        self.menu_section = None
        self.rebuild_rows()
        suffix = (f" — {len(skipped)} skipped: " + ", ".join(skipped)
                  if skipped else "")
        self.say(f"loaded chart {self.helm_dir} — {loaded} template(s){suffix}")

    def _fallback_chart_docs(self, text):
        """Keep a template as a generic resource when YAML recovery fails."""
        import re
        found = []
        for m in re.finditer(r"(?m)^\s*kind:\s*([A-Za-z0-9_.-]+)\s*$", text or ""):
            kind = m.group(1)
            head = (text or "")[:m.start()]
            av = re.findall(r"(?m)^\s*apiVersion:\s*([A-Za-z0-9_./-]+)\s*$", head)
            api = av[-1] if av else "v1"
            vals = {"metadata": {"name": kind.lower()}}
            found.append(crdimport.Imported(
                f"generic:{api}:{kind}", vals, api_version=api, kind=kind))
        return found

    def edit_file(self, path):
        docs = crdimport.import_file(path)
        earlier, current = docs[:-1], docs[-1]
        queued = []
        for d in earlier:
            queued.append((schema.load_crd(d.crd_key), d.values))
        self.select_crd(current.crd_key)
        self.staged.extend(queued)
        self.values = current.values
        self.source_path = str(path)
        self.undo_stack = []
        self.redo_stack = []
        self.expand_set_branches()
        self.rebuild_rows()
        self.tree_sel = 0
        if len(docs) > 1:
            self.say(f"loaded {len(docs)} documents from the file — s switches between them")

    def expand_set_branches(self):
        if not self.crd:
            return
        expanded = set(self.expanded)
        for c in self.crd.root.kind.object_children() or []:
            path = [c.name]
            _expand_rec(c, path, self.values, expanded)
        self.expanded = expanded

    def selected(self):
        if 0 <= self.tree_sel < len(self.rows):
            return self.rows[self.tree_sel]
        return None

    # ---- tree building

    def rebuild_rows(self):
        if not self.crd:
            self.rows = []
            return
        rows = []
        children = self.crd.root.kind.object_children() or []
        for c in children:
            path = [c.name]
            _walk(c, path, 1, True, self.values, self.expanded, rows)
        if self.helm_mode:
            for r in rows:
                if isinstance(r.value_preview, str) and "{{" in r.value_preview:
                    r.value_preview = self._expand(r.value_preview)
        self.rows = rows
        self.tree_sel = min(self.tree_sel, max(0, len(self.rows) - 1))
        if self.helm_mode:
            raw = self._sync_helm_raw(self.crd, self.values)
            if raw is None:
                raw, _ = emit.render_docs([(self.crd, self.values)], False)
            self.render_text = self._expand(raw)
        else:
            self.render_text = self.render_all()

    def _sync_helm_raw(self, crd, values):
        if crd is None or not isinstance(values, dict):
            return None
        key = id(values)
        raw = self.helm_raw.get(key)
        if raw is None:
            return None
        new_base, _ = emit.render_docs([(crd, values)], False)
        old_base = self.helm_raw_base.get(key)
        if old_base is not None and new_base != old_base:
            raw = helmmod.merge_raw_template(old_base, raw, new_base)
            self.helm_raw[key] = raw
        self.helm_raw_base[key] = new_base
        return raw

    def all_docs(self):
        docs = list(self.staged)
        if self.crd:
            docs.append((self.crd, self.values))
        return docs

    def render_all(self):
        text, _ = emit.render_docs(self.all_docs(), False)
        return text

    # ---- value access

    def value_at(self, path):
        return _value_at(self.values, path)

    def _snapshot(self):
        return (copy.deepcopy(self.values), set(self.expanded), self.tree_sel)

    def _push_undo(self):
        self.undo_stack.append(self._snapshot())
        if len(self.undo_stack) > 100:
            self.undo_stack.pop(0)
        self.redo_stack = []

    def _restore_snapshot(self, snap):
        old_id = id(self.values)
        self.values = copy.deepcopy(snap[0])
        self.expanded = set(snap[1])
        self.tree_sel = snap[2]
        if self.helm_mode and old_id in self.helm_raw:
            new_id = id(self.values)
            self.helm_raw[new_id] = self.helm_raw.pop(old_id)
            if old_id in self.helm_raw_base:
                self.helm_raw_base[new_id] = self.helm_raw_base.pop(old_id)
            if old_id in self.helm_doc_names:
                self.helm_doc_names[new_id] = self.helm_doc_names.pop(old_id)
        self.modal = None
        self.rebuild_rows()

    def undo(self):
        if not self.undo_stack:
            self.say("nothing to undo")
            return
        self.redo_stack.append(self._snapshot())
        self._restore_snapshot(self.undo_stack.pop())
        self.say(f"undo ({len(self.undo_stack)} left, U redoes)")

    def redo(self):
        if not self.redo_stack:
            self.say("nothing to redo")
            return
        self.undo_stack.append(self._snapshot())
        self._restore_snapshot(self.redo_stack.pop())
        self.say(f"redo ({len(self.redo_stack)} left, u undoes)")

    def copy_selected(self):
        row = self.selected()
        if not row or row.is_add:
            self.say("select an array or one of its items to copy")
            return
        path = list(row.path)
        ints = [i for i, seg in enumerate(path) if isinstance(seg, int)]
        if ints:
            item_path = path[:ints[-1] + 1]
            val = self.value_at(item_path)
            if val is None:
                self.say("nothing to copy on that row")
                return
            self.tree_clip = {"kind": "item", "value": copy.deepcopy(val)}
            self.say(f"copied {path_str(item_path)} — p pastes it into the array")
            return
        val = self.value_at(path)
        if isinstance(val, list):
            self.tree_clip = {"kind": "list", "value": copy.deepcopy(val)}
            self.say(f"copied list {path_str(path)} ({len(val)} item(s)) — p pastes it")
            return
        self.say("select an array or one of its items to copy")

    def paste_clipboard(self):
        clip = self.tree_clip
        if clip is None:
            self.say("clipboard is empty — select an array item and press y")
            return
        row = self.selected()
        path = list(row.path) if row else []
        target = None
        pos = None
        if row is not None and row.is_add:
            target = path
        elif row is not None and path and isinstance(path[-1], int):
            target = path[:-1]
            pos = path[-1] + 1
        else:
            val = self.value_at(path) if row else None
            if isinstance(val, list):
                target = path
            else:
                ints = [i for i, seg in enumerate(path) if isinstance(seg, int)]
                if ints:
                    ip = ints[-1]
                    target = path[:ip]
                    pos = path[ip] + 1
        if target is None:
            self.say("select an array or one of its items to paste into")
            return
        arr = self.value_at(target)
        self._push_undo()
        if not isinstance(arr, list):
            _set_rec_root(self.values, target, [])
            arr = self.value_at(target)
        if not isinstance(arr, list):
            return
        if clip["kind"] == "list":
            items = copy.deepcopy(clip["value"])
            if pos is None:
                arr.extend(items)
            else:
                arr[pos:pos] = items
            n = len(items)
        else:
            item = copy.deepcopy(clip["value"])
            if pos is None:
                arr.append(item)
            else:
                arr.insert(pos, item)
            n = 1
        self.rebuild_rows()
        self.say(f"pasted {n} item(s) into {path_str(target)}")

    def set_value(self, path, v):
        previous_type = None
        if self.crd is not None and self.crd.kind == "Secret" and path == ["type"]:
            previous_type = (self.values or {}).get("type")
        self._push_undo()
        _set_rec_root(self.values, path, v)
        if (self.crd is not None and self.crd.kind == "Secret"
                and path == ["type"] and isinstance(v, str)):
            secret.ensure_type_keys(self.values, v, previous=previous_type)

    def remove_value(self, path):
        if not path:
            return
        self._push_undo()
        self._remove_from(self.values, path)
        self.prune()

    def _remove_from(self, root, path):
        _remove_rec(root, path)

    def push_array_item(self, path):
        self._push_undo()
        cur = self.values
        for i, seg in enumerate(path):
            nxt = path[i + 1] if i + 1 < len(path) else None
            if isinstance(seg, str):
                if not isinstance(cur, dict):
                    return
                want_list = nxt is None or isinstance(nxt, int)
                entry = cur.get(seg)
                if not isinstance(entry, list if want_list else dict):
                    entry = [] if want_list else {}
                    cur[seg] = entry
                cur = entry
            else:
                if not isinstance(cur, list) or seg >= len(cur):
                    return
                cur = cur[seg]
        if not isinstance(cur, list):
            return
        cur.append({})

    def prune(self):
        if not self.crd:
            return
        _prune_dir(self.crd.root, self.values)

    def commit_list(self, m):
        self._push_undo()
        commit_list(self, m)
        # commit_list uses set_value/remove_value; keep one snapshot for the action
        if len(self.undo_stack) >= 2:
            self.undo_stack.pop()

    # ---- schema cursor

    def cursor_at(self, path):
        if not self.crd:
            return None
        cur = DocCursor("", self.crd.root.description, self.crd.root.kind,
                        self.crd.root.default, self.crd.root.required)
        for seg in path:
            if isinstance(seg, str):
                children = cur.kind.object_children()
                if children is None:
                    return None
                c = next((c for c in children if c.name == seg), None)
                if c is None:
                    return None
                cur = DocCursor(c.name, c.description, c.kind, c.default, c.required)
            else:
                if cur.kind.ty != "array":
                    return None
                cur = DocCursor(f"{cur.name}[{seg}]", cur.kind.item_description,
                                cur.kind.item, None, False)
        return cur

    # ---- copy formats, stacks, quota, drift, delete impact

    def open_copy_formats(self, docs=None, text=None, path=None):
        if docs is None:
            if text is None:
                if self.crd is None:
                    self.say("nothing open to copy — open a kind or generate a manifest")
                    return
                text, _warns = emit.render_docs([(self.crd, self.values)], False)
                path = path or self.source_path
            try:
                docs = [d for d in yaml.safe_load_all(text or "") if d is not None]
            except yaml.YAMLError as exc:
                self.say(f"could not read the manifest: {exc}")
                return
        docs = [d for d in docs if d is not None]
        if not docs:
            self.say("nothing to copy yet — fill in at least one field")
            return
        values = [label for _fmt, label in copyformats.FORMATS]
        em = EnumModal(
            "Copy manifest as",
            ["Pick a format. crdforge copies the text to the clipboard.",
             "Use the masked format before you share Secret output."],
            "↑↓ pick · Enter copy · Esc cancel",
            values, 0, False, [],
        )
        em.copy_format = True
        em.copy_docs = docs
        em.copy_path = path
        self.modal = em

    def _commit_copy_format(self):
        m = self.modal
        if m is None or not getattr(m, "copy_format", False):
            return
        idx = max(0, min(m.selected, len(copyformats.FORMATS) - 1))
        fmt, label = copyformats.FORMATS[idx]
        try:
            cfg = self.config or {}
            text = copyformats.build(
                fmt, getattr(m, "copy_docs", []),
                path=getattr(m, "copy_path", None),
                context=self.kube_context or None,
                repo_url=str(cfg.get("argocd_repo_url") or "").strip() or None,
                project=str(cfg.get("argocd_project") or "default").strip() or None,
                target_path=str(cfg.get("argocd_path") or ".").strip() or None)
        except ValueError as exc:
            self.say(str(exc))
            return
        from .kubectl import copy_to_clipboard
        ok, err = copy_to_clipboard(text)
        if ok:
            self.modal = None
            self.say(f"copied: {label}")
        else:
            self.say(err or "could not copy to the clipboard")

    def open_stacks(self, keep_sel=False):
        old_sel = (self.stacks_state or {}).get("sel", 0) if keep_sel else 0
        expanded = set((self.stacks_state or {}).get("expanded") or set())
        items = stacks.load()
        self.stacks_state = {
            "stacks": items, "sel": min(old_sel, max(0, len(items) - 1)),
            "expanded": expanded, "confirm": None, "error": None,
        }
        self.screen = SCREEN_STACKS
        self.modal = None

    def _commit_stack_add(self):
        m = self.modal
        if m is None:
            return
        if hasattr(m, "stack_name"):
            name = m.stack_name
            path = (m.input or "").strip()
        else:
            name = (m.input or "").strip()
            path = getattr(m, "stack_path", "")
        if not name:
            m.error = "type a stack name"
            return
        if not path:
            m.error = "type the manifest path"
            return
        path = os.path.abspath(os.path.expanduser(path))
        if not os.path.isfile(path):
            m.error = f"file not found: {path}"
            return
        ok, err = stacks.add_path(name, path)
        if not ok:
            m.error = err or "could not add to stack"
            return
        self.modal = None
        self.say(f"added {os.path.basename(path)} to stack '{name}'")
        if self.screen == SCREEN_STACKS:
            self.open_stacks(keep_sel=True)

    def _commit_stack_new(self):
        m = self.modal
        if m is None:
            return
        name = (m.input or "").strip()
        if not name:
            m.error = "type a stack name"
            return
        ok, err = stacks.create(name)
        if not ok:
            m.error = err or "could not create stack"
            return
        self.modal = None
        self.open_stacks()
        idx = next((i for i, s in enumerate(self.stacks_state["stacks"])
                    if s["name"] == name), 0)
        self.stacks_state["sel"] = idx
        self.say(f"created stack '{name}' — press s to add manifests")

    def stacks_key(self, key):
        st = self.stacks_state or {}
        items = st.get("stacks") or []
        n = max(len(items), 1)
        st["sel"] = min(st.get("sel", 0), n - 1)
        if key == "f":
            self.toggle_wide()
            return
        if key in (ESC, "q"):
            self._menu_back(("stacks",))
            return
        if key == "r":
            old = st.get("sel", 0)
            self.open_stacks(keep_sel=True)
            self.stacks_state["sel"] = min(old, max(len(self.stacks_state["stacks"]) - 1, 0))
            self.say("stacks reloaded")
            return
        if key == "n":
            m = TextModal(
                title="New stack",
                desc=["Give this stack a name. Use a short name such as",
                      "database or web-app."],
                info="Enter: create · Esc: cancel", input="", cursor=0,
                edit=EditKind("text"), path=[], error=None,
                cel=False, snippet=0, multiline=False,
            )
            m.stack_prompt = True
            m.stack_new = True
            self.modal = m
            return
        if key in (UP, DOWN, PAGEUP, PAGEDOWN):
            st["confirm"] = None
            step = 10 if key in (PAGEUP, PAGEDOWN) else 1
            delta = -step if key in (UP, PAGEUP) else step
            st["sel"] = max(0, min(n - 1, st.get("sel", 0) + delta))
            return
        if not items:
            if key in ("a", "d", "x", "s", ENTER):
                self.say("no stacks yet — press n to create one, or press s in the library")
            return
        stack = items[min(st.get("sel", 0), len(items) - 1)]
        name = stack["name"]
        if key in (ENTER, "v"):
            expanded = st.setdefault("expanded", set())
            if name in expanded:
                expanded.discard(name)
            else:
                expanded.add(name)
            return
        if key == "s":
            m = TextModal(
                title=f"Add manifest to stack '{name}'",
                desc=["Type the path of a saved YAML manifest.",
                      "Example: save_dir/my-app.yaml",
                      "Use ~ for your home folder."],
                info="Enter: add · Esc: cancel", input="", cursor=0,
                edit=EditKind("text"), path=[], error=None,
                cel=False, snippet=0, multiline=False,
            )
            m.stack_prompt = True
            m.stack_new = False
            m.stack_name = name
            self.modal = m
            return
        if key == "a":
            self.apply_stack(name)
            return
        if key == "d":
            if st.get("confirm") != name:
                st["confirm"] = name
                self.say(f"press d again to delete stack '{name}'")
                return
            stacks.delete(name)
            self.open_stacks(keep_sel=True)
            self.say(f"deleted stack '{name}'")
            return
        if key == "x":
            if not stack.get("paths"):
                self.say(f"stack '{name}' has no manifests")
                return
            if st.get("confirm") != "LAST:" + name:
                st["confirm"] = "LAST:" + name
                self.say(f"press x again to remove the last manifest from '{name}'")
                return
            stacks.remove_path(name, stack["paths"][-1])
            self.open_stacks(keep_sel=True)
            self.say(f"removed the last manifest from stack '{name}'")
            return

    def apply_stack(self, name):
        stack = stacks.get(name)
        if stack is None:
            self.say(f"stack '{name}' not found")
            return
        paths = list(stack.get("paths") or [])
        missing = stacks.missing(stack)
        if missing:
            self._finish_done({
                "title": f"✗ Stack has missing files — {name}",
                "path": "",
                "output": "Missing file(s):\n" + "\n".join(missing),
                "ok": False, "action": "stack-apply",
            }, SCREEN_STACKS)
            return
        if not paths:
            self.say(f"stack '{name}' has no manifests — press s to add one")
            return
        ctx = self.kube_context or None
        label = self.context_label()
        if self.config.get("server_dry_run", True):
            for path in paths:
                res = cluster.dry_run_manifest(ctx, path)
                out = "\n".join(x for x in (res.out.strip(), res.err.strip()) if x)
                if not res.ok:
                    out = out or "dry-run failed"
                    out = applyops.with_explanation(out, "Why the dry-run failed")
                    self._finish_done({
                        "title": f"✗ Stack dry-run failed — {name}",
                        "path": path,
                        "output": f"Stopped at {path}\n\n{out}",
                        "ok": False, "action": "stack-apply",
                    }, SCREEN_STACKS)
                    return
        lines = []
        failed = None
        for path in paths:
            res = cluster.apply_manifest(ctx, path)
            out = "\n".join(x for x in (res.out.strip(), res.err.strip()) if x)
            if not out:
                out = "applied" if res.ok else "command failed"
            changelog.log_entry(label, "apply", path, out, res.ok)
            lines.append(f"{'✓' if res.ok else '✗'} {path}")
            if not res.ok:
                failed = (path, out)
                break
        if failed:
            path, out = failed
            out = applyops.with_explanation(
                f"Stopped at {path}\n\n{out}", "Why the stack apply failed")
            self._finish_done({
                "title": f"✗ Stack apply failed — {name}",
                "path": path, "output": "\n".join(lines) + "\n\n" + out,
                "ok": False, "action": "stack-apply",
            }, SCREEN_STACKS)
            services.notify(f"Stack apply failed: {name} on {label}",
                            "\n".join(lines) + "\n\n" + out, config=self.config)
            return
        self._finish_done({
            "title": f"✓ Applied stack — {name} · {label}",
            "path": "", "output": "Applied in order:\n" + "\n".join(lines),
            "ok": True, "action": "stack-apply",
        }, SCREEN_STACKS)

    def open_quota(self):
        res = cluster.quota_overview(self.kube_context or None)
        self.quota_state = {
            "rows": res.get("rows") or [], "error": res.get("error"),
            "sel": 0,
        }
        self.screen = SCREEN_QUOTA
        self.modal = None

    def quota_key(self, key):
        st = self.quota_state or {}
        rows = st.get("rows") or []
        n = max(len(rows), 1)
        st["sel"] = min(st.get("sel", 0), n - 1)
        if key == "f":
            self.toggle_wide()
            return
        if key == "W":
            self.toggle_watch()
            return
        if key in (ESC, "q"):
            self._menu_back(("quota",))
            return
        if key == "r":
            old = st.get("sel", 0)
            self.open_quota()
            self.quota_state["sel"] = min(old, max(len(self.quota_state["rows"]) - 1, 0))
            self.say("quotas refreshed")
            return
        if key == "n" and rows:
            ns_opts = sorted({r["namespace"] for r in rows if r.get("namespace")})
            ns = st.get("namespace") or ""
            opts = [""] + ns_opts
            idx = opts.index(ns) if ns in opts else 0
            new_ns = opts[(idx + 1) % len(opts)]
            st["namespace"] = new_ns
            st["sel"] = 0
            self.say("namespace: " + (new_ns or "all namespaces"))
            return
        if key in (UP, DOWN, PAGEUP, PAGEDOWN):
            step = 10 if key in (PAGEUP, PAGEDOWN) else 1
            delta = -step if key in (UP, PAGEUP) else step
            st["sel"] = max(0, min(n - 1, st.get("sel", 0) + delta))

    def open_drift(self, keep_sel=False):
        old = (self.drift_state or {}).get("sel", 0) if keep_sel else 0
        directory = os.path.expanduser(
            self.config.get("drift_dir") or self.config.get("save_dir", ".") or ".")
        res = drift.scan(self.kube_context or None, directory)
        rows = res.get("rows") or []
        self.drift_state = {
            "directory": directory, "rows": rows,
            "counts": res.get("counts") or {},
            "sel": min(old, max(0, len(rows) - 1)), "scroll": 0,
        }
        self.screen = SCREEN_DRIFT
        self.modal = None

    def drift_key(self, key):
        st = self.drift_state or {}
        rows = st.get("rows") or []
        n = max(len(rows), 1)
        st["sel"] = min(st.get("sel", 0), n - 1)
        if key == "f":
            self.toggle_wide()
            return
        if key in (ESC, "q"):
            self._menu_back(("drift",))
            return
        if key == "r":
            old = st.get("sel", 0)
            self.open_drift(keep_sel=True)
            self.drift_state["sel"] = min(old, max(len(self.drift_state["rows"]) - 1, 0))
            self.say("folder drift refreshed")
            return
        if key in (UP, DOWN, PAGEUP, PAGEDOWN):
            step = 10 if key in (PAGEUP, PAGEDOWN) else 1
            delta = -step if key in (UP, PAGEUP) else step
            st["sel"] = max(0, min(n - 1, st.get("sel", 0) + delta))
            return
        if key in (ENTER, "v", "l") and rows:
            row = rows[st.get("sel", 0)]
            output = row.get("output") or row.get("detail") or "No differences."
            self._finish_done({
                "title": f"Drift — {row['name']} ({row['status']})",
                "path": row.get("path", ""), "output": output,
                "ok": row.get("status") == "in-sync",
                "action": "drift",
            }, SCREEN_DRIFT)
            return

    def open_delete_impact(self, kind, name, namespace):
        res = cluster.delete_impact(self.kube_context or None, kind, name,
                                    namespace or None)
        self.delete_impact_state = {
            "kind": kind, "name": name, "namespace": namespace or "",
            "result": res, "scroll": 0,
        }
        self.screen = SCREEN_DELETEIMPACT
        self.modal = None

    def deleteimpact_key(self, key):
        st = self.delete_impact_state or {}
        if key == "f":
            self.toggle_wide()
            return
        if key in (ESC, "q"):
            if self.resource_state is not None:
                self.screen = SCREEN_RESOURCES
            else:
                self._menu_back("resources")
            return
        if key == "r":
            self.open_delete_impact(st.get("kind"), st.get("name"),
                                    st.get("namespace"))
            self.say("impact check refreshed")
            return
        if key == UP:
            st["scroll"] = max(0, st.get("scroll", 0) - 1)
        elif key == DOWN:
            st["scroll"] = st.get("scroll", 0) + 1
        elif key == PAGEUP:
            st["scroll"] = max(0, st.get("scroll", 0) - 10)
        elif key == PAGEDOWN:
            st["scroll"] = st.get("scroll", 0) + 10

    # ---- port-forward manager

    def _refresh_portforwards(self, keep_sel=True):
        old = (self.portforwards_state or {}).get("sel", 0) if keep_sel else 0
        back = (self.portforwards_state or {}).get("back") if keep_sel else None
        entries = portforward.list_entries()
        self.portforwards_state = {
            "entries": entries, "sel": min(old, max(0, len(entries) - 1)),
            "back": back, "error": None,
        }

    def open_portforwards(self, back=None):
        if back is not None:
            self._portforwards_back = back
        self._refresh_portforwards(keep_sel=False)
        self.portforwards_state["back"] = getattr(self, "_portforwards_back", None)
        self.screen = SCREEN_PORTFORWARDS
        self.modal = None

    def portforwards_key(self, key):
        st = self.portforwards_state or {}
        entries = st.get("entries") or []
        n = max(len(entries), 1)
        st["sel"] = min(st.get("sel", 0), n - 1)
        if key == "f":
            self.toggle_wide()
            return
        if key in (ESC, "q"):
            back = st.get("back")
            self._portforwards_back = None
            if back == SCREEN_RESOURCES:
                self.screen = SCREEN_RESOURCES
            else:
                self._menu_back(("portforwards",))
            return
        if key == "r":
            self._refresh_portforwards(keep_sel=True)
            self.say("port-forwards refreshed")
            return
        if key == "C":
            kept = portforward.clear_dead()
            self._refresh_portforwards(keep_sel=True)
            self.say(f"cleared stopped port-forwards — {len(kept)} running")
            return
        if key in (UP, DOWN, PAGEUP, PAGEDOWN):
            step = 10 if key in (PAGEUP, PAGEDOWN) else 1
            delta = -step if key in (UP, PAGEUP) else step
            st["sel"] = max(0, min(n - 1, st.get("sel", 0) + delta))
            return
        if not entries:
            if key in ("d", "x", "c"):
                self.say("no port-forwards tracked yet — start one from Resources with p")
            return
        row = entries[min(st.get("sel", 0), len(entries) - 1)]
        if key == "c":
            from .kubectl import copy_to_clipboard
            cmd = row.get("command") or portforward.label(row)
            ok, err = copy_to_clipboard(cmd)
            self.say("✓ copied port-forward command" if ok else f"copy failed: {err}")
            return
        if key in ("d", "x"):
            ok, err = portforward.stop(row.get("pid"))
            if ok:
                self._refresh_portforwards(keep_sel=True)
                self.say(f"stopped port-forward pid {row.get('pid')}")
            else:
                st["error"] = err or "could not stop port-forward"
                self.say(st["error"])

    # ---- services

    def open_services(self):
        rows = services.status(self.config)
        self.services_state = {
            "rows": rows, "sel": 0, "result": [], "error": None,
            "directory": os.path.abspath(os.path.expanduser(
                self.config.get("save_dir", ".") or ".")),
        }
        self.screen = SCREEN_SERVICES
        self.modal = None

    def _service_prompt(self, kind, title, desc, info, prefill=""):
        m = TextModal(
            title=title, desc=desc, info=info, input=prefill,
            cursor=len(prefill), edit=EditKind("text"), path=[],
            error=None, cel=False, snippet=0, multiline=False,
        )
        m.service_prompt = kind
        self.modal = m

    def services_key(self, key):
        st = self.services_state or {}
        rows = st.get("rows") or []
        n = max(len(rows), 1)
        if key == "f":
            self.toggle_wide()
            return
        if key in (ESC, "q"):
            self._menu_back(("services",))
            return
        if key == "r":
            old = st.get("sel", 0)
            self.open_services()
            self.services_state["sel"] = min(old, max(len(rows) - 1, 0))
            self.say("service status refreshed")
            return
        if key in (UP, DOWN, PAGEUP, PAGEDOWN):
            step = 10 if key in (PAGEUP, PAGEDOWN) else 1
            delta = -step if key in (UP, PAGEUP) else step
            st["sel"] = max(0, min(n - 1, st.get("sel", 0) + delta))
            return
        if key == "g":
            directory = st.get("directory") or os.path.abspath(os.path.expanduser(
                self.config.get("save_dir", ".") or "."))
            res = services.gitops_bundle(directory, config=self.config)
            if res.get("ok"):
                st["error"] = None
                st["result"] = [
                    f"✓ wrote GitOps bundle to {res.get('directory')}",
                    "files: " + ", ".join(res.get("files") or []),
                    "secrets masked: " + ("yes" if res.get("redacted") else "no"),
                ]
                self.say(f"GitOps bundle written to {res.get('directory')}")
            else:
                st["error"] = res.get("error") or "GitOps export failed"
                self.say(st["error"])
            return
        if key in ("o", "t"):
            label = "Upload folder as tar.gz" if key == "t" else "Upload folder recursively"
            self._service_prompt(
                "upload_dir" if key == "o" else "upload_tar",
                label,
                ["Format: PATH [DEST]",
                 "Path is a folder (for example the Helm chart folder).",
                 "DEST defaults to storage_bucket/storage_prefix or CRDFORGE_STORAGE_DEST."],
                "Enter: upload · Esc: cancel")
            return
        if key == "v":
            directory = st.get("directory") or os.path.abspath(os.path.expanduser(
                self.config.get("save_dir", ".") or "."))
            res = services.git_push(directory, config=self.config)
            if res.get("ok"):
                st["error"] = None
                st["result"] = [f"✓ git commit/push in {directory}", res.get("output") or ""]
                self.say("git commit/push done")
            else:
                st["error"] = res.get("error") or "git commit/push failed"
                self.say(st["error"])
            return
        if key == "u":
            self._service_prompt(
                "upload", "Upload file to object storage",
                ["Format: PATH [DEST]",
                 "DEST defaults to CRDFORGE_STORAGE_DEST or S3_BUCKET.",
                 "Uses aws, mc, rclone, gsutil, or azcopy when found."],
                "Enter: upload · Esc: cancel")
            return
        if key == "i":
            self._service_prompt(
                "secret", "Import a Secret from a manager",
                ["Format: PROVIDER REF [NAME] [NAMESPACE]",
                 "Providers: vault, aws, azure, onepassword.",
                 "Example: vault secret/app my-secret default",
                 "The Secret manifest is saved to save_dir."],
                "Enter: import · Esc: cancel")
            return
        if key == "c":
            self._service_prompt(
                "image", "Check an image in its registry",
                ["Format: REGISTRY/REPOSITORY:TAG",
                 "Uses skopeo, crane, or docker when found."],
                "Enter: check · Esc: cancel")
            return

    def _commit_service_prompt(self):
        m = self.modal
        st = self.services_state
        if m is None or st is None:
            return
        kind = getattr(m, "service_prompt", "")
        raw = (m.input or "").strip()
        try:
            parts = shlex.split(raw)
        except ValueError as exc:
            m.error = str(exc)
            return
        if not parts:
            m.error = "enter a value"
            return
        if kind == "upload":
            path = parts[0]
            dest = parts[1] if len(parts) > 1 else None
            if len(parts) > 2:
                m.error = "use: PATH [DEST]"
                return
            res = services.upload_file(path, dest=dest)
            if not res.get("ok"):
                m.error = res.get("error") or "upload failed"
                return
            self.modal = None
            st["error"] = None
            st["result"] = [f"✓ uploaded {path}", res.get("command") or "",
                            res.get("output") or ""]
            self.say(f"uploaded {path}")
            return
        if kind in ("upload_dir", "upload_tar"):
            path = parts[0]
            dest = parts[1] if len(parts) > 1 else None
            if len(parts) > 2:
                m.error = "use: PATH [DEST]"
                return
            res = services.upload_path(path, dest=dest, tar=(kind == "upload_tar"),
                                       config=self.config)
            if not res.get("ok"):
                m.error = res.get("error") or "upload failed"
                return
            self.modal = None
            st["error"] = None
            st["result"] = [f"✓ uploaded {path} ({res.get('mode', 'folder')})",
                            res.get("command") or "", res.get("output") or ""]
            self.say(f"uploaded {path}")
            return
        if kind == "secret":
            if len(parts) < 2 or len(parts) > 4:
                m.error = "use: PROVIDER REF [NAME] [NAMESPACE]"
                return
            provider, ref = parts[0], parts[1]
            name = parts[2] if len(parts) > 2 else None
            namespace = (parts[3] if len(parts) > 3 else
                         str(self.config.get("default_namespace") or "").strip() or None)
            res = services.import_secret(provider, ref, name=name,
                                         namespace=namespace)
            if not res.get("ok"):
                m.error = res.get("error") or "secret import failed"
                return
            directory = st.get("directory") or "."
            secret_name = res.get("name") or name or "secret"
            path = os.path.join(directory, secret_name + ".yaml")
            try:
                os.makedirs(directory, exist_ok=True)
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write(res.get("manifest") or "")
            except OSError as exc:
                m.error = str(exc)
                return
            self.modal = None
            st["error"] = None
            st["result"] = [f"✓ imported secret {provider}:{ref}", f"saved {path}"]
            self.say(f"secret saved to {path}")
            return
        if kind == "image":
            if len(parts) != 1:
                m.error = "use: REGISTRY/REPOSITORY:TAG"
                return
            res = services.check_image(parts[0])
            if not res.get("ok"):
                m.error = res.get("error") or "registry check failed"
                return
            self.modal = None
            st["error"] = None
            digest = res.get("digest") or "(digest not shown)"
            st["result"] = [f"✓ image found: {parts[0]}", f"digest: {digest}",
                            res.get("command") or ""]
            self.say(f"image found — {digest}")
            return

    # ---- external editor

    def _editor_shell(self, path):
        cmd = config_mod.editor_command() + [os.path.abspath(os.path.expanduser(path))]
        return " ".join(shlex.quote(x) for x in cmd)

    def open_external(self, path, reload=None):
        path = os.path.abspath(os.path.expanduser(path or ""))
        if not path or not os.path.isfile(path):
            self.say(f"file not found: {path or '(empty)'}")
            return False
        if self.run_shell is None:
            self.say("external editor is not available in this session")
            return False
        self.run_shell(self._editor_shell(path))
        self.needs_clear = True
        if reload is not None:
            reload()
        self.say(f"opened {os.path.basename(path)} in the external editor")
        return True

    def edit_current_externally(self):
        if self.helm_mode:
            self.say("use the Helm keys to edit charts; external editor works on saved YAML manifests")
            return
        if self.screen != SCREEN_GENERATE:
            if self.crd is None:
                self.say("nothing open to edit")
                return
            self.open_generate()
        gen = self.gen
        if gen is None:
            return
        if getattr(gen, "node_export", False):
            self.say("node configuration files are saved directly — press Enter, then edit the saved file from the library")
            return
        if not self._write_gen_file():
            return
        path = os.path.abspath(os.path.expanduser(gen.path_input))
        if self.run_shell is None:
            self.say("external editor is not available in this session")
            return
        self.run_shell(self._editor_shell(path))
        self.needs_clear = True
        try:
            self.edit_file(path)
        except Exception as exc:
            self.say(f"wrote {path}, but could not reload it: {exc}")
            return
        self.say(f"reloaded {os.path.basename(path)} after external edit")

    # ---- watch mode

    def toggle_watch(self):
        supported = (SCREEN_CLUSTER, SCREEN_RESOURCES, SCREEN_EVENTS, SCREEN_QUOTA)
        if self.screen not in supported:
            self.say("watch mode works on Dashboard, Resources, Events, and Quotas")
            return
        self.watch = not bool(self.watch)
        if self.watch:
            self.watch_next = time.monotonic() + self.watch_interval
            secs = int(self.watch_interval) if float(self.watch_interval).is_integer() else self.watch_interval
            self.say(f"watch mode ON — refresh every {secs}s · press W to stop")
        else:
            self.say("watch mode OFF")

    def tick(self):
        if not self.watch:
            return
        if self.screen not in (SCREEN_CLUSTER, SCREEN_RESOURCES,
                               SCREEN_EVENTS, SCREEN_QUOTA):
            self.watch = False
            return
        now = time.monotonic()
        if now < self.watch_next:
            return
        self.watch_next = now + self.watch_interval
        if self.screen == SCREEN_CLUSTER:
            scroll = self.cluster_scroll
            self.open_cluster()
            self.cluster_scroll = scroll
        elif self.screen == SCREEN_RESOURCES:
            self._reload_resources()
        elif self.screen == SCREEN_EVENTS:
            st = self.events_state or {}
            sel = st.get("sel", 0)
            search = st.get("search") or ""
            self.open_events(st.get("namespace") or "", search=search)
            self.events_state["sel"] = min(sel, max(0, len(self.events_state.get("visible") or []) - 1))
        elif self.screen == SCREEN_QUOTA:
            st = self.quota_state or {}
            old_sel = st.get("sel", 0)
            ns = st.get("namespace") or ""
            self.open_quota()
            self.quota_state["namespace"] = ns
            visible = [r for r in self.quota_state.get("rows") or []
                       if not ns or r.get("namespace") == ns]
            self.quota_state["sel"] = min(old_sel, max(0, len(visible) - 1))

    # ---- generate screen

    def open_generate(self):
        preview, warns = emit.render_docs(self.all_docs(), self.comments)
        node_export = (self.crd is not None and not self.staged
                       and self.crd.key in nodeconfig.EXPORT_KEYS)
        if node_export:
            text = nodeconfig.export_text(self.crd.key, self.values)
            if text is not None:
                preview, warns = text, []
        default = self.default_manifest_path()
        self.gen = GenState(default, len(default), warns, preview)
        self.gen.node_export = node_export
        self.gen.crd_key = self.crd.key if self.crd is not None else ""
        self.gen.scroll = 0
        self.screen = SCREEN_GENERATE

    def default_manifest_path(self):
        if self.source_path is not None:
            return self.source_path
        save_dir = self.config.get("save_dir", ".")
        if (self.crd is not None and not self.staged
                and self.crd.key in nodeconfig.EXPORT_KEYS):
            fname = nodeconfig.suggested_filename(self.crd.key, self.values)
            return os.path.normpath(os.path.join(save_dir, fname))
        name = ""
        if isinstance(self.values, dict):
            meta = self.values.get("metadata")
            if isinstance(meta, dict) and isinstance(meta.get("name"), str):
                name = meta["name"]
        kind = self.crd.kind.lower() if self.crd else ""
        if self.staged:
            fname = "manifest.yaml"
        elif not name:
            fname = f"{kind}.yaml"
        else:
            fname = f"{name}.yaml"
        return os.path.normpath(os.path.join(save_dir, fname))

    def _write_gen_file(self):
        gen = self.gen
        if not gen:
            return False
        try:
            with open(gen.path_input, "w", encoding="utf-8") as fh:
                fh.write(gen.preview)
            gen.error = None
            return True
        except OSError as e:
            gen.error = str(e)
            return False

    def write_manifest(self):
        gen = self.gen
        if not gen:
            return
        try:
            target = os.path.abspath(os.path.expanduser(gen.path_input))
            if os.path.isfile(target):
                manifestlib.snapshot_file(target, self._versions_root())
        except OSError:
            pass
        if not self._write_gen_file():
            return
        extras = []
        if getattr(gen, "node_export", False) and not self.staged:
            files = nodeconfig.zone_files(getattr(gen, "crd_key", ""), self.values)
            base_dir = os.path.dirname(os.path.abspath(gen.path_input)) or "."
            for fname, text in files.items():
                try:
                    with open(os.path.join(base_dir, fname), "w", encoding="utf-8") as fh:
                        fh.write(text)
                    extras.append(fname)
                except OSError as e:
                    gen.error = str(e)
                    return
        self.written = gen.path_input
        output = ""
        if extras:
            output = "Also wrote zone file(s): " + ", ".join(sorted(extras))
        self.done_result = {
            "title": "✓ Manifest written",
            "path": gen.path_input,
            "output": output,
            "ok": True,
            "action": "save",
        }
        self.done_scroll = 0
        self.screen = SCREEN_DONE

    def _finish_done(self, result, back=None):
        self.done_result = result
        self.done_back = back or SCREEN_BROWSER
        self.done_scroll = 0
        self.screen = SCREEN_DONE

    def _show_diff(self, path, back):
        res = cluster.diff_manifest(self.kube_context or None, path)
        label = self.context_label()
        if not res.ok:
            title = "✗ Diff failed"
            output = res.err or res.out or "command failed"
        elif res.out.strip():
            title = f"Diff — changes found on {label}"
            output = res.out.strip()
        else:
            title = f"Diff — no changes on {label}"
            output = "No differences."
        self._finish_done({
            "title": title, "path": path, "output": output,
            "ok": res.ok, "action": "diff",
        }, back)

    def _validate_text(self, text):
        res = validate.check_text(text)
        lines = ["error: " + x for x in res.get("errors", [])]
        lines += ["warning: " + x for x in res.get("warnings", [])]
        return res, lines

    def _start_apply(self, path, back, label=None):
        """Run the configured server dry-run first, or apply directly."""
        label = label or self.context_label()
        if self.config.get("server_dry_run", True):
            res = cluster.dry_run_manifest(self.kube_context or None, path)
            out = "\n".join(x for x in (res.out.strip(), res.err.strip()) if x)
            if res.ok:
                self.pending_apply = {"path": path, "back": back, "label": label}
                self._finish_done({
                    "title": f"✓ Server dry-run passed — press A to apply to {label}",
                    "path": path,
                    "output": out or "Dry-run succeeded. No changes were made.",
                    "ok": True, "action": "dryrun",
                }, back)
            else:
                self.pending_apply = None
                out = out or "dry-run failed"
                out = applyops.with_explanation(out, "Why the dry-run failed")
                self._finish_done({
                    "title": "✗ Server dry-run failed", "path": path,
                    "output": out, "ok": False,
                    "action": "dryrun",
                }, back)
            return
        self._apply_now(path, back, label)

    def _apply_now(self, path, back, label):
        if self.config.get("require_approval"):
            try:
                from . import approvals
                approved = approvals.has_approval(path, config=self.config)
            except Exception:
                approved = False
            if not approved:
                self.pending_apply = None
                self._finish_done({
                    "title": "✗ Approval required",
                    "path": path, "action": "apply", "ok": False,
                    "output": "Submit this manifest with 'crdforge approval submit FILE' and get it approved first.",
                }, back)
                return
        res = cluster.apply_manifest(self.kube_context or None, path)
        try:
            from . import audit
            audit.log("apply", path, "ok" if res.ok else (res.err or "failed"), actor="tui")
        except Exception:
            pass
        if res.ok:
            try:
                from . import versions
                versions.record_file(path, actor="tui", context=str(label or ""))
            except Exception:
                pass
        out = "\n".join(x for x in (res.out.strip(), res.err.strip()) if x)
        if not out:
            out = "applied" if res.ok else "command failed"
        self.pending_apply = None
        changelog.log_entry(label, "apply", path, out, res.ok)
        if not res.ok:
            out = applyops.with_explanation(out)
        self._finish_done({
            "title": f"✓ Applied to {label}" if res.ok else "✗ Apply failed — see reason below",
            "path": path, "output": out, "ok": res.ok, "action": "apply",
        }, back)
        if res.ok and self.config.get("auto_wait_ready"):
            refs = applyops.parse_resources_file(path)
            if refs:
                self.open_wait_ready(path, back=back, refs=refs, auto=False)
        if not res.ok:
            services.notify(f"Apply failed on {label}", out, config=self.config)

    def _commit_pending_apply(self):
        p = self.pending_apply
        if not p:
            self.say("nothing pending to apply — press A on a manifest or chart")
            return
        self._apply_now(p["path"], p["back"], p["label"])

    def apply_from_generate(self, diff=False):
        gen = self.gen
        if not gen:
            return
        if getattr(gen, "node_export", False):
            self.say("this node configuration saves as a native file — use Enter to save")
            return
        if not self._write_gen_file():
            return
        self.written = gen.path_input
        if diff:
            gen.error = None
            self._show_diff(gen.path_input, SCREEN_BROWSER)
            return
        check, lines = self._validate_text(gen.preview)
        if not check["ok"]:
            self._finish_done({
                "title": f"✗ Schema check failed — {len(check['errors'])} error(s)",
                "path": gen.path_input,
                "output": "\n".join(lines),
                "ok": False, "action": "validate",
            }, SCREEN_BROWSER)
            return
        self._start_apply(gen.path_input, SCREEN_BROWSER)

    def validate_from_generate(self):
        gen = self.gen
        if not gen:
            return
        if getattr(gen, "node_export", False):
            self.say("node configuration exports are native files, not YAML manifests")
            return
        check, lines = self._validate_text(gen.preview)
        title = ("✓ Offline schema check passed" if check["ok"]
                 else f"✗ Offline schema check — {len(check['errors'])} error(s)")
        output = "\n".join(lines) or (
            f"Checked {len(check['docs'])} document(s): no issues.")
        self._finish_done({
            "title": title, "path": gen.path_input, "output": output,
            "ok": check["ok"], "action": "validate",
        }, SCREEN_BROWSER)

    # ---- modal openers

    def open_editor_for(self, path):
        modal = self.build_modal(path)
        if modal == "expand":
            self.toggle_expand(path)
            return
        if isinstance(modal, TextModal):
            modal.cursor = len(modal.input)
        self.modal = modal

    def build_modal(self, path):
        cursor = self.cursor_at(path)
        if cursor is None:
            return None
        title = path_str(path)
        desc = emit.wrap(cursor.description, 64)
        current = _value_at(self.values, path)
        default_hint = f"default: {cursor.default}" if cursor.default is not None else None
        is_cel = (
            self.crd is not None
            and self.crd.kind in ("ValidatingAdmissionPolicy", "MutatingAdmissionPolicy")
            and cursor.name in ("expression", "messageExpression")
        )

        def make_text(info, edit):
            inp = _prefill(current, cursor.default)
            return TextModal(
                title=title, desc=desc, info=info, input=inp, cursor=0,
                edit=edit, path=list(path), error=None, cel=is_cel,
                snippet=0, multiline="\n" in inp,
            )

        if self.crd is not None and self.crd.kind != "Secret":
            hint = secret.field_hint(path)
            if hint:
                desc = list(desc) + emit.wrap(hint, 64)
        if (self.crd is not None and self.crd.kind == "Secret"
                and path == ["type"]):
            stype = (self.values or {}).get("type") or "Opaque"
            options = secret.type_options()
            selected = options.index(stype) if stype in options else 0
            info = secret.type_info(stype)
            desc = list(desc) + emit.wrap(secret.type_hint(stype), 64)
            if info.get("extra"):
                desc += emit.wrap(info["extra"], 64)
            em = EnumModal(title, desc,
                           _req_info(cursor.required, "Secret type") +
                           " · t types a custom type",
                           options, selected, False, list(path))
            em.details = [
                f"{name}: {secret.type_description(name)} "
                f"(required data keys: {', '.join(secret.type_keys(name)) or 'none'})"
                for name in options
            ]
            return em

        kind = cursor.kind
        if kind.ty == "object":
            return "expand"
        if kind.ty == "array" and kind.item.object_children() is not None:
            return "expand"
        if kind.ty == "bool":
            selected = 0
            if isinstance(current, bool) and current is False:
                selected = 1
            return EnumModal(title, desc, _req_info(cursor.required, "boolean"),
                             ["true", "false"], selected, True, list(path))
        if kind.ty == "enum":
            values = kind.values
            cur = current if isinstance(current, str) else None
            selected = values.index(cur) if cur in values else 0
            info = _req_info(cursor.required, "string (enum)")
            if default_hint:
                info = f"{info} · {default_hint}"
            return EnumModal(title, desc, info, values, selected, False, list(path))
        if kind.ty == "str":
            return make_text(_info_line(default_hint, kind.pattern, "string", cursor.required),
                             EditKind("text", kind.pattern))
        if kind.ty == "int":
            return make_text(_info_line(default_hint, None, "integer", cursor.required),
                             EditKind("int"))
        if kind.ty == "number":
            return make_text(_info_line(default_hint, None, "number", cursor.required),
                             EditKind("number"))
        if kind.ty == "quantity":
            return make_text(_info_line(default_hint, None,
                                        "integer or quantity string (e.g. 10Gi)",
                                        cursor.required),
                             EditKind("quantity"))
        if kind.ty == "freeform":
            if current is None:
                inp = ""
            else:
                try:
                    inp = yaml.safe_dump(current, sort_keys=False).rstrip()
                except Exception:
                    inp = ""
            return TextModal(title, desc,
                             "free-form: enter inline YAML, e.g. {key: value}",
                             inp, 0, EditKind("freeform"), list(path), None, False, 0, False)
        if kind.ty == "map":
            items = []
            if isinstance(current, dict):
                items = [(k, v if isinstance(v, str) else "") for k, v in current.items()]
            secret_map = None
            if (self.crd is not None and self.crd.kind == "Secret"
                    and list(path) in (["data"], ["stringData"])):
                secret_map = list(path)[0]
                stype = (self.values or {}).get("type") or "Opaque"
                desc = list(desc) + emit.wrap(secret.type_hint(stype), 64)
                for skey in secret.key_suggestions(stype):
                    desc += emit.wrap(f"{skey}: {secret.key_help(stype, skey)}", 64)
            lm = ListModal(
                title, desc,
                _req_info(cursor.required, f"map of {kind.value.type_name()} values"),
                True, items, 0, list(path), "", 0, ("idle",), EditKind("text"), False,
            )
            if secret_map is not None:
                lm.secret_map = secret_map
                lm.info = lm.info + " · type keys suggested when adding"
            if list(path) in (["metadata", "annotations"], ["metadata", "labels"]) and self.crd is not None:
                lm.annotation_crd = self.crd
                lm.annotation_labels = list(path)[1] == "labels"
                lm.info = lm.info + (" · known labels suggested when adding"
                                     if lm.annotation_labels else
                                     " · known annotations suggested when adding")
            return lm
        if kind.ty == "array":
            ik = kind.item
            if ik.ty == "int":
                item_edit = EditKind("int")
            elif ik.ty == "number":
                item_edit = EditKind("number")
            else:
                item_edit = EditKind("text")
            items = []
            if isinstance(current, list):
                items = [("", _scalar_str(v) or "") for v in current]
            return ListModal(
                title, desc,
                _req_info(cursor.required, f"list of {ik.type_name()} items"),
                False, items, 0, list(path), "", 0, ("idle",), item_edit, False,
            )
        return None

    # ---- footer message / layout

    def say(self, msg):
        self.message = msg
        self.message_until = time.monotonic() + MESSAGE_LIFETIME

    def expire_message(self):
        if self.message_until is not None and time.monotonic() >= self.message_until:
            self.message = None
            self.message_until = None

    def toggle_wide(self):
        self.wide = not self.wide
        if self.wide:
            self.say("layout: full terminal — screens span the whole window (f: centered)")
        else:
            self.say("layout: centered — compact boxes (f: full terminal)")

    # ---- key handling

    def _typing_now(self):
        """True when the current screen is taking typed text."""
        if self.modal is not None:
            return True
        if self.screen == SCREEN_MENU:
            return self.menu_search is not None or self.docs_sel is not None
        if self.screen == SCREEN_BROWSER:
            return self.search is not None or self.docs_sel is not None
        if self.screen == SCREEN_LOGS:
            return (self.logs_state or {}).get("search_input") is not None
        if self.screen == SCREEN_EVENTS:
            return (self.events_state or {}).get("search_input") is not None
        if self.screen == SCREEN_GENERATE:
            return True
        if self.screen == SCREEN_KUBECTL:
            k = self.kubectl
            if k is None:
                return False
            return (k.stage in ("kind_other", "name", "exec", "extra", "custom")
                    or (isinstance(k.stage, tuple)
                        and k.stage[0] in ("flag_value", "jsonpath")))
        return False

    def open_keyhelp(self):
        question = not self._typing_now()
        rows = keyhelp.flatten(
            self.screen, self.helm_mode,
            secret=bool(self.crd is not None and self.crd.kind == "Secret"),
            question=question)
        sel = next((i for i, r in enumerate(rows) if "key" in r), 0)
        self.keyhelp = {"rows": rows, "sel": sel, "question": question}
        self.keyhelp_back = self.screen
        self.keyhelp_modal = self.modal
        self.modal = None
        self.screen = SCREEN_KEYS

    def close_keyhelp(self):
        back = self.keyhelp_back or SCREEN_MENU
        self.screen = back
        self.modal = self.keyhelp_modal
        self.keyhelp = None
        self.keyhelp_modal = None

    def keyhelp_key(self, key):
        st = self.keyhelp
        if st is None:
            self.screen = SCREEN_MENU
            return
        rows = st["rows"]
        selectable = [i for i, r in enumerate(rows) if "key" in r]
        if key in (ESC, "q", F1, "?"):
            self.close_keyhelp()
            return
        if not selectable:
            return
        cur = st.get("sel", selectable[0])
        if cur not in selectable:
            cur = selectable[0]
        pos = selectable.index(cur)
        if key == UP:
            pos = (pos - 1) % len(selectable)
        elif key == DOWN:
            pos = (pos + 1) % len(selectable)
        elif key == PAGEUP:
            pos = max(0, pos - 10)
        elif key == PAGEDOWN:
            pos = min(len(selectable) - 1, pos + 10)
        elif key == HOME:
            pos = 0
        elif key == END:
            pos = len(selectable) - 1
        elif key == ENTER:
            row = rows[cur]
            action = row.get("key")
            back = self.keyhelp_back
            modal = self.keyhelp_modal
            self.keyhelp = None
            self.keyhelp_modal = None
            self.screen = back
            self.modal = modal
            if action in (None, F1, "?"):
                return
            self.on_key(action)
            return
        else:
            return
        st["sel"] = selectable[pos]

    def on_key(self, key):
        if key == CTRL_C:
            self.quit = True
            return
        self.message = None
        self.message_until = None
        if self.screen == SCREEN_ROLE:
            self.role_key(key)
            return
        if self.screen == SCREEN_KEYS:
            self.keyhelp_key(key)
            return
        if key == F1 or (key == "?" and not self._typing_now()):
            self.open_keyhelp()
            return
        if self.screen == SCREEN_MENU:
            if self.modal is not None:
                self._handle_modal_key(key)
            else:
                self.menu_key(key)
        elif self.screen == SCREEN_BROWSER:
            if self.modal is not None:
                self._handle_modal_key(key)
            else:
                self.browser_key(key)
        elif self.screen == SCREEN_HELM:
            if self.modal is not None:
                self._handle_modal_key(key)
            else:
                self.helm_key(key)
        elif self.screen == SCREEN_GENERATE:
            if self.modal is not None:
                self._handle_modal_key(key)
            else:
                self.generate_key(key)
        elif self.screen == SCREEN_DONE:
            self.done_key(key)
        elif self.screen == SCREEN_KUBECTL:
            self.kubectl_key(key)
        elif self.screen == SCREEN_CONTEXTS:
            self.context_key(key)
        elif self.screen == SCREEN_CLUSTER:
            self.cluster_key(key)
        elif self.screen == SCREEN_LOGS:
            self.logs_key(key)
        elif self.screen == SCREEN_LIBRARY:
            self.library_key(key)
        elif self.screen == SCREEN_RESOURCES:
            self.resource_key(key)
        elif self.screen == SCREEN_EVENTS:
            self.events_key(key)
        elif self.screen == SCREEN_SECRET:
            self.secret_view_key(key)
        elif self.screen == SCREEN_HISTORY:
            self.history_key(key)
        elif self.screen == SCREEN_BACKUPS:
            self.backups_key(key)
        elif self.screen == SCREEN_DIAGRAM:
            self.diagram_key(key)
        elif self.screen == SCREEN_IMAGES:
            self.images_key(key)
        elif self.screen == SCREEN_SECURITY:
            self.security_key(key)
        elif self.screen == SCREEN_NODES:
            self.nodes_key(key)
        elif self.screen == SCREEN_INGRESS:
            self.ingress_key(key)
        elif self.screen == SCREEN_STORAGE:
            self.storage_key(key)
        elif self.screen == SCREEN_RBAC:
            self.rbac_key(key)
        elif self.screen == SCREEN_HELMDIFF:
            self.helmdiff_key(key)
        elif self.screen == SCREEN_APPLYPLAN:
            self.applyplan_key(key)
        elif self.screen == SCREEN_VERSIONS:
            self.versions_key(key)
        elif self.screen == SCREEN_CLUSTERDIFF:
            self.clusterdiff_key(key)
        elif self.screen == SCREEN_PLUGINS:
            self.plugins_key(key)
        elif self.screen == SCREEN_PROFILES:
            self.profiles_key(key)
        elif self.screen == SCREEN_NETPOL:
            self.netpol_key(key)
        elif self.screen == SCREEN_CHANGELOG:
            self.changelog_key(key)
        elif self.screen == SCREEN_FINALIZERS:
            self.finalizers_key(key)
        elif self.screen == SCREEN_WAITREADY:
            self.waitready_key(key)
        elif self.screen == SCREEN_STACKS:
            if self.modal is not None:
                self._handle_modal_key(key)
            else:
                self.stacks_key(key)
        elif self.screen == SCREEN_QUOTA:
            self.quota_key(key)
        elif self.screen == SCREEN_DRIFT:
            self.drift_key(key)
        elif self.screen == SCREEN_DELETEIMPACT:
            self.deleteimpact_key(key)
        elif self.screen == SCREEN_PORTFORWARDS:
            self.portforwards_key(key)
        elif self.screen == SCREEN_SERVICES:
            if self.modal is not None:
                self._handle_modal_key(key)
            else:
                self.services_key(key)
        if self.modal is not None and isinstance(self.modal, TextModal) and self.helm_mode:
            self._update_autocomplete(self.modal)
        if self.modal is not None and isinstance(self.modal, ListModal):
            if getattr(self.modal, "annotation_crd", None) is not None:
                self._update_annotation_suggestions(self.modal)
            if getattr(self.modal, "secret_map", None) is not None:
                self._update_secret_suggestions(self.modal)

    def _expand(self, text):
        return helmmod.expand_helm(text, self.helm_values, self.helm_release,
                                   self.helm_chart, self.helm_tpl_files)

    def _commit_helm_modal(self):
        m = self.modal
        if m is None:
            return
        if getattr(m, "helm_chart_edit", False):
            self.helm_chart = m.input
        elif getattr(m, "helm_release_edit", False):
            self.helm_release_text = m.input
            self.sync_helm_release()
        elif getattr(m, "helm_tpl_edit", False):
            name = getattr(m, "helm_tpl_name", "_helpers.tpl")
            self.helm_tpl_files[name] = m.input
        elif getattr(m, "helm_raw_edit", False):
            key = id(self.values)
            self.helm_raw[key] = m.input
            if self.crd is not None:
                base, _ = emit.render_docs([(self.crd, self.values)], False)
                self.helm_raw_base[key] = base
            self.say("raw template saved for this document")
        elif getattr(m, "helm_values", False):
            self.helm_values = m.input
        elif getattr(m, "helm_generate_path", False):
            target = self.resolve_chart_dir(m.input)
            self.helm_dir = target
            self.modal = None
            self.generate_helm(target)
            return
        self.modal = None
        if self.crd is not None:
            self.rebuild_rows()

    def _block_balance(self, text):
        import re
        bal = 0
        for mm in re.finditer(r"\{\{(-?)\s*(?!\{)((?:(?!\{\{).)*?)\s*(-?)\}\}", text or "", re.S):
            e = mm.group(2).strip()
            tag = e.split(None, 1)[0] if e else ""
            if tag in ("if", "with", "range", "define", "block"):
                bal += 1
            elif tag == "end":
                bal -= 1
        return bal

    @staticmethod
    def _line_col(text, pos):
        before = text[:max(0, min(pos, len(text)))]
        line = before.count("\n")
        col = len(before) - (before.rfind("\n") + 1)
        return line, col

    @staticmethod
    def _cursor_from_line_col(lines, line, col):
        if not lines:
            return 0
        line = max(0, min(line, len(lines) - 1))
        return sum(len(ln) + 1 for ln in lines[:line]) + min(col, len(lines[line]))

    def _start_end_prompt(self, m, opener_idx, token, indent):
        lines = m.input.split("\n")
        cur_line, col = self._line_col(m.input, m.cursor)
        idx = max(0, min(opener_idx + 1, len(lines)))
        lines.insert(idx, indent + token)
        if idx <= cur_line:
            cur_line += 1
        m.input = "\n".join(lines)
        m.cursor = self._cursor_from_line_col(lines, cur_line, col)
        m._auto_ends = getattr(m, "_auto_ends", 0) + 1
        m.end_prompt = {"line": idx, "buf": "", "token": token,
                        "indent": indent, "total": len(lines)}

    def _move_end_line(self, m, new_line):
        st = getattr(m, "end_prompt", None)
        if not st:
            return
        lines = m.input.split("\n")
        old = st.get("line", 0)
        if old < 0 or old >= len(lines):
            return
        cur_line, col = self._line_col(m.input, m.cursor)
        end_text = lines.pop(old)
        if cur_line > old:
            cur_line -= 1
        elif cur_line == old:
            cur_line = min(old, max(0, len(lines) - 1))
            col = 0
        new_line = max(0, min(int(new_line), len(lines)))
        lines.insert(new_line, end_text)
        if new_line <= cur_line:
            cur_line += 1
        m.input = "\n".join(lines)
        m.cursor = self._cursor_from_line_col(lines, cur_line, col)
        st["line"] = new_line
        st["total"] = len(lines)

    def _handle_end_prompt_key(self, m, key):
        st = m.end_prompt
        if key in (ENTER, ESC):
            m.end_prompt = None
            return
        if key == UP:
            st["buf"] = ""
            self._move_end_line(m, st["line"] - 1)
            return
        if key == DOWN:
            st["buf"] = ""
            self._move_end_line(m, st["line"] + 1)
            return
        if key == BACKSPACE:
            st["buf"] = (st.get("buf") or "")[:-1]
            if st["buf"]:
                self._move_end_line(m, int(st["buf"]) - 1)
            return
        if isinstance(key, str) and len(key) == 1 and key.isdigit():
            st["buf"] = (st.get("buf") or "") + key
            self._move_end_line(m, int(st["buf"]) - 1)
            return

    def _auto_close_blocks(self, m, old_input=None, inserting=True):
        if m is None or not isinstance(m, TextModal):
            return
        if getattr(m, "end_prompt", None):
            return
        if old_input is None:
            old_input = m.input
        old_bal = self._block_balance(old_input)
        new_bal = self._block_balance(m.input)
        # add an end when an insertion completes a new block opener
        if inserting and new_bal > old_bal:
            add = new_bal - old_bal
            if m.multiline:
                import re
                token_re = re.compile(
                    r"\{\{(-?)\s*(?!\{)((?:(?!\{\{).)*?)\s*(-?)\}\}", re.S)
                best = None
                for mm in token_re.finditer(m.input[:m.cursor]):
                    e = mm.group(2).strip()
                    tag = e.split(None, 1)[0] if e else ""
                    if tag in ("if", "with", "range", "define", "block"):
                        best = mm
                if best is not None:
                    opener_idx = m.input[:best.start()].count("\n")
                    line_start = m.input.rfind("\n", 0, best.start()) + 1
                    rest = m.input[line_start:]
                    indent = rest[:len(rest) - len(rest.lstrip(" \t"))]
                    token = "{{- end }}" if best.group(1) == "-" else "{{ end }}"
                    self._start_end_prompt(m, opener_idx, token, indent)
            else:
                for _ in range(add):
                    m.input += "{{ end }}"
                m._auto_ends = getattr(m, "_auto_ends", 0) + add
            new_bal = self._block_balance(m.input)
        # remove an orphaned auto-added end when the opener was cleared
        auto = getattr(m, "_auto_ends", 0)
        if new_bal < 0 and auto > 0:
            import re
            pat = re.compile(r"(?m)^[ \t]*\{\{-?\s*end\s*-?\}\}[ \t]*(?:\n|$)")
            for _ in range(min(-new_bal, auto)):
                matches = list(pat.finditer(m.input))
                if matches:
                    after = [mm for mm in matches if mm.start() >= m.cursor]
                    chosen = after[-1] if after else matches[-1]
                    start, stop = chosen.span()
                    m.input = m.input[:start] + m.input[stop:]
                    if m.cursor >= stop:
                        m.cursor -= (stop - start)
                    elif m.cursor > start:
                        m.cursor = start
                else:
                    idx = m.input.rfind("{{ end }}")
                    if idx < 0:
                        break
                    m.input = m.input[:idx] + m.input[idx + len("{{ end }}"):]
                    if m.cursor > idx:
                        m.cursor = max(idx, m.cursor - len("{{ end }}"))
                m._auto_ends = max(0, getattr(m, "_auto_ends", 0) - 1)

    def _handle_modal_key(self, key):
        m = self.modal
        if m is not None and getattr(m, "copy_format", False):
            n = max(len(m.values), 1)
            if key == ESC:
                self.modal = None
            elif key == UP:
                m.selected = (m.selected + n - 1) % n
            elif key == DOWN:
                m.selected = (m.selected + 1) % n
            elif key == ENTER:
                self._commit_copy_format()
            return
        if key == F2 and (isinstance(m, TextModal) or isinstance(m, ListModal)):
            self.line_numbers = not getattr(self, "line_numbers", True)
            self.say("line numbers ON" if self.line_numbers else "line numbers OFF")
            return
        if m is not None and isinstance(m, TextModal) and getattr(m, "end_prompt", None):
            if key == CTRL_S and getattr(m, "helm_values", False):
                m.end_prompt = None
            else:
                self._handle_end_prompt_key(m, key)
                return
        old_input = m.input if (m is not None and isinstance(m, TextModal)) else None
        inserting = (isinstance(key, str) and len(key) == 1) or key == TAB
        if (m is not None and isinstance(m, TextModal) and key == CTRL_SPACE
                and self.helm_mode):
            self._update_autocomplete(m, force=True)
            return
        if m is not None and isinstance(m, TextModal) and getattr(m, "autocomplete", None):
            n = len(m.autocomplete)
            if key == UP:
                m.ac_sel = max(0, m.ac_sel - 1)
                return
            if key == DOWN:
                m.ac_sel = min(n - 1, m.ac_sel + 1)
                return
            if key == PAGEUP:
                m.ac_sel = max(0, m.ac_sel - 8)
                return
            if key == PAGEDOWN:
                m.ac_sel = min(n - 1, m.ac_sel + 8)
                return
            if key == HOME:
                m.ac_sel = 0
                return
            if key == END:
                m.ac_sel = n - 1
                return
            if key == TAB:
                cand = m.autocomplete[m.ac_sel]
                if str(getattr(m, "ac_mode", "")).startswith("yaml"):
                    start = max(0, min(getattr(m, "ac_start", m.cursor), m.cursor))
                    ins = cand
                    if (getattr(m, "ac_mode", "") == "yaml_value"
                            and start > 0 and m.input[start - 1:start] == ":"):
                        ins = " " + cand
                    m.input = m.input[:start] + ins + m.input[m.cursor:]
                    m.cursor = start + len(ins)
                    m.autocomplete = []
                    m.ac_force = False
                    return
                before = m.input[:m.cursor]
                idx = before.rfind("{{")
                if idx >= 0:
                    p = idx + 2
                    while p < m.cursor and before[p] in " \t":
                        p += 1
                    if p < m.cursor and before[p] == "-":
                        p += 1
                        while p < m.cursor and before[p] in " \t":
                            p += 1
                    seg = before[p:m.cursor]
                    end = len(seg)
                    while end > 0 and seg[end - 1].isspace():
                        end -= 1
                    if end == 0:
                        start = m.cursor
                    else:
                        st = end
                        while st > 0 and not seg[st - 1].isspace():
                            st -= 1
                        piece = seg[st:end]
                        if "(" in piece:
                            st = st + piece.rfind("(") + 1
                        tail = seg[st:end]
                        if tail in ("|", ":=", ")", "(", "!"):
                            start = m.cursor
                        else:
                            start = p + st
                    m.input = m.input[:start] + cand + m.input[m.cursor:]
                    m.cursor = start + len(cand)
                else:
                    m.input = m.input[:m.cursor] + cand + m.input[m.cursor:]
                    m.cursor += len(cand)
                m.autocomplete = []
                self._auto_close_blocks(m, old_input, True)
                return
        if m is not None and getattr(m, "helm_generate_path", False):
            if key == ESC:
                self.modal = None
                return
            if key == ENTER:
                self._commit_helm_modal()
                return
            from .editors import text_key
            nxt, _ = text_key(self, m, key)
            self.modal = nxt
            return
        if m is not None and getattr(m, "helm_values", False):
            if key == ESC:
                self.modal = None
                return
            if key == CTRL_S:
                self._commit_helm_modal()
                return
            if key == ENTER and m.multiline:
                m.ac_force = False
            if key == TAB and m.multiline:
                if getattr(m, "indent_tab", False):
                    unit = " " * config_mod.get("indent")
                    m.input = m.input[:m.cursor] + unit + m.input[m.cursor:]
                    m.cursor += len(unit)
                    self._auto_close_blocks(m, old_input, False)
                    return
                self._commit_helm_modal()
                return
            if key == ENTER and not m.multiline:
                self._commit_helm_modal()
                return
            from .editors import text_key
            nxt, _ = text_key(self, m, key)
            self.modal = nxt
            self._auto_close_blocks(self.modal, old_input, inserting)
            return
        if m is not None and getattr(m, "import_prompt", False):
            if key == ESC:
                self.modal = None
                return
            if key == ENTER:
                self._commit_import_prompt()
                return
            from .editors import text_key
            nxt, _ = text_key(self, m, key)
            self.modal = nxt
            return
        if m is not None and getattr(m, "stack_prompt", False):
            if key == ESC:
                self.modal = None
                return
            if key == ENTER:
                if getattr(m, "stack_new", False):
                    self._commit_stack_new()
                else:
                    self._commit_stack_add()
                return
            from .editors import text_key
            nxt, _ = text_key(self, m, key)
            self.modal = nxt
            return
        if m is not None and getattr(m, "cani_prompt", False):
            if key == ESC:
                self.modal = None
                return
            if key == ENTER:
                self._commit_cani_prompt()
                return
            from .editors import text_key
            nxt, _ = text_key(self, m, key)
            self.modal = nxt
            return
        if m is not None and getattr(m, "finalizer_kind_prompt", False):
            if key == ESC:
                self.modal = None
                if self.finalizers_state is not None and not self.finalizers_state.get("kind"):
                    self._menu_back(("finalizers",))
                return
            if key == ENTER:
                self._commit_finalizer_kind()
                return
            from .editors import text_key
            nxt, _ = text_key(self, m, key)
            self.modal = nxt
            return
        if m is not None and getattr(m, "secret_helper", False):
            if key == ESC:
                self.modal = None
                return
            if key in (TAB, CTRL_S):
                self._commit_secret_helper()
                return
            from .editors import text_key
            nxt, _ = text_key(self, m, key)
            self.modal = nxt
            return
        if m is not None and getattr(m, "scale_prompt", False):
            if key == ESC:
                self.modal = None
                return
            if key == ENTER:
                self._commit_scale_prompt()
                return
            from .editors import text_key
            nxt, _ = text_key(self, m, key)
            self.modal = nxt
            return
        if m is not None and getattr(m, "portforward_prompt", False):
            if key == ESC:
                self.modal = None
                return
            if key == ENTER:
                self._commit_portforward_prompt()
                return
            from .editors import text_key
            nxt, _ = text_key(self, m, key)
            self.modal = nxt
            return
        if m is not None and getattr(m, "service_prompt", False):
            if key == ESC:
                self.modal = None
                return
            if key == ENTER:
                self._commit_service_prompt()
                return
            from .editors import text_key
            nxt, _ = text_key(self, m, key)
            self.modal = nxt
            return
        if m is not None and (getattr(m, "image_add", False)
                              or getattr(m, "image_mirrors", False)
                              or getattr(m, "image_credentials", False)
                              or getattr(m, "image_nodes", False)
                              or getattr(m, "resource_label", False)
                              or getattr(m, "profile_save", False)
                              or getattr(m, "netpol_field", False)):
            if key == ESC:
                self.modal = None
                return
            if key == ENTER:
                if getattr(m, "image_add", False):
                    self._commit_image_add()
                elif getattr(m, "image_mirrors", False):
                    self._commit_image_mirrors()
                elif getattr(m, "image_credentials", False):
                    self._commit_image_credentials()
                elif getattr(m, "image_nodes", False):
                    self._commit_image_nodes()
                elif getattr(m, "resource_label", False):
                    self._commit_resource_label()
                elif getattr(m, "profile_save", False):
                    self._commit_profile_save()
                else:
                    self._commit_netpol_field()
                return
            from .editors import text_key
            nxt, _ = text_key(self, m, key)
            self.modal = nxt
            return
        modal_key(self, key)
        if self.modal is m and self.modal is not None and isinstance(self.modal, TextModal):
            self._auto_close_blocks(self.modal, old_input, inserting)

    def _menu_activate(self, e):
        typ = e[0]
        if typ == "group":
            self.menu_page = e[1]
            self.menu_section = None
            self.menu_sel = 0
        elif typ == "area":
            self.menu_page = e[1]
            self.menu_section = None
            self.menu_sel = 0
        elif typ == "section":
            self.menu_section = e[1]
            self.menu_page = "section"
            self.menu_sel = 0
        elif typ == "kind":
            try:
                self.select_crd(schema.BUNDLED[e[1]].key)
            except Exception as ex:
                self.say(str(ex))
        elif typ == "tool":
            self.open_cli_tool(e[1])
        elif typ == "kubectl":
            self.open_kubectl()
        elif typ == "helm":
            self.open_helm()
        elif typ == "contexts":
            self.open_contexts()
        elif typ == "cluster":
            self.open_cluster()
        elif typ == "import":
            self.open_import_prompt()
        elif typ == "logs":
            self.open_logs()
        elif typ == "library":
            self.open_library()
        elif typ == "resources":
            self.open_resources()
        elif typ == "events":
            self.open_events()
        elif typ == "history":
            self.open_history()
        elif typ == "backups":
            self.open_backups()
        elif typ == "diagram":
            self.open_diagram(SCREEN_MENU)
        elif typ == "imagepull":
            self.open_image_puller()
        elif typ == "security":
            self.open_security("cluster")
        elif typ == "nodes":
            self.open_nodes()
        elif typ == "ingress":
            self.open_ingress()
        elif typ == "storage":
            self.open_storage()
        elif typ == "rbac":
            self.open_rbac()
        elif typ == "netpol":
            self.open_netpol()
        elif typ == "plugins":
            self.open_plugins()
        elif typ == "profiles":
            self.open_profiles()
        elif typ == "changelog":
            self.open_changelog()
        elif typ == "finalizers":
            self.open_finalizers()
        elif typ == "quota":
            self.open_quota()
        elif typ == "stacks":
            self.open_stacks()
        elif typ == "drift":
            self.open_drift()
        elif typ == "portforwards":
            self.open_portforwards()
        elif typ == "services":
            self.open_services()

    def _menu_back(self, typ):
        self.screen = SCREEN_MENU
        self.menu_section = None
        self.menu_search = None
        self.menu_page, self.menu_sel = menu_location(typ)

    def open_role_prompt(self):
        self.screen = SCREEN_ROLE
        self.role_sel = (roles.ROLE_ORDER.index(self.role)
                         if self.role in roles.ROLE_ORDER else 0)

    def choose_role(self, role):
        if role not in roles.ROLES:
            return False
        self.role = role
        self.screen = SCREEN_MENU
        self.menu_page = "root"
        self.menu_sel = 0
        self.menu_section = None
        self.menu_search = None
        self.say(f"Role: {roles.role_label(role)}")
        return True

    def role_key(self, key):
        n = len(roles.ROLE_ORDER)
        if key == "q":
            self.quit = True
        elif key == ESC:
            if self.role is not None:
                self.screen = SCREEN_MENU
            else:
                self.quit = True
        elif key == UP:
            self.role_sel = (self.role_sel - 1) % n
        elif key == DOWN:
            self.role_sel = (self.role_sel + 1) % n
        elif isinstance(key, str) and key in [str(i + 1) for i in range(n)]:
            self.choose_role(roles.ROLE_ORDER[int(key) - 1])
        elif key == ENTER:
            self.choose_role(roles.ROLE_ORDER[self.role_sel])

    def menu_key(self, key):
        if self.docs_sel is not None:
            self.docs_key(key)
            return
        if self.menu_search is not None:
            self.menu_search_key(key)
            return
        shortcut_entry = roles.SHORTCUT_ENTRIES.get(key)
        if shortcut_entry and not roles.entry_allowed(self.role, shortcut_entry):
            self.say(f"{roles.role_label(self.role)} role cannot open this screen")
            return
        n = max(len(self.menu_entries()), 1)
        if key == "q":
            self.quit = True
        elif key == "R":
            self.open_role_prompt()
        elif key == ESC:
            if self.helm_mode and self.menu_page == "crds":
                self.return_to_helm()
            elif self.menu_section is not None:
                idx = self.menu_section
                self.menu_section = None
                self.menu_page = "crds"
                self.menu_sel = idx
            elif self.menu_page in ("crds", "cli"):
                self.menu_page, self.menu_sel = menu_location(("area", self.menu_page))
            elif self.menu_page in MENU_GROUPS:
                gi = next((i for i, e in enumerate(ROOT_MENU)
                           if e == ("group", self.menu_page)), 0)
                self.menu_page = "root"
                self.menu_sel = gi
            else:
                self.quit = True
        elif key == UP:
            self.menu_sel = (self.menu_sel + n - 1) % n
        elif key == DOWN:
            self.menu_sel = (self.menu_sel + 1) % n
        elif key == "/":
            self.menu_search = ""
        elif key == "s":
            self.open_docs_picker()
        elif key == "f":
            self.toggle_wide()
        elif key == "x":
            self.open_contexts()
        elif key == "l":
            self.open_logs()
        elif key == "i":
            self.open_import_prompt()
        elif key == "h":
            self.open_history()
        elif key == "b":
            self.open_backups()
        elif key == "e":
            self.open_events()
        elif key == "d":
            self.open_diagram(SCREEN_MENU)
        elif key == "p":
            self.open_image_puller()
        elif key == "k":
            self.open_security("cluster")
        elif key == "n":
            self.open_nodes()
        elif key == "t":
            self.open_ingress()
        elif key == "v":
            self.open_storage()
        elif key == "r":
            self.open_rbac()
        elif key == "y":
            self.open_netpol()
        elif key == "u":
            self.open_plugins()
        elif key == "m":
            self.open_profiles()
        elif key == "c":
            self.open_changelog()
        elif key == "j":
            self.open_finalizers()
        elif key == "Q":
            self.open_quota()
        elif key == "a":
            self.open_stacks()
        elif key == "g":
            self.open_drift()
        elif key == "P":
            self.open_portforwards()
        elif key == "S":
            self.open_services()
        elif key == ENTER:
            entries = self.menu_entries()
            if self.menu_sel < len(entries):
                self._menu_activate(entries[self.menu_sel])

    def menu_search_key(self, key):
        if self.menu_search is None:
            return
        q = self.menu_search
        if key == ESC:
            self.menu_search = None
            self.menu_sel = 0
        elif key == BACKSPACE:
            self.menu_search = q[:-1]
            self.menu_sel = 0
        elif isinstance(key, str) and len(key) == 1:
            self.menu_search = q + key
            self.menu_sel = 0
        elif key in (UP, DOWN):
            n = max(len(self.menu_entries()), 1)
            if key == UP:
                self.menu_sel = (self.menu_sel + n - 1) % n
            else:
                self.menu_sel = (self.menu_sel + 1) % n
        elif key == ENTER:
            if not q:
                self.menu_search = None
                return
            entries = self.menu_entries()
            e = entries[self.menu_sel] if self.menu_sel < len(entries) else None
            self.menu_search = None
            if e:
                self._menu_activate(e)

    def menu_entries(self):
        from . import clitools
        searching = self.menu_search is not None and self.menu_search != ""
        q = self.menu_search.lower() if searching else None

        def matches(i):
            b = schema.BUNDLED[i]
            if not roles.section_allowed(self.role, schema.section_of(b)):
                return False
            if q is None:
                return True
            return (q in b.label.lower() or q in b.blurb.lower()
                    or q in b.api_version or q in b.key.lower())

        def exact_first(ids):
            if q is not None:
                ids = sorted(ids, key=lambda i: (schema.BUNDLED[i].label.lower() != q, i))
            return [("kind", i) for i in ids]

        if searching:
            if self.menu_page == "section" and self.menu_section is not None:
                secs = schema.sections()
                if 0 <= self.menu_section < len(secs):
                    if not roles.section_allowed(self.role, secs[self.menu_section][0]):
                        return []
                    items = secs[self.menu_section][1]
                    return exact_first([i for i in items if matches(i)])
                return []
            entries = exact_first([i for i in range(len(schema.BUNDLED)) if matches(i)])
            for key in clitools.TOOL_KEYS:
                if not roles.tool_allowed(self.role, key):
                    continue
                meta = clitools.TOOL_META[key]
                hay = " ".join((key, meta["label"], meta["command"], meta["blurb"],
                                meta.get("search", ""))).lower()
                if q in hay:
                    entries.append(("tool", key))
            if q in "helm chart builder helm helper":
                entries.append(("helm",))
            if q in "crds ecosystem sections":
                entries.append(("area", "crds"))
            if q in "cli tools command builders":
                entries.append(("area", "cli"))
            if q in "contexts kubeconfig context selector switch cluster":
                entries.append(("contexts",))
            if q in "cluster dashboard overview usage nodes namespaces pods metrics":
                entries.append(("cluster",))
            if q in "logs log reader pod logs":
                entries.append(("logs",))
            if q in "import live object cluster kubectl get":
                entries.append(("import",))
            if q in "library manifests saved files open manifest":
                entries.append(("library",))
            if q in "resources resource list actions delete restart scale port-forward forward":
                entries.append(("resources",))
            if q in "events event viewer cluster events":
                entries.append(("events",))
            if q in "history command history commands":
                entries.append(("history",))
            if q in "backups backup restore archive manifests charts node":
                entries.append(("backups",))
            if q in "diagram mermaid png deployment view boxes":
                entries.append(("diagram",))
            if q in ("image puller images pull mirror mirrors registry retag ctr "
                     "kubeadm metrics-server pause coredns etcd"):
                entries.append(("imagepull",))
            if q in "security scan audit checks posture vulnerabilities":
                entries.append(("security",))
            if q in "node health nodes cordon drain pressure certs certificate expiry":
                entries.append(("nodes",))
            if q in "ingress certificate certs tls certificate expiry https hosts":
                entries.append(("ingress",))
            if q in "storage pvc pv volume volumes storageclass longhorn disk":
                entries.append(("storage",))
            if q in "rbac access roles rolebindings clusterrole permissions who can":
                entries.append(("rbac",))
            if q in "network policy netpol firewall allow deny ingress egress":
                entries.append(("netpol",))
            if q in "plugins plugin extensions custom actions scripts":
                entries.append(("plugins",))
            if q in "profiles profile share team config presets":
                entries.append(("profiles",))
            if q in "change log changelog applies history local":
                entries.append(("changelog",))
            if q in "finalizer finalizers stuck terminating delete stuck":
                entries.append(("finalizers",))
            if q in "quota quotas resourcequota limit limits usage namespace":
                entries.append(("quota",))
            if q in "stacks stack bundle bundles group saved order apply":
                entries.append(("stacks",))
            if q in "drift folder compare live saved manifests changed diff":
                entries.append(("drift",))
            if q in "port-forward port forwards tunnel background manager processes":
                entries.append(("portforwards",))
            if q in ("services service git hosting object storage s3 secret manager "
                     "keycloak vault registry image check integrations"):
                entries.append(("services",))
            for gname, (glabel, _items) in MENU_GROUPS.items():
                if q in f"{gname} {glabel} group section":
                    entries.append(("group", gname))
            return [e for e in entries if roles.entry_allowed(self.role, e)]

        if self.menu_page == "root":
            return [e for e in ROOT_MENU if roles.entry_allowed(self.role, e)]
        if self.menu_page in MENU_GROUPS:
            if not roles.group_allowed(self.role, self.menu_page):
                return []
            return [e for e in MENU_GROUPS[self.menu_page][1]
                    if roles.entry_allowed(self.role, e)]
        if self.menu_page == "crds":
            secs = schema.sections()
            return [("section", i) for i, (name, _items) in enumerate(secs)
                    if roles.section_allowed(self.role, name)]
        if self.menu_page == "cli":
            return [("tool", key) for key in clitools.TOOL_KEYS
                    if roles.tool_allowed(self.role, key)]
        if self.menu_page == "section":
            secs = schema.sections()
            if self.menu_section is not None and 0 <= self.menu_section < len(secs):
                if not roles.section_allowed(self.role, secs[self.menu_section][0]):
                    return []
                return [("kind", i) for i in secs[self.menu_section][1]]
            return []
        return [e for e in ROOT_MENU if roles.entry_allowed(self.role, e)]

    def browser_key(self, key):
        if self.docs_sel is not None:
            self.docs_key(key)
            return
        if self.search is not None:
            self.search_key(key)
            return
        if self.render_focus:
            self.render_focus_key(key)
            return
        if self.modal is not None:
            self._handle_modal_key(key)
            return
        if self.helm_mode and key in (ESC, "b"):
            self.return_to_helm()
            return
        if key == "q":
            self.quit = True
        elif key == "u":
            self.undo()
            return
        elif key == "U":
            self.redo()
            return
        elif key == "y":
            self.copy_selected()
            return
        elif key == "p":
            self.paste_clipboard()
            return
        elif key == "i":
            self.open_import_prompt()
            return
        elif key == "k" and self.crd is not None and self.crd.kind == "Secret":
            self.open_secret_helper()
            return
        elif key == "V" and self.crd is not None and self.crd.kind == "Secret":
            self.open_secret_view()
            return
        elif key == "S":
            self.open_security("manifest", back=SCREEN_BROWSER)
            return
        elif key == "M":
            self.open_diagram(SCREEN_BROWSER)
            return
        elif key == "Y":
            self.open_copy_formats()
            return
        elif key in ("E", "e"):
            self.edit_current_externally()
            return
        elif key == "g":
            if self.helm_mode:
                self.open_helm_generate_prompt()
            else:
                self.open_generate()
        elif key == "T":
            self.upload_current_manifest()
            return
        elif key == "G":
            self.git_current_manifest()
            return
        elif key == "H":
            if self.helm_mode:
                self.open_helm_values()
        elif key == "C":
            if self.helm_mode:
                self.open_helm_chart()
        elif key == "R":
            if self.helm_mode:
                self.open_helm_release()
        elif key == "t":
            if self.helm_mode:
                self.open_helm_raw()
        elif key == "]":
            if self.helm_mode:
                self.helm_view = (self.helm_view + 1) % 4
                if self.helm_view == 1:
                    self.open_helm_values()
                elif self.helm_view == 2:
                    self.open_helm_chart()
                elif self.helm_view == 3:
                    self.open_helm_release()
        elif key == "[":
            if self.helm_mode:
                self.helm_view = (self.helm_view - 1) % 4
                if self.helm_view == 1:
                    self.open_helm_values()
                elif self.helm_view == 2:
                    self.open_helm_chart()
                elif self.helm_view == 3:
                    self.open_helm_release()
        elif key == UP:
            self.move_sel(-1)
        elif key == DOWN:
            self.move_sel(1)
        elif key == LEFT:
            self.collapse_current()
        elif key in (RIGHT, ENTER):
            self.activate_selected()
        elif key == "x":
            self.clear_selected()
        elif key == "d":
            self.delete_selected_item()
        elif key == "o":
            self.stage_current()
        elif key == "s":
            self.open_docs_picker()
        elif key == "f":
            self.toggle_wide()
        elif key == "/":
            self.message = None
            self.search = ("", 0)
        elif key == "n":
            if self.last_query is not None:
                self.jump_to_match(self.last_query)
        elif key == "c":
            self.comments = not self.comments
            if self.comments:
                self.say("documentation comments: ON (included in the generated manifest)")
            else:
                self.say("documentation comments: OFF (clean manifest)")
        elif key == "v":
            self.doc_mode = _DOC_NEXT[self.doc_mode]
            self.render_focus = False
            self.say({
                HELP: "view: documentation pane",
                RENDER: "view: live YAML render of every open document (Tab scrolls)",
                HOVER: "view: help floats next to the selected option",
                HIDDEN: "view: documentation hidden",
            }[self.doc_mode])
        elif key == TAB and self.doc_mode == RENDER:
            self.render_focus = True
        elif key == PAGEUP:
            self.doc_scroll = max(0, self.doc_scroll - 10)
        elif key == PAGEDOWN:
            self.doc_scroll += 10

    def render_focus_key(self, key):
        if key == "q":
            self.quit = True
        elif key == "g":
            self.open_generate()
        elif key == "f":
            self.toggle_wide()
        elif key in (TAB, ESC):
            self.render_focus = False
        elif key == UP:
            self.render_scroll = max(0, self.render_scroll - 1)
        elif key == DOWN:
            self.render_scroll += 1
        elif key == PAGEUP:
            self.render_scroll = max(0, self.render_scroll - 10)
        elif key == PAGEDOWN:
            self.render_scroll += 10

    def stage_current(self):
        has_values = isinstance(self.values, dict) and bool(self.values)
        if self.helm_mode and self.crd is not None:
            self.staged.append((self.crd, self.values))
            self.crd = None
            self.values = {}
        elif self.crd is not None and has_values:
            self.staged.append((self.crd, self.values))
            self.crd = None
            self.values = {}
        else:
            self.values = {}
        if self.helm_mode:
            self.screen = SCREEN_HELM
            self.helm_sel = 0
        else:
            self.screen = SCREEN_MENU
            self.menu_page = "crds"
        self.menu_section = None
        self.menu_sel = 0
        self.menu_search = None
        self.modal = None
        self.search = None
        self.render_focus = False
        self.docs_sel = None
        self.rebuild_rows()

    # ---- open-document picker

    def open_docs_picker(self):
        if not self.staged:
            if self.screen == SCREEN_MENU:
                self.say("no queued documents yet — open a kind, then press o to add another")
            else:
                self.say("only one document open — press o to queue it and start another")
            return
        self.docs_sel = 0
        self.message = None

    def docs_count(self):
        return len(self.staged) + (1 if self.crd is not None else 0)

    def docs_key(self, key):
        n = max(self.docs_count(), 1)
        if key == "q":
            self.quit = True
        elif key == ESC:
            self.docs_sel = None
        elif key == UP:
            if self.docs_sel is not None:
                self.docs_sel = (self.docs_sel + n - 1) % n
        elif key == DOWN:
            if self.docs_sel is not None:
                self.docs_sel = (self.docs_sel + 1) % n
        elif key == ENTER:
            self.switch_doc()

    def switch_doc(self):
        idx = self.docs_sel
        if idx is None:
            return
        at_menu = self.screen == SCREEN_MENU
        if idx >= len(self.staged):
            self.docs_sel = None
            return
        crd, values = self.staged.pop(idx)
        if not at_menu:
            has_values = isinstance(self.values, dict) and bool(self.values)
            if self.crd is not None and has_values:
                self.staged.insert(idx, (self.crd, self.values))
                self.values = {}
            self.crd = None
        self.crd = crd
        self.values = values
        self.screen = SCREEN_BROWSER
        self.modal = None
        self.search = None
        self.doc_scroll = 0
        self.render_focus = False
        self.render_scroll = 0
        self.docs_sel = None
        self.expanded = {""}
        self.expand_set_branches()
        self.rebuild_rows()
        self.tree_sel = 0
        name = "(unnamed)"
        if isinstance(self.values, dict):
            meta = self.values.get("metadata")
            if isinstance(meta, dict) and isinstance(meta.get("name"), str):
                name = meta["name"]
        self.say(f"editing {self.crd.kind} '{name}' — {self.docs_count()} documents open")

    # ---- search

    def search_key(self, key):
        if self.search is None:
            return
        query, cursor = self.search
        if key == ESC:
            self.search = None
        elif key == ENTER:
            self.last_query = query
            self.jump_to_match(query)
        elif key == BACKSPACE:
            if cursor > 0:
                query = query[:cursor - 1] + query[cursor:]
                cursor -= 1
            self.search = (query, cursor)
        elif key == DELETE:
            if cursor < len(query):
                query = query[:cursor] + query[cursor + 1:]
            self.search = (query, cursor)
        elif key == LEFT:
            self.search = (query, max(0, cursor - 1))
        elif key == RIGHT:
            self.search = (query, min(len(query), cursor + 1))
        elif key == HOME:
            self.search = (query, 0)
        elif key == END:
            self.search = (query, len(query))
        elif isinstance(key, str) and len(key) == 1:
            query = query[:cursor] + key + query[cursor:]
            self.search = (query, cursor + 1)

    def jump_to_match(self, query):
        norm = query.lstrip(".").strip().lower()
        if not norm or not self.rows:
            return
        sel = self.tree_sel
        n = len(self.rows)
        hit = None
        for k in range(1, n + 1):
            idx = (sel + k) % n
            if norm in path_str(self.rows[idx].path).lower():
                hit = list(self.rows[idx].path)
                break
        if hit is not None:
            path = hit
        else:
            path = self.schema_search(norm)
            if path is None:
                self.say(f"no match for '{norm}'")
                return
        for i in range(1, len(path)):
            self.expanded.add(path_str(path[:i]))
        want = path_str(path)
        self.rebuild_rows()
        found = next((i for i, r in enumerate(self.rows) if path_str(r.path) == want), None)
        if found is not None:
            self.tree_sel = found
            self.doc_scroll = 0
        else:
            for l in range(len(path) - 1, 0, -1):
                anc = path_str(path[:l])
                found = next((i for i, r in enumerate(self.rows) if path_str(r.path) == anc), None)
                if found is not None:
                    self.tree_sel = found
                    self.doc_scroll = 0
                    break
        self.message = None

    def schema_search(self, norm):
        if not self.crd:
            return None
        hit = [None]
        for c in self.crd.root.kind.object_children() or []:
            path = [c.name]
            _schema_search_rec(c, path, self.values, norm, hit)
            if hit[0] is not None:
                break
        return hit[0]

    def move_sel(self, d):
        n = len(self.rows)
        if n == 0:
            return
        nxt = max(0, min(n - 1, self.tree_sel + d))
        if nxt != self.tree_sel:
            self.doc_scroll = 0
        self.tree_sel = nxt

    def activate_selected(self):
        row = self.selected()
        if not row:
            return
        path = list(row.path)
        if row.is_add:
            self.add_array_item_at(path)
            return
        self.open_editor_for(path)

    def add_array_item_at(self, path):
        self._push_undo()
        cur = self.values
        for i, seg in enumerate(path):
            nxt = path[i + 1] if i + 1 < len(path) else None
            if isinstance(seg, str):
                if not isinstance(cur, dict):
                    return
                want_list = nxt is None or isinstance(nxt, int)
                entry = cur.get(seg)
                if not isinstance(entry, list if want_list else dict):
                    entry = [] if want_list else {}
                    cur[seg] = entry
                cur = entry
            else:
                if not isinstance(cur, list) or seg >= len(cur):
                    return
                cur = cur[seg]
        if not isinstance(cur, list):
            return
        cur.append({})
        self.expanded.add(path_str(path))
        self.rebuild_rows()
        n = len(cur)
        if n == 0:
            return
        want = path_str(list(path) + [n - 1])
        found = next((i for i, r in enumerate(self.rows) if path_str(r.path) == want), None)
        if found is not None:
            self.tree_sel = found

    def collapse_current(self):
        row = self.selected()
        if not row:
            return
        key = path_str(row.path)
        if row.expanded:
            self.expanded.discard(key)
            self.rebuild_rows()
        elif len(row.path) > 1:
            parent = row.path[:-1]
            self.expanded.discard(path_str(parent))
            self.rebuild_rows()

    def clear_selected(self):
        row = self.selected()
        if not row or row.is_add:
            return
        path = list(row.path)
        if _value_at(self.values, path) is not None:
            self.remove_value(path)
            self.rebuild_rows()

    def delete_selected_item(self):
        row = self.selected()
        if not row:
            return
        if not (row.path and isinstance(row.path[-1], int)):
            return
        self.remove_value(list(row.path))
        self.rebuild_rows()

    def toggle_expand(self, path):
        key = path_str(path)
        if key in self.expanded:
            self.expanded.remove(key)
        else:
            self.expanded.add(key)
        self.rebuild_rows()

    def generate_key(self, key):
        if key == ESC:
            self.screen = SCREEN_BROWSER
            return
        if key == "T":
            self.upload_current_manifest()
            return
        if key == "G":
            self.git_current_manifest()
            return
        if key == ENTER:
            self.write_manifest()
            return
        if key == "A":
            self.apply_from_generate(False)
            return
        if key == "D":
            self.apply_from_generate(True)
            return
        if key == "V":
            self.validate_from_generate()
            return
        if key == "S":
            self.open_security("manifest", back=SCREEN_GENERATE)
            return
        if key == "P":
            self.open_apply_plan()
            return
        if key == "M":
            self.open_diagram(SCREEN_GENERATE)
            return
        if key == "Y":
            gen = self.gen
            if gen is not None:
                self.open_copy_formats(text=gen.preview,
                                       path=gen.path_input)
            return
        if key == "E":
            self.edit_current_externally()
            return
        gen = self.gen
        if not gen:
            return
        if key == UP:
            gen.scroll = max(0, gen.scroll - 1)
        elif key == DOWN:
            gen.scroll += 1
        elif key == BACKSPACE:
            if gen.cursor > 0:
                gen.path_input = gen.path_input[:gen.cursor - 1] + gen.path_input[gen.cursor:]
                gen.cursor -= 1
        elif key == DELETE:
            if gen.cursor < len(gen.path_input):
                gen.path_input = gen.path_input[:gen.cursor] + gen.path_input[gen.cursor + 1:]
        elif key == LEFT:
            gen.cursor = max(0, gen.cursor - 1)
        elif key == RIGHT:
            if gen.cursor < len(gen.path_input):
                gen.cursor += 1
        elif key == HOME:
            gen.cursor = 0
        elif key == END:
            gen.cursor = len(gen.path_input)
        elif isinstance(key, str) and len(key) == 1:
            gen.path_input = (gen.path_input[:gen.cursor] + key
                              + gen.path_input[gen.cursor:])
            gen.cursor += 1

    def done_key(self, key):
        result = self.done_result or {}
        action = result.get("action")
        if key == "A" and action == "dryrun" and self.pending_apply:
            self._commit_pending_apply()
            return
        if key == "A" and action == "helm-dryrun":
            self.apply_helm(confirm=True)
            return
        if key == "w" and action == "apply" and result.get("ok"):
            self.open_wait_ready(result.get("path"), back=SCREEN_DONE)
            return
        if key == "r":
            self.pending_apply = None
            back = getattr(self, "done_back", SCREEN_BROWSER)
            if back == SCREEN_LIBRARY:
                self.open_library()
            elif back == SCREEN_RBAC:
                self.screen = SCREEN_RBAC
            elif back == SCREEN_FINALIZERS:
                self.screen = SCREEN_FINALIZERS
            elif back == SCREEN_STACKS:
                self.open_stacks()
            elif back == SCREEN_DRIFT:
                self.open_drift()
            elif back == SCREEN_RESOURCES:
                self._reload_resources()
            elif back == SCREEN_HELM:
                self.screen = SCREEN_HELM
                self.modal = None
            elif back == SCREEN_GENERATE and self.gen is not None:
                self.screen = SCREEN_GENERATE
            elif self.helm_mode and self.crd is None:
                self.return_to_helm()
            else:
                self.screen = SCREEN_BROWSER
        elif key == "g":
            self.pending_apply = None
            if self.gen is not None and not self.helm_mode:
                self.screen = SCREEN_GENERATE
        elif key in (UP, DOWN, PAGEUP, PAGEDOWN):
            step = 10 if key in (PAGEUP, PAGEDOWN) else 1
            delta = -step if key in (UP, PAGEUP) else step
            self.done_scroll = max(0, getattr(self, "done_scroll", 0) + delta)
        elif key in ("q", ESC):
            self.quit = True

    # ---- cluster context, dashboard, logs, import, secrets, helm apply

    def context_label(self):
        if self.kube_context:
            return self.kube_context
        if self.contexts_info and self.contexts_info.get("current"):
            return self.contexts_info["current"]
        return "current kubeconfig context"

    def refresh_contexts(self):
        self.contexts_info = cluster.list_contexts()
        return self.contexts_info

    def context_options(self):
        info = self.contexts_info or {}
        return [""] + list(info.get("contexts") or [])

    def open_contexts(self):
        self.refresh_contexts()
        opts = self.context_options()
        if self.kube_context in opts:
            self.context_sel = opts.index(self.kube_context)
        else:
            self.context_sel = 0
        self.screen = SCREEN_CONTEXTS
        self.modal = None

    def context_key(self, key):
        opts = self.context_options()
        n = max(len(opts), 1)
        self.context_sel = min(self.context_sel, n - 1)
        if key in (ESC, "q"):
            self._menu_back(("contexts",))
            return
        if key == "f":
            self.toggle_wide()
            return
        if key == "r":
            self.refresh_contexts()
            self.say("contexts refreshed")
            return
        if key == UP:
            self.context_sel = (self.context_sel + n - 1) % n
            return
        if key == DOWN:
            self.context_sel = (self.context_sel + 1) % n
            return
        if key == ENTER:
            chosen = opts[self.context_sel] if self.context_sel < len(opts) else ""
            self.kube_context = chosen
            self.cluster_data = None
            label = chosen or "kubeconfig current context"
            self.say(f"active context: {label}")
            self._menu_back(("contexts",))

    def open_cluster(self):
        if self.contexts_info is None:
            self.refresh_contexts()
        self.cluster_data = cluster.cluster_overview(self.kube_context or None)
        self.cluster_scroll = 0
        self.screen = SCREEN_CLUSTER
        self.modal = None

    def cluster_key(self, key):
        if key in (ESC, "q"):
            self._menu_back(("cluster",))
            return
        if key == "f":
            self.toggle_wide()
            return
        if key == "W":
            self.toggle_watch()
            return
        if key == "r":
            self.open_cluster()
            self.say("cluster data refreshed")
            return
        if key == "c":
            self.open_contexts()
            return
        if key == "l":
            self.open_logs()
            return
        if key == "e":
            self.open_events()
            return
        if key == "R":
            self.open_resources()
            return
        if key == UP:
            self.cluster_scroll = max(0, self.cluster_scroll - 1)
        elif key == DOWN:
            self.cluster_scroll += 1
        elif key == PAGEUP:
            self.cluster_scroll = max(0, self.cluster_scroll - 10)
        elif key == PAGEDOWN:
            self.cluster_scroll += 10

    def open_logs(self, back=None):
        if self.contexts_info is None:
            self.refresh_contexts()
        res = cluster.list_pods(self.kube_context or None)
        self.logs_state = {
            "pods": res.get("pods") or [], "sel": 0, "text": "", "scroll": 0,
            "pod": None, "error": res.get("error"), "view": "list",
            "search": "", "search_input": None, "matches": [], "match_sel": 0,
            "metrics": cluster.summarize_logs(""),
        }
        self.logs_back = back or self.screen
        self.screen = SCREEN_LOGS
        self.modal = None

    def _refresh_log_matches(self, st):
        q = (st.get("search") or "").strip().lower()
        lines = (st.get("text") or "").splitlines()
        st["matches"] = ([i for i, line in enumerate(lines) if q in line.lower()]
                         if q else [])
        if st.get("match_sel", 0) >= len(st.get("matches") or []):
            st["match_sel"] = 0

    def _jump_log_match(self, st, idx=None):
        matches = st.get("matches") or []
        if not matches:
            return
        if idx is None:
            idx = st.get("match_sel", 0)
        idx = max(0, min(len(matches) - 1, idx))
        st["match_sel"] = idx
        st["scroll"] = max(0, matches[idx] - 2)

    def _load_pod_logs(self):
        st = self.logs_state
        if not st:
            return
        pods = st.get("pods") or []
        if not pods:
            st["error"] = "no pods found in this context"
            return
        idx = min(st.get("sel", 0), len(pods) - 1)
        pod = pods[idx]
        tail = int(self.config.get("log_tail", 200) or 200)
        container = pod["containers"][0] if pod.get("containers") else None
        res = cluster.pod_logs(self.kube_context or None, pod["namespace"],
                               pod["name"], tail=tail, container=container)
        if res.ok:
            st.update({"view": "view", "pod": pod, "text": res.out,
                       "scroll": 0, "error": None})
        else:
            st.update({"view": "view", "pod": pod,
                       "text": res.err or res.out or "could not read logs",
                       "scroll": 0, "error": res.err})
        st["search_input"] = None
        st["metrics"] = cluster.summarize_logs(st.get("text") or "")
        self._refresh_log_matches(st)

    def logs_key(self, key):
        st = self.logs_state
        if st is None:
            self.screen = SCREEN_MENU
            return
        pods = st.get("pods") or []
        n = max(len(pods), 1)
        if st.get("search_input") is not None:
            inp = st.get("search_input") or ""
            if key == ESC:
                st["search_input"] = None
            elif key == ENTER:
                st["search"] = inp.strip()
                st["search_input"] = None
                st["match_sel"] = 0
                self._refresh_log_matches(st)
                matches = st.get("matches") or []
                if matches:
                    self._jump_log_match(st, 0)
                    self.say(f"{len(matches)} match(es) for '{st['search']}'")
                elif st.get("search"):
                    self.say(f"no matches for '{st['search']}'")
            elif key == BACKSPACE:
                st["search_input"] = inp[:-1]
            elif isinstance(key, str) and len(key) == 1:
                st["search_input"] = inp + key
            return
        if key == "f":
            self.toggle_wide()
            return
        if key == "q":
            self.quit = True
            return
        if key == ESC:
            if st.get("view") == "view":
                if st.get("search"):
                    st["search"] = ""
                    st["match_sel"] = 0
                    self._refresh_log_matches(st)
                    return
                st["view"] = "list"
                st["text"] = ""
                st["scroll"] = 0
                st["pod"] = None
                return
            self.screen = self.logs_back or SCREEN_MENU
            self.logs_state = None
            if self.screen == SCREEN_MENU:
                self._menu_back(("logs",))
            return
        if key == "r":
            if st.get("view") == "view" and st.get("pod") is not None:
                self._load_pod_logs()
            else:
                self.open_logs(self.logs_back)
            return
        if key == "b" and st.get("view") == "view":
            st["view"] = "list"
            st["text"] = ""
            st["scroll"] = 0
            st["pod"] = None
            st["search"] = ""
            st["matches"] = []
            st["match_sel"] = 0
            return
        if key == "/" and st.get("view") == "view":
            st["search_input"] = st.get("search") or ""
            return
        if key == "c" and st.get("view") == "view" and st.get("search"):
            st["search"] = ""
            st["search_input"] = None
            st["match_sel"] = 0
            self._refresh_log_matches(st)
            self.say("search cleared")
            return
        if st.get("view") == "view":
            matches = st.get("matches") or []
            if key == UP:
                st["scroll"] = max(0, st["scroll"] - 1)
            elif key == DOWN:
                st["scroll"] += 1
            elif key == PAGEUP:
                st["scroll"] = max(0, st["scroll"] - 10)
            elif key == PAGEDOWN:
                st["scroll"] += 10
            elif key == ENTER:
                self._load_pod_logs()
            elif key == "n" and matches:
                self._jump_log_match(st, (st.get("match_sel", 0) + 1) % len(matches))
            elif key == "N" and matches:
                self._jump_log_match(st, (st.get("match_sel", 0) - 1) % len(matches))
            return
        if key == UP:
            st["sel"] = (st.get("sel", 0) + n - 1) % n
        elif key == DOWN:
            st["sel"] = (st.get("sel", 0) + 1) % n
        elif key == PAGEUP:
            st["sel"] = max(0, st.get("sel", 0) - 10)
        elif key == PAGEDOWN:
            st["sel"] = min(n - 1, st.get("sel", 0) + 10)
        elif key == ENTER:
            self._load_pod_logs()

    def open_import_prompt(self):
        m = TextModal(
            title="Import live object",
            desc=["Enter: kind name [-n namespace] (fetched with kubectl get -o yaml)",
                  "Examples: deployment web -n default · pod web-0 · node worker-1"],
            info=f"context: {self.context_label()} · Enter: import · Esc: cancel",
            input="", cursor=0, edit=EditKind("text"), path=[],
            error=None, cel=False, snippet=0, multiline=False,
        )
        m.import_prompt = True
        self.modal = m

    def _commit_import_prompt(self):
        m = self.modal
        if m is None:
            return
        try:
            words = shlex.split(m.input.strip())
        except ValueError as exc:
            m.error = str(exc)
            return
        if len(words) < 2:
            m.error = "give a kind and a name (e.g. deployment web -n default)"
            return
        kind, name = words[0], words[1]
        namespace = None
        rest = words[2:]
        i = 0
        while i < len(rest):
            if rest[i] in ("-n", "--namespace") and i + 1 < len(rest):
                namespace = rest[i + 1]
                i += 2
            else:
                i += 1
        ctx = self.kube_context or None
        res = cluster.get_object(ctx, kind, name, namespace)
        if not res.ok:
            m.error = res.err or f"could not get {kind}/{name}"
            return
        try:
            doc = yaml.safe_load(res.out)
            if not isinstance(doc, dict):
                m.error = "kubectl did not return a YAML object"
                return
            meta = doc.get("metadata")
            if isinstance(meta, dict):
                for field in ("resourceVersion", "uid", "creationTimestamp",
                              "generation", "managedFields", "selfLink"):
                    meta.pop(field, None)
            doc.pop("status", None)
            docs = crdimport.import_str(yaml.safe_dump(doc, sort_keys=False))
        except Exception as exc:
            m.error = str(exc)
            return
        earlier, current = docs[:-1], docs[-1]
        self.modal = None
        self.select_crd(current.crd_key)
        for d in earlier:
            self.staged.append((schema.load_crd(d.crd_key), d.values))
        self.values = current.values
        self.expand_set_branches()
        self.rebuild_rows()
        self.tree_sel = 0
        label = f"{kind}/{name}" + (f" -n {namespace}" if namespace else "")
        self.say(f"imported {label} from {self.context_label()} — g generates, a applies")

    def open_secret_helper(self):
        stype = (self.values or {}).get("type") or "Opaque"
        info = secret.type_info(stype)
        desc = ["One entry per line: key=value or key=@/path/to/file",
                "Values go into .data as base64. Existing keys stay.",
                secret.type_hint(stype)]
        for key in secret.key_suggestions(stype):
            desc.append(f"{key}: {secret.key_help(stype, key)}")
        if info.get("extra"):
            desc.append(info["extra"])
        m = TextModal(
            title="Secret helper (base64)",
            desc=desc,
            info=f"context: {self.context_label()} · Tab/Ctrl+S: add · Esc: cancel",
            input="", cursor=0, edit=EditKind("text"), path=[],
            error=None, cel=False, snippet=0, multiline=True,
        )
        m.secret_helper = True
        self.modal = m

    def _commit_secret_helper(self):
        m = self.modal
        if m is None:
            return
        try:
            entries = secret.encode_entries(m.input)
        except secret.SecretError as exc:
            m.error = str(exc)
            return
        self._push_undo()
        secret.merge_into_secret(self.values, entries)
        self.modal = None
        self.rebuild_rows()
        self.say(f"secret: added {len(entries)} key(s) as base64 to .data")

    def apply_helm(self, confirm=False):
        self.generate_helm(self.helm_dir)
        rel = (self.helm_release.get("Name") or "").strip() or "my-release"
        namespace = (self.helm_release.get("Namespace") or "").strip()
        if not namespace:
            namespace = self.config.get("helm_namespace", "default")
        ctx = self.kube_context or None
        label = self.context_label()
        self.written = self.helm_dir
        if self.config.get("server_dry_run", True) and not confirm:
            res = cluster.helm_apply(ctx, rel, self.helm_dir, namespace, dry_run=True)
            out = "\n".join(x for x in (res.out.strip(), res.err.strip()) if x)
            if res.ok:
                self.pending_helm = True
                title = f"✓ Helm dry-run passed — press A to apply {rel} to {label}"
                output = out or "Dry-run succeeded. No changes were made."
                self._finish_done({
                    "title": title, "path": self.helm_dir, "output": output,
                    "ok": True, "action": "helm-dryrun",
                }, SCREEN_HELM)
            else:
                self.pending_helm = False
                self._finish_done({
                    "title": "✗ Helm dry-run failed", "path": self.helm_dir,
                    "output": out or "helm dry-run failed", "ok": False,
                    "action": "helm-dryrun",
                }, SCREEN_HELM)
            return
        res = cluster.helm_apply(ctx, rel, self.helm_dir, namespace)
        self.pending_helm = False
        if res.ok:
            title = f"✓ Helm release {rel} applied to {label}"
            output = res.out.strip() or f"release {rel} installed or upgraded in {namespace}"
        else:
            title = "✗ Helm apply failed — see reason below"
            output = "\n".join(x for x in (res.out.strip(), res.err.strip()) if x)
            output = output or "helm command failed"
            output = applyops.with_explanation(output, "Why the Helm apply failed")
        changelog.log_entry(label, "helm-apply", self.helm_dir, output, res.ok,
                            release=rel, namespace=namespace)
        if not res.ok:
            services.notify(f"Helm apply failed: {rel} on {label}", output,
                            config=self.config)
        self._finish_done({
            "title": title, "path": self.helm_dir, "output": output,
            "ok": res.ok, "action": "helm apply",
        }, SCREEN_HELM)

    # ---- saved manifest library

    def open_library(self):
        directory = os.path.expanduser(self.config.get("save_dir", ".") or ".")
        self.library_state = {
            "dir": directory,
            "files": manifestlib.list_manifests(directory),
            "sel": 0, "confirm": None, "error": None,
        }
        self.screen = SCREEN_LIBRARY
        self.modal = None

    def library_key(self, key):
        st = self.library_state
        if st is None:
            self.screen = SCREEN_MENU
            return
        if self.modal is not None:
            self._handle_modal_key(key)
            return
        files = st.get("files") or []
        n = max(len(files), 1)
        if key == "f":
            self.toggle_wide()
            return
        if key in (ESC, "q"):
            self._menu_back("library")
            return
        if key == "r":
            self.open_library()
            self.say("manifests reloaded")
            return
        if key in (UP, DOWN, PAGEUP, PAGEDOWN):
            st["confirm"] = None
            step = 10 if key in (PAGEUP, PAGEDOWN) else 1
            delta = -step if key in (UP, PAGEUP) else step
            sel = max(0, min(n - 1, st.get("sel", 0) + delta))
            st["sel"] = sel
            return
        if not files:
            if key in (ENTER, "A", "D", "d"):
                self.say("no manifests in " + st.get("dir", "."))
            return
        row = files[min(st.get("sel", 0), len(files) - 1)]
        if key == "d":
            if st.get("confirm") != row["path"]:
                st["confirm"] = row["path"]
                self.say(f"press d again to delete {row['name']}")
                return
            ok, err = manifestlib.delete_manifest(row["path"])
            if ok:
                self.open_library()
                self.say(f"deleted {row['name']}")
            else:
                st["error"] = err
            return
        st["confirm"] = None
        if key == "e":
            self.open_external(row["path"], reload=self.open_library)
            return
        if key == "T":
            self._upload_path_action(row["path"])
            return
        if key == "G":
            self._git_path_action(row["path"])
            return
        if key == ENTER:
            try:
                self.edit_file(row["path"])
            except Exception as exc:
                st["error"] = str(exc)
            return
        if key == "D":
            self._show_diff(row["path"], SCREEN_LIBRARY)
            return
        if key == "v":
            self.open_versions(row["path"])
            return
        if key == "C":
            self.open_cluster_diff(row["path"])
            return
        if key == "s":
            m = TextModal(
                title=f"Add {row['name']} to a stack",
                desc=["Type an existing stack name, or a new name to create one.",
                      "Stacks apply their manifests in the order you add them."],
                info="Enter: add · Esc: cancel", input="", cursor=0,
                edit=EditKind("text"), path=[], error=None,
                cel=False, snippet=0, multiline=False,
            )
            m.stack_prompt = True
            m.stack_new = False
            m.stack_path = row["path"]
            self.modal = m
            return
        if key == "A":
            try:
                with open(row["path"], encoding="utf-8") as fh:
                    text = fh.read()
            except OSError as exc:
                st["error"] = str(exc)
                return
            check, lines = self._validate_text(text)
            if not check["ok"]:
                self._finish_done({
                    "title": f"✗ Schema check failed — {len(check['errors'])} error(s)",
                    "path": row["path"], "output": "\n".join(lines),
                    "ok": False, "action": "validate",
                }, SCREEN_LIBRARY)
                return
            self._start_apply(row["path"], SCREEN_LIBRARY)

    # ---- cluster resource list and actions

    def open_resources(self, kind=None, namespace=None):
        if self.contexts_info is None:
            self.refresh_contexts()
        if self.screen not in (SCREEN_RESOURCES, SCREEN_DONE, SCREEN_LOGS):
            self.resources_back = self.screen
        kind = kind or "pods"
        namespace = namespace or ""
        res = cluster.list_resources(self.kube_context or None, kind,
                                     namespace or None)
        nsres = cluster.list_namespaces(self.kube_context or None)
        self.resource_state = {
            "kind": kind, "namespace": namespace,
            "rows": res.get("rows") or [], "error": res.get("error"),
            "namespaces": nsres.get("namespaces") or [],
            "sel": 0, "confirm": None, "selected": set(),
        }
        self.screen = SCREEN_RESOURCES
        self.modal = None

    def _reload_resources(self):
        st = self.resource_state
        if st is None:
            self.open_resources()
            return
        old_sel = st.get("sel", 0)
        res = cluster.list_resources(self.kube_context or None,
                                     st.get("kind") or "pods",
                                     st.get("namespace") or None)
        st["rows"] = res.get("rows") or []
        st["error"] = res.get("error")
        st["confirm"] = None
        st["sel"] = min(old_sel, max(0, len(st["rows"]) - 1))
        self.screen = SCREEN_RESOURCES

    def _resource_say_error(self, res, fallback):
        msg = (res.err or res.out or fallback).strip()
        self.say((msg.splitlines()[0] if msg else fallback)[:160])

    def _open_pod_logs(self, row):
        if self.contexts_info is None:
            self.refresh_contexts()
        pod = {
            "name": row.get("name", ""), "namespace": row.get("namespace", ""),
            "phase": row.get("status") or "", "restarts": row.get("restarts", 0),
            "node": row.get("node", ""), "containers": row.get("containers") or [],
        }
        self.logs_state = {
            "pods": [pod], "sel": 0, "text": "", "scroll": 0,
            "pod": None, "error": None, "view": "list",
        }
        self.logs_back = SCREEN_RESOURCES
        self.screen = SCREEN_LOGS
        self.modal = None
        self._load_pod_logs()

    def resource_key(self, key):
        st = self.resource_state
        if st is None:
            self.screen = SCREEN_MENU
            return
        if self.modal is not None:
            self._handle_modal_key(key)
            return
        rows = st.get("rows") or []
        n = max(len(rows), 1)
        kind = st.get("kind") or "pods"
        namespace = st.get("namespace") or ""
        if key == "f":
            self.toggle_wide()
            return
        if key == "W":
            self.toggle_watch()
            return
        if key == "P":
            self.open_portforwards(back=SCREEN_RESOURCES)
            return
        if key in (ESC, "q"):
            if getattr(self, "resources_back", SCREEN_MENU) == SCREEN_CLUSTER:
                self.screen = SCREEN_CLUSTER
            else:
                self._menu_back("resources")
            return
        if key == "r":
            self._reload_resources()
            self.say("resources refreshed")
            return
        if key in ("k", LEFT, RIGHT):
            kinds = RESOURCE_KINDS
            idx = kinds.index(kind) if kind in kinds else 0
            step = -1 if key == LEFT else 1
            new_kind = kinds[(idx + step) % len(kinds)]
            self.open_resources(new_kind, namespace)
            self.say(f"resource kind: {new_kind}")
            return
        if key == "n":
            opts = [""] + list(st.get("namespaces") or [])
            idx = opts.index(namespace) if namespace in opts else 0
            new_ns = opts[(idx + 1) % len(opts)]
            self.open_resources(kind, new_ns)
            self.say("namespace: " + (new_ns or "all namespaces"))
            return
        if key in (UP, DOWN, PAGEUP, PAGEDOWN):
            st["confirm"] = None
            step = 10 if key in (PAGEUP, PAGEDOWN) else 1
            delta = -step if key in (UP, PAGEUP) else step
            st["sel"] = max(0, min(n - 1, st.get("sel", 0) + delta))
            return
        if not rows:
            if key in (ENTER, "l", "d", "R", "s", "p"):
                self.say(f"no {kind} found")
            return
        row = rows[min(st.get("sel", 0), len(rows) - 1)]
        ctx = self.kube_context or None
        ns = row.get("namespace") or None
        selected = st.setdefault("selected", set())
        row_key = (kind, row.get("namespace") or "", row.get("name") or "")
        if key in (" ", "SPACE"):
            if row_key in selected:
                selected.discard(row_key)
            else:
                selected.add(row_key)
            self.say(f"{len(selected)} selected")
            return
        if key == "L":
            m = TextModal(
                title=f"Label selected {kind} ({len(selected) or 1})",
                desc=["Enter key=value. It is applied to the selected rows,",
                      "or to the current row when nothing is marked.",
                      "Example: app=web"], info="Enter: apply label · Esc: cancel",
                input="", cursor=0, edit=EditKind("text"), path=[],
                error=None, cel=False, snippet=0, multiline=False,
            )
            m.resource_label = True
            self.modal = m
            return
        if key == "X":
            targets = [s for s in selected if s[0] == kind]
            if not targets:
                self.say("mark rows with Space first")
                return
            if st.get("confirm") != "MULTI-DELETE":
                st["confirm"] = "MULTI-DELETE"
                self.say(f"press X again to delete {len(targets)} selected {kind}")
                return
            st["confirm"] = None
            done = 0
            for _k, sns, sname in sorted(targets):
                res = cluster.delete_resource(ctx, kind, sname, sns or None)
                if res.ok:
                    done += 1
                    selected.discard((_k, sns, sname))
            self._reload_resources()
            self.say(f"deleted {done}/{len(targets)} selected {kind}")
            return
        if key == "T":
            targets = [s for s in selected if s[0] == kind]
            if not targets:
                self.say("mark rows with Space first")
                return
            if kind not in ("deployments", "statefulsets", "daemonsets"):
                self.say("restart works for deployments, statefulsets and daemonsets")
                return
            done = 0
            for _k, sns, sname in sorted(targets):
                res = cluster.restart_resource(ctx, kind, sname, sns or None)
                if res.ok:
                    done += 1
            self._reload_resources()
            self.say(f"restarted {done}/{len(targets)} selected {kind}")
            return
        if key == "I":
            self.open_delete_impact(kind, row.get("name", ""),
                                    row.get("namespace") or "")
            return
        if key == "d":
            ident = row.get("name", "")
            if st.get("confirm") != ident:
                st["confirm"] = ident
                where = f"{row.get('namespace')}/{ident}" if row.get("namespace") else ident
                imp = cluster.delete_impact(ctx, kind, ident, ns)
                st["impact"] = imp
                count = imp.get("count", 0)
                if count:
                    names = ", ".join(
                        f"{d.get('kind')}/{d.get('name')}"
                        for d in (imp.get("dependents") or [])[:3])
                    more = f" (+{count - 3} more)" if count > 3 else ""
                    self.say(f"press d again to delete {kind}/{where} — "
                             f"impact: {count} dependent(s): {names}{more}")
                elif imp.get("errors"):
                    self.say(f"press d again to delete {kind}/{where} — "
                             f"impact check incomplete: {imp['errors'][0][:80]}")
                else:
                    self.say(f"press d again to delete {kind}/{where} — "
                             f"impact check found no dependents")
                return
            res = cluster.delete_resource(ctx, kind, ident, ns)
            if res.ok:
                self._reload_resources()
                self.say(f"deleted {kind}/{ident}")
            else:
                self._resource_say_error(res, "delete failed")
            return
        st["confirm"] = None
        if key in (ENTER, "l"):
            if kind == "pods":
                self._open_pod_logs(row)
                return
            res = cluster.get_object(ctx, kind, row.get("name", ""), ns)
            if not res.ok:
                self._resource_say_error(res, "could not read object")
                return
            self._finish_done({
                "title": f"{kind}/{row.get('name', '')} — {self.context_label()}",
                "path": "", "output": res.out, "ok": True, "action": "view",
            }, SCREEN_RESOURCES)
            return
        if key == "R":
            if kind not in ("deployments", "statefulsets", "daemonsets"):
                self.say("restart works for deployments, statefulsets and daemonsets")
                return
            res = cluster.restart_resource(ctx, kind, row.get("name", ""), ns)
            if res.ok:
                self._reload_resources()
                self.say(f"restarted {kind}/{row.get('name', '')}")
            else:
                self._resource_say_error(res, "restart failed")
            return
        if key == "s":
            if kind not in ("deployments", "statefulsets", "daemonsets"):
                self.say("scale works for deployments, statefulsets and daemonsets")
                return
            cur = row.get("replicas")
            prefill = str(cur if cur is not None else 1)
            m = TextModal(
                title=f"Scale {kind}/{row.get('name', '')}",
                desc=["Enter the new replica count (whole number, 0 pauses).",
                      f"target: {kind}/{row.get('name', '')} · context: {self.context_label()}"],
                info="Enter: scale · Esc: cancel",
                input=prefill, cursor=len(prefill), edit=EditKind("int"),
                path=[], error=None, cel=False, snippet=0, multiline=False,
            )
            m.scale_prompt = True
            m.scale_target = {"kind": kind, "name": row.get("name", ""),
                               "namespace": row.get("namespace", "")}
            self.modal = m
            return
        if key == "p":
            if kind == "nodes":
                self.say("port-forward needs a pod, service or workload")
                return
            m = TextModal(
                title=f"Port-forward {kind}/{row.get('name', '')}",
                desc=["Format local:remote, e.g. 8080:80",
                      f"target: {kind}/{row.get('name', '')} · context: {self.context_label()}"],
                info="Enter: start kubectl port-forward in the background · Esc: cancel",
                input="8080:80", cursor=len("8080:80"), edit=EditKind("text"),
                path=[], error=None, cel=False, snippet=0, multiline=False,
            )
            m.portforward_prompt = True
            m.pf_target = {
                "kind": cluster.KIND_SINGULAR.get(kind, "pod"),
                "name": row.get("name", ""),
                "namespace": row.get("namespace", ""),
            }
            self.modal = m
            return

    def _commit_scale_prompt(self):
        m = self.modal
        if m is None:
            return
        raw = (m.input or "").strip()
        try:
            replicas = int(raw)
            if replicas < 0:
                raise ValueError
        except ValueError:
            m.error = "enter a whole number >= 0"
            return
        tgt = getattr(m, "scale_target", {}) or {}
        res = cluster.scale_resource(self.kube_context or None, tgt.get("kind"),
                                     tgt.get("name"), replicas,
                                     tgt.get("namespace") or None)
        if res.ok:
            self.modal = None
            self._reload_resources()
            self.say(f"scaled {tgt.get('kind')}/{tgt.get('name')} to {replicas}")
        else:
            m.error = (res.err or res.out or "scale failed").strip().splitlines()[0]

    def _commit_portforward_prompt(self):
        m = self.modal
        if m is None:
            return
        raw = (m.input or "").strip()
        if ":" not in raw:
            m.error = "use local:remote, e.g. 8080:80"
            return
        left, right = raw.split(":", 1)
        try:
            local = int(left.strip())
            remote = int(right.strip())
            if not (1 <= local <= 65535 and 1 <= remote <= 65535):
                raise ValueError
        except ValueError:
            m.error = "ports must be whole numbers from 1 to 65535"
            return
        tgt = getattr(m, "pf_target", {}) or {}
        res = cluster.start_port_forward(
            self.kube_context or None, tgt.get("kind"), tgt.get("name"),
            tgt.get("namespace"), local, remote)
        if not res.get("ok"):
            m.error = res.get("error") or "could not start port-forward"
            return
        cmd = res.get("command") or cluster.port_forward_text(
            self.kube_context or None, tgt.get("kind"), tgt.get("name"),
            tgt.get("namespace"), local, remote)
        history.add(cmd)
        if res.get("pid"):
            portforward.add({
                "pid": res.get("pid"), "context": self.kube_context or "",
                "kind": tgt.get("kind"), "name": tgt.get("name"),
                "namespace": tgt.get("namespace") or "",
                "local": local, "remote": remote, "command": cmd,
                "log": res.get("log") or "",
            })
        self.modal = None
        self.say(f"port-forward started (pid {res.get('pid')}) — {cmd}")

    # ---- cluster events

    def _apply_event_filter(self, st):
        events = st.get("events") or []
        visible = cluster.filter_events(events, st.get("search") or "")
        st["visible"] = visible
        st["metrics"] = cluster.event_metrics(events)
        if st.get("sel", 0) >= len(visible):
            st["sel"] = max(0, len(visible) - 1)

    def open_events(self, namespace=None, search=None):
        if self.contexts_info is None:
            self.refresh_contexts()
        if self.screen == SCREEN_EVENTS:
            back = self.events_back
        else:
            back = self.screen
        ns = namespace or ""
        res = cluster.get_events(self.kube_context or None, ns or None)
        nsres = cluster.list_namespaces(self.kube_context or None)
        events = res.get("events") or []
        self.events_state = {
            "events": events, "error": res.get("error"),
            "namespace": ns, "namespaces": nsres.get("namespaces") or [],
            "sel": 0, "search": search or "", "search_input": None,
            "visible": events, "metrics": res.get("metrics") or cluster.event_metrics(events),
        }
        self.events_back = back
        self.screen = SCREEN_EVENTS
        self.modal = None
        self._apply_event_filter(self.events_state)

    def events_key(self, key):
        st = self.events_state
        if st is None:
            self.screen = SCREEN_MENU
            return
        if st.get("search_input") is not None:
            inp = st.get("search_input") or ""
            if key == ESC:
                st["search_input"] = None
            elif key == ENTER:
                st["search"] = inp.strip()
                st["search_input"] = None
                st["sel"] = 0
                self._apply_event_filter(st)
                count = len(st.get("visible") or [])
                if st.get("search"):
                    self.say(f"{count} event(s) match '{st['search']}'")
            elif key == BACKSPACE:
                st["search_input"] = inp[:-1]
            elif isinstance(key, str) and len(key) == 1:
                st["search_input"] = inp + key
            return
        events = st.get("visible") if "visible" in st else (st.get("events") or [])
        n = max(len(events), 1)
        if key == "f":
            self.toggle_wide()
            return
        if key == "W":
            self.toggle_watch()
            return
        if key in (ESC, "q"):
            if key == ESC and (st.get("search") or ""):
                st["search"] = ""
                st["search_input"] = None
                st["sel"] = 0
                self._apply_event_filter(st)
                return
            back = self.events_back or SCREEN_MENU
            if back == SCREEN_CLUSTER:
                self.screen = SCREEN_CLUSTER
            else:
                self._menu_back("events")
            return
        if key == "/":
            st["search_input"] = st.get("search") or ""
            return
        if key == "c" and (st.get("search") or ""):
            st["search"] = ""
            st["search_input"] = None
            st["sel"] = 0
            self._apply_event_filter(st)
            self.say("filter cleared")
            return
        if key == "r":
            self.open_events(st.get("namespace") or "", search=st.get("search") or "")
            self.say("events refreshed")
            return
        if key == "n":
            opts = [""] + list(st.get("namespaces") or [])
            cur = st.get("namespace") or ""
            idx = opts.index(cur) if cur in opts else 0
            new_ns = opts[(idx + 1) % len(opts)]
            self.open_events(new_ns, search=st.get("search") or "")
            self.say("namespace: " + (new_ns or "all namespaces"))
            return
        if key in (UP, DOWN, PAGEUP, PAGEDOWN):
            step = 10 if key in (PAGEUP, PAGEDOWN) else 1
            delta = -step if key in (UP, PAGEUP) else step
            st["sel"] = max(0, min(n - 1, st.get("sel", 0) + delta))

    # ---- Secret decode view

    def open_secret_view(self):
        if self.crd is None or self.crd.kind != "Secret":
            return
        self.secret_view = {
            "info": secret.decode_secret(self.values),
            "sel": 0, "revealed": set(),
        }
        self.screen = SCREEN_SECRET
        self.modal = None

    def secret_view_key(self, key):
        st = self.secret_view
        if st is None:
            self.screen = SCREEN_BROWSER
            return
        entries = (st.get("info") or {}).get("entries") or []
        n = max(len(entries), 1)
        if key == "f":
            self.toggle_wide()
            return
        if key in (ESC, "q"):
            self.secret_view = None
            self.screen = SCREEN_BROWSER
            return
        if key in (UP, DOWN, PAGEUP, PAGEDOWN):
            step = 10 if key in (PAGEUP, PAGEDOWN) else 1
            delta = -step if key in (UP, PAGEUP) else step
            st["sel"] = max(0, min(n - 1, st.get("sel", 0) + delta))
            return
        if not entries:
            return
        idx = min(st.get("sel", 0), len(entries) - 1)
        entry = entries[idx]
        ident = (entry.get("field"), entry.get("key"))
        if key in ("v", ENTER):
            if ident in st["revealed"]:
                st["revealed"].discard(ident)
            else:
                st["revealed"].add(ident)
            return
        if key in ("c", "y"):
            if entry.get("missing"):
                self.say(f"{entry.get('key')} is required but not set")
                return
            if entry.get("value") is None:
                self.say(entry.get("error") or "value could not be decoded")
                return
            from .kubectl import copy_to_clipboard
            ok, err = copy_to_clipboard(entry["value"])
            if ok:
                self.say(f"copied decoded value of {entry.get('key')}")
            else:
                self.say(f"copy failed: {err}")

    # ---- command history

    def open_history(self):
        self.history = history.load()
        self.history_sel = 0
        self.screen = SCREEN_HISTORY
        self.modal = None

    def history_key(self, key):
        items = self.history or []
        n = max(len(items), 1)
        if key == "f":
            self.toggle_wide()
            return
        if key in (ESC, "q"):
            self._menu_back("history")
            return
        if key == "r":
            self.history = history.load()
            self.history_sel = 0
            self.say("history reloaded")
            return
        if key in (UP, DOWN, PAGEUP, PAGEDOWN):
            step = 10 if key in (PAGEUP, PAGEDOWN) else 1
            delta = -step if key in (UP, PAGEUP) else step
            self.history_sel = max(0, min(n - 1, self.history_sel + delta))
            return
        if not items:
            if key in (ENTER, "R", "x"):
                self.say("command history is empty")
            return
        idx = min(self.history_sel, len(items) - 1)
        cmd = items[idx]
        if key in (ENTER, "c"):
            from .kubectl import copy_to_clipboard
            ok, err = copy_to_clipboard(cmd)
            if ok:
                self.say("✓ copied — paste it into your terminal")
            else:
                self.say(f"copy failed: {err}")
            return
        if key == "R":
            if self.run_shell:
                self.run_shell(cmd)
                self.needs_clear = True
            else:
                self.say("shell is not available in this session")
            return
        if key == "x":
            self.history = history.remove(cmd)
            self.history_sel = min(self.history_sel, max(0, len(self.history) - 1))
            self.say("removed from history")

    # ---- backups

    def _backup_sources(self):
        cfg = self.config
        sources = []
        save_dir = os.path.abspath(os.path.expanduser(cfg.get("save_dir", ".") or "."))
        for path in backup.collect_saved_files(save_dir):
            sources.append(path)
        for raw in (cfg.get("helm_dir", ""), cfg.get("diagram_dir", "")):
            if not raw:
                continue
            path = os.path.abspath(os.path.expanduser(raw))
            if not os.path.exists(path):
                continue
            if path in sources:
                continue
            sources.append(path)
        return sources

    def open_backups(self):
        directory = os.path.expanduser(self.config.get("backup_dir", "backups") or "backups")
        self.backups_state = {
            "dir": os.path.abspath(directory),
            "backups": backup.list_backups(directory),
            "sel": 0, "error": None, "confirm": None,
        }
        self.screen = SCREEN_BACKUPS
        self.modal = None

    def _backup_extra_files(self):
        extra = {}
        docs = self.all_docs()
        if docs:
            try:
                text, _ = emit.render_docs(docs, self.comments)
                extra["current/manifest.yaml"] = text
            except Exception:
                pass
        return extra

    def create_backup_now(self):
        res = backup.create_backup(
            self.config.get("backup_dir", "backups"),
            sources=self._backup_sources(),
            extra_files=self._backup_extra_files(),
            meta={"context": self.context_label()},
        )
        if res.get("ok"):
            self.open_backups()
            self.say(f"✓ backup created: {res['path']} ({len(res.get('files') or [])} file(s))")
            return res
        if self.backups_state is None:
            self.open_backups()
        self.backups_state["error"] = res.get("error")
        self.say(f"backup failed: {res.get('error')}")
        return res

    def backups_key(self, key):
        st = self.backups_state
        if st is None:
            self.screen = SCREEN_MENU
            return
        items = st.get("backups") or []
        n = max(len(items), 1)
        if key == "f":
            self.toggle_wide()
            return
        if key in (ESC, "q"):
            self._menu_back("backups")
            return
        if key == "r":
            self.open_backups()
            self.say("backups reloaded")
            return
        if key == "b":
            self.create_backup_now()
            return
        if key in (UP, DOWN, PAGEUP, PAGEDOWN):
            step = 10 if key in (PAGEUP, PAGEDOWN) else 1
            delta = -step if key in (UP, PAGEUP) else step
            st["sel"] = max(0, min(n - 1, st.get("sel", 0) + delta))
            return
        if not items:
            if key in ("x", "R", "d"):
                self.say("no backups yet — press b to create one")
            return
        row = items[min(st.get("sel", 0), len(items) - 1)]
        if key == "t":
            res = backup.test_restore(row["path"])
            ok = res.get("ok")
            lines = [f"archive: {row['path']}",
                     f"files: {res.get('files', 0)}  bytes: {res.get('bytes', 0)}",
                     f"temporary restore folder: {res.get('path', '')}"]
            for w in res.get("warnings") or []:
                lines.append("warning: " + w)
            if res.get("error"):
                lines.append("error: " + res["error"])
            self._finish_done({
                "title": "✓ Restore test passed (temporary folder)" if ok
                         else "✗ Restore test failed",
                "path": row["path"], "output": "\n".join(lines),
                "ok": bool(ok), "action": "restore-test",
            }, SCREEN_BACKUPS)
            return
        if key in ("x", "R"):
            dest = os.path.join(st.get("dir"), "restore-" + time.strftime("%Y%m%d-%H%M%S"))
            if os.path.exists(dest):
                dest += f"-{int(time.time() * 1000) % 1000}"
            res = backup.restore_backup(row["path"], dest)
            if res.get("ok"):
                self.say(f"restored {res.get('files')} file(s) to {res.get('path')}")
            else:
                self.say(f"restore failed: {res.get('error')}")
            return
        if key == "d":
            if st.get("confirm") != row["path"]:
                st["confirm"] = row["path"]
                self.say(f"press d again to delete backup {row['name']}")
                return
            try:
                os.remove(row["path"])
            except OSError as exc:
                st["error"] = str(exc)
                return
            self.open_backups()
            self.say(f"deleted backup {row['name']}")

    # ---- deployment diagram

    def open_diagram(self, back=None):
        if back is None:
            back = (self.diagram_back if self.screen == SCREEN_DIAGRAM
                    else self.screen)
        model = diagram.build_model(self.all_docs(), context=self.context_label())
        self.diagram_state = {
            "model": model, "view": "boxes", "scroll": 0, "saved": None,
        }
        self.diagram_back = back or SCREEN_MENU
        self.screen = SCREEN_DIAGRAM
        self.modal = None

    def save_diagram_now(self):
        st = self.diagram_state
        if st is None:
            return None
        directory = os.path.expanduser(self.config.get("diagram_dir", "diagrams") or "diagrams")
        try:
            res = diagram.save_diagram(st.get("model") or {"namespaces": []},
                                       directory, context=self.context_label())
        except OSError as exc:
            self.say(f"could not save diagram: {exc}")
            return None
        st["saved"] = res
        self.say(f"saved diagram PNG {res['png']} and Mermaid {res['mmd']}")
        return res

    def diagram_key(self, key):
        st = self.diagram_state
        if st is None:
            self.screen = SCREEN_MENU
            return
        if key == "f":
            self.toggle_wide()
            return
        if key in (ESC, "q"):
            back = self.diagram_back or SCREEN_MENU
            self.screen = back
            if back == SCREEN_MENU:
                self._menu_back("diagram")
            elif back == SCREEN_HELM:
                self.helm_mode = True
            return
        if key == "m":
            st["view"] = "mermaid" if st.get("view") == "boxes" else "boxes"
            st["scroll"] = 0
            return
        if key == "p":
            self.save_diagram_now()
            return
        if key in (UP, DOWN, PAGEUP, PAGEDOWN):
            step = 10 if key in (PAGEUP, PAGEDOWN) else 1
            delta = -step if key in (UP, PAGEUP) else step
            st["scroll"] = max(0, st.get("scroll", 0) + delta)

    # ---- image puller

    @staticmethod
    def _cfg_list(value):
        if isinstance(value, (list, tuple)):
            return [str(x).strip() for x in value if str(x).strip()]
        if isinstance(value, str):
            return [x.strip() for x in value.replace("\n", ",").split(",") if x.strip()]
        return []

    def open_image_puller(self):
        cfg = config_mod.load_safe()
        self.config = cfg
        images = self._cfg_list(cfg.get("image_pull_images"))
        mirrors = self._cfg_list(cfg.get("image_mirrors"))
        self.images_state = {
            "images": images,
            "mirrors": mirrors,
            "namespace": cfg.get("image_namespace") or "k8s.io",
            "source_registry": cfg.get("image_source_registry") or "registry.k8s.io",
            "credentials": self._cfg_list(cfg.get("image_registry_credentials")),
            "nodes": self._cfg_list(cfg.get("image_pull_nodes")),
            "pin_digest": bool(cfg.get("image_pin_digest")),
            "entries": [], "sel": 0, "confirm": None, "script": "",
            "ssh_script": "", "status": None, "status_error": None,
        }
        self._rebuild_image_plan()
        self.screen = SCREEN_IMAGES
        self.modal = None

    def _rebuild_image_plan(self):
        st = self.images_state
        if st is None:
            return
        entries = imagepull.build_plan(
            st.get("images") or [], st.get("mirrors") or [],
            namespace=st.get("namespace") or "k8s.io",
            default_registry=st.get("source_registry") or "registry.k8s.io")
        for entry in entries:
            entry["pin_digest"] = bool(st.get("pin_digest"))
        st["entries"] = entries
        if entries:
            st["sel"] = max(0, min(st.get("sel", 0), len(entries) - 1))
        else:
            st["sel"] = 0
        self._refresh_image_scripts(st)
        st["status"] = None
        st["status_error"] = None
        st["confirm"] = None

    def _refresh_image_scripts(self, st):
        st["script"] = imagepull.script(
            st.get("entries") or [], st.get("namespace") or "k8s.io",
            st.get("mirrors") or [], st.get("credentials") or [])
        st["ssh_script"] = imagepull.ssh_script(
            st.get("nodes") or [], st.get("entries") or [],
            st.get("namespace") or "k8s.io", st.get("mirrors") or [],
            st.get("credentials") or [])

    def _persist_image_config(self):
        st = self.images_state
        if st is None:
            return
        try:
            cfg = config_mod.set_values({
                "image_pull_images": list(st.get("images") or []),
                "image_mirrors": list(st.get("mirrors") or []),
                "image_registry_credentials": list(st.get("credentials") or []),
                "image_pull_nodes": list(st.get("nodes") or []),
                "image_pin_digest": bool(st.get("pin_digest")),
            })
            self.config = cfg
        except OSError as exc:
            self.say(f"could not save config: {exc}")

    def open_image_add_prompt(self):
        m = TextModal(
            title="Add image to pull",
            desc=["Enter an image reference. Short names use image_source_registry.",
                  "Examples: metrics-server/metrics-server:v0.7.2",
                  "          registry.k8s.io/pause:3.10"],
            info=f"source registry: {(self.images_state or {}).get('source_registry', 'registry.k8s.io')}"
                 " · Enter: add · Esc: cancel",
            input="", cursor=0, edit=EditKind("text"), path=[],
            error=None, cel=False, snippet=0, multiline=False,
        )
        m.image_add = True
        self.modal = m

    def _commit_image_add(self):
        m = self.modal
        st = self.images_state
        if m is None or st is None:
            return
        raw = (m.input or "").strip()
        try:
            info = imagepull.parse_ref(
                raw, st.get("source_registry") or "registry.k8s.io")
        except ValueError as exc:
            m.error = str(exc)
            return
        target = info["target"]
        images = list(st.get("images") or [])
        if target in images:
            self.modal = None
            self.say(f"{target} is already in the list")
            return
        images.append(target)
        st["images"] = images
        self.modal = None
        self._persist_image_config()
        self._rebuild_image_plan()
        cands = imagepull.mirror_candidates(
            target, st.get("mirrors") or [],
            st.get("source_registry") or "registry.k8s.io")
        self.say(f"added {target} — {len(cands)} mirror candidate(s)")

    def open_image_mirrors_prompt(self):
        st = self.images_state or {}
        current = ", ".join(st.get("mirrors") or [])
        m = TextModal(
            title="Image pull mirrors",
            desc=["Enter mirror registries/repositories separated by commas or new lines.",
                  "They are saved to image_mirrors in config.toml and tried in order.",
                  "For registry.k8s.io images both the full path and the flat name are tried."],
            info="Enter: save mirrors · Esc: cancel",
            input=current, cursor=len(current), edit=EditKind("text"),
            path=[], error=None, cel=False, snippet=0, multiline=False,
        )
        m.image_mirrors = True
        self.modal = m

    def _commit_image_mirrors(self):
        m = self.modal
        st = self.images_state
        if m is None or st is None:
            return
        mirrors = self._cfg_list(m.input)
        if not mirrors:
            m.error = "give at least one mirror registry"
            return
        st["mirrors"] = mirrors
        self.modal = None
        self._persist_image_config()
        self._rebuild_image_plan()
        self.say(f"{len(mirrors)} mirror(s) saved: " + ", ".join(mirrors))

    def open_image_credentials_prompt(self):
        st = self.images_state or {}
        current = ", ".join(st.get("credentials") or [])
        m = TextModal(
            title="Image registry credentials",
            desc=["Enter mirror logins as registry=user:password, separated by commas.",
                  "Passwords stay in config.toml and are passed to ctr with --user.",
                  "Example: registry.aliyuncs.com=alice:secret"],
            info="Enter: save credentials · Esc: cancel",
            input=current, cursor=len(current), edit=EditKind("text"),
            path=[], error=None, cel=False, snippet=0, multiline=False,
        )
        m.image_credentials = True
        self.modal = m

    def _commit_image_credentials(self):
        m = self.modal
        st = self.images_state
        if m is None or st is None:
            return
        entries = [x.strip() for x in (m.input or "").replace("\n", ",").split(",")
                   if x.strip()]
        for item in entries:
            if "=" not in item or not item.split("=", 1)[0].strip():
                m.error = "use registry=user:password"
                return
        st["credentials"] = entries
        self.modal = None
        self._persist_image_config()
        self._rebuild_image_plan()
        shown = imagepull.redact_credentials(entries)
        self.say("credentials saved: " + (", ".join(shown) if shown else "none"))

    def open_image_nodes_prompt(self):
        st = self.images_state or {}
        current = ", ".join(st.get("nodes") or [])
        m = TextModal(
            title="Image pull nodes (SSH)",
            desc=["Enter node names or user@host entries separated by commas.",
                  "They are saved to image_pull_nodes in config.toml.",
                  "Press S to run the pull script on every node over SSH."],
            info="Enter: save nodes · Esc: cancel",
            input=current, cursor=len(current), edit=EditKind("text"),
            path=[], error=None, cel=False, snippet=0, multiline=False,
        )
        m.image_nodes = True
        self.modal = m

    def _commit_image_nodes(self):
        m = self.modal
        st = self.images_state
        if m is None or st is None:
            return
        nodes = [x.strip() for x in (m.input or "").replace("\n", ",").split(",")
                 if x.strip()]
        st["nodes"] = nodes
        self.modal = None
        self._persist_image_config()
        self._rebuild_image_plan()
        self.say("pull nodes saved: " + (", ".join(nodes) if nodes else "none"))

    def refresh_image_status(self):
        st = self.images_state
        if st is None:
            return
        ns = st.get("namespace") or "k8s.io"
        res = cluster._run("ctr", ["-n", ns, "images", "ls"], timeout=20)
        if not res.ok:
            st["status"] = None
            st["status_error"] = res.err or "could not list local images with ctr"
            self.say("status check failed: " + st["status_error"][:100])
            return
        refs, digests = imagepull.parse_ctr_images_with_digests(res.out)
        if not refs:
            refs = imagepull.parse_ctr_images(res.out)
        st["status"] = imagepull.status_report(st.get("entries") or [], refs, digests)
        st["status_error"] = None
        # Attach digests to entries so digest pinning commands can be generated.
        for entry, row in zip(st.get("entries") or [], st["status"]["rows"]):
            entry["digest"] = row.get("digest") or ""
            entry["pin_digest"] = bool(st.get("pin_digest") and entry["digest"])
        self._refresh_image_scripts(st)
        rep = st["status"]
        self.say(f"pull status: {rep['present']} of {rep['total']} images present on this node")

    def _image_run_ssh(self):
        st = self.images_state
        if st is None:
            return
        if not (st.get("nodes") or []):
            self.say("set nodes first with N")
            return
        script = st.get("ssh_script") or ""
        if self.run_shell is None:
            self.say("no shell here — press C to copy the SSH pull script")
            return
        import tempfile
        try:
            fd, path = tempfile.mkstemp(prefix="crdforge-pull-ssh-", suffix=".sh")
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(script)
        except OSError as exc:
            self.say(f"could not write SSH pull script: {exc}")
            return
        self.say("running pulls over SSH — output appears in the terminal")
        self.run_shell(f"bash {shlex.quote(path)}")
        self.needs_clear = True
        self.say("SSH pulls finished — press t to check status on this node")

    def _image_run_script(self, entries, label):
        st = self.images_state
        if st is None or not entries:
            self.say("nothing to pull")
            return
        script = imagepull.script(entries, st.get("namespace") or "k8s.io",
                                  st.get("mirrors") or [],
                                  st.get("credentials") or [])
        if self.run_shell is None:
            self.say("no shell here — press c to copy the pull script")
            return
        import tempfile
        try:
            fd, path = tempfile.mkstemp(prefix="crdforge-pull-", suffix=".sh")
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(script)
        except OSError as exc:
            self.say(f"could not write pull script: {exc}")
            return
        self.say(f"running {label} pulls — output appears in the terminal")
        self.run_shell(f"bash {shlex.quote(path)}")
        self.needs_clear = True
        self.say(f"{label} pulls finished — press r to reload the plan")

    def images_key(self, key):
        st = self.images_state
        if st is None:
            self.screen = SCREEN_MENU
            return
        if self.modal is not None:
            self._handle_modal_key(key)
            return
        entries = st.get("entries") or []
        n = max(len(entries), 1)
        if key == "f":
            self.toggle_wide()
            return
        if key in (ESC, "q"):
            self._menu_back(("imagepull",))
            return
        if key == "a":
            self.open_image_add_prompt()
            return
        if key == "m":
            self.open_image_mirrors_prompt()
            return
        if key == "L":
            self.open_image_credentials_prompt()
            return
        if key == "N":
            self.open_image_nodes_prompt()
            return
        if key == "t":
            self.refresh_image_status()
            return
        if key == "g":
            st["pin_digest"] = not bool(st.get("pin_digest"))
            for entry in entries:
                entry["pin_digest"] = bool(st["pin_digest"] and entry.get("digest"))
            self._persist_image_config()
            self._refresh_image_scripts(st)
            self.say("digest pinning: " + ("on" if st["pin_digest"] else "off"))
            return
        if key == "S":
            self._image_run_ssh()
            return
        if key == "C":
            from .kubectl import copy_to_clipboard
            ok, err = copy_to_clipboard(st.get("ssh_script") or "")
            self.say("✓ copied the SSH pull script" if ok else f"copy failed: {err}")
            return
        if key == "r":
            self.open_image_puller()
            self.say("image puller reloaded from config")
            return
        if key == "c":
            from .kubectl import copy_to_clipboard
            ok, err = copy_to_clipboard(st.get("script") or "")
            if ok:
                self.say("✓ copied the pull script — run it on a node with bash")
            else:
                self.say(f"copy failed: {err}")
            return
        if key == "y":
            from .kubectl import copy_to_clipboard
            if not entries:
                return
            entry = entries[min(st.get("sel", 0), len(entries) - 1)]
            lines = [f"# {entry.get('target')}"]
            for _action, cmd in imagepull.entry_commands(
                    entry, st.get("namespace") or "k8s.io",
                    st.get("credentials") or []):
                lines.append(cmd)
            ok, err = copy_to_clipboard("\n".join(lines) + "\n")
            if ok:
                self.say("✓ copied commands for the selected image")
            else:
                self.say(f"copy failed: {err}")
            return
        if key == "P":
            self._image_run_script(entries, "all")
            return
        if key == "p":
            if entries:
                entry = entries[min(st.get("sel", 0), len(entries) - 1)]
                self._image_run_script([entry], "selected")
            return
        if key == "d":
            if not entries:
                return
            idx = min(st.get("sel", 0), len(entries) - 1)
            target = entries[idx].get("target") or entries[idx].get("input")
            if st.get("confirm") != target:
                st["confirm"] = target
                self.say(f"press d again to delete {target}")
                return
            images = list(st.get("images") or [])
            ref = entries[idx].get("input")
            removed = False
            for candidate in (ref, target):
                if candidate in images:
                    images.remove(candidate)
                    removed = True
                    break
            if not removed and idx < len(images):
                images.pop(idx)
            st["images"] = images
            st["confirm"] = None
            self._persist_image_config()
            self._rebuild_image_plan()
            self.say(f"removed {target}")
            return
        if key in (UP, DOWN, PAGEUP, PAGEDOWN):
            step = 10 if key in (PAGEUP, PAGEDOWN) else 1
            delta = -step if key in (UP, PAGEUP) else step
            st["confirm"] = None
            st["sel"] = max(0, min(n - 1, st.get("sel", 0) + delta))

    # ---- security, node health, ingress, storage, RBAC, helm diff

    def open_security(self, mode="cluster", back=None):
        if mode == "manifest":
            report = security.scan_manifest(self.all_docs())
        else:
            if self.contexts_info is None:
                self.refresh_contexts()
            report = security.scan_cluster(self.kube_context or None)
        self.security_state = {
            "mode": mode, "report": report, "scroll": 0,
            "back": back or SCREEN_MENU,
        }
        self.screen = SCREEN_SECURITY
        self.modal = None

    def security_key(self, key):
        st = self.security_state or {}
        if key in (ESC, "q"):
            back = st.get("back") or SCREEN_MENU
            if back in (SCREEN_BROWSER, SCREEN_GENERATE):
                self.screen = back
            else:
                self._menu_back(("security",))
            return
        if key == "f":
            self.toggle_wide()
            return
        if key == "r":
            self.open_security(st.get("mode") or "cluster", st.get("back"))
            self.say("security check refreshed")
            return
        if key == "m":
            mode = "manifest" if st.get("mode") == "cluster" else "cluster"
            self.open_security(mode, st.get("back"))
            return
        if key in ("e", "H"):
            self.export_security_report("html" if key == "H" else "md")
            return
        if key == UP:
            st["scroll"] = max(0, st.get("scroll", 0) - 1)
        elif key == DOWN:
            st["scroll"] = st.get("scroll", 0) + 1
        elif key == PAGEUP:
            st["scroll"] = max(0, st.get("scroll", 0) - 10)
        elif key == PAGEDOWN:
            st["scroll"] = st.get("scroll", 0) + 10

    def open_nodes(self, keep_sel=False):
        if self.contexts_info is None:
            self.refresh_contexts()
        old = (self.nodes_state or {}).get("sel", 0) if keep_sel else 0
        data = cluster.node_health(self.kube_context or None)
        n = max(len(data.get("nodes") or []), 1)
        self.nodes_state = {"data": data, "sel": min(old, n - 1),
                            "confirm": None, "result": None}
        self.screen = SCREEN_NODES
        self.modal = None

    def nodes_key(self, key):
        st = self.nodes_state or {}
        nodes = (st.get("data") or {}).get("nodes") or []
        n = max(len(nodes), 1)
        st["sel"] = min(st.get("sel", 0), n - 1)
        if key in (ESC, "q"):
            self._menu_back(("nodes",))
            return
        if key == "f":
            self.toggle_wide()
            return
        if key == "r":
            self.open_nodes(keep_sel=True)
            self.say("node health refreshed")
            return
        if key == UP:
            st["sel"] = (st.get("sel", 0) + n - 1) % n
            st["confirm"] = None
            return
        if key == DOWN:
            st["sel"] = (st.get("sel", 0) + 1) % n
            st["confirm"] = None
            return
        if not nodes:
            return
        node = nodes[st["sel"]]
        name = node.get("name") or ""
        if key == "c":
            unsched = not node.get("unschedulable")
            res = cluster.cordon_node(self.kube_context or None, name, unsched)
            if res.ok:
                st["result"] = ("cordoned " if unsched else "uncordoned ") + name
                self.say(st["result"])
                self.open_nodes(keep_sel=True)
            else:
                st["result"] = res.err or res.out or "cordon failed"
                self.say(st["result"])
            return
        if key == "D":
            if st.get("confirm") != name:
                st["confirm"] = name
                self.say(f"press D again to drain {name}")
                return
            st["confirm"] = None
            res = cluster.drain_node(self.kube_context or None, name)
            st["result"] = (res.out or res.err or ("drained " if res.ok else "drain failed"))[:400]
            self.say(f"drained {name}" if res.ok else f"drain failed: {res.err[:120]}")
            self.open_nodes(keep_sel=True)
            self.nodes_state["result"] = st["result"]
            return

    def open_ingress(self):
        if self.contexts_info is None:
            self.refresh_contexts()
        data = cluster.ingress_certificates(self.kube_context or None)
        self.ingress_state = {"data": data, "scroll": 0}
        self.screen = SCREEN_INGRESS
        self.modal = None

    def ingress_key(self, key):
        st = self.ingress_state or {}
        if key in (ESC, "q"):
            self._menu_back(("ingress",))
            return
        if key == "f":
            self.toggle_wide()
            return
        if key == "r":
            self.open_ingress()
            self.say("ingress and certificate data refreshed")
            return
        if key == UP:
            st["scroll"] = max(0, st.get("scroll", 0) - 1)
        elif key == DOWN:
            st["scroll"] = st.get("scroll", 0) + 1
        elif key == PAGEUP:
            st["scroll"] = max(0, st.get("scroll", 0) - 10)
        elif key == PAGEDOWN:
            st["scroll"] = st.get("scroll", 0) + 10

    def open_storage(self):
        if self.contexts_info is None:
            self.refresh_contexts()
        data = cluster.storage_overview(self.kube_context or None)
        self.storage_state = {"data": data, "scroll": 0}
        self.screen = SCREEN_STORAGE
        self.modal = None

    def storage_key(self, key):
        st = self.storage_state or {}
        if key in (ESC, "q"):
            self._menu_back(("storage",))
            return
        if key == "f":
            self.toggle_wide()
            return
        if key == "r":
            self.open_storage()
            self.say("storage data refreshed")
            return
        if key == UP:
            st["scroll"] = max(0, st.get("scroll", 0) - 1)
        elif key == DOWN:
            st["scroll"] = st.get("scroll", 0) + 1
        elif key == PAGEUP:
            st["scroll"] = max(0, st.get("scroll", 0) - 10)
        elif key == PAGEDOWN:
            st["scroll"] = st.get("scroll", 0) + 10

    def open_rbac(self):
        if self.contexts_info is None:
            self.refresh_contexts()
        data = cluster.rbac_overview(self.kube_context or None)
        self.rbac_state = {"data": data, "scroll": 0}
        self.screen = SCREEN_RBAC
        self.modal = None

    def rbac_key(self, key):
        st = self.rbac_state or {}
        if self.modal is not None:
            self._handle_modal_key(key)
            return
        if key in (ESC, "q"):
            self._menu_back(("rbac",))
            return
        if key == "f":
            self.toggle_wide()
            return
        if key == "r":
            self.open_rbac()
            self.say("RBAC data refreshed")
            return
        if key == "i":
            m = TextModal(
                title="RBAC can-i check",
                desc=["Check if the current user may do an action.",
                      "Format: verb resource [name] [-n namespace] [--as user]",
                      "Examples: get pods · create deployments.apps web -n prod",
                      "delete secrets -n default · patch pods/log --subresource=log"],
                info=f"context: {self.context_label()} · Enter: check · Esc: cancel",
                input="", cursor=0, edit=EditKind("text"), path=[],
                error=None, cel=False, snippet=0, multiline=False,
            )
            m.cani_prompt = True
            self.modal = m
            return
        if key == UP:
            st["scroll"] = max(0, st.get("scroll", 0) - 1)
        elif key == DOWN:
            st["scroll"] = st.get("scroll", 0) + 1
        elif key == PAGEUP:
            st["scroll"] = max(0, st.get("scroll", 0) - 10)
        elif key == PAGEDOWN:
            st["scroll"] = st.get("scroll", 0) + 10

    def _commit_cani_prompt(self):
        m = self.modal
        if m is None:
            return
        text = (m.input or "").strip()
        try:
            req = cluster.parse_cani_request(text)
        except ValueError as exc:
            m.error = str(exc)
            return
        res = cluster.can_i(self.kube_context or None, req)
        allowed = cluster.can_i_allowed(res)
        raw = "\n".join(x for x in ((res.out or "").strip(), (res.err or "").strip()) if x)
        parts = [f"request: {text}"]
        if raw:
            parts.append(raw)
        if allowed is True:
            title = f"✓ Allowed: {req['verb']} {req['resource']}"
            parts.append("The current user may do this action.")
        elif allowed is False:
            title = f"✗ Not allowed: {req['verb']} {req['resource']}"
            parts.append("The current user lacks permission. Check RoleBindings and ClusterRoleBindings, or ask a cluster admin.")
        else:
            title = "Can-i check result"
            if not raw:
                parts.append("kubectl returned no output. Check that kubectl works and the context is reachable.")
        self.modal = None
        self._finish_done({
            "title": title, "path": "", "output": "\n".join(parts),
            "ok": allowed is not False, "action": "cani",
        }, SCREEN_RBAC)

    # ---- local change log, finalizer manager, wait for ready

    def open_changelog(self):
        try:
            entries = changelog.load()
        except Exception as exc:  # pragma: no cover - defensive
            entries = []
        self.changelog_state = {"entries": entries, "sel": 0,
                                "expanded": set(), "confirm": None,
                                "error": None}
        self.screen = SCREEN_CHANGELOG
        self.modal = None

    def changelog_key(self, key):
        st = self.changelog_state or {}
        entries = st.get("entries") or []
        n = max(len(entries), 1)
        st["sel"] = min(st.get("sel", 0), n - 1)
        if key == "f":
            self.toggle_wide()
            return
        if key in (ESC, "q"):
            self._menu_back(("changelog",))
            return
        if key == "r":
            old = st.get("sel", 0)
            self.open_changelog()
            self.changelog_state["sel"] = min(old, max(len(self.changelog_state["entries"]) - 1, 0))
            self.say("change log reloaded")
            return
        if key == UP:
            st["sel"] = (st.get("sel", 0) + n - 1) % n
            st["confirm"] = None
            return
        if key == DOWN:
            st["sel"] = (st.get("sel", 0) + 1) % n
            st["confirm"] = None
            return
        if key == PAGEUP:
            st["sel"] = max(0, st.get("sel", 0) - 10)
            st["confirm"] = None
            return
        if key == PAGEDOWN:
            st["sel"] = min(n - 1, st.get("sel", 0) + 10)
            st["confirm"] = None
            return
        if not entries:
            return
        if key in (ENTER, "v"):
            if st["sel"] in st["expanded"]:
                st["expanded"].discard(st["sel"])
            else:
                st["expanded"].add(st["sel"])
            return
        if key == "d":
            idx = st["sel"]
            if st.get("confirm") != ("del", idx):
                st["confirm"] = ("del", idx)
                self.say("press d again to delete this change log entry")
                return
            st["confirm"] = None
            changelog.remove(idx)
            old = min(idx, max(len(changelog.load()) - 1, 0))
            self.open_changelog()
            self.changelog_state["sel"] = old
            self.say("deleted change log entry")
            return
        if key == "x":
            if st.get("confirm") != ("clear",):
                st["confirm"] = ("clear",)
                self.say("press x again to clear the whole change log")
                return
            st["confirm"] = None
            changelog.clear()
            self.open_changelog()
            self.say("change log cleared")

    def open_finalizers(self, kind=None, keep_sel=False):
        if self.contexts_info is None:
            self.refresh_contexts()
        old = (self.finalizers_state or {}).get("sel", 0) if keep_sel else 0
        if not kind:
            if self.screen != SCREEN_FINALIZERS or self.finalizers_state is None:
                self.finalizers_state = {"kind": "", "rows": [], "sel": 0,
                                         "confirm": None, "error": None,
                                         "result": None}
            m = TextModal(
                title="Finalizers — resource kind",
                desc=["Type a resource kind to list objects that have finalizers.",
                      "Examples: volumes.longhorn.io · pvc · secrets · deployments",
                      "Press k on the list to change the kind."],
                info=f"context: {self.context_label()} · Enter: list · Esc: cancel",
                input="", cursor=0, edit=EditKind("text"), path=[],
                error=None, cel=False, snippet=0, multiline=False,
            )
            m.finalizer_kind_prompt = True
            self.screen = SCREEN_FINALIZERS
            self.modal = m
            return
        res = cluster.list_finalizers(self.kube_context or None, kind)
        rows = res.get("rows") or []
        self.finalizers_state = {
            "kind": kind, "rows": rows,
            "sel": min(old, max(len(rows) - 1, 0)),
            "confirm": None, "error": res.get("error"),
            "result": (self.finalizers_state or {}).get("result") if keep_sel else None,
        }
        self.screen = SCREEN_FINALIZERS
        self.modal = None

    def _commit_finalizer_kind(self):
        m = self.modal
        if m is None:
            return
        kind = (m.input or "").strip()
        if not kind:
            m.error = "enter a resource kind, e.g. pvc or volumes.longhorn.io"
            return
        self.open_finalizers(kind)

    def finalizers_key(self, key):
        st = self.finalizers_state or {}
        if self.modal is not None:
            self._handle_modal_key(key)
            return
        rows = st.get("rows") or []
        n = max(len(rows), 1)
        st["sel"] = min(st.get("sel", 0), n - 1)
        if key == "f":
            self.toggle_wide()
            return
        if key in (ESC, "q"):
            self._menu_back(("finalizers",))
            return
        if key == "k":
            self.open_finalizers()
            return
        if key == "r":
            kind = st.get("kind")
            if kind:
                self.open_finalizers(kind, keep_sel=True)
                self.say("finalizer list refreshed")
            else:
                self.open_finalizers()
            return
        if key == UP:
            st["sel"] = (st.get("sel", 0) + n - 1) % n
            st["confirm"] = None
            return
        if key == DOWN:
            st["sel"] = (st.get("sel", 0) + 1) % n
            st["confirm"] = None
            return
        if not rows:
            return
        row = rows[st["sel"]]
        ident = f"{row.get('namespace')}/{row.get('name')}"
        if key == "d":
            if st.get("confirm") != ident:
                st["confirm"] = ident
                count = len(row.get("finalizers") or [])
                self.say(f"press d again to remove {count} finalizer(s) from {ident}")
                return
            st["confirm"] = None
            kind = st.get("kind") or row.get("kind") or ""
            res = cluster.remove_finalizers(self.kube_context or None, kind,
                                            row.get("name") or "",
                                            row.get("namespace") or "", [])
            if res.ok:
                st["result"] = f"removed finalizers from {ident}"
                self.say(st["result"])
                self.open_finalizers(kind, keep_sel=True)
            else:
                st["result"] = (res.err or res.out or "patch failed").strip()[:200]
                self.say(f"finalizer removal failed: {st['result'][:120]}")

    def open_wait_ready(self, path=None, back=SCREEN_DONE, refs=None, auto=False):
        refs = refs if refs is not None else applyops.parse_resources_file(path or "")
        if not refs:
            self.say("no named resources in the manifest to wait for")
            return
        if self.contexts_info is None:
            self.refresh_contexts()
        try:
            timeout = int(self.config.get("wait_timeout", 60) or 60)
        except (TypeError, ValueError):
            timeout = 60
        ctx = self.kube_context or None
        if auto:
            result = cluster.wait_ready(ctx, refs, timeout=timeout)
        else:
            result = cluster.check_ready(ctx, refs)
            result.setdefault("timed_out", False)
            result.setdefault("checks", 1)
            result.setdefault("elapsed", 0.0)
        status = ("ready" if result.get("ok") else
                  ("timeout" if result.get("timed_out") else "not ready"))
        self.wait_state = {
            "path": path or "", "refs": refs, "result": result,
            "status": status, "back": back, "timeout": timeout, "scroll": 0,
        }
        self.screen = SCREEN_WAITREADY
        self.modal = None

    def waitready_key(self, key):
        st = self.wait_state or {}
        if key == "f":
            self.toggle_wide()
            return
        if key in (ESC, "q"):
            self.screen = st.get("back") or SCREEN_DONE
            self.wait_state = None
            return
        refs = st.get("refs") or []
        ctx = self.kube_context or None
        if key == "r" and refs:
            res = cluster.check_ready(ctx, refs)
            res.setdefault("timed_out", False)
            res.setdefault("checks", 1)
            res.setdefault("elapsed", 0.0)
            st["result"] = res
            st["status"] = "ready" if res.get("ok") else "not ready"
            self.say("readiness refreshed")
            return
        if key == "w" and refs:
            timeout = int(st.get("timeout") or 60)
            res = cluster.wait_ready(ctx, refs, timeout=timeout)
            st["result"] = res
            st["status"] = ("ready" if res.get("ok") else
                            ("timeout" if res.get("timed_out") else "not ready"))
            if not res.get("ok"):
                services.notify(f"Wait for ready failed: {st.get('path') or ''}",
                                f"status: {st['status']}", config=self.config)
            self.say("all resources are Ready" if res.get("ok") else "wait ended — not all resources are Ready")
            return
        if key == UP:
            st["scroll"] = max(0, st.get("scroll", 0) - 1)
        elif key == DOWN:
            st["scroll"] = st.get("scroll", 0) + 1
        elif key == PAGEUP:
            st["scroll"] = max(0, st.get("scroll", 0) - 10)
        elif key == PAGEDOWN:
            st["scroll"] = st.get("scroll", 0) + 10

    def open_helm_ops(self):
        release = str(self.helm_release.get("Name") or "my-release")
        namespace = str(self.helm_release.get("Namespace") or
                        self.config.get("helm_namespace") or "default")
        ctx = self.kube_context or None
        history = cluster.helm_history(ctx, release, namespace)
        live = cluster.helm_values(ctx, release, None, namespace)
        ops = {"release": release, "namespace": namespace,
               "history": history, "sel": 0, "confirm": None,
               "values_error": None, "diff": []}
        if live.ok:
            ops["diff"] = helmmod.values_diff(
                self.helm_values, live.out,
                "local values", f"live {release} ({namespace})")
        else:
            ops["values_error"] = live.err or "could not read live release values"
        self.helm_ops = ops
        self.screen = SCREEN_HELMDIFF
        self.modal = None

    def helmdiff_key(self, key):
        ops = self.helm_ops or {}
        revs = (ops.get("history") or {}).get("revisions") or []
        n = max(len(revs), 1)
        ops["sel"] = min(ops.get("sel", 0), n - 1)
        if key in (ESC, "q"):
            self.screen = SCREEN_HELM
            self.helm_mode = True
            return
        if key == "f":
            self.toggle_wide()
            return
        if key == "r":
            self.open_helm_ops()
            self.say("Helm history and values refreshed")
            return
        if key == UP:
            ops["sel"] = (ops.get("sel", 0) + n - 1) % n
            ops["confirm"] = None
        elif key == DOWN:
            ops["sel"] = (ops.get("sel", 0) + 1) % n
            ops["confirm"] = None
        elif key == "B":
            if not revs:
                self.say("no Helm revisions available to roll back to")
                return
            rev = revs[ops.get("sel", 0)].get("revision")
            if ops.get("confirm") != rev:
                ops["confirm"] = rev
                self.say(f"press B again to roll back {ops.get('release')} to revision {rev}")
                return
            ops["confirm"] = None
            res = cluster.helm_rollback(self.kube_context or None,
                                       ops.get("release"), rev,
                                       ops.get("namespace") or "default")
            if res.ok:
                self.say(f"rolled back {ops.get('release')} to revision {rev}")
            else:
                self.say(f"rollback failed: {(res.err or res.out)[:120]}")
            self.open_helm_ops()

    # ---- apply plan, manifest versions, cluster diff, plugins, profiles, netpol

    def _versions_root(self):
        return manifestlib.versions_root_for_config(config_mod.config_path())

    def open_apply_plan(self):
        docs = self.all_docs()
        if not docs and self.gen:
            try:
                parsed = [d for d in yaml.safe_load_all(self.gen.preview or "") if isinstance(d, dict)]
            except yaml.YAMLError as exc:
                self.say(f"could not parse manifest for apply plan: {exc}")
                return
            docs = parsed
        ctx = self.kube_context or None

        def lookup(kind, name, ns):
            if not name:
                return None, None
            res = cluster.get_object(ctx, kind, name, ns or None)
            if res.ok:
                try:
                    return yaml.safe_load(res.out) or {}, None
                except yaml.YAMLError as exc:
                    return None, f"invalid live YAML: {exc}"
            msg = (res.err or res.out or "not found").strip()
            first = msg.splitlines()[0] if msg else "not found"
            if "not found" in msg.lower() or "NotFound" in msg:
                return None, None
            return None, first[:100]

        entries = plan.build_plan(docs, lookup)
        self.apply_plan_state = {
            "entries": entries, "lines": plan.plan_lines(entries),
            "scroll": 0, "path": self.gen.path_input if self.gen else "",
        }
        self.screen = SCREEN_APPLYPLAN
        self.modal = None

    def applyplan_key(self, key):
        st = self.apply_plan_state or {}
        if key in (ESC, "q"):
            self.screen = SCREEN_GENERATE
            return
        if key == "f":
            self.toggle_wide()
            return
        if key == "r":
            self.open_apply_plan()
            self.say("apply plan refreshed")
            return
        if key == UP:
            st["scroll"] = max(0, st.get("scroll", 0) - 1)
        elif key == DOWN:
            st["scroll"] = st.get("scroll", 0) + 1
        elif key == PAGEUP:
            st["scroll"] = max(0, st.get("scroll", 0) - 10)
        elif key == PAGEDOWN:
            st["scroll"] = st.get("scroll", 0) + 10

    def open_versions(self, path):
        versions = manifestlib.list_versions(path, self._versions_root())
        self.versions_state = {"path": path, "versions": versions, "sel": 0,
                               "confirm": None, "error": None}
        self.screen = SCREEN_VERSIONS
        self.modal = None

    def versions_key(self, key):
        st = self.versions_state or {}
        versions = st.get("versions") or []
        n = max(len(versions), 1)
        st["sel"] = min(st.get("sel", 0), n - 1)
        if key == "f":
            self.toggle_wide()
            return
        if key in (ESC, "q"):
            self.open_library()
            return
        if key == "r":
            self.open_versions(st.get("path"))
            self.say("versions reloaded")
            return
        if key == UP:
            st["sel"] = (st.get("sel", 0) + n - 1) % n
            return
        if key == DOWN:
            st["sel"] = (st.get("sel", 0) + 1) % n
            return
        if not versions:
            if key == ENTER:
                self.say("no saved versions for this manifest")
            return
        row = versions[st["sel"]]
        target = st.get("path") or ""
        if key == "d":
            if st.get("confirm") != row["path"]:
                st["confirm"] = row["path"]
                self.say("press d again to delete this version")
                return
            try:
                os.remove(row["path"])
            except OSError as exc:
                st["error"] = str(exc)
                return
            self.open_versions(target)
            self.say("deleted saved version")
            return
        st["confirm"] = None
        if key == ENTER:
            try:
                if os.path.isfile(target):
                    manifestlib.snapshot_file(target, self._versions_root())
            except OSError:
                pass
            ok, err = manifestlib.restore_version(row["path"], target)
            if ok:
                self.open_versions(target)
                self.say(f"restored {os.path.basename(target)} from saved version")
            else:
                st["error"] = err
                self.say(f"restore failed: {err}")

    def open_cluster_diff(self, path):
        try:
            with open(path, encoding="utf-8") as fh:
                text = fh.read()
        except OSError as exc:
            self.say(f"could not read {path}: {exc}")
            return
        try:
            docs = [d for d in yaml.safe_load_all(text) if isinstance(d, dict)]
        except yaml.YAMLError as exc:
            self.say(f"could not parse YAML: {exc}")
            return
        ctx = self.kube_context or None
        live_objects = {}

        def lookup(kind, name, ns):
            res = cluster.get_object(ctx, kind, name, ns or None)
            if res.ok:
                try:
                    obj = yaml.safe_load(res.out) or {}
                except yaml.YAMLError as exc:
                    return None, f"invalid live YAML: {exc}"
                live_objects[(kind, name, ns)] = obj
                return obj, None
            msg = (res.err or res.out or "not found").strip()
            if "not found" in msg.lower() or "NotFound" in msg:
                return None, None
            return None, (msg.splitlines()[0] if msg else "not found")[:100]

        entries = plan.build_plan(docs, lookup)
        self.clusterdiff_state = {
            "path": path, "entries": entries, "lines": plan.plan_lines(entries),
            "live": live_objects, "scroll": 0, "error": None,
        }
        self.screen = SCREEN_CLUSTERDIFF
        self.modal = None

    def clusterdiff_key(self, key):
        st = self.clusterdiff_state or {}
        if key == "f":
            self.toggle_wide()
            return
        if key in (ESC, "q"):
            self.open_library()
            return
        if key == "r":
            self.open_cluster_diff(st.get("path"))
            self.say("cluster diff refreshed")
            return
        if key == "a":
            path = st.get("path") or ""
            self._start_apply(path, SCREEN_LIBRARY)
            return
        if key == "i":
            live = list((st.get("live") or {}).values())
            if not live:
                self.say("no live objects to import")
                return
            path = st.get("path") or ""
            try:
                if os.path.isfile(path):
                    manifestlib.snapshot_file(path, self._versions_root())
                with open(path, "w", encoding="utf-8") as fh:
                    yaml.safe_dump_all(live, fh, sort_keys=False)
            except OSError as exc:
                self.say(f"could not write live object: {exc}")
                return
            self.open_cluster_diff(path)
            self.say(f"replaced {os.path.basename(path)} with the live object(s)")
            return
        if key == UP:
            st["scroll"] = max(0, st.get("scroll", 0) - 1)
        elif key == DOWN:
            st["scroll"] = st.get("scroll", 0) + 1
        elif key == PAGEUP:
            st["scroll"] = max(0, st.get("scroll", 0) - 10)
        elif key == PAGEDOWN:
            st["scroll"] = st.get("scroll", 0) + 10

    def _commit_resource_label(self):
        m = self.modal
        st = self.resource_state
        if m is None or st is None:
            return
        text = (m.input or "").strip()
        if "=" not in text:
            m.error = "use key=value"
            return
        lkey, lval = text.split("=", 1)
        lkey, lval = lkey.strip(), lval.strip()
        if not lkey or not lval:
            m.error = "use key=value"
            return
        kind = st.get("kind") or ""
        rows = st.get("rows") or []
        selected = st.setdefault("selected", set())
        targets = [s for s in selected if s[0] == kind]
        if not targets and rows:
            row = rows[min(st.get("sel", 0), len(rows) - 1)]
            targets = [(kind, row.get("namespace") or "", row.get("name") or "")]
        if not targets:
            m.error = "nothing selected"
            return
        done = 0
        for _k, sns, sname in sorted(targets):
            res = cluster.label_resource(self.kube_context or None, kind, sname,
                                         sns or None, lkey, lval)
            if res.ok:
                done += 1
        self.modal = None
        self._reload_resources()
        self.say(f"labelled {done}/{len(targets)} {kind} with {lkey}={lval}")

    # ---- plugins

    def open_plugins(self):
        directory = os.path.expanduser(self.config.get("plugin_dir", "plugins") or "plugins")
        res = plugins.load_plugins(directory)
        self.plugins_state = {"dir": directory, "actions": res["actions"],
                              "errors": res["errors"], "sel": 0}
        self.screen = SCREEN_PLUGINS
        self.modal = None

    def plugins_key(self, key):
        st = self.plugins_state or {}
        actions = st.get("actions") or []
        n = max(len(actions), 1)
        st["sel"] = min(st.get("sel", 0), n - 1)
        if key == "f":
            self.toggle_wide()
            return
        if key in (ESC, "q"):
            self._menu_back(("plugins",))
            return
        if key == "r":
            self.open_plugins()
            self.say("plugins reloaded")
            return
        if key == UP:
            st["sel"] = (st.get("sel", 0) + n - 1) % n
            return
        if key == DOWN:
            st["sel"] = (st.get("sel", 0) + 1) % n
            return
        if key == ENTER and actions:
            action = actions[st["sel"]]
            cmd = action.get("command") or ""
            if self.run_shell is not None:
                self.say(f"running plugin action: {action.get('name')}")
                self.run_shell(cmd)
                self.needs_clear = True
            else:
                from .kubectl import copy_to_clipboard
                ok, err = copy_to_clipboard(cmd + "\n")
                self.say("✓ copied plugin command" if ok else f"copy failed: {err}")

    # ---- profiles

    def open_profiles(self):
        directory = os.path.expanduser(self.config.get("profile_dir", "profiles") or "profiles")
        self.profiles_state = {
            "dir": directory, "profiles": profiles.list_profiles(directory),
            "sel": 0, "confirm": None, "error": None,
        }
        self.screen = SCREEN_PROFILES
        self.modal = None

    def profiles_key(self, key):
        st = self.profiles_state or {}
        items = st.get("profiles") or []
        n = max(len(items), 1)
        st["sel"] = min(st.get("sel", 0), n - 1)
        if self.modal is not None:
            self._handle_modal_key(key)
            return
        if key == "f":
            self.toggle_wide()
            return
        if key in (ESC, "q"):
            self._menu_back(("profiles",))
            return
        if key == "r":
            self.open_profiles()
            self.say("profiles reloaded")
            return
        if key == "s":
            m = TextModal(
                title="Save profile",
                desc=["Save the current config as a shareable profile file.",
                      "Enter a profile name. Example: prod-baseline"],
                info=f"folder: {st.get('dir')} · Enter: save · Esc: cancel",
                input="", cursor=0, edit=EditKind("text"), path=[],
                error=None, cel=False, snippet=0, multiline=False,
            )
            m.profile_save = True
            self.modal = m
            return
        if key == UP:
            st["sel"] = (st.get("sel", 0) + n - 1) % n
            st["confirm"] = None
            return
        if key == DOWN:
            st["sel"] = (st.get("sel", 0) + 1) % n
            st["confirm"] = None
            return
        if not items:
            return
        row = items[st["sel"]]
        if key == "d":
            if st.get("confirm") != row["path"]:
                st["confirm"] = row["path"]
                self.say(f"press d again to delete profile {row['name']}")
                return
            ok, err = profiles.delete_profile(row["path"])
            if ok:
                self.open_profiles()
                self.say(f"deleted profile {row['name']}")
            else:
                st["error"] = err
            return
        st["confirm"] = None
        if key == ENTER:
            res = profiles.apply_profile(row["path"])
            if not res["ok"]:
                st["error"] = res["error"]
                self.say(f"profile load failed: {res['error']}")
                return
            self.config = res.get("config") or config_mod.load_safe()
            self.line_numbers = bool(self.config.get("line_numbers", True))
            new_ctx = res["values"].get("kube_context")
            if isinstance(new_ctx, str):
                self.kube_context = new_ctx
                self.cluster_data = None
            self.comments = bool(self.config.get("comments", True))
            self.helm_dir = self.config.get("helm_dir", self.helm_dir)
            self.say(f"loaded profile {row['name']}")

    def _commit_profile_save(self):
        m = self.modal
        st = self.profiles_state
        if m is None or st is None:
            return
        name = (m.input or "").strip()
        if not name:
            m.error = "enter a profile name"
            return
        res = profiles.save_profile(st.get("dir"), name, self.config,
                                    context=self.kube_context or "")
        if not res["ok"]:
            m.error = res["error"]
            return
        self.modal = None
        self.open_profiles()
        self.say(f"saved profile {os.path.basename(res['path'])}")

    # ---- network policy builder

    def open_netpol(self):
        values = {key: default for key, _label, default in netpol.FIELDS}
        self.netpol_state = {"values": values, "sel": 0, "error": None}
        self.screen = SCREEN_NETPOL
        self.modal = None

    def netpol_key(self, key):
        st = self.netpol_state or {}
        if self.modal is not None:
            self._handle_modal_key(key)
            return
        fields = netpol.FIELDS
        n = max(len(fields), 1)
        st["sel"] = max(0, min(st.get("sel", 0), n - 1))
        if key == "f":
            self.toggle_wide()
            return
        if key in (ESC, "q"):
            self._menu_back(("netpol",))
            return
        if key == UP:
            st["sel"] = (st.get("sel", 0) + n - 1) % n
            return
        if key == DOWN:
            st["sel"] = (st.get("sel", 0) + 1) % n
            return
        if key == "r":
            self.open_netpol()
            self.say("network policy form reset")
            return
        if key == ENTER:
            field, label, _default = fields[st["sel"]]
            cur = str((st.get("values") or {}).get(field) or "")
            m = TextModal(
                title=f"NetworkPolicy — {label}",
                desc=[label, "Enter a value, or leave empty to use no selector/rule."],
                info="Enter: set value · Esc: cancel",
                input=cur, cursor=len(cur), edit=EditKind("text"), path=[],
                error=None, cel=False, snippet=0, multiline=False,
            )
            m.netpol_field = field
            self.modal = m
            return
        text = netpol.policy_yaml(st.get("values") or {})
        if key == "c":
            from .kubectl import copy_to_clipboard
            ok, err = copy_to_clipboard(text)
            self.say("✓ copied NetworkPolicy YAML" if ok else f"copy failed: {err}")
            return
        if key in ("w", "g"):
            vals = st.get("values") or {}
            directory = os.path.expanduser(self.config.get("save_dir", ".") or ".")
            fname = f"netpol-{str(vals.get('name') or 'policy').replace('/', '-')}.yaml"
            path = os.path.join(directory, fname)
            try:
                os.makedirs(directory, exist_ok=True)
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write(text)
            except OSError as exc:
                st["error"] = str(exc)
                self.say(f"could not write {path}: {exc}")
                return
            self._finish_done({
                "title": "✓ NetworkPolicy written", "path": path,
                "output": text, "ok": True, "action": "save",
            }, SCREEN_NETPOL)
            return

    def _commit_netpol_field(self):
        m = self.modal
        st = self.netpol_state
        if m is None or st is None:
            return
        field = getattr(m, "netpol_field", "")
        st.setdefault("values", {})[field] = (m.input or "").strip()
        self.modal = None

    def export_security_report(self, fmt="md"):
        data = report.build_report_data(self.kube_context or None)
        text = report.html(data) if fmt == "html" else report.markdown(data)
        directory = os.path.expanduser(self.config.get("report_dir", "reports") or "reports")
        try:
            os.makedirs(directory, exist_ok=True)
            path = os.path.join(directory, "cluster-report-" + time.strftime("%Y%m%d-%H%M%S") + "." + fmt)
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(text)
        except OSError as exc:
            self.say(f"could not write report: {exc}")
            return
        self.say(f"saved report {path}")

    def open_helm_rendered(self):
        rel = str(self.helm_release.get("Name") or "my-release")
        ns = str(self.helm_release.get("Namespace") or
                 self.config.get("helm_namespace") or "default")
        res = helmmod.render_chart(self.helm_dir, rel, ns,
                                   context=self.kube_context or None)
        if res.get("ok"):
            items = res.get("items") or []
            lines = [f"{it['kind']}/{it['name']}" for it in items]
            output = "\n".join(lines) if lines else "No manifests in chart output."
            title = f"Rendered manifest list — {len(items)} item(s)"
        else:
            title = "✗ Helm template failed"
            output = res.get("error") or "helm template failed"
        self._finish_done({
            "title": title, "path": self.helm_dir, "output": output,
            "ok": bool(res.get("ok")), "action": "helm-render",
        }, SCREEN_HELM)

    # ---- kubectl wiring

    def open_kubectl(self):
        self.open_cli_tool("kubectl")

    def open_cli_tool(self, key):
        from . import clitools
        k = clitools.make_state(key)
        if key == "kubectl":
            k.apply_file_hint = self.default_manifest_path()
        k.preferred_context = self.kube_context or None
        if self.kube_context:
            k.context = self.kube_context
            k.context_checked = True
        self.cli_tool = key
        self.kubectl = k
        self.screen = SCREEN_KUBECTL
        self.message = None

    def open_helm(self):
        self.helm_mode = True
        if not self.helm_tpl_files:
            self.helm_tpl_files = helmmod.load_tpl_files(self.helm_dir) if os.path.isdir(self.helm_dir) else {}
        self.helm_values = self.helm_values or "# default values\n"
        self.sync_helm_release()
        self.screen = SCREEN_HELM
        self.helm_sel = 0
        self.menu_section = None
        self.menu_sel = 0
        self.modal = None

    def open_helm_values(self):
        m = TextModal(
            title="values.yaml", desc=["Edit Helm values (YAML). Use {{ }} for templates."],
            info="helm values", input=self.helm_values, cursor=len(self.helm_values),
            edit=EditKind("freeform"), path=[], error=None, cel=False,
            snippet=0, multiline=True,
        )
        m.helm_values = True
        m.indent_tab = True
        self.modal = m

    def sync_helm_release(self):
        import yaml
        try:
            data = yaml.safe_load(self.helm_release_text) or {}
        except Exception:
            data = {}
        if isinstance(data, dict):
            self.helm_release = data

    def open_helm_release(self):
        m = TextModal(
            title="Release", desc=["Edit Helm release values (YAML): Name, Namespace, etc."],
            info="release values", input=self.helm_release_text, cursor=len(self.helm_release_text),
            edit=EditKind("freeform"), path=[], error=None, cel=False,
            snippet=0, multiline=True,
        )
        m.helm_values = True
        m.helm_release_edit = True
        m.indent_tab = True
        self.modal = m

    def open_helm_chart(self):
        m = TextModal(
            title="Chart.yaml", desc=["Edit Helm chart metadata (YAML)."],
            info="chart metadata", input=self.helm_chart, cursor=len(self.helm_chart),
            edit=EditKind("freeform"), path=[], error=None, cel=False,
            snippet=0, multiline=True,
        )
        m.helm_values = True
        m.helm_chart_edit = True
        m.indent_tab = True
        self.modal = m

    def open_helm_raw(self):
        if self.crd is None:
            return
        raw = self._sync_helm_raw(self.crd, self.values)
        if raw is None:
            raw, _ = emit.render_docs([(self.crd, self.values)], False)
        m = TextModal(
            title=f"{self.crd.kind} template",
            desc=["Edit the raw Helm template. Insert {{ }} anywhere: variables, if/with/range, include."],
            info="raw template — Ctrl+S saves",
            input=raw, cursor=len(raw), edit=EditKind("freeform"), path=[],
            error=None, cel=False, snippet=0, multiline=True,
        )
        m.helm_values = True
        m.helm_raw_edit = True
        m.indent_tab = True
        self.modal = m

    def _helm_root_ctx(self):
        try:
            values = yaml.safe_load(self.helm_values) or {}
        except Exception:
            values = {}
        if not isinstance(values, dict):
            values = {}
        release = self.helm_release if isinstance(self.helm_release, dict) else {}
        chart = {}
        for k, v in release.items():
            if isinstance(k, str) and k.startswith("chart_"):
                chart[k[len("chart_"):]] = v
        return {"Values": values, "Release": release, "Chart": chart}

    def _helm_new_state(self, root=None):
        if root is None:
            root = self._helm_root_ctx()
        entry = {"ctx": root, "vars": {}, "outer_ctx": root,
                 "outer_vars": {}, "frame": "root"}
        return {"root": root, "entries": [entry]}

    def _helm_clone_state(self, state):
        if state is None:
            return None
        entries = []
        for e in state["entries"]:
            ne = dict(e)
            ne["vars"] = dict(e.get("vars", {}))
            ne["outer_vars"] = dict(e.get("outer_vars", {}))
            entries.append(ne)
        return {"root": state["root"], "entries": entries}

    def _helm_walk(self, cur, segs):
        for seg in segs:
            if isinstance(cur, dict):
                if seg in cur:
                    cur = cur[seg]
                    continue
                return None
            if isinstance(cur, list):
                try:
                    i = int(seg)
                except Exception:
                    return None
                if 0 <= i < len(cur):
                    cur = cur[i]
                    continue
                return None
            return None
        return cur

    def _helm_split_assign(self, expr):
        import re
        m = re.match(
            r"^\s*(\$[A-Za-z_]\w*(?:\s*,\s*\$[A-Za-z_]\w*)?)\s*(:=|=)\s*(.+)$",
            expr or "", re.S)
        if not m:
            return None, None, expr
        names = [x.strip().lstrip("$") for x in m.group(1).split(",")]
        return names, m.group(2), m.group(3).strip()

    def _helm_eval_expr(self, expr, state):
        expr = (expr or "").strip()
        if not expr:
            return None
        root = state["root"]
        entry = state["entries"][-1]
        ctx = entry["ctx"]
        vars_ = entry["vars"]
        if expr == ".":
            return ctx
        if expr == "$":
            return root
        if expr.startswith("$."):
            return self._helm_walk(root, expr[2:].split("."))
        if expr.startswith("$"):
            body = expr[1:]
            parts = body.split(".")
            name = parts[0]
            rest = parts[1:]
            if name in vars_:
                return self._helm_walk(vars_[name], rest)
            return None
        for name in ("Values", "Release", "Chart"):
            head = "." + name
            if expr == head:
                return root.get(name, {})
            if expr.startswith(head + "."):
                segs = [s for s in expr[len(head) + 1:].split(".") if s != ""]
                return self._helm_walk(root.get(name, {}), segs)
        if expr.startswith("."):
            rest = expr[1:]
            segs = [s for s in rest.split(".") if s != ""] if rest else []
            return self._helm_walk(ctx, segs)
        return None

    def _helm_apply_token(self, expr, state):
        import re
        expr = (expr or "").strip()
        if not expr or expr.startswith("/*"):
            return
        tag = expr.split(None, 1)[0]
        rest = expr[len(tag):].strip()
        entries = state["entries"]
        root = state["root"]
        if tag == "end":
            if len(entries) > 1:
                entries.pop()
            return
        if tag == "else":
            if len(entries) > 1:
                e = entries[-1]
                e["ctx"] = e.get("outer_ctx", root)
                e["vars"] = dict(e.get("outer_vars", {}))
            return
        if tag in ("if", "with", "range"):
            cur = entries[-1]
            outer_ctx = cur["ctx"]
            outer_vars = dict(cur["vars"])
            e = {"ctx": outer_ctx, "vars": dict(outer_vars),
                 "outer_ctx": outer_ctx, "outer_vars": outer_vars,
                 "frame": tag}
            names, _op, real = self._helm_split_assign(rest)
            val = self._helm_eval_expr(real if names else rest, state)
            if tag == "if":
                if names:
                    e["vars"][names[-1]] = val
                entries.append(e)
                return
            if tag == "with":
                if isinstance(val, list) and val and isinstance(val[0], dict):
                    e["ctx"] = val[0]
                elif val is not None:
                    e["ctx"] = val
                if names:
                    e["vars"][names[-1]] = val
                entries.append(e)
                return
            # range
            pair = None
            if isinstance(val, list):
                if val:
                    pair = (0, val[0])
            elif isinstance(val, dict):
                pair = next(iter(val.items()), None)
            if pair is not None:
                k, v = pair
                if names:
                    if len(names) == 1:
                        e["vars"][names[0]] = v
                    else:
                        e["vars"][names[0]] = k
                        e["vars"][names[1]] = v
                e["ctx"] = v
            if names and names[-1] not in e["vars"]:
                e["vars"][names[-1]] = None
            entries.append(e)
            return
        names, op, real = self._helm_split_assign(expr)
        if names and op in (":=", "="):
            val = self._helm_eval_expr(real, state)
            if op == ":=":
                entries[-1]["vars"][names[-1]] = val
            else:
                for i in range(len(entries) - 1, -1, -1):
                    if names[-1] in entries[i]["vars"]:
                        entries[i]["vars"][names[-1]] = val
                        break
                else:
                    entries[-1]["vars"][names[-1]] = val

    def _helm_context_stack(self, text_before, state=None):
        import re
        if state is None:
            state = self._helm_new_state()
        idx = text_before.rfind("{{")
        if idx >= 0 and "}}" not in text_before[idx + 2:]:
            scan = text_before[:idx]
        else:
            scan = text_before
        for m in re.finditer(r"\{\{(-?)\s*(.*?)\s*(-?)\}\}", scan or "", re.S):
            self._helm_apply_token(m.group(2), state)
        return state

    def _helm_raw_state(self, path):
        """State of the template block that encloses a CRD field in the raw template."""
        import re
        if self.crd is None or not isinstance(self.values, dict) or not path:
            return None
        raw = self._sync_helm_raw(self.crd, self.values)
        if raw is None:
            raw = self.helm_raw.get(id(self.values))
        if not raw:
            return None
        state = self._helm_new_state(self._helm_root_ctx())
        token_re = re.compile(r"\{\{(-?)\s*(.*?)\s*(-?)\}\}", re.S)
        frames = []
        seq = {}
        target = tuple(path)
        best = None
        best_len = -1
        fallback = None

        def record(path_tuple):
            nonlocal best, best_len, fallback
            fallback = self._helm_clone_state(state)
            if len(path_tuple) <= best_len:
                return
            if len(path_tuple) <= len(target) and target[:len(path_tuple)] == path_tuple:
                best = self._helm_clone_state(state)
                best_len = len(path_tuple)

        for line in raw.split("\n"):
            stripped = line.strip()
            if stripped.startswith("{{"):
                for m in token_re.finditer(line):
                    self._helm_apply_token(m.group(2), state)
                if token_re.sub("", line).strip() == "":
                    continue
            clean = token_re.sub("", line)
            if clean.strip() == "" or clean.lstrip().startswith("#"):
                if stripped.startswith("{{"):
                    continue
                clean = ""
            if clean.strip() == "" or clean.strip() == "---":
                continue
            indent = len(clean) - len(clean.lstrip(" "))
            content = clean.lstrip(" ")
            while frames and frames[-1][0] >= indent:
                frames.pop()
            parent = frames[-1][1] if frames else ()
            if content == "-" or content.startswith("- "):
                idx = seq.get(parent, 0)
                seq[parent] = idx + 1
                item_path = tuple(parent) + (idx,)
                record(item_path)
                frames.append((indent, item_path))
                rest = content[1:].strip()
                if rest and ":" in rest and not rest.startswith(("'", '"')):
                    key = rest.split(":", 1)[0].strip().strip("'\"")
                    if key:
                        key_path = item_path + (key,)
                        record(key_path)
                        if rest.split(":", 1)[1].strip() == "":
                            key_indent = indent + (len(content) - len(rest))
                            frames.append((key_indent, key_path))
            elif ":" in content and not content.startswith(("'", '"')):
                key = content.split(":", 1)[0].strip().strip("'\"")
                if key:
                    key_path = tuple(parent) + (key,)
                    record(key_path)
                    if content.split(":", 1)[1].strip() == "":
                        frames.append((indent, key_path))
            if not stripped.startswith("{{"):
                for m in token_re.finditer(line):
                    self._helm_apply_token(m.group(2), state)
        # If the field is not in the raw template, keep the last document
        # state so variables defined before the first field stay in scope.
        return best if best is not None else fallback

    def _helm_raw_observed_keys(self):
        """Map variable names to keys used as `$name.key` in the raw template."""
        import re
        if self.crd is None or not isinstance(self.values, dict):
            return {}
        raw = self._sync_helm_raw(self.crd, self.values)
        if raw is None:
            raw = self.helm_raw.get(id(self.values))
        out = {}
        if not raw:
            return out
        for m in re.finditer(r"\$([A-Za-z_]\w*)\.([A-Za-z_]\w*)", raw):
            name, key = m.group(1), m.group(2)
            if name in ("Values", "Release", "Chart"):
                continue
            keys = out.setdefault(name, [])
            if key not in keys:
                keys.append(key)
        return out

    def _helm_add_ctx_keys(self, cands, obj, prefix=""):
        if not isinstance(obj, dict):
            return
        for k in obj.keys():
            c = f"{prefix}.{k}" if prefix else f".{k}"
            if c not in cands:
                cands.append(c)

    def _annotation_items(self, crd, labels=False):
        from . import annotations as ann_mod
        if labels:
            return ann_mod.labels_for_crd(crd)
        return ann_mod.for_crd(crd)

    def _annotation_key_for_value(self, m, key):
        for item in self._annotation_items(m.annotation_crd,
                                         getattr(m, "annotation_labels", False)):
            if item["key"] == key:
                return item
        return None

    def _update_annotation_suggestions(self, m):
        if m is None or getattr(m, "annotation_crd", None) is None:
            return
        stage = m.stage if m.stage else ("idle",)
        token = ""
        cands = []
        if stage[0] == "add_key":
            token = (m.input or "")
            existing = {k for k, _ in m.items}
            for item in self._annotation_items(m.annotation_crd,
                                               getattr(m, "annotation_labels", False)):
                key = item["key"]
                if key in existing:
                    continue
                if token.lower() in key.lower():
                    cands.append(key)
        elif stage[0] in ("add_value", "edit_value"):
            if stage[0] == "add_value":
                key = stage[1] if len(stage) > 1 else ""
            else:
                idx = stage[1] if len(stage) > 1 else -1
                key = m.items[idx][0] if 0 <= idx < len(m.items) else ""
            token = (m.input or "")
            item = self._annotation_key_for_value(m, key)
            if item:
                for val in item.get("values") or []:
                    if token.lower() in val.lower():
                        cands.append(val)
        cands.sort(key=lambda c: (not c.lower().startswith(token.lower()), c.lower()))
        # Prefix matches first, then alphabetical. Preserve catalog order for
        # an empty token if the list is short.
        if not token:
            if stage[0] == "add_key":
                ordered = []
                existing = {k for k, _ in m.items}
                for item in self._annotation_items(m.annotation_crd,
                                                   getattr(m, "annotation_labels", False)):
                    key = item["key"]
                    if key not in existing and key not in ordered:
                        ordered.append(key)
                cands = ordered
            else:
                item = self._annotation_key_for_value(
                    m, stage[1] if stage[0] == "add_value" and len(stage) > 1
                    else (m.items[stage[1]][0] if stage[0] == "edit_value"
                          and len(stage) > 1 and 0 <= stage[1] < len(m.items) else ""))
                cands = list((item or {}).get("values") or [])
        m.suggestions = cands[:30]
        if stage[0] == "add_key" and not token:
            m.sug_sel = 0
        else:
            m.sug_sel = min(getattr(m, "sug_sel", 0),
                            max(0, len(m.suggestions) - 1))
        sig = (stage, m.input)
        if getattr(m, "_sug_sig", None) != sig:
            m.sug_sel = 0
            m._sug_sig = sig

    def _update_secret_suggestions(self, m):
        if m is None or getattr(m, "secret_map", None) is None:
            return
        stage = m.stage if m.stage else ("idle",)
        stype = (self.values or {}).get("type") or "Opaque"
        if stage[0] == "add_key":
            token = m.input or ""
            existing = {k for k, _ in m.items}
            cands = [key for key in secret.key_suggestions(stype)
                     if key not in existing and token.lower() in key.lower()]
            m.suggestions = cands[:30]
            sig = (stage, m.input)
            if getattr(m, "_sug_sig", None) != sig:
                m.sug_sel = 0
                m._sug_sig = sig
            m.sug_sel = min(getattr(m, "sug_sel", 0),
                            max(0, len(m.suggestions) - 1))
        else:
            m.suggestions = []

    def _helm_annotation_context(self, m, before):
        """Detect an annotations:/labels: block in Helm values or templates."""
        if not (getattr(m, "helm_values", False)
                or getattr(m, "helm_raw_edit", False)
                or getattr(m, "helm_tpl_edit", False)):
            return None
        if getattr(m, "helm_chart_edit", False) or getattr(m, "helm_release_edit", False):
            return None
        line_start = before.rfind("\n") + 1
        line = before[line_start:]
        if line.lstrip(" \t").startswith("#"):
            return None
        indent = len(line) - len(line.lstrip(" \t"))
        stripped = line.lstrip(" \t")
        prev_lines = before[:line_start].splitlines()

        def last_nonempty():
            for raw in reversed(prev_lines):
                if raw.strip() and not raw.lstrip().startswith("#"):
                    return raw
            return None

        # Directly on a map header such as "    annotations:".
        if stripped and ":" in stripped:
            kpart, rest = stripped.split(":", 1)
            if kpart.strip() in ("annotations", "labels") and not rest.strip():
                return {"map_kind": kpart.strip(), "mode": "key", "key": "",
                        "token": "", "start": m.cursor, "indent": indent + 2}
        effective = indent
        map_kind = None
        if not stripped:
            prev = last_nonempty()
            if prev is not None:
                pind = len(prev) - len(prev.lstrip(" \t"))
                pst = prev.strip()
                if ":" in pst and pst.split(":", 1)[0].strip() in ("annotations", "labels") \
                        and not pst.split(":", 1)[1].strip():
                    if indent >= pind:
                        token_start = line_start + len(line)
                        return {"map_kind": pst.split(":", 1)[0].strip(),
                                "mode": "key", "key": "", "token": "",
                                "start": token_start, "indent": pind + 2}
                if effective <= pind:
                    effective = pind + 1
        for raw in reversed(prev_lines):
            if not raw.strip() or raw.lstrip().startswith("#"):
                continue
            ind = len(raw) - len(raw.lstrip(" \t"))
            if ind < effective:
                st = raw.strip()
                if ":" in st:
                    k = st.split(":", 1)[0].strip()
                    if k in ("annotations", "labels"):
                        map_kind = k
                break
        if map_kind is None:
            return None
        if ":" in stripped:
            kpart, _ = stripped.split(":", 1)
            key = kpart.strip()
            if "{{" in key:
                return None
            colon_idx = line.find(":")
            after = line[colon_idx + 1:]
            skip = len(after) - len(after.lstrip(" \t"))
            start = line_start + colon_idx + 1 + skip
            if m.cursor <= line_start + colon_idx:
                tok = stripped[:max(0, m.cursor - line_start - indent)]
                return {"map_kind": map_kind, "mode": "key", "key": "",
                        "token": tok, "start": line_start + indent, "indent": indent}
            if m.cursor < start:
                start = m.cursor
                token = ""
            else:
                token = m.input[start:m.cursor]
            return {"map_kind": map_kind, "mode": "value", "key": key,
                    "token": token, "start": start, "indent": indent}
        token = m.input[line_start + indent:m.cursor] if m.cursor >= line_start + indent else ""
        return {"map_kind": map_kind, "mode": "key", "key": "", "token": token,
                "start": line_start + indent, "indent": indent}

    def _update_autocomplete(self, m, force=False):
        before = m.input[:m.cursor]
        if force:
            m.ac_force = True
        idx = before.rfind("{{")
        in_template = idx >= 0
        if in_template and "}}" in before[idx + 2:]:
            in_template = False
        if not in_template:
            ctx = self._helm_annotation_context(m, before)
            if ctx is not None:
                labels = ctx["map_kind"] == "labels"
                items = ann_mod.all_label_items() if labels else ann_mod.all_annotation_items()
                token = ctx["token"] or ""
                if ctx["mode"] == "key":
                    cands = [item["key"] for item in items]
                else:
                    item = ann_mod.find_item(ctx["key"], labels=labels)
                    cands = list(item.get("values") or []) if item else []
                if token:
                    filtered = [c for c in cands if token.lower() in c.lower()]
                    filtered.sort(key=lambda c: (not c.lower().startswith(token.lower()), c.lower()))
                else:
                    filtered = cands
                m.autocomplete = filtered[:30]
                m.ac_mode = "yaml_" + ctx["mode"]
                m.ac_start = ctx["start"]
                m.ac_ctx_kind = ctx["map_kind"]
            elif force or getattr(m, "ac_force", False):
                line = before[before.rfind("\n") + 1:]
                token = line.lstrip(" \t")
                start = m.cursor - len(token)
                if start < 0:
                    start = m.cursor
                    token = ""
                cands = [item["key"] for item in ann_mod.all_annotation_items()]
                if token:
                    filtered = [c for c in cands if token.lower() in c.lower()]
                else:
                    filtered = cands
                m.autocomplete = filtered[:30]
                m.ac_mode = "yaml_key"
                m.ac_start = start
                m.ac_ctx_kind = "annotations"
            else:
                m.autocomplete = []
                m.ac_mode = ""
                return
            sig = (getattr(m, "ac_mode", ""), getattr(m, "ac_start", 0),
                   m.input, m.cursor)
            if getattr(m, "_ac_sig", None) != sig:
                m.ac_sel = 0
                m._ac_sig = sig
            m.ac_sel = min(m.ac_sel, max(0, len(m.autocomplete) - 1))
            return
        expr = before[idx + 2:]
        expr = expr.lstrip()
        if expr.startswith("-"):
            expr = expr[1:]
        if not expr or expr[-1].isspace():
            token = ""
        else:
            last = expr.split()[-1]
            if "(" in last:
                last = last.rsplit("(", 1)[1]
            token = last
            if token in ("|", ":=", ")", "(", "!", "&", ">", "<", "="):
                token = ""
        path = getattr(m, "path", None)
        base = self._helm_raw_state(path) if path else None
        state = self._helm_clone_state(base) if base is not None else None
        state = self._helm_context_stack(before, state)
        entry = state["entries"][-1]
        ctx = entry["ctx"]
        vars_ = entry["vars"]
        root = state["root"]
        values = root.get("Values", {})
        release = root.get("Release", {})
        chart = root.get("Chart", {})
        cands = []
        # variables in scope first, with their keys
        observed = self._helm_raw_observed_keys()
        for name, val in vars_.items():
            v = f"${name}"
            if v not in cands:
                cands.append(v)
            if isinstance(val, dict):
                self._helm_add_ctx_keys(cands, val, prefix=v)
            elif isinstance(val, list) and val and isinstance(val[0], dict):
                self._helm_add_ctx_keys(cands, val[0], prefix=v)
            for key in observed.get(name, []):
                c = f"{v}.{key}"
                if c not in cands:
                    cands.append(c)
        # current block context (with/range dot) comes before .Values etc.
        if isinstance(ctx, dict):
            self._helm_add_ctx_keys(cands, ctx)
        elif isinstance(ctx, list) and ctx and isinstance(ctx[0], dict):
            self._helm_add_ctx_keys(cands, ctx[0])
        # .Release and .Chart values
        for rname, d in ((".Release", release), (".Chart", chart)):
            if rname not in cands:
                cands.append(rname)
            for k, v in d.items():
                if isinstance(k, str) and k.startswith("chart_"):
                    continue
                if isinstance(v, (dict, list)):
                    continue
                c = f"{rname}.{k}"
                if c not in cands:
                    cands.append(c)
        # inside an open block, offer end/else early so they are always reachable
        if len(state["entries"]) > 1:
            for kw in ("end", "else"):
                if kw not in cands:
                    cands.append(kw)
        # first-layer .Values keys, then functions/keywords
        for c in helmmod.helm_candidates(self.helm_values):
            if c not in cands:
                cands.append(c)
        if token.startswith("$"):
            # root aliases for typing $ / $.Values inside a block
            root_cands = ["$", "$.Values", "$.Release", "$.Chart"]
            for rname, d in (("$.Release", release), ("$.Chart", chart)):
                for k, v in d.items():
                    if isinstance(k, str) and k.startswith("chart_"):
                        continue
                    if isinstance(v, (dict, list)):
                        continue
                    root_cands.append(f"{rname}.{k}")
            for c in helmmod.helm_candidates(self.helm_values):
                if c.startswith(".Values"):
                    root_cands.append("$" + c)
            for c in root_cands:
                if c not in cands:
                    cands.append(c)
        if token:
            filtered = [c for c in cands if token.lower() in c.lower()]
        else:
            filtered = cands
        m.autocomplete = filtered[:30]
        m.ac_mode = "template"
        sig = (token, m.input, m.cursor)
        if getattr(m, "_ac_sig", None) != sig:
            m.ac_sel = 0
            m._ac_sig = sig
        m.ac_sel = min(m.ac_sel, max(0, len(m.autocomplete) - 1))

    def helm_entries(self):
        ents = [("values", "values.yaml"), ("chart", "Chart.yaml"),
                ("release", "Release")]
        for name in sorted(self.helm_tpl_files.keys()):
            ents.append(("tpl", name))
        ents.append(("newtpl", "+ new .tpl file"))
        for i, (crd, values) in enumerate(self.staged):
            name = "(unnamed)"
            if isinstance(values, dict):
                meta = values.get("metadata")
                if isinstance(meta, dict) and isinstance(meta.get("name"), str):
                    name = meta["name"]
            ents.append(("doc", i, crd.kind, name))
        return ents

    def open_helm_tpl(self, name):
        body = self.helm_tpl_files.get(name, "")
        m = TextModal(
            title=name, desc=["Edit Helm template (_helpers.tpl). Define templates with {{ define \"name\" }}."],
            info="tpl file", input=body, cursor=len(body),
            edit=EditKind("freeform"), path=[], error=None, cel=False,
            snippet=0, multiline=True,
        )
        m.helm_values = True
        m.helm_tpl_edit = True
        m.helm_tpl_name = name
        m.indent_tab = True
        self.modal = m

    def new_helm_tpl(self):
        name = "_helpers.tpl"
        i = 1
        while name in self.helm_tpl_files:
            name = f"tpl-{i}.tpl"
            i += 1
        self.helm_tpl_files[name] = ""
        self.open_helm_tpl(name)

    def open_helm_doc(self, idx):
        if idx < 0 or idx >= len(self.staged):
            return
        crd, values = self.staged.pop(idx)
        self.crd = crd
        self.values = values
        self.screen = SCREEN_BROWSER
        self.modal = None
        self.search = None
        self.doc_scroll = 0
        self.render_focus = False
        self.expanded = {""}
        self.expand_set_branches()
        self.rebuild_rows()
        self.tree_sel = 0

    def return_to_helm(self):
        if self.crd is not None:
            self.staged.append((self.crd, self.values))
            self.crd = None
            self.values = {}
        self.screen = SCREEN_HELM
        self.modal = None
        self.search = None
        self.render_focus = False

    def helm_key(self, key):
        ents = self.helm_entries()
        n = max(len(ents), 1)
        self.helm_sel = min(self.helm_sel, n - 1)
        if key == "U":
            self.upload_helm_chart(False)
            return
        if key == "T":
            self.upload_helm_chart(True)
            return
        if key == "G":
            self.git_helm_chart()
            return
        if key in ("q", ESC):
            self.helm_mode = False
            self._menu_back(("helm",))
            return
        if key == UP:
            self.helm_sel = (self.helm_sel + n - 1) % n
            return
        if key == DOWN:
            self.helm_sel = (self.helm_sel + 1) % n
            return
        if key == "f":
            self.toggle_wide()
            return
        if key == "a":
            self.screen = SCREEN_MENU
            self.menu_page = "crds"
            self.menu_section = None
            self.menu_sel = 0
            self.say("pick a kind — press o in the browser to add it to the chart")
            return
        if key == "n":
            self.new_helm_tpl()
            return
        if key == "g":
            self.open_helm_generate_prompt()
            return
        if key == "A":
            self.apply_helm()
            return
        if key == "M":
            self.open_diagram(SCREEN_HELM)
            return
        if key == "V":
            self.open_helm_ops()
            return
        if key == "L":
            self.open_helm_rendered()
            return
        if key == "d":
            if self.helm_sel < len(ents):
                e = ents[self.helm_sel]
                if e[0] == "tpl":
                    self.helm_tpl_files.pop(e[1], None)
                    self.say(f"deleted {e[1]}")
                elif e[0] == "doc":
                    try:
                        _crd, vals = self.staged.pop(e[1])
                        key = id(vals)
                        self.helm_raw.pop(key, None)
                        self.helm_raw_base.pop(key, None)
                        self.helm_doc_names.pop(key, None)
                    except IndexError:
                        pass
                    self.say("deleted template")
            n2 = max(len(self.helm_entries()), 1)
            self.helm_sel = min(self.helm_sel, n2 - 1)
            return
        if key == ENTER:
            if self.helm_sel >= len(ents):
                return
            e = ents[self.helm_sel]
            if e[0] == "values":
                self.open_helm_values()
            elif e[0] == "chart":
                self.open_helm_chart()
            elif e[0] == "release":
                self.open_helm_release()
            elif e[0] == "tpl":
                self.open_helm_tpl(e[1])
            elif e[0] == "newtpl":
                self.new_helm_tpl()
            elif e[0] == "doc":
                self.open_helm_doc(e[1])

    def resolve_chart_dir(self, text):
        text = (text or "").strip()
        if not text:
            text = self.config.get("helm_dir", "helm-chart")
        text = os.path.expanduser(text)
        if os.path.isabs(text):
            return os.path.normpath(text)
        base = self.config.get("helm_dir", ".")
        base = os.path.expanduser(base)
        # An empty or '.' base means the current directory.
        if base in ("", "."):
            return os.path.normpath(text)
        return os.path.normpath(os.path.join(base, text))

    def open_helm_generate_prompt(self):
        base = self.config.get("helm_dir", "helm-chart")
        default = self.helm_dir
        m = TextModal(
            title="Helm chart directory",
            desc=["Enter a directory name (relative to helm_dir) or a full path.",
                  f"base helm_dir: {base}"],
            info="Enter: generate the chart · Esc: cancel",
            input=default, cursor=len(default), edit=EditKind("text"),
            path=[], error=None, cel=False, snippet=0, multiline=False,
        )
        m.helm_generate_path = True
        self.modal = m

    def _current_manifest_path(self, write=True):
        if self.screen == SCREEN_GENERATE and self.gen is not None:
            path = os.path.abspath(os.path.expanduser(self.gen.path_input))
            if write and not self._write_gen_file():
                return None
            self.written = self.gen.path_input
            return path
        path = os.path.abspath(os.path.expanduser(self.default_manifest_path()))
        if write:
            try:
                text, _warns = emit.render_docs(self.all_docs(), self.comments)
                parent = os.path.dirname(path)
                if parent:
                    os.makedirs(parent, exist_ok=True)
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write(text)
                self.written = path
            except OSError as exc:
                self.say(f"could not save manifest: {exc}")
                return None
        return path

    def _upload_path_action(self, path, tar=False):
        res = services.upload_path(path, tar=tar, config=self.config)
        if res.get("ok"):
            mode = res.get("mode") or "file"
            extra = f" ({mode})" if mode == "tar" else ""
            self.say(f"uploaded {os.path.basename(path.rstrip('/'))}{extra}")
            if res.get("command"):
                self.say(f"uploaded {os.path.basename(path.rstrip('/'))} · {res['command']}")
        else:
            self.say(res.get("error") or "upload failed")
        return res

    def _git_path_action(self, path, message=None):
        res = services.git_version_path(path, message=message, config=self.config)
        if res.get("ok"):
            self.say(res.get("output") or f"git: saved {os.path.basename(path)}")
        else:
            self.say(res.get("error") or "git commit failed")
        return res

    def upload_current_manifest(self):
        path = self._current_manifest_path(True)
        if not path:
            return {"ok": False, "error": "no manifest"}
        return self._upload_path_action(path)

    def git_current_manifest(self, message=None):
        path = self._current_manifest_path(True)
        if not path:
            return {"ok": False, "error": "no manifest"}
        return self._git_path_action(path, message=message)

    def upload_helm_chart(self, tar=False):
        self.generate_helm(self.helm_dir)
        res = self._upload_path_action(self.helm_dir, tar=tar)
        return res

    def git_helm_chart(self, message=None):
        self.generate_helm(self.helm_dir)
        return self._git_path_action(self.helm_dir, message=message)

    def generate_helm(self, target=None):
        target = target or self.helm_dir
        docs = self.all_docs()
        raws = []
        names = []
        for crd, values in docs:
            raw = self._sync_helm_raw(crd, values)
            if raw is None:
                raw = self.helm_raw.get(id(values))
            raws.append(raw)
            names.append(self.helm_doc_names.get(id(values)))
        base = os.path.basename(os.path.normpath(target))
        chart_text = self.helm_chart
        if base and "name: crdforge-chart" in chart_text:
            chart_text = chart_text.replace("name: crdforge-chart", f"name: {base}", 1)
            self.helm_chart = chart_text
        root = helmmod.write_chart(target, docs, self.helm_values,
                                   None, chart_text,
                                   self.helm_tpl_files, raws, names)
        if os.path.isdir(root):
            loaded = helmmod.load_tpl_files(root)
            for k, v in loaded.items():
                self.helm_tpl_files.setdefault(k, v)
        self.helm_dir = root
        self.say(f"chart written to {root}")

    def kubectl_key(self, key):
        from .kubectl import copy_to_clipboard
        k = self.kubectl
        if k is None:
            return
        text_stage = (k.stage in ("kind_other", "name", "exec", "extra", "custom")
                      or (isinstance(k.stage, tuple) and k.stage[0] in ("flag_value", "jsonpath")))
        if key == "f" and not text_stage:
            self.toggle_wide()
            return
        outcome = k.on_key(key)
        kind = outcome[0]
        if kind == "none":
            return
        if kind == "copy":
            history.add(outcome[1])
            ok, err = copy_to_clipboard(outcome[1])
            if ok:
                self.say("✓ copied — paste it into your terminal")
            else:
                self.say(f"copy failed: {err}")
        elif kind == "run":
            cmd = outcome[1]
            if self.kube_context and cmd.startswith("kubectl "):
                from .kubectl import quote
                cmd = f"kubectl --context {quote(self.kube_context)} " + cmd[len("kubectl "):]
            history.add(cmd)
            if self.run_shell:
                self.run_shell(cmd)
            self.needs_clear = True
        elif kind == "menu":
            from . import clitools
            tool = self.cli_tool
            self.screen = SCREEN_MENU
            self.menu_page = "cli"
            self.menu_sel = (clitools.TOOL_KEYS.index(tool)
                             if tool in clitools.TOOL_KEYS else 0)
            self.menu_section = None
            self.menu_search = None
            self.kubectl = None
            self.cli_tool = None


# ---- free functions -------------------------------------------------------

def _expand_rec(d, path, values, expanded):
    v = _value_at(values, path)
    if v is None:
        return
    has_data = (isinstance(v, dict) and bool(v)) or (isinstance(v, list) and bool(v))
    if not has_data:
        return
    expanded.add(path_str(path))
    k = d.kind
    if k.ty == "object":
        for c in k.children or []:
            path.append(c.name)
            _expand_rec(c, path, values, expanded)
            path.pop()
    elif k.ty == "array":
        children = k.item.object_children()
        if children is not None:
            n = len(v) if isinstance(v, list) else 0
            for i in range(n):
                for c in children:
                    path.append(i)
                    path.append(c.name)
                    _expand_rec(c, path, values, expanded)
                    path.pop()
                    path.pop()


def _walk(d, path, depth, parent_active, values, expanded, rows):
    v = _value_at(values, path)
    is_null = v is None
    branch_active = isinstance(v, dict) and bool(v)
    k = d.kind
    expandable = k.ty == "object" or (k.ty == "array" and k.item.object_children() is not None)
    required_missing = (d.required and not expandable and d.default is None
                        and is_null and parent_active)
    rows.append(Row(
        path=list(path), depth=depth, label=d.name, is_add=False,
        expandable=expandable,
        expanded=expandable and path_str(path) in expanded,
        value_preview=_preview_of(v), required_missing=required_missing,
    ))
    if not rows or not rows[-1].expanded:
        return
    if k.ty == "object":
        for c in k.children or []:
            path.append(c.name)
            _walk(c, path, depth + 1, branch_active, values, expanded, rows)
            path.pop()
    elif k.ty == "array":
        n = len(v) if isinstance(v, list) else 0
        if k.item.object_children() is not None:
            for i in range(n):
                item_dir = Directive(
                    name=f"{d.name}[{i}]",
                    description=k.item_description,
                    kind=k.item,
                    default=None,
                    required=False,
                )
                path.append(i)
                _walk(item_dir, path, depth + 1, True, values, expanded, rows)
                path.pop()
            rows.append(Row(
                path=list(path), depth=depth + 1, label=d.name, is_add=True,
                expandable=False, expanded=False, value_preview=None,
                required_missing=False,
            ))


def _schema_search_rec(d, path, values, norm, hit):
    if hit[0] is not None:
        return
    if norm in path_str(path).lower():
        hit[0] = list(path)
        return
    k = d.kind
    if k.ty == "object":
        for c in k.children or []:
            path.append(c.name)
            _schema_search_rec(c, path, values, norm, hit)
            path.pop()
            if hit[0] is not None:
                return
    elif k.ty == "array" and k.item.object_children() is not None:
        arr = _value_at(values, path)
        n = max(len(arr) if isinstance(arr, list) else 0, 1)
        for i in range(n):
            path.append(i)
            if k.item.ty == "object":
                for c in k.item.children or []:
                    path.append(c.name)
                    _schema_search_rec(c, path, values, norm, hit)
                    path.pop()
                    if hit[0] is not None:
                        break
            path.pop()
            if hit[0] is not None:
                return


def _value_at(root, path):
    cur = root
    for seg in path:
        if isinstance(seg, int):
            if not isinstance(cur, list) or seg >= len(cur):
                return None
            cur = cur[seg]
        else:
            if not isinstance(cur, dict) or seg not in cur:
                return None
            cur = cur[seg]
    return cur


def _set_rec_root(root, path, v):
    if not path:
        if isinstance(root, dict):
            root.clear()
            if isinstance(v, dict):
                root.update(v)
        return
    cur = root
    for i, seg in enumerate(path[:-1]):
        nxt = path[i + 1]
        if isinstance(seg, str):
            if not isinstance(cur, dict):
                return
            entry = cur.get(seg)
            if entry is None:
                entry = [] if isinstance(nxt, int) else {}
                cur[seg] = entry
            cur = entry
        else:
            if not isinstance(cur, list) or seg >= len(cur):
                return
            cur = cur[seg]
    last = path[-1]
    if isinstance(last, str):
        if isinstance(cur, dict):
            cur[last] = v
    else:
        if isinstance(cur, list) and last < len(cur):
            cur[last] = v


def _remove_rec(cur, path):
    if not path:
        return
    seg = path[0]
    rest = path[1:]
    if not rest:
        if isinstance(seg, str):
            if isinstance(cur, dict):
                cur.pop(seg, None)
        else:
            if isinstance(cur, list) and seg < len(cur):
                cur.pop(seg)
        return
    if isinstance(seg, str):
        if isinstance(cur, dict) and seg in cur:
            _remove_rec(cur[seg], rest)
    else:
        if isinstance(cur, list) and seg < len(cur):
            _remove_rec(cur[seg], rest)


def _prune_dir(d, v):
    k = d.kind
    if k.ty == "object":
        if not isinstance(v, dict):
            return
        for c in k.children or []:
            if c.name in v:
                _prune_dir(c, v[c.name])
        for key in list(v.keys()):
            if isinstance(v[key], dict) and not v[key]:
                del v[key]
    elif k.ty == "array":
        if not isinstance(v, list):
            return
        children = k.item.object_children()
        if children is not None:
            for it in v:
                if isinstance(it, dict):
                    for c in children:
                        if c.name in it:
                            _prune_dir(c, it[c.name])
                    for key in list(it.keys()):
                        if isinstance(it[key], dict) and not it[key]:
                            del it[key]
        v[:] = [it for it in v if not (isinstance(it, dict) and not it)]


def _scalar_str(v):
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return str(v)
    if isinstance(v, str):
        return v
    return None


def _preview_of(v):
    if v is None:
        return None
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, str):
        return _truncate(v.replace("\n", " ⏎ "), 28)
    if isinstance(v, (int, float)):
        return str(v)
    if isinstance(v, dict):
        if not v:
            return "{}"
        keys = ", ".join(str(k) for k in v.keys())
        return _truncate("{" + keys + "}", 40)
    if isinstance(v, list):
        return f"[{len(v)}]"
    return None


def _truncate(s, n):
    if len(s) <= n:
        return s
    return s[:n] + "…"


def _info_line(default, pattern, ty, required):
    parts = [f"type: {ty}"]
    if default is not None:
        parts.append(f"default: {default}")
    if pattern is not None:
        parts.append(f"pattern: {pattern}")
    parts.append("required" if required else "optional")
    return " · ".join(parts)


def _required_flag(required):
    return "required" if required else "optional"


def _req_info(required, base):
    return f"{base} · {_required_flag(required)}"


def _prefill(current, default):
    if current is not None:
        s = _scalar_str(current)
        if s is not None:
            return s
    return default or ""
