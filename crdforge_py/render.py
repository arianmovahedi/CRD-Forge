"""Rendering with curses: menu, tree browser, generate/done, modals, kubectl.

Python port of src/tui/render.rs.
"""
from __future__ import annotations

import os
import textwrap
import time

from . import diagram as diagrammod
from . import emit, schema, secret
from . import term as curses
from . import imagepull, keyhelp, quota, roles
from .app import (HIDDEN, HELP, HOVER, MENU_GROUPS, RENDER, SCREEN_BACKUPS,
                  SCREEN_BROWSER, SCREEN_CLUSTER, SCREEN_CONTEXTS, SCREEN_DIAGRAM,
                  SCREEN_DONE, SCREEN_EVENTS, SCREEN_GENERATE, SCREEN_HELM,
                  SCREEN_HISTORY, SCREEN_IMAGES, SCREEN_KEYS, SCREEN_KUBECTL,
                  SCREEN_LIBRARY, SCREEN_LOGS, SCREEN_MENU, SCREEN_RESOURCES,
                  SCREEN_SECRET, SCREEN_SECURITY, SCREEN_NODES, SCREEN_INGRESS,
                  SCREEN_STORAGE, SCREEN_RBAC, SCREEN_HELMDIFF,
                  SCREEN_APPLYPLAN, SCREEN_VERSIONS, SCREEN_CLUSTERDIFF,
                  SCREEN_PLUGINS, SCREEN_PROFILES, SCREEN_NETPOL,
                  SCREEN_CHANGELOG, SCREEN_FINALIZERS, SCREEN_WAITREADY,
                  SCREEN_STACKS, SCREEN_QUOTA, SCREEN_DRIFT, SCREEN_DELETEIMPACT,
                  SCREEN_PORTFORWARDS, SCREEN_SERVICES, SCREEN_ROLE, path_str)
from .editors import EnumModal, ListModal, TextModal, stage_label
from .keys import (BACKSPACE, DELETE, DOWN, END, ENTER, ESC, HOME, LEFT,
                   PAGEDOWN, PAGEUP, RIGHT, TAB, UP)
from .kubectl import (ACTIONS, CUSTOM_CHOICE, JSONPATH_CHEATSHEET,
                      JSONPATH_TEMPLATES, KIND_OTHER,
                      command_text, command_text_live, flags_for, kinds_for,
                      warnings)
from .schema import FieldKind, section_of, sections

HINT_BROWSER = ("↑↓ move · Enter edit · g generate · o add doc · v view · "
                "V secret view · M diagram · F1 keys · q quit")
HINT_HELM = ("↑↓ move · Enter edit · H vals · C chart · R rel · t raw · "
             "V diff/rollback · g write · A apply · M diagram · F1 keys · q quit")
HINT_SEARCH = ("type to search (e.g. .spec.instances or instance) · Enter: next "
               "match · Esc: close")
HINT_RENDER = ("↑↓/PgUp/PgDn scroll the render · Tab/Esc: back to the tree · "
               "g generate · q quit")

CEL_VARS = [
    ("object", "the incoming object"),
    ("oldObject", "the existing object (on UPDATE/DELETE)"),
    ("request", "admission request attributes: operation, userInfo, name, namespace…"),
    ("namespaceObject", "metadata of the object's namespace"),
    ("params", "the paramKind resource matched by matchConstraints"),
    ("variables", "expressions declared in spec.variables"),
    ("authorizer", "authorization checks (matchConditions only)"),
]

_SECTION_COLORS = {
    "CloudNativePG": "light_green",
    "HashiCorp Vault": "light_magenta",
    "Native Kubernetes": "light_blue",
    "ArgoCD": "yellow",
    "Kyverno": "magenta",
    "Gateway API": "light_cyan",
    "Capsule (multi-tenant Kubernetes)": "light_yellow",
    "KEDA (event-driven autoscaler)": "light_red",
    "cert-manager": "light_green",
    "Prometheus Operator": "red",
    "Jaeger": "cyan",
    "Argo Rollouts": "yellow",
    "Velero": "blue",
    "Rook Ceph": "green",
    "Elastic (ECK)": "yellow",
    "Grafana Operator": "yellow",
    "Loki Operator": "magenta",
    "OpenTelemetry": "cyan",
    "Cilium": "green",
    "Traefik": "light_cyan",
    "Istio": "light_blue",
    "Strimzi Kafka": "light_red",
    "KubeVirt": "light_magenta",
    "MetalLB": "yellow",
    "External Secrets Operator": "light_green",
    "Kubeadm": "light_blue",
    "Longhorn": "light_yellow",
    "Keycloak Operator": "light_cyan",
    "Sealed Secrets": "yellow",
    "Percona Operators": "light_green",
    "Redis Operator": "red",
    "ClickHouse Operator": "yellow",
}

_BASE = {
    "cyan": curses.COLOR_CYAN,
    "yellow": curses.COLOR_YELLOW,
    "green": curses.COLOR_GREEN,
    "red": curses.COLOR_RED,
    "magenta": curses.COLOR_MAGENTA,
    "white": curses.COLOR_WHITE,
    "blue": curses.COLOR_BLUE,
    "black": curses.COLOR_BLACK,
    "light_green": curses.COLOR_GREEN,
    "light_magenta": curses.COLOR_MAGENTA,
    "light_blue": curses.COLOR_BLUE,
    "light_cyan": curses.COLOR_CYAN,
    "light_yellow": curses.COLOR_YELLOW,
    "light_red": curses.COLOR_RED,
    "dark_gray": curses.COLOR_WHITE,
}
_PAIRS = {}
_ATTR_CACHE = {}


def init_colors():
    _PAIRS.clear()
    _ATTR_CACHE.clear()
    if not curses.has_colors():
        return
    curses.start_color()
    try:
        curses.use_default_colors()
        bg = -1
    except curses.error:
        bg = curses.COLOR_BLACK
    idx = 1
    for name, fg in _BASE.items():
        try:
            curses.init_pair(idx, fg, bg)
            _PAIRS[name] = idx
            idx += 1
        except curses.error:
            pass


def A(color=None, bold=False, rev=False, dim=False, italic=False):
    key = (color, bold, rev, dim, italic)
    if key in _ATTR_CACHE:
        return _ATTR_CACHE[key]
    attr = 0
    if color and color in _PAIRS:
        attr |= curses.color_pair(_PAIRS[color])
    if color in ("light_green", "light_magenta", "light_blue", "light_cyan",
                 "light_yellow", "light_red"):
        attr |= curses.A_BOLD
    if bold:
        attr |= curses.A_BOLD
    if rev:
        attr |= curses.A_REVERSE
    if dim or color == "dark_gray":
        attr |= curses.A_DIM
    if italic:
        attr |= getattr(curses, "A_ITALIC", 0)
    _ATTR_CACHE[key] = attr
    return attr


def _safe_addstr(stdscr, y, x, text, attr=0):
    h, w = stdscr.getmaxyx()
    if y < 0 or y >= h or x < 0 or x >= w or not text:
        return
    text = text[:max(0, w - x)]
    try:
        stdscr.addstr(y, x, text, attr)
    except curses.error:
        pass


def draw_spans(stdscr, y, x, spans, max_x=None, attr_extra=0):
    h, w = stdscr.getmaxyx()
    if max_x is None:
        max_x = w
    cx = x
    for text, attr in spans:
        if cx >= max_x:
            break
        avail = max_x - cx
        if avail <= 0:
            break
        t = text[:avail]
        _safe_addstr(stdscr, y, cx, t, attr | attr_extra)
        cx += len(t)
    return cx


def draw_text(stdscr, y, x, text, attr=0, max_x=None):
    h, w = stdscr.getmaxyx()
    if max_x is None:
        max_x = w
    if y < 0 or y >= h or x >= max_x:
        return
    _safe_addstr(stdscr, y, x, text[:max(0, max_x - x)], attr)


def fill_rect(stdscr, x, y, w, h):
    for row in range(y, y + h):
        draw_text(stdscr, row, x, " " * w, 0, max_x=x + w)


def draw_box(stdscr, x, y, w, h, title="", border_color="cyan",
             title_attr=None):
    if w < 2 or h < 2:
        return
    fill_rect(stdscr, x, y, w, h)
    ba = A(border_color)
    ta = title_attr if title_attr is not None else A(border_color, bold=True)
    _safe_addstr(stdscr, y, x, "╭" + "─" * (w - 2) + "╮", ba)
    for row in range(y + 1, y + h - 1):
        _safe_addstr(stdscr, row, x, "│", ba)
        _safe_addstr(stdscr, row, x + w - 1, "│", ba)
    _safe_addstr(stdscr, y + h - 1, x, "╰" + "─" * (w - 2) + "╯", ba)
    if title:
        draw_text(stdscr, y, x + 2, title, ta, max_x=x + w - 2)


def centered_abs(w, h, aw, ah):
    w = max(3, min(w, aw))
    h = max(3, min(h, ah))
    return (aw - w) // 2, (ah - h) // 2, w, h


def centered_pct(pct_w, pct_h, aw, ah):
    w = aw * pct_w // 100
    h = ah * pct_h // 100
    return (aw - w) // 2, (ah - h) // 2, w, h


def shell(wide, aw, ah, pct_w, pct_h):
    if wide:
        return 0, 0, aw, ah
    return centered_pct(pct_w, pct_h, aw, ah)


def _wrap_line(line, width):
    if width <= 0:
        return [""]
    if len(line) <= width:
        return [line]
    out = textwrap.wrap(line, width=width, replace_whitespace=False,
                        drop_whitespace=False, break_long_words=True,
                        break_on_hyphens=False)
    return out or [""]


def _multiline_view(text, cursor):
    lines = text.split("\n") if text else [""]
    before = text[:cursor]
    cur_line = before.count("\n")
    line_start = before.rfind("\n") + 1
    col = cursor - line_start
    total = len(lines)
    show = 10
    start = 0 if total <= show else min(max(0, cur_line - (show - 1)), total - show)
    end = min(start + show, total)
    return lines, cur_line, col, start, end


def _multiline_input_lines(text, cursor, width, line_numbers=False):
    lines, cur_line, col, start, end = _multiline_view(text, cursor)
    gw = len(str(len(lines)))
    out = []
    for i in range(start, end):
        ln = lines[i]
        if i == cur_line:
            c = min(col, len(ln))
            at = ln[c] if c < len(ln) else " "
            after = ln[c + 1:] if c < len(ln) else ""
            spans = [(ln[:c], 0), (at, A(rev=True)), (after, 0)]
        else:
            spans = [(ln, 0)]
        if line_numbers:
            spans = [(f"{i + 1:>{gw}} │ ", A("dark_gray"))] + spans
        out.append(spans)
    return out


def _split_cursor_spans(s, cursor, prefix="> ", prefix_attr=None):
    c = min(cursor, len(s))
    before = s[:c]
    at = s[c] if c < len(s) else " "
    after = s[c + 1:] if c < len(s) else ""
    if prefix_attr is None:
        prefix_attr = A("cyan")
    return [(prefix, prefix_attr), (before, 0), (at, A(rev=True)), (after, 0)]


def _tree_line(row):
    pad = "  " * row.depth
    if row.is_add:
        return [("  " + pad, 0), (f"+ add {row.label} item", A("dark_gray", italic=True))]
    marker = ("▾ " if row.expanded else "▸ ") if row.expandable else "  "
    spans = [("  " + pad, 0), (marker, A("light_blue"))]
    if row.required_missing:
        spans.append((f"{row.label}!", A("red", bold=True)))
    else:
        spans.append((row.label, A("white", bold=True)))
    if row.value_preview is not None:
        spans.append((f": {row.value_preview}", A("light_green")))
    return spans


def _child_option_line(c):
    spans = [(f"  {c.name}", 0)]
    if c.default is not None:
        spans.append((f"  ({c.kind.type_name()} — default {c.default})", A("dark_gray")))
    else:
        spans.append((f"  ({c.kind.type_name()})", A("dark_gray")))
    if c.required:
        spans.append(("  required", A("red")))
    else:
        spans.append(("  optional", A("dark_gray")))
    return spans


def doc_tooltip(app):
    row = app.selected()
    if not row:
        return [[("Nothing selected.", A("dark_gray"))]]
    if row.is_add:
        return [
            [(f"Add an item to {row.label}", A(bold=True))],
            [("", 0)],
            [("Press Enter to append a new empty item to this list,", 0)],
            [("then fill in its fields. Press d on an item to delete it.", 0)],
        ]
    cur = app.cursor_at(row.path)
    if not cur:
        return []
    lines = []
    title = [(cur.name, A("cyan", bold=True)),
             (f"  —  {cur.kind.type_name()}", A("dark_gray"))]
    if cur.required:
        title.append(("  [required]", A("red")))
    else:
        title.append(("  [optional]", A("dark_gray")))
    lines.append(title)
    if row.value_preview is not None:
        lines.append([(f"current value: {row.value_preview}", A("green"))])
    lines.append([("", 0)])

    desc = cur.description or "(no documentation available)"
    if app.crd and app.crd.kind in ("ValidatingAdmissionPolicy", "MutatingAdmissionPolicy") \
            and cur.name in ("expression", "messageExpression"):
        lines.append([("CEL evaluation context:", A("yellow", bold=True))])
        for v, d in CEL_VARS:
            lines.append([(f"  {v}", A("light_cyan")), (f"  — {d}", A("dark_gray"))])
        lines.append([("", 0)])
    for l in emit.wrap(desc, 62):
        lines.append([(l, 0)])
    lines.append([("", 0)])

    k = cur.kind
    if k.ty == "enum":
        lines.append([("Allowed values:", A("yellow", bold=True))])
        for v in k.values:
            mark = "  ● " if row.value_preview == v else "  ○ "
            lines.append([(f"{mark}{v}", 0)])
    elif k.ty == "str":
        if k.pattern:
            lines.append([(f"Must match: {k.pattern}", A("yellow"))])
    elif k.ty == "object":
        lines.append([(f"Contains {len(k.children or [])} options (required ones marked):",
                      A("yellow", bold=True))])
        for c in k.children or []:
            lines.append(_child_option_line(c))
    elif k.ty == "array":
        lines.append([(f"Array of {k.item.type_name()} items", A("yellow", bold=True))])
        if k.item_description:
            for l in emit.wrap(f"Each item: {k.item_description}", 62):
                lines.append([(l, 0)])
        children = k.item.object_children()
        if children is not None:
            lines.append([("Each item may set (required ones marked):", A("yellow", bold=True))])
            for c in children:
                lines.append(_child_option_line(c))
    elif k.ty == "map":
        lines.append([(f"Map — any keys allowed, values of type {k.value.type_name()}.",
                      A("yellow"))])
    elif k.ty == "freeform":
        lines.append([("Free-form — any fields allowed (enter inline YAML, e.g. {key: value}).",
                      A("yellow"))])
    elif k.ty == "quantity":
        lines.append([("Accepts an integer or a quantity string (e.g. 10Gi, 512Mi).",
                      A("yellow"))])
    if cur.default is not None:
        lines.append([("", 0)])
        lines.append([(f"Default: {cur.default}", A("green"))])
    return lines


# ---- top-level draw -------------------------------------------------------

def draw(stdscr, app):
    stdscr.erase()
    if app.screen == SCREEN_ROLE:
        draw_role(stdscr, app)
    elif app.screen == SCREEN_MENU:
        draw_menu(stdscr, app)
        draw_modal(stdscr, app)
        draw_docs_picker(stdscr, app)
    elif app.screen == SCREEN_BROWSER:
        draw_browser(stdscr, app)
        draw_modal(stdscr, app)
        draw_docs_picker(stdscr, app)
    elif app.screen == SCREEN_GENERATE:
        draw_generate(stdscr, app)
        draw_modal(stdscr, app)
    elif app.screen == SCREEN_DONE:
        draw_done(stdscr, app)
    elif app.screen == SCREEN_KUBECTL:
        draw_kubectl(stdscr, app)
    elif app.screen == SCREEN_HELM:
        draw_helm(stdscr, app)
        draw_modal(stdscr, app)
    elif app.screen == SCREEN_CONTEXTS:
        draw_contexts(stdscr, app)
    elif app.screen == SCREEN_CLUSTER:
        draw_cluster(stdscr, app)
    elif app.screen == SCREEN_LOGS:
        draw_logs(stdscr, app)
    elif app.screen == SCREEN_LIBRARY:
        draw_library(stdscr, app)
    elif app.screen == SCREEN_RESOURCES:
        draw_resources(stdscr, app)
    elif app.screen == SCREEN_EVENTS:
        draw_events(stdscr, app)
    elif app.screen == SCREEN_SECRET:
        draw_secret(stdscr, app)
    elif app.screen == SCREEN_HISTORY:
        draw_history(stdscr, app)
    elif app.screen == SCREEN_BACKUPS:
        draw_backups(stdscr, app)
    elif app.screen == SCREEN_DIAGRAM:
        draw_diagram(stdscr, app)
    elif app.screen == SCREEN_KEYS:
        draw_keyhelp(stdscr, app)
    elif app.screen == SCREEN_IMAGES:
        draw_images(stdscr, app)
        draw_modal(stdscr, app)
    elif app.screen == SCREEN_SECURITY:
        draw_security(stdscr, app)
    elif app.screen == SCREEN_NODES:
        draw_nodes(stdscr, app)
    elif app.screen == SCREEN_INGRESS:
        draw_ingress(stdscr, app)
    elif app.screen == SCREEN_STORAGE:
        draw_storage(stdscr, app)
    elif app.screen == SCREEN_RBAC:
        draw_rbac(stdscr, app)
    elif app.screen == SCREEN_HELMDIFF:
        draw_helmdiff(stdscr, app)
    elif app.screen == SCREEN_APPLYPLAN:
        draw_applyplan(stdscr, app)
    elif app.screen == SCREEN_VERSIONS:
        draw_versions(stdscr, app)
    elif app.screen == SCREEN_CLUSTERDIFF:
        draw_clusterdiff(stdscr, app)
    elif app.screen == SCREEN_PLUGINS:
        draw_plugins(stdscr, app)
    elif app.screen == SCREEN_PROFILES:
        draw_profiles(stdscr, app)
        draw_modal(stdscr, app)
    elif app.screen == SCREEN_NETPOL:
        draw_netpol(stdscr, app)
        draw_modal(stdscr, app)
    elif app.screen == SCREEN_CHANGELOG:
        draw_changelog(stdscr, app)
    elif app.screen == SCREEN_FINALIZERS:
        draw_finalizers(stdscr, app)
        draw_modal(stdscr, app)
    elif app.screen == SCREEN_WAITREADY:
        draw_waitready(stdscr, app)
    elif app.screen == SCREEN_STACKS:
        draw_stacks(stdscr, app)
        draw_modal(stdscr, app)
    elif app.screen == SCREEN_QUOTA:
        draw_quota(stdscr, app)
    elif app.screen == SCREEN_DRIFT:
        draw_drift(stdscr, app)
    elif app.screen == SCREEN_DELETEIMPACT:
        draw_deleteimpact(stdscr, app)
    elif app.screen == SCREEN_PORTFORWARDS:
        draw_portforwards(stdscr, app)
    elif app.screen == SCREEN_SERVICES:
        draw_services(stdscr, app)
        draw_modal(stdscr, app)


# ---- docs picker ----------------------------------------------------------

def draw_docs_picker(stdscr, app):
    if app.docs_sel is None:
        return
    docs = app.all_docs()
    n = len(docs)
    if n == 0:
        return
    ah, aw = stdscr.getmaxyx()
    w = 56
    h = min(n + 2, max(3, ah - 2))
    x, y, w, h = centered_abs(w, h, aw, ah)
    draw_box(stdscr, x, y, w, h,
             f" open documents ({n}) — Enter: edit · Esc: close ",
             "blue", A("cyan", bold=True))
    for i, (crd, values) in enumerate(docs):
        if y + 1 + i >= y + h - 1:
            break
        name = "(unnamed)"
        if isinstance(values, dict):
            meta = values.get("metadata")
            if isinstance(meta, dict) and isinstance(meta.get("name"), str):
                name = meta["name"]
        is_current = (i + 1 == n and app.crd is not None)
        text = f"{i + 1}. {crd.kind:<22} {name}"
        picked = i == app.docs_sel
        spans = [("▶ " if picked else "  ", A("light_green", bold=True)),
                 (text, A("yellow") if is_current else 0)]
        if is_current:
            spans.append(("  · editing", A("dark_gray", italic=True)))
        draw_spans(stdscr, y + 1 + i, x + 1, spans, max_x=x + w - 1)


# ---- role picker ----------------------------------------------------------

def draw_role(stdscr, app):
    ah, aw = stdscr.getmaxyx()
    x, y, w, h = shell(app.wide, aw, ah, 74, 78)
    draw_box(stdscr, x, y, w, h, " crdforge │ choose your role", "cyan",
             A("cyan", bold=True))
    top = y + 2
    opts = roles.options()
    for i, (key, label, desc) in enumerate(opts):
        price = i == app.role_sel
        row_y = top + i * 3
        if row_y + 2 >= y + h - 2:
            break
        spans = [("▶ " if price else "  ", A("light_green", bold=True)),
                 (f"{i + 1}. {label}", A("yellow", bold=True) if price else 0)]
        if app.role == key:
            spans.append(("  · current", A("dark_gray", italic=True)))
        draw_spans(stdscr, row_y, x + 1, spans, max_x=x + w - 1)
        draw_spans(stdscr, row_y + 1, x + 1,
                   [(f"    {desc}", A("dark_gray"))], max_x=x + w - 1)
    footer_y = y + h - 2
    draw_text(stdscr, footer_y, x + 1,
              " ↑↓ select · Enter choose · 1-5 quick pick · q quit",
              A("dark_gray"), max_x=x + w - 1)


# ---- menu -----------------------------------------------------------------

def draw_menu(stdscr, app):
    ah, aw = stdscr.getmaxyx()
    x, y, w, h = shell(app.wide, aw, ah, 74, 78)
    secs = sections()
    queued = "" if not app.staged else f"  · {len(app.staged) + 1} documents queued"
    if app.menu_page == "section" and app.menu_section is not None \
            and 0 <= app.menu_section < len(secs):
        title = f" crdforge │ {secs[app.menu_section][0]}{queued}"
    elif app.menu_page in MENU_GROUPS:
        title = f" crdforge │ {MENU_GROUPS[app.menu_page][0]}{queued}"
    elif app.menu_page == "crds":
        title = f" crdforge │ CRDs — choose an ecosystem{queued}"
    elif app.menu_page == "cli":
        title = f" crdforge │ CLI Tools{queued}"
    else:
        ctx = app.kube_context or (app.contexts_info or {}).get("current") or ""
        tag = f" · ctx: {ctx}" if ctx else ""
        role_tag = f" · role: {roles.role_label(app.role)}"
        title = f" crdforge — CRDs · Helm · CLI Tools · Cluster{tag}{role_tag}{queued}"
    draw_box(stdscr, x, y, w, h, title, "cyan", A("cyan", bold=True))

    top = y + 1
    list_top = y + 2
    footer_y = y + h - 2
    list_h = max(0, footer_y - list_top)
    if app.menu_search is not None:
        q = app.menu_search
        spans = [("/ ", A("cyan", bold=True)), (q, 0), (" ", A(rev=True))]
        draw_spans(stdscr, top, x + 1, spans, max_x=x + w - 1)

    entries = app.menu_entries()
    blocks = []
    sel_block = 0
    for row_ix, e in enumerate(entries):
        if e[0] == "section":
            if row_ix == app.menu_sel:
                sel_block = len(blocks)
            name, kinds = secs[e[1]]
            col = _SECTION_COLORS.get(name, "white")
            blocks.append([
                [(name, A(col, bold=True)), (f"  ({len(kinds)} kinds)", A("dark_gray"))],
                [("  pick a resource managed by this ecosystem ↵", A("dark_gray"))],
                [("", 0)],
            ])
        elif e[0] == "kind":
            if row_ix == app.menu_sel:
                sel_block = len(blocks)
            b = schema.BUNDLED[e[1]]
            col = _SECTION_COLORS.get(section_of(b), "white")
            tag = f"  · {section_of(b)}" if (app.menu_page != "section" or app.menu_search) else ""
            blocks.append([
                [(b.label, A(col, bold=True)),
                 (f"  {b.api_version}", A("dark_gray")),
                 (tag, A("dark_gray", italic=True))],
                [(f"  {b.blurb}", A("dark_gray"))],
                [("", 0)],
            ])
        elif e[0] == "group":
            if row_ix == app.menu_sel:
                sel_block = len(blocks)
            gname = e[1]
            glabel, items = MENU_GROUPS.get(gname, (gname, []))
            labels = []
            for it in items:
                if it[0] == "area":
                    labels.append("CRDs" if it[1] == "crds" else "CLI Tools")
                else:
                    labels.append({
                        "helm": "Helm", "library": "Manifest library",
                        "import": "Import", "cluster": "Dashboard",
                        "resources": "Resources", "events": "Events",
                        "logs": "Logs", "contexts": "Contexts",
                        "history": "History", "backups": "Backups",
                        "diagram": "Diagram", "imagepull": "Image puller",
                        "security": "Security", "nodes": "Node health",
                        "ingress": "Ingress/certs", "storage": "Storage",
                        "rbac": "RBAC", "netpol": "NetworkPolicy",
                        "plugins": "Plugins", "profiles": "Profiles",
                        "quota": "Quotas", "stacks": "Stacks",
                        "drift": "Folder drift",
                        "changelog": "Change log", "finalizers": "Finalizers",
                        "portforwards": "Port forwards", "services": "Services",
                    }.get(it[0], str(it[0])))
            blocks.append([
                [(glabel, A("light_cyan", bold=True)),
                 (f"  ({len(items)} sections)", A("dark_gray"))],
                [("  " + " · ".join(labels), A("dark_gray"))],
                [("", 0)],
            ])
        elif e[0] == "area":
            if row_ix == app.menu_sel:
                sel_block = len(blocks)
            if e[1] == "crds":
                n_kinds = len(schema.BUNDLED)
                blocks.append([
                    [("CRDs", A("light_cyan", bold=True)),
                     (f"  ({n_kinds} kinds · {len(secs)} ecosystems)", A("dark_gray"))],
                    [("  browse and edit CustomResourceDefinitions, native kinds,",
                      A("dark_gray"))],
                    [("  Kubeadm and node configuration schemas", A("dark_gray"))],
                    [("", 0)],
                ])
            else:
                from . import clitools
                tools = " · ".join(clitools.TOOL_KEYS[:6])
                blocks.append([
                    [("CLI Tools", A("light_cyan", bold=True)),
                     (f"  ({len(clitools.TOOL_KEYS)} builders · {tools}…)", A("dark_gray"))],
                    [("  interactive command builders for Kubernetes and platform CLIs,",
                      A("dark_gray"))],
                    [("  with flags, copy, and run actions", A("dark_gray"))],
                    [("", 0)],
                ])
        elif e[0] == "contexts":
            if row_ix == app.menu_sel:
                sel_block = len(blocks)
            cur = app.kube_context or (app.contexts_info or {}).get("current") or ""
            blocks.append([
                [("Cluster contexts", A("light_cyan", bold=True)),
                 (f"  (active: {cur or 'kubeconfig current'})", A("dark_gray"))],
                [("  switch the kubeconfig context used by builders, apply, diff,",
                  A("dark_gray"))],
                [("  logs and the dashboard (x)", A("dark_gray"))],
                [("", 0)],
            ])
        elif e[0] == "cluster":
            if row_ix == app.menu_sel:
                sel_block = len(blocks)
            blocks.append([
                [("Cluster dashboard", A("light_cyan", bold=True))],
                [("  namespaces, nodes, pod health, CPU/memory usage and logs", A("dark_gray"))],
                [("  for the selected context (l opens the log reader)", A("dark_gray"))],
                [("", 0)],
            ])
        elif e[0] == "import":
            if row_ix == app.menu_sel:
                sel_block = len(blocks)
            blocks.append([
                [("Import live object", A("light_cyan", bold=True))],
                [("  fetch an existing object from the selected context with", A("dark_gray"))],
                [("  kubectl get -o yaml and edit it in the builder (i)", A("dark_gray"))],
                [("", 0)],
            ])
        elif e[0] in ("logs", "context"):
            if row_ix == app.menu_sel:
                sel_block = len(blocks)
            blocks.append([
                [("Log reader" if e[0] == "logs" else "Context", A("light_cyan", bold=True))],
                [("  live kubectl data for the selected context", A("dark_gray"))],
                [("", 0)],
            ])
        elif e[0] == "library":
            if row_ix == app.menu_sel:
                sel_block = len(blocks)
            blocks.append([
                [("Saved manifest library", A("light_cyan", bold=True))],
                [("  browse files in save_dir: Enter edit · D diff · A apply · d delete", A("dark_gray"))],
                [("", 0)],
            ])
        elif e[0] == "resources":
            if row_ix == app.menu_sel:
                sel_block = len(blocks)
            blocks.append([
                [("Cluster resources", A("light_cyan", bold=True))],
                [("  pods, deployments, services and more: logs, delete, restart,", A("dark_gray"))],
                [("  scale and port-forward actions", A("dark_gray"))],
                [("", 0)],
            ])
        elif e[0] == "events":
            if row_ix == app.menu_sel:
                sel_block = len(blocks)
            blocks.append([
                [("Cluster events", A("light_cyan", bold=True))],
                [("  recent Kubernetes events for the selected context (e)", A("dark_gray"))],
                [("", 0)],
            ])
        elif e[0] == "history":
            if row_ix == app.menu_sel:
                sel_block = len(blocks)
            blocks.append([
                [("Command history", A("light_cyan", bold=True))],
                [("  saved CLI commands: Enter copy · R run · x remove (h)", A("dark_gray"))],
                [("", 0)],
            ])
        elif e[0] == "backups":
            if row_ix == app.menu_sel:
                sel_block = len(blocks)
            blocks.append([
                [("Backups", A("light_cyan", bold=True))],
                [("  back up manifests, Helm charts, node configs and diagrams;", A("dark_gray"))],
                [("  list and restore archives (b)", A("dark_gray"))],
                [("", 0)],
            ])
        elif e[0] == "diagram":
            if row_ix == app.menu_sel:
                sel_block = len(blocks)
            blocks.append([
                [("Deployment diagram", A("light_cyan", bold=True))],
                [("  boxes view and Mermaid text; save PNG + .mmd to diagram_dir (d)", A("dark_gray"))],
                [("", 0)],
            ])
        elif e[0] == "imagepull":
            if row_ix == app.menu_sel:
                sel_block = len(blocks)
            blocks.append([
                [("Image puller (mirrors)", A("light_cyan", bold=True))],
                [("  pull kubeadm / metrics-server images from configured mirrors", A("dark_gray"))],
                [("  and re-tag them as the original registry.k8s.io name (p)", A("dark_gray"))],
                [("", 0)],
            ])
        elif e[0] == "security":
            if row_ix == app.menu_sel:
                sel_block = len(blocks)
            blocks.append([
                [("Cluster security check", A("light_cyan", bold=True))],
                [("  scan pods, services, certs, and RBAC for weak spots (k)", A("dark_gray"))],
                [("", 0)],
            ])
        elif e[0] == "nodes":
            if row_ix == app.menu_sel:
                sel_block = len(blocks)
            blocks.append([
                [("Node health, cordon, drain", A("light_cyan", bold=True))],
                [("  node conditions, pressure, usage, cert expiry (n)", A("dark_gray"))],
                [("", 0)],
            ])
        elif e[0] == "ingress":
            if row_ix == app.menu_sel:
                sel_block = len(blocks)
            blocks.append([
                [("Ingress and certificates", A("light_cyan", bold=True))],
                [("  hosts, TLS secrets, cert-manager certs, expiry (t)", A("dark_gray"))],
                [("", 0)],
            ])
        elif e[0] == "storage":
            if row_ix == app.menu_sel:
                sel_block = len(blocks)
            blocks.append([
                [("PVC and storage", A("light_cyan", bold=True))],
                [("  PVCs, StorageClasses, Longhorn volumes (v)", A("dark_gray"))],
                [("", 0)],
            ])
        elif e[0] == "rbac":
            if row_ix == app.menu_sel:
                sel_block = len(blocks)
            blocks.append([
                [("RBAC visualizer", A("light_cyan", bold=True))],
                [("  who can do what; flag cluster-admin and wildcards (r)", A("dark_gray"))],
                [("", 0)],
            ])
        elif e[0] == "netpol":
            if row_ix == app.menu_sel:
                sel_block = len(blocks)
            blocks.append([
                [("NetworkPolicy builder", A("light_cyan", bold=True))],
                [("  fill a small rule form and preview NetworkPolicy YAML (y)", A("dark_gray"))],
                [("", 0)],
            ])
        elif e[0] == "plugins":
            if row_ix == app.menu_sel:
                sel_block = len(blocks)
            blocks.append([
                [("Plugins", A("light_cyan", bold=True))],
                [("  local YAML/JSON/Python actions from plugin_dir (u)", A("dark_gray"))],
                [("", 0)],
            ])
        elif e[0] == "profiles":
            if row_ix == app.menu_sel:
                sel_block = len(blocks)
            blocks.append([
                [("Shareable profiles", A("light_cyan", bold=True))],
                [("  save and load config profiles from profile_dir (m)", A("dark_gray"))],
                [("", 0)],
            ])
        elif e[0] == "quota":
            if row_ix == app.menu_sel:
                sel_block = len(blocks)
            blocks.append([
                [("Namespace quota view", A("light_cyan", bold=True))],
                [("  ResourceQuota usage and limits per namespace (Q)", A("dark_gray"))],
                [("", 0)],
            ])
        elif e[0] == "changelog":
            if row_ix == app.menu_sel:
                sel_block = len(blocks)
            blocks.append([
                [("Local change log", A("light_cyan", bold=True))],
                [("  applies, diffs and results recorded by crdforge (c)", A("dark_gray"))],
                [("", 0)],
            ])
        elif e[0] == "finalizers":
            if row_ix == app.menu_sel:
                sel_block = len(blocks)
            blocks.append([
                [("Stuck finalizer manager", A("light_cyan", bold=True))],
                [("  find and remove finalizers from terminating objects (j)", A("dark_gray"))],
                [("", 0)],
            ])
        elif e[0] == "portforwards":
            if row_ix == app.menu_sel:
                sel_block = len(blocks)
            blocks.append([
                [("Port-forward manager", A("light_cyan", bold=True))],
                [("  list background port-forwards, stop them, copy commands (P)", A("dark_gray"))],
                [("", 0)],
            ])
        elif e[0] == "services":
            if row_ix == app.menu_sel:
                sel_block = len(blocks)
            blocks.append([
                [("Services", A("light_cyan", bold=True))],
                [("  Git hosting, object storage, secret managers, registry (S)", A("dark_gray"))],
                [("", 0)],
            ])
        elif e[0] == "stacks":
            if row_ix == app.menu_sel:
                sel_block = len(blocks)
            blocks.append([
                [("Saved stacks and bundles", A("light_cyan", bold=True))],
                [("  apply related manifests together in saved order (a)", A("dark_gray"))],
                [("", 0)],
            ])
        elif e[0] == "drift":
            if row_ix == app.menu_sel:
                sel_block = len(blocks)
            blocks.append([
                [("Folder drift view", A("light_cyan", bold=True))],
                [("  compare saved manifests with the live cluster (g)", A("dark_gray"))],
                [("", 0)],
            ])
        elif e[0] == "helm":
            if row_ix == app.menu_sel:
                sel_block = len(blocks)
            blocks.append([
                [("Helm chart builder", A("light_cyan", bold=True))],
                [("  scaffold a Helm chart (Chart.yaml, values.yaml, templates/) and",
                  A("dark_gray"))],
                [("  generate templates from the CRDs you build",
                  A("dark_gray"))],
                [("", 0)],
            ])
        elif e[0] == "tool":
            if row_ix == app.menu_sel:
                sel_block = len(blocks)
            from . import clitools
            key = e[1]
            meta = clitools.TOOL_META[key]
            blocks.append([
                [(clitools.tool_title(key), A("light_cyan", bold=True)),
                 (f"  $ {meta['command']}", A("dark_gray"))],
                [(f"  {meta['blurb']}", A("dark_gray"))],
                [("", 0)],
            ])
        else:
            if row_ix == app.menu_sel:
                sel_block = len(blocks)
            blocks.append([
                [("Menu entry", A("light_cyan", bold=True))],
                [("  press Enter to open", A("dark_gray"))],
                [("", 0)],
            ])
    if not blocks:
        blocks.append([[("(no match)", A("dark_gray"))]])

    # scrolling in line space
    line_offsets = []
    total_lines = 0
    for b in blocks:
        line_offsets.append(total_lines)
        total_lines += len(b)
    sel_line = line_offsets[sel_block] if sel_block < len(line_offsets) else 0
    view_start = 0
    if total_lines > list_h:
        if sel_line < 0:
            view_start = 0
        elif sel_line + 3 > list_h:
            view_start = max(0, sel_line - list_h + 3)
    for bi, b in enumerate(blocks):
        start = line_offsets[bi]
        rev = bi == sel_block
        for li, spans in enumerate(b):
            screen_ln = start + li - view_start
            if 0 <= screen_ln < list_h:
                draw_spans(stdscr, list_top + screen_ln, x + 1,
                           spans if not rev else [(t, a | A(rev=True)) for t, a in spans],
                           max_x=x + w - 1)

    if app.menu_search is not None:
        hint = "type to filter · ↑↓ pick · Enter: open · Esc: close"
    elif app.menu_page == "section":
        hint = "↑↓ select · Enter edit · Esc back · / search this section · q quit"
    elif app.menu_page == "crds":
        hint = "↑↓ select ecosystem · Enter open · Esc back · / search all kinds · q quit"
    elif app.menu_page == "cli":
        hint = "↑↓ select tool · Enter open · Esc back · / search all · q quit"
    elif app.menu_page in MENU_GROUPS:
        hint = "↑↓ select · Enter open · Esc back · / search · F1 keys · q quit"
    else:
        hint = "↑↓ select group · Enter open · R role · F1 all keys · / search · q quit"
    if app.message is not None:
        draw_text(stdscr, footer_y, x + 1, f" {app.message}", A("yellow"), max_x=x + w - 1)
    else:
        draw_text(stdscr, footer_y, x + 1, hint, A("dark_gray"), max_x=x + w - 1)


# ---- browser --------------------------------------------------------------

def draw_browser(stdscr, app):
    ah, aw = stdscr.getmaxyx()
    body_top, body_bot = 1, ah - 2
    body_h = max(0, body_bot - body_top + 1)
    if app.search is not None:
        q, cursor = app.search
        spans = [("/ ", A("cyan", bold=True))]
        spans += _split_cursor_spans(q, cursor, prefix="")[1:]
        draw_spans(stdscr, 0, 0, spans, max_x=aw)
    else:
        kind = app.crd.kind if app.crd else ""
        api = app.crd.api_version if app.crd else ""
        spans = [
            (" crdforge ", A("cyan", bold=True)),
            ("│ ", 0),
            (kind, A(bold=True)),
            (f" · {api}", A("dark_gray")),
            (" · comments on" if app.comments else " · comments off", A("dark_gray")),
            (f" · view: {app.doc_mode}", A("dark_gray")),
        ]
        if app.staged:
            spans.append((f" · {len(app.staged) + 1} docs", A("light_yellow")))
        if getattr(app, "helm_mode", False):
            spans.append((" · HELM", A("light_cyan", bold=True)))
        if app.crd is not None and app.crd.kind == "Secret":
            stype = (app.values or {}).get("type") or "Opaque"
            req = ", ".join(secret.type_keys(stype)) or "none"
            spans.append((f" · secret type: {stype} (needs: {req})",
                          A("light_yellow")))
        draw_spans(stdscr, 0, 0, spans, max_x=aw)

    if app.doc_mode == HELP:
        left_w = aw * 44 // 100
        right_x, right_w = left_w, aw - left_w
    elif app.doc_mode == RENDER:
        left_w = aw // 2
        right_x, right_w = left_w, aw - left_w
    else:
        left_w = aw
        right_x, right_w = aw, 0

    draw_box(stdscr, 0, body_top, left_w, body_h, " configuration ", "blue",
             A("cyan", bold=True))
    content_x = 1
    list_top = body_top + 1
    list_h = max(0, body_h - 2)
    # tree scroll
    sel = min(app.tree_sel, max(0, len(app.rows) - 1))
    view_start = 0
    if sel >= list_h and list_h > 0:
        view_start = sel - list_h + 1
    for vi in range(list_h):
        idx = view_start + vi
        if idx >= len(app.rows):
            break
        row = app.rows[idx]
        spans = _tree_line(row)
        if idx == sel:
            spans = [(t, a | A(rev=True)) for t, a in spans]
        draw_spans(stdscr, list_top + vi, content_x, spans, max_x=left_w - 1)

    if app.doc_mode == HELP:
        row = app.selected()
        title = f" {path_str(row.path)} " if row else " documentation "
        draw_box(stdscr, right_x, body_top, right_w, body_h, title, "magenta",
                 A("magenta", bold=True))
        lines = doc_tooltip(app)
        avail = max(0, body_h - 2)
        for i, spans in enumerate(lines):
            y = body_top + 1 + i - app.doc_scroll
            if body_top + 1 <= y <= body_top + body_h - 2:
                draw_spans(stdscr, y, right_x + 1, spans, max_x=right_x + right_w - 1)
    elif app.doc_mode == RENDER:
        doc_count = len(app.staged) + (1 if app.crd is not None else 0)
        if app.render_focus:
            title = f" YAML render ({doc_count} docs) — Tab: back to tree "
        else:
            title = f" YAML render ({doc_count} docs) — Tab: scroll "
        draw_box(stdscr, right_x, body_top, right_w, body_h, title, "light_green",
                 A("light_green", bold=True))
        wrapped = []
        for ln in app.render_text.splitlines():
            wrapped.extend(_wrap_line(ln, max(1, right_w - 2)))
        avail = max(0, body_h - 2)
        for i in range(avail):
            wi = i + app.render_scroll
            if wi < len(wrapped):
                draw_text(stdscr, body_top + 1 + i, right_x + 1, wrapped[wi],
                          0, max_x=right_x + right_w - 1)
    elif app.doc_mode == HOVER:
        draw_hover(stdscr, app, body_top, body_h, ah, aw)

    # footer
    fy = ah - 1
    if app.render_focus:
        draw_text(stdscr, fy, 0, HINT_RENDER, A("dark_gray"), max_x=aw)
    elif app.search is not None:
        draw_text(stdscr, fy, 0, HINT_SEARCH, A("dark_gray"), max_x=aw)
    elif app.message is not None:
        draw_text(stdscr, fy, 0, f" {app.message}", A("yellow"), max_x=aw)
    else:
        hint = HINT_HELM if getattr(app, "helm_mode", False) else HINT_BROWSER
        draw_text(stdscr, fy, 0, hint, A("dark_gray"), max_x=aw)


def draw_hover(stdscr, app, body_top, body_h, ah, aw):
    if not app.rows:
        return
    lines = doc_tooltip(app)
    if not lines:
        return
    h = max(5, min(len(lines) + 2, ah // 2))
    w = max(30, min(aw * 42 // 100, aw - 2))
    row_y = body_top + 1 + max(0, app.tree_sel)
    y = max(0, min(row_y - 1, ah - h - 1))
    x = max(0, aw - w - 1)
    draw_box(stdscr, x, y, w, h, " help ", "magenta", A("magenta", bold=True))
    for i in range(min(len(lines), h - 2)):
        draw_spans(stdscr, y + 1 + i, x + 1, lines[i], max_x=x + w - 1)


# ---- generate / done ------------------------------------------------------

def draw_generate(stdscr, app):
    gen = app.gen
    if not gen:
        return
    ah, aw = stdscr.getmaxyx()
    if gen.error:
        draw_box(stdscr, 0, 0, aw, 3, " Output file (fix the error below) ", "red")
    else:
        draw_box(stdscr, 0, 0, aw, 3, " Output file ", "cyan")
    spans = _split_cursor_spans(gen.path_input, gen.cursor, prefix="")
    draw_spans(stdscr, 1, 1, spans, max_x=aw - 1)

    body_y = 3
    body_h = max(0, ah - 1 - body_y)
    if gen.warnings:
        wh = min(len(gen.warnings) + 2, body_h)
        draw_box(stdscr, 0, body_y, aw, wh,
                 " Required fields still missing — the manifest may be rejected ", "yellow")
        for i, wrn in enumerate(gen.warnings):
            if 1 + i < wh - 1:
                draw_text(stdscr, body_y + 1 + i, 1, f"! {wrn}", A("yellow"), max_x=aw - 1)
        body_y += wh
        body_h = max(0, ah - 1 - body_y)
    ptitle = " Preview "
    draw_box(stdscr, 0, body_y, aw, body_h, ptitle, "light_green",
             A("light_green", bold=True))
    lines = gen.preview.splitlines()
    for i in range(max(0, body_h - 2)):
        li = i + gen.scroll
        if li < len(lines):
            draw_text(stdscr, body_y + 1 + i, 1, lines[li], 0, max_x=aw - 1)

    if gen.error:
        footer = f" {gen.error} "
    elif getattr(gen, "node_export", False):
        footer = " Enter: save native file · Esc: back · ↑↓: scroll · F1 keys "
    else:
        footer = (" Enter: save · A: apply · D: diff · V: schema check · "
                  "M: diagram · F1 keys · Esc: back ")
    draw_text(stdscr, ah - 1, 0, footer, A("dark_gray"), max_x=aw)


def draw_done(stdscr, app):
    ah, aw = stdscr.getmaxyx()
    res = app.done_result or {
        "title": "✓ Manifest written", "path": app.written or "manifest",
        "output": "", "ok": True,
    }
    title = res.get("title") or "Done"
    ok = res.get("ok", True)
    path = res.get("path") or app.written or ""
    output = res.get("output") or ""
    border = "green" if ok else "red"
    x, y, w, h = centered_pct(80 if output else 60, 80 if output else 60, aw, ah)
    draw_box(stdscr, x, y, w, h, f" {title} ", border,
             A(border, bold=True))
    draw_text(stdscr, y + 1, x + 2, path, A("light_green"), max_x=x + w - 2)
    out_lines = output.splitlines() if output else []
    body_top = y + 3
    body_h = max(0, h - 5)
    scroll = max(0, getattr(app, "done_scroll", 0))
    if out_lines:
        for i in range(body_h):
            idx = scroll + i
            if idx >= len(out_lines):
                break
            line = out_lines[idx]
            attr = A("red") if line.startswith(("-", "<")) else (
                A("green") if line.startswith(("+", ">")) else 0)
            if line.startswith("diff "):
                attr = A("cyan", bold=True)
            draw_text(stdscr, body_top + i, x + 2, line, attr, max_x=x + w - 2)
    hint = "r: back · g: generate · F1 keys · q: quit"
    if res.get("action") in ("dryrun", "helm-dryrun"):
        hint = "A: apply now · " + hint
    if res.get("action") == "apply" and res.get("ok"):
        hint = "w: wait for ready · " + hint
    if out_lines:
        hint = "↑↓: scroll · " + hint
    draw_text(stdscr, y + h - 2, x + 2, hint, A("dark_gray"), max_x=x + w - 2)


def draw_contexts(stdscr, app):
    ah, aw = stdscr.getmaxyx()
    x, y, w, h = shell(app.wide, aw, ah, 74, 78)
    info = app.contexts_info or {}
    cur = app.kube_context or info.get("current") or ""
    draw_box(stdscr, x, y, w, h,
             f" Cluster contexts — active: {cur or 'kubeconfig current'} ",
             "cyan", A("cyan", bold=True))
    top = y + 2
    footer_y = y + h - 2
    hint = "↑↓ select · Enter: use · r: reload · F1 keys · Esc: back · q: quit"
    if info.get("error"):
        draw_text(stdscr, top, x + 2,
                  "! " + str(info["error"]), A("yellow"), max_x=x + w - 2)
        top += 2
    opts = app.context_options()
    if not opts[1:]:
        draw_text(stdscr, top, x + 2,
                  "(no contexts found — is kubectl installed and KUBECONFIG set?)",
                  A("dark_gray"), max_x=x + w - 2)
    for i, name in enumerate(opts):
        row = top + i
        if row >= footer_y:
            break
        if i == app.context_sel:
            attr = A(rev=True)
        else:
            attr = A("light_green", bold=True) if name and name == cur else 0
        label = "(use kubeconfig current context)" if i == 0 else name
        if i == 0:
            label += f"  — current: {info.get('current') or 'unknown'}"
        draw_text(stdscr, row, x + 2, label, attr, max_x=x + w - 2)
    if app.message:
        draw_text(stdscr, footer_y, x + 1, " " + app.message, A("yellow"), max_x=x + w - 1)
    else:
        draw_text(stdscr, footer_y, x + 1, hint, A("dark_gray"), max_x=x + w - 1)


def _bar(pct, width=18):
    try:
        value = max(0.0, min(100.0, float(pct or 0)))
    except (TypeError, ValueError):
        value = 0.0
    filled = int(round(width * value / 100.0))
    return "█" * filled + "░" * (width - filled)


def _usage_attr(pct):
    if pct is None:
        return A("dark_gray")
    if pct >= 90:
        return A("red")
    if pct >= 75:
        return A("yellow")
    return A("green")


def draw_cluster(stdscr, app):
    ah, aw = stdscr.getmaxyx()
    x, y, w, h = shell(app.wide, aw, ah, 96, 94)
    data = app.cluster_data or {}
    title = f" Cluster dashboard — {data.get('context') or app.context_label()} "
    if app.watch:
        title = title[:-1] + " · WATCH ON " 
    draw_box(stdscr, x, y, w, h, title, "cyan", A("cyan", bold=True))
    lines = []
    if data.get("error"):
        lines.append(("! " + str(data["error"]), A("red")))
    server = data.get("server") or {}
    header = f"Kubernetes version: {data.get('version', 'unknown')}"
    if server.get("platform"):
        header += f"  ·  platform: {server['platform']}"
    lines.append((header, 0))
    nodes = data.get("nodes") or []
    node_total = data.get("node_count", len(nodes))
    ready = data.get("ready_nodes", sum(1 for n in nodes if n.get("ready")))
    lines.append((f"Nodes ready   {_bar(100.0 * ready / node_total if node_total else 0.0)}  "
                  f"{ready}/{node_total} ({100.0 * ready / node_total if node_total else 0.0:.0f}%)",
                  A("green") if node_total and ready == node_total else A("yellow" if ready else "red")))
    ns = data.get("namespaces") or []
    lines.append((f"Namespaces: {data.get('namespace_count', len(ns))}", A("light_cyan", bold=True)))
    if ns:
        lines.append(("  " + ", ".join(ns[:12]) + (f" … (+{len(ns) - 12})" if len(ns) > 12 else ""), A("dark_gray")))

    usage = data.get("usage") or []
    node_usage = data.get("node_usage") or []
    summary = data.get("summary") or {}
    usage_by_name = {u.get("name"): u for u in node_usage}
    lines.append(("", 0))
    lines.append(("Cluster resource usage (gauges)", A("light_cyan", bold=True)))
    if usage or node_usage:
        cpu_avg = summary.get("cpu_pct")
        mem_avg = summary.get("mem_pct")
        if cpu_avg is not None:
            lines.append((f"  CPU average   {_bar(cpu_avg)}  {cpu_avg:5.1f}%", _usage_attr(cpu_avg)))
        if mem_avg is not None:
            lines.append((f"  Memory average {_bar(mem_avg)}  {mem_avg:5.1f}%", _usage_attr(mem_avg)))
        if node_usage:
            for u in node_usage[:16]:
                name = str(u.get("name") or "")
                cpu_pct = u.get("cpu_pct")
                mem_pct = u.get("mem_pct")
                cpu_txt = f"{cpu_pct:5.1f}%" if cpu_pct is not None else str(u.get("cpu_text") or "?")
                mem_txt = f"{mem_pct:5.1f}%" if mem_pct is not None else str(u.get("mem_text") or "?")
                lines.append((f"  {name[:22]:<22} cpu {_bar(cpu_pct, 12)} {cpu_txt}  "
                              f"mem {_bar(mem_pct, 12)} {mem_txt}",
                              _usage_attr(max(cpu_pct or 0, mem_pct or 0))))
                lines.append((f"  {'':<22} cpu used {u.get('cpu', '?')}  ·  mem used {u.get('mem', '?')}",
                              A("dark_gray")))
        else:
            for u in usage[:12]:
                lines.append(("  " + u, 0))
    else:
        lines.append(("  (metrics unavailable: " + str(data.get("usage_error") or "no data") + ")", A("dark_gray")))

    pods = data.get("pods") or {}
    total = int(pods.get("total") or 0)
    lines.append(("", 0))
    lines.append((f"Pods — {total} total  ·  restarts {data.get('pod_restarts', 0)}  ·  "
                  f"crashloop {data.get('pod_crashloop', 0)}", A("light_cyan", bold=True)))
    for key, label in (("running", "running"), ("pending", "pending"),
                       ("failed", "failed"), ("succeeded", "succeeded"),
                       ("other", "other")):
        val = int(pods.get(key) or 0)
        if key == "other" and not val:
            continue
        pct = (100.0 * val / total) if total else 0.0
        attr = A("green") if key == "running" else (
            A("red") if key == "failed" else (
                A("yellow") if key == "pending" else A("dark_gray")))
        lines.append((f"  {label:<10} {_bar(pct)}  {val:>4} ({pct:4.1f}%)", attr))

    ns_counts = data.get("pod_namespace_counts") or {}
    if ns_counts:
        lines.append(("", 0))
        lines.append(("Pods per namespace", A("light_cyan", bold=True)))
        max_count = max(ns_counts.values()) or 1
        for nsname, count in list(ns_counts.items())[:10]:
            bar = _bar(100.0 * count / max_count, 14)
            lines.append((f"  {nsname[:20]:<20} {bar} {count}", A("light_cyan")))
        if len(ns_counts) > 10:
            lines.append((f"  … (+{len(ns_counts) - 10} more namespaces)", A("dark_gray")))

    workloads = data.get("workloads") or {}
    if workloads:
        lines.append(("", 0))
        lines.append(("Workloads: " + "  ·  ".join(f"{k} {v}" for k, v in workloads.items()),
                      A("light_cyan", bold=True)))

    problems = data.get("problem_pods") or []
    if problems:
        lines.append(("", 0))
        lines.append(("Pods needing attention", A("yellow", bold=True)))
        for p in problems[:10]:
            note = "CrashLoopBackOff" if p.get("crashloop") else str(p.get("phase") or "?")
            attr = A("red") if p.get("crashloop") or str(p.get("phase")).lower() == "failed" else A("yellow")
            lines.append((f"  {p.get('namespace', '')}/{p.get('name', '')}  {note}  "
                          f"restarts {p.get('restarts', 0)}", attr))

    top_pods = data.get("top_pods") or []
    if top_pods:
        lines.append(("", 0))
        lines.append(("Top pods (kubectl top pods -A)", A("light_cyan", bold=True)))
        for p in top_pods[:10]:
            lines.append((f"  {p.get('namespace', '')}/{p.get('name', '')}  "
                          f"cpu {p.get('cpu', '?')}  mem {p.get('mem', '?')}", 0))

    lines.append(("", 0))
    lines.append((f"Node details ({len(nodes)})", A("light_cyan", bold=True)))
    if not nodes:
        lines.append(("  (no nodes reported)", A("dark_gray")))
    for n in nodes:
        mark = "●" if n.get("ready") else "○"
        state = "Ready" if n.get("ready") else "NotReady"
        roles = ",".join(n.get("roles") or []) or "-"
        ip = n.get("internal_ip") or n.get("external_ip") or "-"
        attr = A("green") if n.get("ready") else A("red")
        lines.append((f"  {mark} {n.get('name', '')}  {state}  role={roles}  ip={ip}", attr))
        meta = []
        if n.get("kubelet"):
            meta.append(f"kubelet {n['kubelet']}")
        if n.get("runtime"):
            meta.append(f"runtime {n['runtime']}")
        if n.get("kernel"):
            meta.append(f"kernel {n['kernel']}")
        if n.get("architecture"):
            meta.append(f"arch {n['architecture']}")
        if n.get("os"):
            meta.append(str(n["os"]))
        if meta:
            lines.append(("      " + "  ·  ".join(meta), A("dark_gray")))
        cap = []
        cpu_cap = n.get("cpu_allocatable") or n.get("cpu_capacity")
        mem_cap = n.get("mem_allocatable") or n.get("mem_capacity")
        pods_cap = n.get("pods_allocatable") or n.get("pods_capacity")
        if cpu_cap:
            cap.append(f"cpu {cpu_cap}")
        if mem_cap:
            cap.append(f"mem {mem_cap}")
        if pods_cap:
            cap.append(f"pods {pods_cap}")
        u = usage_by_name.get(n.get("name"))
        if u:
            cap.append(f"used cpu {u.get('cpu', '?')} ({u.get('cpu_text', '?')})")
            cap.append(f"mem {u.get('mem', '?')} ({u.get('mem_text', '?')})")
        if cap:
            lines.append(("      " + "  ·  ".join(cap), A("dark_gray")))
        flags = []
        if n.get("unschedulable"):
            flags.append("unschedulable (cordoned)")
        if n.get("pressure"):
            flags.append("pressure: " + ", ".join(n["pressure"]))
        if n.get("taints"):
            flags.append("taints: " + ", ".join(n["taints"]))
        if n.get("external_ip"):
            flags.append(f"external ip {n['external_ip']}")
        if flags:
            lines.append(("      " + "  ·  ".join(flags), A("yellow")))

    body_top = y + 2
    body_h = max(0, h - 4)
    scroll = max(0, getattr(app, "cluster_scroll", 0))
    for i in range(body_h):
        idx = scroll + i
        if idx >= len(lines):
            break
        text, attr = lines[idx]
        draw_text(stdscr, body_top + i, x + 2, text, attr, max_x=x + w - 2)
    footer_y = y + h - 2
    if app.message:
        draw_text(stdscr, footer_y, x + 1, " " + app.message, A("yellow"), max_x=x + w - 1)
    else:
        draw_text(stdscr, footer_y, x + 1,
                  ("WATCH ON · " if app.watch else "") + "l logs · e events · R resources · c contexts · W watch · r refresh · F1 keys · Esc menu",
                  A("dark_gray"), max_x=x + w - 1)


def draw_logs(stdscr, app):
    ah, aw = stdscr.getmaxyx()
    st = app.logs_state or {}
    x, y, w, h = shell(app.wide, aw, ah, 90, 90)
    ctx = app.context_label()
    footer_y = y + h - 2
    if st.get("view") == "view":
        pod = st.get("pod") or {}
        title = f" Logs — {pod.get('namespace', '')}/{pod.get('name', '')} · {ctx} "
        draw_box(stdscr, x, y, w, h, title, "cyan", A("cyan", bold=True))
        text = st.get("text") or "(no log output)"
        lines = text.splitlines()
        m = st.get("metrics") or {}
        size = int(m.get("bytes") or 0)
        if size >= 1048576:
            size_txt = f"{size / 1048576:.1f}MB"
        elif size >= 1024:
            size_txt = f"{size / 1024:.1f}KB"
        else:
            size_txt = f"{size}B"
        summary = (f"lines {m.get('lines', 0)}  ·  {size_txt}  ·  "
                   f"errors {m.get('errors', 0)}  ·  warnings {m.get('warnings', 0)}  ·  "
                   f"fatals {m.get('fatals', 0)}")
        draw_text(stdscr, y + 1, x + 2, summary, A("light_cyan"), max_x=x + w - 2)
        matches = st.get("matches") or []
        if st.get("search_input") is not None:
            inp = st.get("search_input") or ""
            draw_text(stdscr, y + 2, x + 2, f"/ {inp}_", A("cyan", bold=True),
                      max_x=x + w - 2)
        elif st.get("search"):
            q = st.get("search")
            if matches:
                cur = st.get("match_sel", 0) + 1
                line = (f"filter: \"{q}\" · match {cur}/{len(matches)} "
                        "(n next · N prev · c clear · / edit)")
            else:
                line = f"filter: \"{q}\" · no matches (c clear · / edit)"
            draw_text(stdscr, y + 2, x + 2, line, A("yellow"), max_x=x + w - 2)
        else:
            draw_text(stdscr, y + 2, x + 2, "press / to search these logs",
                      A("dark_gray"), max_x=x + w - 2)
        body_top = y + 3
        body_h = max(0, footer_y - body_top)
        scroll = max(0, st.get("scroll", 0))
        q = (st.get("search") or "").strip().lower()
        current_match = None
        if matches and st.get("match_sel", 0) < len(matches):
            current_match = matches[st.get("match_sel", 0)]
        for i in range(body_h):
            idx = scroll + i
            if idx >= len(lines):
                break
            attr = 0
            if q and q in lines[idx].lower():
                attr = A("yellow", bold=True)
                if idx == current_match:
                    attr = attr | A(rev=True)
            draw_text(stdscr, body_top + i, x + 2, lines[idx], attr, max_x=x + w - 2)
        draw_text(stdscr, footer_y, x + 1,
                  "↑↓/PgUp/PgDn scroll · / search · n/N match · c clear · F1 keys · b/Esc list",
                  A("dark_gray"), max_x=x + w - 1)
        return
    title = f" Log reader — {ctx} · pick a pod "
    draw_box(stdscr, x, y, w, h, title, "cyan", A("cyan", bold=True))
    pods = st.get("pods") or []
    top = y + 2
    if st.get("error"):
        draw_text(stdscr, top, x + 2, "! " + str(st["error"]), A("yellow"), max_x=x + w - 2)
        top += 2
    if not pods:
        draw_text(stdscr, top, x + 2, "(no pods found in this context)", A("dark_gray"), max_x=x + w - 2)
    avail = max(0, footer_y - top)
    sel = max(0, st.get("sel", 0))
    start = 0 if sel < avail else sel - avail + 1
    for i in range(avail):
        idx = start + i
        if idx >= len(pods):
            break
        pod = pods[idx]
        label = (f"{pod.get('namespace', ''):<18} {pod.get('name', ''):<38} "
                 f"{pod.get('phase', ''):<10} restarts:{pod.get('restarts', 0)}")
        attr = A(rev=True) if idx == sel else 0
        draw_text(stdscr, top + i, x + 2, label, attr, max_x=x + w - 2)
    if app.message:
        draw_text(stdscr, footer_y, x + 1, " " + app.message, A("yellow"), max_x=x + w - 1)
    else:
        draw_text(stdscr, footer_y, x + 1,
                  "↑↓ pick pod · Enter: read logs · r: reload · F1 keys · Esc: back · q: quit",
                  A("dark_gray"), max_x=x + w - 1)


def _draw_message_or_hint(stdscr, app, x, y, w, hint):
    if app.message:
        draw_text(stdscr, y, x + 1, " " + app.message, A("yellow"), max_x=x + w - 1)
    else:
        draw_text(stdscr, y, x + 1, hint, A("dark_gray"), max_x=x + w - 1)


def _window(sel, total, height):
    if total <= height or height <= 0:
        return 0
    if sel < height:
        return 0
    return min(sel - height + 1, max(0, total - height))


def draw_library(stdscr, app):
    ah, aw = stdscr.getmaxyx()
    st = app.library_state or {}
    x, y, w, h = shell(app.wide, aw, ah, 88, 86)
    title = f" Saved manifest library — {st.get('dir', '.')} "
    draw_box(stdscr, x, y, w, h, title, "cyan", A("cyan", bold=True))
    top = y + 2
    footer_y = y + h - 2
    files = st.get("files") or []
    if st.get("error"):
        draw_text(stdscr, top, x + 2, "! " + str(st["error"]), A("red"), max_x=x + w - 2)
        top += 2
    if not files:
        draw_text(stdscr, top, x + 2,
                  "(no manifests found — save one from the Generate screen with g)",
                  A("dark_gray"), max_x=x + w - 2)
    avail = max(0, footer_y - top - 1)
    sel = max(0, st.get("sel", 0))
    start = _window(sel, len(files), avail)
    if files:
        draw_text(stdscr, top, x + 2,
                  f"{'NAME':<40} {'SIZE':>9}  MODIFIED", A("dark_gray"), max_x=x + w - 2)
    for i in range(avail):
        idx = start + i
        if idx >= len(files):
            break
        row = files[idx]
        when = time.strftime("%Y-%m-%d %H:%M", time.localtime(row.get("mtime", 0)))
        label = f"{row.get('name', ''):<40} {row.get('size', 0):>8} B  {when}"
        attr = A(rev=True) if idx == sel else 0
        draw_text(stdscr, top + 1 + i, x + 2, label, attr, max_x=x + w - 2)
    if st.get("confirm"):
        hint = f" press d again to delete {os.path.basename(st['confirm'])} · any other key cancels "
    else:
        hint = ("↑↓ · Enter open · e external editor · D diff · C compare · v versions · "
                "A apply · s stack · d del · F1 · Esc")
    _draw_message_or_hint(stdscr, app, x, footer_y, w, hint)


def draw_resources(stdscr, app):
    ah, aw = stdscr.getmaxyx()
    st = app.resource_state or {}
    ctx = app.context_label()
    kind = st.get("kind", "pods")
    ns = st.get("namespace") or "all namespaces"
    x, y, w, h = shell(app.wide, aw, ah, 92, 90)
    title = f" Cluster resources — {kind} · {ns} · {ctx} "
    if app.watch:
        title = title[:-1] + " · WATCH ON "
    draw_box(stdscr, x, y, w, h, title, "cyan", A("cyan", bold=True))
    top = y + 2
    footer_y = y + h - 2
    if st.get("error"):
        draw_text(stdscr, top, x + 2, "! " + str(st["error"]), A("yellow"), max_x=x + w - 2)
        top += 2
    rows = st.get("rows") or []
    if not rows:
        draw_text(stdscr, top, x + 2, f"(no {kind} found)", A("dark_gray"), max_x=x + w - 2)
    header = f"{'NAME':<34} {'NAMESPACE':<16} {'STATUS':<14} DETAIL"
    draw_text(stdscr, top, x + 2, header, A("dark_gray"), max_x=x + w - 2)
    avail = max(0, footer_y - top - 1)
    sel = max(0, st.get("sel", 0))
    start = _window(sel, len(rows), avail)
    selected = st.get("selected") or set()
    for i in range(avail):
        idx = start + i
        if idx >= len(rows):
            break
        row = rows[idx]
        mark = "[x] " if (kind, row.get("namespace") or "", row.get("name") or "") in selected else "[ ] "
        label = (f"{mark}{row.get('name', ''):<30} {(row.get('namespace') or '-'):<16} "
                 f"{row.get('status', ''):<14} {row.get('detail', '')}")
        attr = A(rev=True) if idx == sel else 0
        draw_text(stdscr, top + 1 + i, x + 2, label, attr, max_x=x + w - 2)
    if st.get("confirm"):
        if st.get("confirm") == "MULTI-DELETE":
            hint = " press X again to delete all marked rows · any other key cancels "
        else:
            hint = f" press d again to delete {st['confirm']} · any other key cancels "
    else:
        hint = (("WATCH ON · " if app.watch else "") +
                "↑↓ · Space mark · X del marked · T restart marked · L label · Enter logs · "
                "d del · I impact · R restart · s scale · p forward · P forwards · W watch · k kind · n ns · F1 · Esc")
    _draw_message_or_hint(stdscr, app, x, footer_y, w, hint)


def draw_events(stdscr, app):
    ah, aw = stdscr.getmaxyx()
    st = app.events_state or {}
    ctx = app.context_label()
    ns = st.get("namespace") or "all namespaces"
    x, y, w, h = shell(app.wide, aw, ah, 94, 92)
    draw_box(stdscr, x, y, w, h, f" Cluster events — {ns} · {ctx} ", "cyan",
             A("cyan", bold=True))
    top = y + 1
    footer_y = y + h - 2
    metrics = st.get("metrics") or {}
    all_events = st.get("events") or []
    total = metrics.get("total", len(all_events))
    warns = metrics.get("warnings", 0)
    normal = metrics.get("normal", 0)
    warn_pct = (100.0 * warns / total) if total else 0.0
    metric_line = (f"Events {total}  ·  warnings {warns}  ·  normal {normal}")
    if metrics.get("other"):
        metric_line += f"  ·  other {metrics.get('other')}"
    metric_line += (f"  ·  objects {metrics.get('objects', 0)}  ·  "
                    f"namespaces {metrics.get('namespaces', 0)}")
    if metrics.get("top_reason"):
        metric_line += f"  ·  top reason {metrics.get('top_reason')}"
    draw_text(stdscr, top, x + 2, metric_line, A("light_cyan"), max_x=x + w - 2)
    top += 1
    bar_line = (f"warning {_bar(warn_pct)} {warns} ({warn_pct:4.1f}%)   "
                f"normal {_bar(100.0 - warn_pct if total else 0.0)} {normal}")
    draw_text(stdscr, top, x + 2, bar_line,
              A("yellow") if warns else A("green"), max_x=x + w - 2)
    top += 1
    if st.get("search_input") is not None:
        draw_text(stdscr, top, x + 2, f"/ {st.get('search_input') or ''}_",
                  A("cyan", bold=True), max_x=x + w - 2)
    elif st.get("search"):
        shown = len(st.get("visible") if "visible" in st else all_events)
        draw_text(stdscr, top, x + 2,
                  f"filter: \"{st['search']}\" — showing {shown} of {len(all_events)} "
                  "(c clear · / edit)", A("yellow"), max_x=x + w - 2)
    else:
        draw_text(stdscr, top, x + 2, "press / to search events", A("dark_gray"),
                  max_x=x + w - 2)
    top += 1
    if st.get("error"):
        draw_text(stdscr, top, x + 2, "! " + str(st["error"]), A("yellow"), max_x=x + w - 2)
        top += 2
    events = st.get("visible") if "visible" in st else all_events
    if not events:
        msg = ("(no events match this search)" if st.get("search")
               else "(no events found in this context)")
        draw_text(stdscr, top, x + 2, msg, A("dark_gray"), max_x=x + w - 2)
    avail = max(0, footer_y - top)
    sel = max(0, st.get("sel", 0))
    start = _window(sel, len(events), avail)
    for i in range(avail):
        idx = start + i
        if idx >= len(events):
            break
        ev = events[idx]
        when = str(ev.get("time") or "")[:19].replace("T", " ")
        label = (f"{ev.get('type', ''):<8} {ev.get('reason', ''):<20} "
                 f"{ev.get('object', ''):<32} {ev.get('namespace', ''):<12} "
                 f"x{ev.get('count', 1)}  {when}  {ev.get('message', '')}")
        attr = A("red") if ev.get("type") == "Warning" else 0
        if idx == sel:
            attr = attr | A(rev=True)
        draw_text(stdscr, top + i, x + 2, label, attr, max_x=x + w - 2)
    _draw_message_or_hint(stdscr, app, x, footer_y, w,
                          ("WATCH ON · " if app.watch else "") +
                          "↑↓ pick · / search · c clear · n namespace · W watch · r reload · F1 keys · Esc back")


def draw_secret(stdscr, app):
    ah, aw = stdscr.getmaxyx()
    st = app.secret_view or {}
    info = st.get("info") or {}
    ctx = app.context_label()
    x, y, w, h = shell(app.wide, aw, ah, 88, 86)
    stype = info.get("type") or "Opaque"
    draw_box(stdscr, x, y, w, h, f" Secret view — {stype} · {ctx} ", "cyan",
             A("cyan", bold=True))
    top = y + 2
    footer_y = y + h - 2
    desc = info.get("description") or secret.type_description(stype)
    draw_text(stdscr, top, x + 2, desc, A("dark_gray"), max_x=x + w - 2)
    top += 1
    req = info.get("required") or []
    if req:
        draw_text(stdscr, top, x + 2, "required keys for this type: " + ", ".join(req),
                  A("light_cyan"), max_x=x + w - 2)
    else:
        draw_text(stdscr, top, x + 2, "no required keys for this type",
                  A("dark_gray"), max_x=x + w - 2)
    top += 1
    entries = info.get("entries") or []
    if not entries:
        draw_text(stdscr, top + 1, x + 2, "(no data or stringData entries)",
                  A("dark_gray"), max_x=x + w - 2)
    avail = max(0, footer_y - top - 1)
    sel = max(0, st.get("sel", 0))
    start = _window(sel, len(entries), avail)
    draw_text(stdscr, top, x + 2, f"{'FIELD':<12} {'KEY':<30} VALUE",
              A("dark_gray"), max_x=x + w - 2)
    revealed = st.get("revealed") or set()
    for i in range(avail):
        idx = start + i
        if idx >= len(entries):
            break
        e = entries[idx]
        if e.get("missing"):
            shown = "<missing — required for this type>"
            attr = A("yellow")
        elif (e.get("field"), e.get("key")) in revealed:
            val = e.get("value")
            shown = "" if val is None else str(val).replace("\n", "\\n")
            if e.get("binary"):
                shown = f"[binary] {shown}"
            if e.get("error"):
                shown = f"[error: {e['error']}]"
            attr = A("light_green")
        else:
            shown = "••••••••" + ("  (binary)" if e.get("binary") else "")
            attr = A("dark_gray")
        label = f"{e.get('field', ''):<12} {e.get('key', ''):<30} {shown}"
        if idx == sel:
            attr = attr | A(rev=True)
        draw_text(stdscr, top + 1 + i, x + 2, label, attr, max_x=x + w - 2)
    _draw_message_or_hint(stdscr, app, x, footer_y, w,
                          "↑↓ pick · v/Enter reveal · c copy · F1 keys · Esc back")


def draw_history(stdscr, app):
    ah, aw = stdscr.getmaxyx()
    items = app.history or []
    x, y, w, h = shell(app.wide, aw, ah, 88, 86)
    draw_box(stdscr, x, y, w, h, " Command history ", "cyan", A("cyan", bold=True))
    top = y + 2
    footer_y = y + h - 2
    if not items:
        draw_text(stdscr, top, x + 2,
                  "(no commands yet — copy or run a command in a CLI builder)",
                  A("dark_gray"), max_x=x + w - 2)
    avail = max(1, footer_y - top)
    sel = max(0, app.history_sel)
    start = _window(sel, len(items), avail)
    for i in range(avail):
        idx = start + i
        if idx >= len(items):
            break
        attr = A(rev=True) if idx == sel else 0
        draw_text(stdscr, top + i, x + 2,
                  f"{idx + 1:>3}. {items[idx]}", attr, max_x=x + w - 2)
    _draw_message_or_hint(stdscr, app, x, footer_y, w,
                          "↑↓ pick · Enter copy · R run · x remove · F1 keys · Esc back")


def draw_backups(stdscr, app):
    ah, aw = stdscr.getmaxyx()
    st = app.backups_state or {}
    x, y, w, h = shell(app.wide, aw, ah, 88, 86)
    draw_box(stdscr, x, y, w, h, f" Backups — {st.get('dir', 'backups')} ", "cyan",
             A("cyan", bold=True))
    top = y + 2
    footer_y = y + h - 2
    if st.get("error"):
        draw_text(stdscr, top, x + 2, "! " + str(st["error"]), A("red"), max_x=x + w - 2)
        top += 2
    items = st.get("backups") or []
    if not items:
        draw_text(stdscr, top, x + 2,
                  "(no backups yet — press b to back up manifests, charts and node configs)",
                  A("dark_gray"), max_x=x + w - 2)
    else:
        draw_text(stdscr, top, x + 2, f"{'ARCHIVE':<46} {'SIZE':>10}  CREATED",
                  A("dark_gray"), max_x=x + w - 2)
    avail = max(0, footer_y - top - 1)
    sel = max(0, st.get("sel", 0))
    start = _window(sel, len(items), avail)
    for i in range(avail):
        idx = start + i
        if idx >= len(items):
            break
        row = items[idx]
        when = time.strftime("%Y-%m-%d %H:%M", time.localtime(row.get("mtime", 0)))
        kb = row.get("size", 0) / 1024.0
        label = f"{row.get('name', ''):<46} {kb:>8.1f}KB  {when}"
        attr = A(rev=True) if idx == sel else 0
        draw_text(stdscr, top + 1 + i, x + 2, label, attr, max_x=x + w - 2)
    if st.get("confirm"):
        hint = f" press d again to delete {st['confirm']} · any other key cancels "
    else:
        hint = ("b create · x restore · d delete · r reload · F1 keys · Esc back")
    _draw_message_or_hint(stdscr, app, x, footer_y, w, hint)


def draw_diagram(stdscr, app):
    ah, aw = stdscr.getmaxyx()
    st = app.diagram_state or {}
    model = st.get("model") or {}
    ctx = app.context_label()
    view = st.get("view") or "boxes"
    x, y, w, h = shell(app.wide, aw, ah, 92, 90)
    title = f" Deployment view — {model.get('context') or ctx} · {view} · {model.get('item_count', 0)} item(s) "
    draw_box(stdscr, x, y, w, h, title, "cyan", A("cyan", bold=True))
    top = y + 2
    footer_y = y + h - 2
    body_w = min(max(20, w - 4), 72)
    if view == "mermaid":
        lines = diagrammod.mermaid_text(model).splitlines()
    else:
        lines = diagrammod.boxes_text(model, width=body_w)
    scroll = max(0, st.get("scroll", 0))
    avail = max(0, footer_y - top)
    for i in range(avail):
        idx = scroll + i
        if idx >= len(lines):
            break
        draw_text(stdscr, top + i, x + 2, lines[idx], 0, max_x=x + w - 2)
    _draw_message_or_hint(stdscr, app, x, footer_y, w,
                          "m: boxes/mermaid · p: save PNG + MMD · F1 keys · Esc back")


def draw_images(stdscr, app):
    ah, aw = stdscr.getmaxyx()
    st = app.images_state or {}
    entries = st.get("entries") or []
    mirrors = st.get("mirrors") or []
    namespace = st.get("namespace") or "k8s.io"
    source = st.get("source_registry") or "registry.k8s.io"
    x, y, w, h = shell(app.wide, aw, ah, 96, 94)
    draw_box(stdscr, x, y, w, h,
             f" Image puller — {len(entries)} image(s) · mirrors: {len(mirrors)} ",
             "cyan", A("cyan", bold=True))
    top = y + 2
    footer_y = y + h - 2
    outer_h = max(1, footer_y - top)
    sel = max(0, st.get("sel", 0))
    if entries:
        sel = min(sel, len(entries) - 1)
    blocks = []
    creds = imagepull.redact_credentials(st.get("credentials") or [])
    nodes = st.get("nodes") or []
    mirror_txt = ", ".join(mirrors) if mirrors else "(none — press m or set image_mirrors in config.toml)"
    status = st.get("status")
    status_txt = "not checked (press t)"
    if status:
        status_txt = f"{status['present']} of {status['total']} present on this node"
    elif st.get("status_error"):
        status_txt = "error: " + str(st["status_error"])[:60]
    head_rows = [
        (f"Mirrors: {mirror_txt}", A("light_cyan", bold=True)),
        (f"Namespace: {namespace}  ·  source registry: {source}  ·  images: {len(entries)}",
         A("dark_gray")),
        (f"Credentials: {', '.join(creds) if creds else '(none — press L)'}  ·  pull status: {status_txt}",
         A("dark_gray")),
        (f"SSH nodes: {', '.join(nodes) if nodes else '(none — press N)'}  ·  press S to run on nodes",
         A("dark_gray")),
        ("", 0),
    ]
    blocks.append((None, head_rows))
    if not entries:
        blocks.append((None, [
            ("(no images configured — press a to add one)", A("dark_gray")),
        ]))
    status_rows = (status or {}).get("rows") or []
    for i, entry in enumerate(entries):
        target = entry.get("target") or entry.get("input") or "?"
        mark = "▶" if i == sel else " "
        state = ""
        if i < len(status_rows):
            state = "  [✓ present]" if status_rows[i].get("present") else "  [✗ missing]"
            if status_rows[i].get("digest") and st.get("pin_digest"):
                state += "  [digest pinned]"
        lines = [(f"{mark} {target}{state}", A("light_green", bold=True))]
        if entry.get("error"):
            lines.append((f"    ! {entry['error']}", A("red")))
        for j, cand in enumerate(entry.get("candidates") or []):
            label = "mirror  " if j == 0 else "fallback"
            lines.append((f"    {label}: {cand}", A("cyan")))
        for action, cmd in imagepull.entry_commands(
                entry, namespace, st.get("credentials") or []):
            lines.append((f"      {action}: {cmd}", A("dark_gray")))
        lines.append(("", 0))
        blocks.append((i, lines))
    offsets = []
    total_lines = 0
    sel_line = 0
    for bi, (img_idx, lines) in enumerate(blocks):
        offsets.append(total_lines)
        if img_idx == sel:
            sel_line = total_lines
        total_lines += len(lines)
    start_line = max(0, min(sel_line - outer_h // 3, max(0, total_lines - outer_h)))
    end_line = start_line + outer_h
    for bi, (img_idx, lines) in enumerate(blocks):
        bstart = offsets[bi]
        bend = bstart + len(lines)
        if bend <= start_line or bstart >= end_line:
            continue
        rev = img_idx is not None and img_idx == sel
        for li, (text, attr) in enumerate(lines):
            gline = bstart + li
            if gline < start_line or gline >= end_line:
                continue
            row = top + (gline - start_line)
            use_attr = A(rev=True) if rev else attr
            draw_text(stdscr, row, x + 2, text, use_attr, max_x=x + w - 2)
    confirm = st.get("confirm")
    if confirm:
        hint = f" press d again to delete {confirm} · any other key cancels"
    else:
        hint = ("↑↓ · a add · d del · m mirrors · L creds · N nodes · t status · g pin"
                " · c/C copy · S SSH · y cmds · P/p pull · r reload · F1 · Esc")
    _draw_message_or_hint(stdscr, app, x, footer_y, w, hint)


def _scroll_draw(stdscr, app, x, y, w, footer_y, lines, scroll, sel_line=None,
                 title="", color="cyan"):
    """Draw a simple scrollable line list in a box."""
    top = y + 2
    top = y + 2
    outer_h = max(1, footer_y - top)
    if sel_line is not None:
        scroll = max(0, min(sel_line - outer_h // 3, max(0, len(lines) - outer_h)))
    else:
        scroll = max(0, min(scroll, max(0, len(lines) - outer_h)))
    for i in range(outer_h):
        idx = scroll + i
        if idx >= len(lines):
            break
        text, attr = lines[idx]
        if idx == sel_line:
            attr = A(rev=True)
        draw_text(stdscr, top + i, x + 2, text, attr, max_x=x + w - 2)
    return scroll


def draw_security(stdscr, app):
    ah, aw = stdscr.getmaxyx()
    st = app.security_state or {}
    rep = st.get("report") or {}
    mode = st.get("mode") or "cluster"
    x, y, w, h = shell(app.wide, aw, ah, 96, 94)
    label = ("Cluster security check" if mode == "cluster"
             else "Manifest security scan")
    draw_box(stdscr, x, y, w, h,
             f" {label} — score {rep.get('score', 100)}/100 · {rep.get('total', 0)} finding(s) ",
             "cyan", A("cyan", bold=True))
    counts = rep.get("counts") or {}
    lines = [
        (f"Score: {rep.get('score', 100)}/100   high: {counts.get('high', 0)}  "
         f"medium: {counts.get('medium', 0)}  low: {counts.get('low', 0)}",
         A("yellow", bold=True)),
    ]
    if mode == "cluster" and rep.get("context"):
        lines.append((f"context: {rep['context']}", A("dark_gray")))
    for err in rep.get("errors") or []:
        lines.append((f"! {err}", A("red")))
    lines.append(("", 0))
    findings = rep.get("findings") or []
    if not findings:
        lines.append(("No findings. Nice.", A("light_green")))
    for f in findings:
        sev = str(f.get("severity") or "info").upper()
        color = {"HIGH": "red", "MEDIUM": "yellow", "LOW": "cyan"}.get(sev, "dark_gray")
        lines.append((f"[{sev}] {f.get('target', '')}", A(color, bold=True)))
        lines.append((f"  {f.get('message', '')}", 0))
        if f.get("hint"):
            lines.append((f"  → {f['hint']}", A("dark_gray")))
        lines.append(("", 0))
    _scroll_draw(stdscr, app, x, y, w, y + h - 2, lines, st.get("scroll", 0))
    _draw_message_or_hint(stdscr, app, x, y + h - 2, w,
                          "↑↓/PgUp/PgDn scroll · m cluster/manifest · r refresh · F1 keys · Esc back")


def draw_nodes(stdscr, app):
    ah, aw = stdscr.getmaxyx()
    st = app.nodes_state or {}
    data = st.get("data") or {}
    nodes = data.get("nodes") or []
    summary = data.get("summary") or {}
    x, y, w, h = shell(app.wide, aw, ah, 96, 94)
    draw_box(stdscr, x, y, w, h,
             f" Node health — {summary.get('ready', 0)}/{summary.get('total', 0)} ready · "
             f"pressure {summary.get('pressure', 0)} · cordoned {summary.get('cordoned', 0)} ",
             "cyan", A("cyan", bold=True))
    lines = []
    sel_line = 0
    sel = max(0, min(st.get("sel", 0), max(len(nodes) - 1, 0)))
    if data.get("error"):
        lines.append((f"! {data['error']}", A("red")))
    if not nodes:
        lines.append(("(no nodes found)", A("dark_gray")))
    for i, n in enumerate(nodes):
        mark = "▶" if i == sel else " "
        state = "Ready" if n.get("ready") else "NotReady"
        if n.get("unschedulable"):
            state += " · cordoned"
        if n.get("pressure"):
            state += " · pressure:" + ",".join(n["pressure"])
        usage = ""
        if n.get("cpu_pct") is not None:
            usage = f" · CPU {n.get('cpu_text', '')} MEM {n.get('mem_text', '')}"
        cert = ""
        if n.get("cert_days") is not None:
            cert = f" · cert {n['cert_days']}d"
        if i == sel:
            sel_line = len(lines)
        lines.append((f"{mark} {n.get('name', '')} [{', '.join(n.get('roles') or [])}] {state}{usage}{cert}",
                      A("light_green") if n.get("ready") else A("red")))
        if i == sel:
            conds = n.get("conditions") or {}
            cond_txt = " ".join(f"{k}={v}" for k, v in sorted(conds.items()))
            lines.append((f"    IP: {n.get('internal_ip', '') or '-'}  kubelet: {n.get('kubelet', '')}  OS: {n.get('os', '')}",
                          A("dark_gray")))
            lines.append((f"    conditions: {cond_txt}", A("dark_gray")))
            lines.append((f"    taints: {', '.join(n.get('taints') or []) or 'none'}", A("dark_gray")))
            lines.append((f"    capacity: cpu {n.get('cpu_capacity', '')} mem {n.get('mem_capacity', '')} pods {n.get('pods_capacity', '')}",
                          A("dark_gray")))
            if n.get("cert_days") is not None:
                col = "red" if n["cert_days"] < 0 else ("yellow" if n["cert_days"] <= 30 else "light_green")
                lines.append((f"    nearest certificate expiry: {n['cert_days']} day(s)", A(col)))
            lines.append(("", 0))
    certs = data.get("certs") or []
    if certs:
        lines.append(("Certificates expiring soon:", A("yellow", bold=True)))
        for c in certs[:12]:
            days = c.get("days")
            col = "red" if days is not None and days < 0 else ("yellow" if days is not None and days <= 30 else "dark_gray")
            lines.append((f"  {c.get('source')}  {c.get('name')}  expires {c.get('expires')} ({days} day(s))", A(col)))
    elif data.get("cert_error"):
        lines.append((f"certificate expiry: {data['cert_error']}", A("dark_gray")))
    if st.get("result"):
        lines.append(("", 0))
        lines.append((f"result: {st['result']}", A("cyan")))
    _scroll_draw(stdscr, app, x, y, w, y + h - 2, lines, 0, sel_line)
    hint = ("↑↓ node · c cordon/uncordon · D drain (twice to confirm) · r refresh · F1 keys · Esc back")
    if st.get("confirm"):
        hint = f"press D again to drain {st['confirm']} · any other key cancels"
    _draw_message_or_hint(stdscr, app, x, y + h - 2, w, hint)


def draw_ingress(stdscr, app):
    ah, aw = stdscr.getmaxyx()
    st = app.ingress_state or {}
    data = st.get("data") or {}
    ing = data.get("ingresses") or []
    certs = data.get("certificates") or []
    tls = data.get("tls_secrets") or []
    x, y, w, h = shell(app.wide, aw, ah, 96, 94)
    draw_box(stdscr, x, y, w, h,
             f" Ingress and certificates — {len(ing)} ingress · {len(certs)} cert-manager · {len(tls)} TLS secret(s) ",
             "cyan", A("cyan", bold=True))
    lines = []
    if data.get("error"):
        lines.append((f"! {data['error']}", A("red")))
    lines.append(("Ingress", A("light_cyan", bold=True)))
    if not ing:
        lines.append(("  (none)", A("dark_gray")))
    for r in ing:
        lines.append((f"  {r.get('namespace')}/{r.get('name')}  class: {r.get('class') or '-'}", A("light_green")))
        lines.append((f"    hosts: {', '.join(r.get('hosts') or []) or '-'}", 0))
        lines.append((f"    backends: {', '.join(r.get('backends') or []) or '-'}", A("dark_gray")))
        if r.get("tls"):
            lines.append((f"    TLS: {', '.join(r['tls'])}", A("cyan")))
    lines.append(("", 0))
    lines.append(("Cert-manager Certificates", A("light_cyan", bold=True)))
    if data.get("cert_error"):
        lines.append((f"  {data['cert_error']}", A("dark_gray")))
    if not certs:
        lines.append(("  (none)", A("dark_gray")))
    for c in certs:
        days = c.get("days")
        col = "red" if days is not None and days < 0 else ("yellow" if days is not None and days <= 30 else "light_green")
        exp = f"expires {c.get('expires')} ({days} day(s))" if c.get("expires") else "expiry unknown"
        lines.append((f"  {c.get('namespace')}/{c.get('name')}  ready: {'yes' if c.get('ready') else 'no'}  issuer: {c.get('issuer') or '-'}  {exp}", A(col)))
        lines.append((f"    dns: {', '.join(c.get('dns') or []) or '-'}", A("dark_gray")))
    lines.append(("", 0))
    lines.append(("TLS Secrets (certificate expiry)", A("light_cyan", bold=True)))
    if not tls:
        lines.append(("  (no kubernetes.io/tls secrets)", A("dark_gray")))
    for s in tls:
        days = s.get("days")
        if days is None:
            col, txt = "dark_gray", "expiry unknown"
        else:
            col = "red" if days < 0 else ("yellow" if days <= 30 else "light_green")
            txt = f"{days} day(s) left ({s.get('not_after', '')})"
        lines.append((f"  {s.get('namespace')}/{s.get('name')}  {txt}", A(col)))
    _scroll_draw(stdscr, app, x, y, w, y + h - 2, lines, st.get("scroll", 0))
    _draw_message_or_hint(stdscr, app, x, y + h - 2, w,
                          "↑↓/PgUp/PgDn scroll · r refresh · F1 keys · Esc back")


def draw_storage(stdscr, app):
    ah, aw = stdscr.getmaxyx()
    st = app.storage_state or {}
    data = st.get("data") or {}
    pvcs = data.get("pvcs") or []
    classes = data.get("classes") or []
    vols = data.get("volumes") or []
    x, y, w, h = shell(app.wide, aw, ah, 96, 94)
    draw_box(stdscr, x, y, w, h,
             f" PVC and storage — {len(pvcs)} PVC · {len(classes)} class(es) · {len(vols)} Longhorn volume(s) ",
             "cyan", A("cyan", bold=True))
    lines = []
    if data.get("error"):
        lines.append((f"! {data['error']}", A("red")))
    lines.append(("PersistentVolumeClaims", A("light_cyan", bold=True)))
    if not pvcs:
        lines.append(("  (none)", A("dark_gray")))
    for p in pvcs:
        col = "yellow" if str(p.get("phase")) != "Bound" else "light_green"
        lines.append((f"  {p.get('namespace')}/{p.get('name')}  {p.get('phase')}  {p.get('capacity') or '-'}  class: {p.get('class') or '-'}  modes: {p.get('modes') or '-'}  pv: {p.get('volume') or '-'}", A(col)))
    lines.append(("", 0))
    lines.append(("StorageClasses", A("light_cyan", bold=True)))
    if not classes:
        lines.append(("  (none)", A("dark_gray")))
    for c in classes:
        lines.append((f"  {c.get('name')}  provisioner: {c.get('provisioner')}  reclaim: {c.get('reclaim')}  binding: {c.get('binding')}  expand: {'yes' if c.get('expands') else 'no'}", 0))
    lines.append(("", 0))
    lines.append(("Longhorn volumes", A("light_cyan", bold=True)))
    if data.get("volume_error"):
        lines.append((f"  {data['volume_error']}", A("dark_gray")))
    if not vols:
        lines.append(("  (none)", A("dark_gray")))
    for v in vols:
        col = "light_green" if str(v.get("robustness")).lower() == "healthy" else "yellow"
        lines.append((f"  {v.get('namespace')}/{v.get('name')}  state: {v.get('state') or '-'}  robustness: {v.get('robustness') or '-'}  size: {v.get('size') or '-'}  actual: {v.get('actual') or '-'}  node: {v.get('node') or '-'}", A(col)))
    _scroll_draw(stdscr, app, x, y, w, y + h - 2, lines, st.get("scroll", 0))
    _draw_message_or_hint(stdscr, app, x, y + h - 2, w,
                          "↑↓/PgUp/PgDn scroll · r refresh · F1 keys · Esc back")


def draw_rbac(stdscr, app):
    ah, aw = stdscr.getmaxyx()
    st = app.rbac_state or {}
    data = st.get("data") or {}
    bindings = data.get("bindings") or []
    roles = data.get("roles") or []
    summary = data.get("summary") or {}
    x, y, w, h = shell(app.wide, aw, ah, 96, 94)
    draw_box(stdscr, x, y, w, h,
             f" RBAC visualizer — {summary.get('bindings', 0)} binding(s) · "
             f"{summary.get('cluster_admin', 0)} cluster-admin · {summary.get('wildcards', 0)} wildcard role(s) ",
             "cyan", A("cyan", bold=True))
    lines = []
    if data.get("error"):
        lines.append((f"! {data['error']}", A("red")))
    lines.append(("Bindings", A("light_cyan", bold=True)))
    if not bindings:
        lines.append(("  (none)", A("dark_gray")))
    for b in bindings:
        flags = []
        if b.get("admin"):
            flags.append("CLUSTER-ADMIN")
        if b.get("wildcard"):
            flags.append("wildcard")
        flag_txt = ("  ⚠ " + ", ".join(flags)) if flags else ""
        col = "red" if b.get("admin") else ("yellow" if b.get("wildcard") else "0")
        scope = "cluster" if b.get("scope") == "cluster" else b.get("namespace", "")
        lines.append((f"  {b.get('kind')} {scope}/{b.get('name')} → {b.get('role_kind')}/"
                      f"{b.get('role')} ({b.get('rules', 0)} rules){flag_txt}",
                      A(col) if col != "0" else 0))
        for s in b.get("subjects") or []:
            sub = s.get("name", "")
            if s.get("namespace"):
                sub = f"{s['namespace']}/{sub}"
            lines.append((f"      {s.get('kind')}: {sub}", A("dark_gray")))
    lines.append(("", 0))
    lines.append(("Wildcard ClusterRoles", A("light_cyan", bold=True)))
    if not roles:
        lines.append(("  (none)", A("dark_gray")))
    for r in roles:
        lines.append((f"  {r.get('name')}  rules: {r.get('rules')}  verbs: {', '.join(r.get('verbs') or [])}  resources: {', '.join(r.get('resources') or [])}", A("yellow")))
    findings = data.get("findings") or []
    if findings:
        lines.append(("", 0))
        lines.append(("Findings", A("light_cyan", bold=True)))
        for f in findings:
            lines.append((f"  [{f.get('severity', '').upper()}] {f.get('target')}: {f.get('message')}", A("red" if f.get("severity") == "high" else "yellow")))
            if f.get("hint"):
                lines.append((f"      → {f['hint']}", A("dark_gray")))
    _scroll_draw(stdscr, app, x, y, w, y + h - 2, lines, st.get("scroll", 0))
    _draw_message_or_hint(stdscr, app, x, y + h - 2, w,
                          "↑↓/PgUp/PgDn scroll · r refresh · F1 keys · Esc back")


def draw_helmdiff(stdscr, app):
    ah, aw = stdscr.getmaxyx()
    ops = app.helm_ops or {}
    history = ops.get("history") or {}
    revs = history.get("revisions") or []
    x, y, w, h = shell(app.wide, aw, ah, 96, 94)
    draw_box(stdscr, x, y, w, h,
             f" Helm values diff and rollback — {ops.get('release')} ({ops.get('namespace')}) ",
             "cyan", A("cyan", bold=True))
    lines = []
    sel = max(0, min(ops.get("sel", 0), max(len(revs) - 1, 0)))
    lines.append(("Revisions (↑↓ pick, B twice to roll back)", A("light_cyan", bold=True)))
    if history.get("error"):
        lines.append((f"  {history['error']}", A("red")))
    if not revs:
        lines.append(("  (no revisions available for this release)", A("dark_gray")))
    for i, r in enumerate(revs):
        mark = "▶" if i == sel else " "
        txt = (f"{mark} rev {r.get('revision')}  {r.get('status')}  {r.get('updated')}  "
               f"chart {r.get('chart')}  {r.get('description')}")
        lines.append((txt, A("light_green", bold=True) if i == sel else 0))
    lines.append(("", 0))
    lines.append(("Values diff (local values.yaml vs live release)", A("light_cyan", bold=True)))
    if ops.get("values_error"):
        lines.append((f"  {ops['values_error']}", A("red")))
    for dl in ops.get("diff") or []:
        if dl.startswith("+++") or dl.startswith("---"):
            attr = A("yellow")
        elif dl.startswith("+"):
            attr = A("light_green")
        elif dl.startswith("-"):
            attr = A("red")
        elif dl.startswith("@@"):
            attr = A("cyan")
        else:
            attr = 0
        lines.append((dl, attr))
    if ops.get("confirm"):
        hint = f"press B again to roll back to revision {ops['confirm']} · any other key cancels"
    else:
        hint = "↑↓ revision · B rollback (twice) · r refresh · F1 keys · Esc back"
    _draw_message_or_hint(stdscr, app, x, y + h - 2, w, hint)
    top = y + 2
    outer_h = max(1, (y + h - 2) - top)
    for i in range(outer_h):
        if i >= len(lines):
            break
        text, attr = lines[i]
        draw_text(stdscr, top + i, x + 2, text, attr, max_x=x + w - 2)



def draw_applyplan(stdscr, app):
    ah, aw = stdscr.getmaxyx()
    st = app.apply_plan_state or {}
    lines = st.get("lines") or []
    x, y, w, h = shell(app.wide, aw, ah, 96, 94)
    draw_box(stdscr, x, y, w, h,
             f" Apply plan preview — {len(st.get('entries') or [])} document(s) ", "cyan",
             A("cyan", bold=True))
    render_lines = []
    for line in lines:
        if line.startswith("["):
            color = "yellow" if "UPDATE" in line else ("light_green" if "CREATE" in line else "dark_gray")
            render_lines.append((line, A(color, bold=True)))
        elif line.strip().startswith("+"):
            render_lines.append((line, A("light_green")))
        elif line.strip().startswith("~"):
            render_lines.append((line, A("yellow")))
        elif line.strip().startswith("-"):
            render_lines.append((line, A("red")))
        else:
            render_lines.append((line, 0))
    if not render_lines:
        render_lines = [("(no documents to plan)", A("dark_gray"))]
    _scroll_draw(stdscr, app, x, y, w, y + h - 2, render_lines, st.get("scroll", 0))
    _draw_message_or_hint(stdscr, app, x, y + h - 2, w,
                          "↑↓/PgUp/PgDn scroll · r refresh · F1 keys · Esc back")


def draw_versions(stdscr, app):
    ah, aw = stdscr.getmaxyx()
    st = app.versions_state or {}
    versions = st.get("versions") or []
    x, y, w, h = shell(app.wide, aw, ah, 92, 90)
    draw_box(stdscr, x, y, w, h,
             f" Saved versions — {os.path.basename(st.get('path') or '')} ({len(versions)}) ",
             "cyan", A("cyan", bold=True))
    lines = []
    if st.get("error"):
        lines.append((f"! {st['error']}", A("red")))
    if not versions:
        lines.append(("(no saved versions yet — versions are saved when a manifest is overwritten)", A("dark_gray")))
    sel = max(0, min(st.get("sel", 0), max(len(versions) - 1, 0)))
    for i, v in enumerate(versions):
        when = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(v.get("mtime", 0)))
        mark = "▶" if i == sel else " "
        lines.append((f"{mark} {when}  {v.get('size', 0):>6} B  {v.get('file', '')}",
                      A("light_green") if i == sel else 0))
    _scroll_draw(stdscr, app, x, y, w, y + h - 2, lines, 0, sel)
    hint = "↑↓ pick · Enter restore · d delete · r reload · F1 keys · Esc back"
    if st.get("confirm"):
        hint = "press d again to delete this saved version · any other key cancels"
    _draw_message_or_hint(stdscr, app, x, y + h - 2, w, hint)


def draw_clusterdiff(stdscr, app):
    ah, aw = stdscr.getmaxyx()
    st = app.clusterdiff_state or {}
    lines = st.get("lines") or []
    x, y, w, h = shell(app.wide, aw, ah, 96, 94)
    draw_box(stdscr, x, y, w, h,
             f" Cluster diff — {os.path.basename(st.get('path') or '')} vs {app.context_label()} ",
             "cyan", A("cyan", bold=True))
    render_lines = []
    for line in lines:
        if line.startswith("["):
            color = "yellow" if "UPDATE" in line else ("light_green" if "CREATE" in line else "dark_gray")
            render_lines.append((line, A(color, bold=True)))
        elif line.strip().startswith("+"):
            render_lines.append((line, A("light_green")))
        elif line.strip().startswith("~"):
            render_lines.append((line, A("yellow")))
        elif line.strip().startswith("-"):
            render_lines.append((line, A("red")))
        else:
            render_lines.append((line, 0))
    if not render_lines:
        render_lines = [("(no documents)", A("dark_gray"))]
    _scroll_draw(stdscr, app, x, y, w, y + h - 2, render_lines, st.get("scroll", 0))
    _draw_message_or_hint(stdscr, app, x, y + h - 2, w,
                          "a apply saved manifest · i import live into file · r refresh · ↑↓ scroll · F1 · Esc")


def draw_plugins(stdscr, app):
    ah, aw = stdscr.getmaxyx()
    st = app.plugins_state or {}
    actions = st.get("actions") or []
    x, y, w, h = shell(app.wide, aw, ah, 96, 94)
    draw_box(stdscr, x, y, w, h,
             f" Plugins — {len(actions)} action(s) from {st.get('dir', '')} ", "cyan",
             A("cyan", bold=True))
    lines = []
    for err in st.get("errors") or []:
        lines.append((f"! {err}", A("red")))
    if not actions:
        lines.append(("(no plugin actions — add YAML/JSON files or trusted Python files with actions() to plugin_dir)", A("dark_gray")))
    sel = max(0, min(st.get("sel", 0), max(len(actions) - 1, 0)))
    for i, a in enumerate(actions):
        mark = "▶" if i == sel else " "
        lines.append((f"{mark} {a.get('name')}  [{a.get('source')}]", A("light_green") if i == sel else 0))
        if a.get("description"):
            lines.append((f"    {a['description']}", A("dark_gray")))
        lines.append((f"    $ {a.get('command')}", A("cyan")))
    _scroll_draw(stdscr, app, x, y, w, y + h - 2, lines, 0, sel)
    _draw_message_or_hint(stdscr, app, x, y + h - 2, w,
                          "↑↓ pick · Enter run/copy action · r reload · F1 keys · Esc back")


def draw_profiles(stdscr, app):
    ah, aw = stdscr.getmaxyx()
    st = app.profiles_state or {}
    items = st.get("profiles") or []
    x, y, w, h = shell(app.wide, aw, ah, 92, 90)
    draw_box(stdscr, x, y, w, h,
             f" Config profiles — {len(items)} in {st.get('dir', '')} ", "cyan",
             A("cyan", bold=True))
    lines = []
    if st.get("error"):
        lines.append((f"! {st['error']}", A("red")))
    if not items:
        lines.append(("(no profiles — press s to save the current config as a profile)", A("dark_gray")))
    sel = max(0, min(st.get("sel", 0), max(len(items) - 1, 0)))
    for i, p in enumerate(items):
        when = time.strftime("%Y-%m-%d %H:%M", time.localtime(p.get("mtime", 0)))
        mark = "▶" if i == sel else " "
        lines.append((f"{mark} {p.get('name', ''):<36} {p.get('size', 0):>6} B  {when}",
                      A("light_green") if i == sel else 0))
    _scroll_draw(stdscr, app, x, y, w, y + h - 2, lines, 0, sel)
    hint = "↑↓ pick · Enter load profile · s save current config · d delete · r reload · F1 · Esc"
    if st.get("confirm"):
        hint = "press d again to delete this profile · any other key cancels"
    _draw_message_or_hint(stdscr, app, x, y + h - 2, w, hint)


def draw_netpol(stdscr, app):
    from . import netpol as netpolmod
    ah, aw = stdscr.getmaxyx()
    st = app.netpol_state or {}
    values = st.get("values") or {}
    fields = netpolmod.FIELDS
    x, y, w, h = shell(app.wide, aw, ah, 96, 94)
    draw_box(stdscr, x, y, w, h, " NetworkPolicy builder ", "cyan", A("cyan", bold=True))
    lines = [("Rule form (Enter edits the selected field)", A("light_cyan", bold=True))]
    sel = max(0, min(st.get("sel", 0), max(len(fields) - 1, 0)))
    for i, (field, label, _default) in enumerate(fields):
        mark = "▶" if i == sel else " "
        val = str(values.get(field) or "")
        lines.append((f"{mark} {label}: {val or '(empty)'}",
                      A("rev") if False else (A("light_green") if i == sel else 0)))
    lines.append(("", 0))
    lines.append(("Preview", A("light_cyan", bold=True)))
    for line in netpolmod.policy_yaml(values).rstrip("\n").splitlines():
        lines.append((line, 0))
    if st.get("error"):
        lines.append((f"! {st['error']}", A("red")))
    _scroll_draw(stdscr, app, x, y, w, y + h - 2, lines, 0, None)
    _draw_message_or_hint(stdscr, app, x, y + h - 2, w,
                          "↑↓ field · Enter edit · c copy YAML · w save YAML · r reset · F1 · Esc")


def draw_changelog(stdscr, app):
    ah, aw = stdscr.getmaxyx()
    st = app.changelog_state or {}
    entries = st.get("entries") or []
    x, y, w, h = shell(app.wide, aw, ah, 104, 94)
    draw_box(stdscr, x, y, w, h,
             f" Local change log — {len(entries)} apply entr{'y' if len(entries) == 1 else 'ies'} ",
             "cyan", A("cyan", bold=True))
    lines = []
    if st.get("error"):
        lines.append((f"! {st['error']}", A("red")))
    if not entries:
        lines.append(("(no applies yet — the log records each apply with time, context, and result)", A("dark_gray")))
    sel = max(0, min(st.get("sel", 0), max(len(entries) - 1, 0)))
    expanded = st.get("expanded") or set()
    for i, e in enumerate(entries):
        mark = "▶" if i == sel else " "
        status = "OK" if e.get("ok") else "FAILED"
        head = (f"{mark} {e.get('ts', '')}  [{status}]  {e.get('action', '')}  "
                f"ctx: {e.get('context') or 'current'}  {e.get('summary', '')}")
        attr = A("red") if not e.get("ok") else (A("light_green") if i == sel else 0)
        lines.append((head, attr))
        if e.get("resources"):
            lines.append(("      resources: " + ", ".join(e["resources"]), A("light_cyan")))
        if e.get("path"):
            lines.append(("      path: " + str(e["path"]), A("dark_gray")))
        if i in expanded:
            for ln in str(e.get("output") or "").splitlines():
                lines.append(("      " + ln, 0))
    _scroll_draw(stdscr, app, x, y, w, y + h - 2, lines, 0, None)
    hint = "↑↓ pick · Enter/v expand · d remove · x clear log (press twice) · r reload · F1 · Esc back"
    if st.get("confirm"):
        hint = "press the same key again to confirm · any other key cancels"
    _draw_message_or_hint(stdscr, app, x, y + h - 2, w, hint)


def draw_finalizers(stdscr, app):
    ah, aw = stdscr.getmaxyx()
    st = app.finalizers_state or {}
    rows = st.get("rows") or []
    kind = st.get("kind") or ""
    x, y, w, h = shell(app.wide, aw, ah, 104, 94)
    title = (f" Finalizer manager — {kind} — {len(rows)} object(s) " if kind
             else " Finalizer manager — choose a resource kind ")
    draw_box(stdscr, x, y, w, h, title, "cyan", A("cyan", bold=True))
    lines = []
    if st.get("error"):
        lines.append((f"! {st['error']}", A("red")))
    if st.get("result"):
        lines.append((f"✓ {st['result']}", A("light_green")))
    if kind and not rows:
        lines.append(("(no objects with finalizers for this kind)", A("dark_gray")))
    if not kind:
        lines.append(("press k or Enter to choose a resource kind", A("dark_gray")))
    sel = max(0, min(st.get("sel", 0), max(len(rows) - 1, 0)))
    for i, r in enumerate(rows):
        mark = "▶" if i == sel else " "
        where = f"{r.get('namespace')}/{r.get('name')}" if r.get("namespace") else r.get("name")
        state = "TERMINATING" if r.get("deleting") else "has finalizers"
        col = "red" if r.get("deleting") else "yellow"
        lines.append((f"{mark} {r.get('kind')}/{where}  [{state}]  finalizers: "
                      + ", ".join(r.get("finalizers") or []),
                      A("light_green") if i == sel else A(col)))
    _scroll_draw(stdscr, app, x, y, w, y + h - 2, lines, 0, None)
    hint = "↑↓ pick · d remove all finalizers (press twice) · k change kind · r refresh · F1 · Esc back"
    if st.get("confirm"):
        hint = f"press d again to remove all finalizers from {st['confirm']} · any other key cancels"
    _draw_message_or_hint(stdscr, app, x, y + h - 2, w, hint)


def draw_waitready(stdscr, app):
    ah, aw = stdscr.getmaxyx()
    st = app.wait_state or {}
    result = st.get("result") or {}
    results = result.get("results") or []
    status = st.get("status") or "not ready"
    x, y, w, h = shell(app.wide, aw, ah, 104, 94)
    draw_box(stdscr, x, y, w, h,
             f" Wait for ready — {status} · checks: {result.get('checks', 1)} · "
             f"elapsed: {result.get('elapsed', 0.0)}s · timeout: {st.get('timeout', 60)}s ",
             "cyan", A("cyan", bold=True))
    lines = []
    if result.get("timed_out"):
        lines.append((f"! timeout reached after {result.get('elapsed', 0.0)}s — some resources are not Ready", A("red")))
    for r in results:
        state = r.get("state") or "pending"
        mark = {"ready": "✓", "pending": "…", "deleting": "!",
                "missing": "✗", "error": "✗"}.get(state, "?")
        col = {"ready": "light_green", "pending": "yellow", "deleting": "red",
               "missing": "red", "error": "red"}.get(state, 0)
        text = f"{mark} {r.get('label')}  {state}  {r.get('reason') or ''}"
        if r.get("message"):
            text += f" — {r['message'][:120]}"
        lines.append((text, A(col)))
        for c in r.get("conditions") or []:
            ctext = f"    {c.get('type')}: {c.get('status')}"
            if c.get("reason"):
                ctext += f" ({c['reason']})"
            if c.get("message"):
                ctext += f" — {c['message'][:100]}"
            lines.append((ctext, A("dark_gray")))
    if not results:
        lines.append(("(no resources to check)", A("dark_gray")))
    _scroll_draw(stdscr, app, x, y, w, y + h - 2, lines, st.get("scroll", 0), None)
    _draw_message_or_hint(stdscr, app, x, y + h - 2, w,
                          "r refresh · w wait until ready or timeout · ↑↓ scroll · F1 keys · Esc back")


def draw_stacks(stdscr, app):
    ah, aw = stdscr.getmaxyx()
    st = app.stacks_state or {}
    items = st.get("stacks") or []
    x, y, w, h = shell(app.wide, aw, ah, 104, 94)
    draw_box(stdscr, x, y, w, h,
             f" Saved stacks — {len(items)} stack{'s' if len(items) != 1 else ''} ",
             "cyan", A("cyan", bold=True))
    lines = []
    if st.get("error"):
        lines.append((f"! {st['error']}", A("red")))
    if not items:
        lines.append(("(no stacks yet — press n to create one, press s to add a manifest path)", A("dark_gray")))
        lines.append(("In the manifest library, press s to add the selected file to a stack.", A("dark_gray")))
    sel = max(0, min(st.get("sel", 0), max(len(items) - 1, 0)))
    expanded = st.get("expanded") or set()
    for i, stack in enumerate(items):
        mark = "▶" if i == sel else " "
        name = stack.get("name") or ""
        paths = stack.get("paths") or []
        head = f"{mark} {name}  ({len(paths)} manifest{'s' if len(paths) != 1 else ''})"
        lines.append((head, A("light_green") if i == sel else 0))
        if name in expanded:
            if not paths:
                lines.append(("    (empty — press s to add a manifest path)", A("dark_gray")))
            for n, path in enumerate(paths, 1):
                missing = "  [missing]" if not os.path.isfile(path) else ""
                lines.append((f"    {n}. {path}{missing}",
                              A("red") if missing else A("dark_gray")))
    _scroll_draw(stdscr, app, x, y, w, y + h - 2, lines, 0, None)
    hint = ("↑↓ pick · Enter/v expand · a apply in order · s add path · n new · "
            "x remove last · d delete · r reload · F1 · Esc back")
    if st.get("confirm"):
        hint = "press the same key again to confirm · any other key cancels"
    _draw_message_or_hint(stdscr, app, x, y + h - 2, w, hint)


def draw_quota(stdscr, app):
    ah, aw = stdscr.getmaxyx()
    st = app.quota_state or {}
    rows = st.get("rows") or []
    ns = st.get("namespace") or ""
    visible = [r for r in rows if not ns or r.get("namespace") == ns]
    ctx = app.context_label()
    x, y, w, h = shell(app.wide, aw, ah, 104, 94)
    draw_box(stdscr, x, y, w, h,
             f" Namespace quotas — {ns or 'all namespaces'} · {len(visible)} quota(s) · {ctx} ",
             "cyan", A("cyan", bold=True))
    lines = []
    if st.get("error"):
        lines.append((f"! {st['error']}", A("red")))
    if not visible and not st.get("error"):
        lines.append(("(no ResourceQuota objects found in this context)", A("dark_gray")))
    sel = max(0, min(st.get("sel", 0), max(len(visible) - 1, 0)))
    for i, row in enumerate(visible):
        mark = "▶" if i == sel else " "
        worst = row.get("worst")
        pct_txt = "?%" if worst is None else f"{worst}%"
        col = {"full": "red", "warn": "yellow", "ok": "light_green"}.get(
            row.get("level"), "dark_gray")
        head = f"{mark} {row.get('namespace') or '-'}/{row.get('name') or '-'}  [{row.get('level') or 'unknown'} {pct_txt}]"
        lines.append((head, A(col, bold=(i == sel)) if i != sel else A(col, bold=True, rev=True)))
        for ent in row.get("entries") or []:
            pct = ent.get("percent")
            bar_n = 0 if pct is None else max(0, min(20, int(round(pct / 5.0))))
            bar = "#" * bar_n + "-" * (20 - bar_n)
            pct_s = "?" if pct is None else f"{pct}%"
            ecol = {"full": "red", "warn": "yellow", "ok": "light_green"}.get(
                ent.get("level"), "dark_gray")
            lines.append((f"    {ent.get('resource', ''):<28} {ent.get('used', ''):>10} / "
                          f"{ent.get('hard', ''):<10} {pct_s:>5}  [{bar}]", A(ecol)))
        lines.append(("", 0))
    _scroll_draw(stdscr, app, x, y, w, y + h - 2, lines, 0, None)
    _draw_message_or_hint(stdscr, app, x, y + h - 2, w,
                          ("WATCH ON · " if app.watch else "") +
                          "↑↓ pick · n filter namespace · W watch · r refresh · F1 keys · Esc back")


def draw_drift(stdscr, app):
    ah, aw = stdscr.getmaxyx()
    st = app.drift_state or {}
    rows = st.get("rows") or []
    counts = st.get("counts") or {}
    ctx = app.context_label()
    x, y, w, h = shell(app.wide, aw, ah, 104, 94)
    summary = (f"{counts.get('in-sync', 0)} in sync · {counts.get('changed', 0)} changed · "
               f"{counts.get('missing', 0)} missing · {counts.get('error', 0)} error")
    draw_box(stdscr, x, y, w, h,
             f" Folder drift — {st.get('directory', '.')} · {summary} · {ctx} ",
             "cyan", A("cyan", bold=True))
    lines = []
    if not rows:
        lines.append(("(no saved manifests in this folder)", A("dark_gray")))
    sel = max(0, min(st.get("sel", 0), max(len(rows) - 1, 0)))
    for i, row in enumerate(rows):
        mark = "▶" if i == sel else " "
        status = row.get("status") or "error"
        col = {"in-sync": "light_green", "changed": "yellow",
               "missing": "red", "error": "red"}.get(status, 0)
        label = f"{mark} {status:<8} {row.get('name', ''):<38} {row.get('detail', '')}"
        lines.append((label, A(col, rev=(i == sel))))
    _scroll_draw(stdscr, app, x, y, w, y + h - 2, lines, 0, None)
    _draw_message_or_hint(stdscr, app, x, y + h - 2, w,
                          "↑↓ pick · Enter/v view diff · r rescan · F1 keys · Esc back")


def draw_deleteimpact(stdscr, app):
    ah, aw = stdscr.getmaxyx()
    st = app.delete_impact_state or {}
    res = st.get("result") or {}
    ctx = app.context_label()
    x, y, w, h = shell(app.wide, aw, ah, 104, 94)
    draw_box(stdscr, x, y, w, h,
             f" Delete impact — {res.get('target') or ''} · {ctx} ",
             "yellow", A("yellow", bold=True))
    lines = []
    count = res.get("count", 0)
    if count:
        lines.append((f"! {count} object(s) depend on this resource:", A("yellow", bold=True)))
    else:
        lines.append(("No dependents found by the checks for this kind.", A("light_green")))
    for dep in res.get("dependents") or []:
        where = f"{dep.get('namespace')}/{dep.get('name')}" if dep.get("namespace") else dep.get("name")
        lines.append((f"  {dep.get('kind')}/{where} — {dep.get('reason')}", A("yellow")))
    if res.get("truncated"):
        lines.append(("  (list cut at 100 objects)", A("dark_gray")))
    for note in res.get("notes") or []:
        lines.append((f"note: {note}", A("dark_gray")))
    for err in res.get("errors") or []:
        lines.append((f"! impact check error: {err}", A("red")))
    lines.append(("", 0))
    lines.append(("This check is a guide. Review the objects before you delete.", A("dark_gray")))
    _scroll_draw(stdscr, app, x, y, w, y + h - 2, lines, st.get("scroll", 0), None)
    _draw_message_or_hint(stdscr, app, x, y + h - 2, w,
                          "↑↓ scroll · r recheck · F1 keys · Esc back")


def draw_portforwards(stdscr, app):
    ah, aw = stdscr.getmaxyx()
    st = app.portforwards_state or {}
    entries = st.get("entries") or []
    running = sum(1 for e in entries if e.get("alive"))
    x, y, w, h = shell(app.wide, aw, ah, 108, 94)
    draw_box(stdscr, x, y, w, h,
             f" Port-forward manager — {running} running / {len(entries)} tracked ",
             "cyan", A("cyan", bold=True))
    lines = []
    if st.get("error"):
        lines.append((f"! {st['error']}", A("red")))
    if not entries:
        lines.append(("(no port-forwards tracked yet)", A("dark_gray")))
        lines.append(("Start one from Resources with p, then return here to manage it.", A("dark_gray")))
        lines.append(("Started port-forwards stay in this list after you close crdforge.", A("dark_gray")))
    sel = max(0, min(st.get("sel", 0), max(len(entries) - 1, 0)))
    for i, row in enumerate(entries):
        mark = "▶" if i == sel else " "
        alive = "running" if row.get("alive") else "stopped"
        col = "light_green" if row.get("alive") else "dark_gray"
        started = time.strftime("%H:%M:%S", time.localtime(float(row.get("started") or 0)))
        head = f"{mark} [{alive:<7}] pid {row.get('pid')}  {portforward_label(row)}  since {started}"
        lines.append((head, A(col, rev=(i == sel))))
        if row.get("command"):
            lines.append((f"    {row['command']}", A("dark_gray")))
        if row.get("log"):
            lines.append((f"    log: {row['log']}", A("dark_gray")))
    _scroll_draw(stdscr, app, x, y, w, y + h - 2, lines, 0, None)
    _draw_message_or_hint(stdscr, app, x, y + h - 2, w,
                          "↑↓ pick · d/x stop · c copy command · C clear stopped · r refresh · F1 keys · Esc back")


def portforward_label(row):
    from . import portforward
    return portforward.label(row)


def draw_services(stdscr, app):
    ah, aw = stdscr.getmaxyx()
    st = app.services_state or {}
    rows = st.get("rows") or []
    x, y, w, h = shell(app.wide, aw, ah, 108, 94)
    title = "Services — Git hosting · object storage · secret managers · registry "
    if app.watch:
        title = title[:-1] + "· WATCH ON "
    draw_box(stdscr, x, y, w, h, title, "cyan", A("cyan", bold=True))
    lines = []
    if st.get("error"):
        lines.append((f"! {st['error']}", A("red")))
    if not rows:
        lines.append(("(no service status yet — press r to refresh)", A("dark_gray")))
    sel = max(0, min(st.get("sel", 0), max(len(rows) - 1, 0)))
    for i, row in enumerate(rows):
        mark = "▶" if i == sel else " "
        ready = bool(row.get("ready"))
        label = "ready" if ready else "not ready"
        col = "light_green" if ready else "yellow"
        lines.append((f"{mark} {row.get('label', ''):<20} [{label:<9}] {row.get('detail', '')}",
                      A(col, rev=(i == sel))))
    lines.append(("", 0))
    result = st.get("result") or []
    if result:
        lines.append(("Last action", A("light_cyan", bold=True)))
        for line in result:
            if line:
                lines.append((f"  {line}", 0))
    else:
        lines.append(("Keys: g GitOps export · u file · o folder · t folder tar · v git push · i secret · c image", A("dark_gray")))
        lines.append(("Use crdforge services ... for the same actions in the terminal.", A("dark_gray")))
    _scroll_draw(stdscr, app, x, y, w, y + h - 2, lines, 0, None)
    _draw_message_or_hint(stdscr, app, x, y + h - 2, w,
                          "g GitOps · u file · o folder · t tar · v git · i secret · c image · r refresh · F1 · Esc back")


def draw_keyhelp(stdscr, app):
    ah, aw = stdscr.getmaxyx()
    st = app.keyhelp or {}
    rows = st.get("rows") or []
    source = keyhelp.screen_title(app.keyhelp_back)
    w = min(78, max(3, aw - 2))
    h = min(max(10, ah - 4), max(6, ah - 2))
    x, y, w, h = centered_abs(w, h, aw, ah)
    draw_box(stdscr, x, y, w, h, f" Key bindings — {source} ", "cyan",
             A("cyan", bold=True))
    top = y + 2
    footer_y = y + h - 2
    avail = max(1, footer_y - top)
    sel = max(0, st.get("sel", 0))
    total = len(rows)
    start = 0
    if sel >= avail:
        start = sel - avail + 1
    if start > max(0, total - avail):
        start = max(0, total - avail)
    for i in range(avail):
        idx = start + i
        if idx >= total:
            break
        r = rows[idx]
        if "header" in r:
            draw_text(stdscr, top + i, x + 2, f"── {r['header']} ──",
                      A("light_cyan", bold=True), max_x=x + w - 2)
        else:
            key_txt = r.get("display", "")
            line = f"{key_txt:<11} {r.get('desc', '')}"
            attr = A(rev=True) if idx == sel else 0
            draw_text(stdscr, top + i, x + 2, line, attr, max_x=x + w - 2)
    hint = ("↑↓ pick · PgUp/PgDn page · Enter: run binding · Esc: close")
    draw_text(stdscr, footer_y, x + 2, hint, A("dark_gray"), max_x=x + w - 2)


# ---- kubectl --------------------------------------------------------------

def kubectl_progress(k):
    a = k.action or "get"
    p = k.pipeline_for_action(a)
    from .kubectl import stage_base
    target = stage_base(k.stage)
    ix = p.index(target) if target in p else 0
    st = k.stage
    if st == "action":
        name = "pick the action"
    elif st in ("kind", "kind_other"):
        name = "pick the resource kind"
    elif st == "name":
        name = "resource name"
    elif st == "flags" or (isinstance(st, tuple) and st[0] in ("flag_value", "flag_enum")):
        name = "flags & options"
    elif isinstance(st, tuple) and st[0] == "jsonpath":
        name = "JSONPath output"
    elif st == "exec":
        name = "the command to run inside the pod"
    elif st == "extra":
        name = "extra arguments"
    elif st == "custom":
        name = "type the command"
    else:
        name = "review"
    return ix + 1, len(p), name


def draw_kubectl(stdscr, app):
    k = app.kubectl
    if not k:
        return
    ah, aw = stdscr.getmaxyx()
    step, total, sname = kubectl_progress(k)
    spans = [
        (" crdforge ", A("cyan", bold=True)),
        ("│ ", 0),
        (k.tool_title(), A("light_cyan", bold=True)),
        (f"  · step {step}/{total}: {sname}", A("dark_gray")),
    ]
    draw_spans(stdscr, 0, 0, spans, max_x=aw)
    area_y, area_h = 1, max(0, ah - 2)

    st = k.stage
    if st == "action":
        draw_k_action(stdscr, k, app.wide, aw, area_y, area_h)
    elif st == "kind":
        draw_k_kind(stdscr, k, app.wide, aw, area_y, area_h)
    elif st in ("kind_other", "name", "exec", "extra", "custom"):
        draw_k_text(stdscr, k, app.wide, aw, area_y, area_h)
    elif st == "flags":
        draw_k_flags(stdscr, k, app.wide, aw, area_y, area_h)
    elif isinstance(st, tuple) and st[0] == "flag_value":
        draw_k_text(stdscr, k, app.wide, aw, area_y, area_h)
    elif isinstance(st, tuple) and st[0] == "flag_enum":
        draw_k_enum(stdscr, k, st[1], app.wide, aw, area_y, area_h)
    elif isinstance(st, tuple) and st[0] == "jsonpath":
        draw_k_jsonpath(stdscr, k, st[1], app.wide, aw, area_y, area_h)
    elif st == "review":
        draw_k_review(stdscr, app, k, app.wide, aw, area_y, area_h)

    fy = ah - 1
    if k.error:
        draw_text(stdscr, fy, 0, f" ! {k.error}", A("red"), max_x=aw)
    elif app.message:
        draw_text(stdscr, fy, 0, f" {app.message}", A("green"), max_x=aw)
    else:
        draw_text(stdscr, fy, 0, k.stage_hint(), A("dark_gray"), max_x=aw)


def _block_scroll(sel, height):
    if height <= 0:
        return 0
    if sel < 0:
        return 0
    if sel + 3 > height:
        return max(0, sel - height + 3)
    return 0


def draw_k_action(stdscr, k, wide, aw, ay, ah):
    x, y, w, h = shell(wide, aw, ah, 72, 78)
    y += ay
    tool = k.tool_title().replace(" command builder", "")
    draw_box(stdscr, x, y, w, h, f" {tool} — what do you want to do? ",
             "light_cyan", A("light_cyan", bold=True))
    actions = k.actions()
    if not actions:
        return
    sel = min(k.sub_sel, len(actions) - 1)
    view = 0
    avail = h - 2
    if sel >= avail:
        view = sel - avail + 1
    for i in range(avail):
        idx = view + i
        if idx >= len(actions):
            break
        a = actions[idx]
        spans = [(f"{a.label:<20}", A("yellow", bold=True)), (a.blurb, A("dark_gray"))]
        if idx == sel:
            spans = [(t, a2 | A(rev=True)) for t, a2 in spans]
        draw_spans(stdscr, y + 1 + i, x + 1, spans, max_x=x + w - 1)


def draw_k_kind(stdscr, k, wide, aw, ay, ah):
    if not k.action:
        return
    x, y, w, h = shell(wide, aw, ah, 54, 64)
    y += ay
    draw_box(stdscr, x, y, w, h, f" {k.binary_for(k.action)} {k.action_word(k.action)} — which resource? ",
             "light_cyan", A("light_cyan", bold=True))
    kinds = k.kinds_for_action(k.action)
    sel = min(k.sub_sel, max(0, len(kinds) - 1))
    avail = h - 2
    view = max(0, sel - avail + 1) if sel >= avail else 0
    for i in range(avail):
        idx = view + i
        if idx >= len(kinds):
            break
        name = kinds[idx]
        if name == KIND_OTHER:
            spans = [(f"{name:<14}", A("light_cyan", bold=True)),
                     ("type the kind yourself", A("dark_gray", italic=True))]
        else:
            spans = [(name, A(bold=True))]
        if idx == sel:
            spans = [(t, a | A(rev=True)) for t, a in spans]
        draw_spans(stdscr, y + 1 + i, x + 1, spans, max_x=x + w - 1)


def draw_k_text(stdscr, k, wide, aw, ay, ah):
    title = None
    if isinstance(k.stage, tuple) and k.stage[0] == "flag_value" and k.action:
        i = k.stage[1]
        defs = k.flags_for_action(k.action)
        if 0 <= i < len(defs):
            title = f" {defs[i].label} — {defs[i].help} "
    if title is None:
        title = {
            "kind_other": " Resource kind (e.g. cronjobs, clusters.postgresql.cnpg.io) ",
            "name": " Resource name (empty lists everything, where the tool allows it) ",
            "exec": " Command — runs inside the pod, added after -- (e.g. ls /data) ",
            "extra": " Extra arguments, appended verbatim (empty skips) ",
            "custom": (" " + " ".join(x for x in (k.binary_for(k.action),
                                                    k.action_word(k.action)) if x)
                       + " … — type the full command tail "),
        }.get(k.stage)
    if title is None:
        return
    if k.multiline:
        title = title + " — multi-line block"
    vlines = max(1, k.input.count("\n") + 1) if k.multiline else 1
    show = min(vlines, 10)
    w = aw if wide else min(72, max(3, aw - 2))
    h = min(5 + show, max(3, ah - 2))
    x, y, w, h = centered_abs(w, h, aw, ah)
    y += ay
    border = "red" if k.error else ("light_yellow" if k.multiline else "cyan")
    draw_box(stdscr, x, y, w, h, title, border, A(bold=True))
    ix, iy = x + 1, y + 1
    live = command_text_live(k)
    if not live:
        draw_text(stdscr, iy, ix, "(the command so far…)", A("dark_gray"), max_x=x + w - 1)
    else:
        draw_text(stdscr, iy, ix, live, A("dark_gray"), max_x=x + w - 1)
    input_y = iy + 2
    if k.multiline:
        lines = _multiline_input_lines(k.input, k.cursor, w - 2)
        for i, spans in enumerate(lines[:show]):
            draw_spans(stdscr, input_y + i, ix, spans, max_x=x + w - 1)
    else:
        spans = _split_cursor_spans(k.input, k.cursor, prefix="> ", prefix_attr=A("cyan"))
        draw_spans(stdscr, input_y, ix, spans, max_x=x + w - 1)
    if k.error:
        draw_text(stdscr, input_y + show, ix, k.error, A("red"), max_x=x + w - 1)
    if k.multiline:
        hint = "Enter: new line · ↑↓: move · Tab: save · Esc: back"
    else:
        hint = "Enter: continue · Esc: back · | on empty input: multi-line block"
    hy = min(y + h - 2, input_y + show + 1)
    draw_text(stdscr, hy, ix, hint, A("dark_gray"), max_x=x + w - 1)


def draw_k_flags(stdscr, k, wide, aw, ay, ah):
    if not k.action:
        return
    defs = k.flags_for_action(k.action)
    if not defs:
        x, y, w, h = shell(wide, aw, ah, 50, 10)
        y += ay
        draw_box(stdscr, x, y, w, h, " Options ", "cyan", A("cyan", bold=True))
        msg = "no options for this action — Tab: continue"
        draw_text(stdscr, y + h // 2, x + max(1, (w - len(msg)) // 2), msg,
                  A("dark_gray"), max_x=x + w - 1)
        return
    x, y, w, h = shell(wide, aw, ah, 70, 78)
    y += ay
    draw_box(stdscr, x, y, w, h, " Options — Enter: set · d: clear · Tab: continue ",
             "cyan", A("cyan", bold=True))
    sel = min(k.flag_sel, len(defs) - 1)
    avail = h - 2
    view_item = 0
    if sel * 2 + 2 > avail:
        view_item = max(0, sel - (avail // 2) + 1)
    row = 0
    for i, d in enumerate(defs):
        if i < view_item:
            continue
        if row + 2 > avail:
            break
        val = k.flag_values[i] if i < len(k.flag_values) else None
        if d.kind.ty == "toggle":
            if val and val.ty == "bool" and val.value is True:
                vtxt, vattr = "on", A("light_green", bold=True)
            else:
                vtxt, vattr = "off", A("dark_gray")
        elif val and val.ty in ("text", "choice"):
            vtxt, vattr = val.value, A("light_green")
        elif val and val.ty == "jsonpath":
            vtxt, vattr = f"jsonpath={val.value}", A("light_green")
        elif val and val.ty == "bool" and val.value is True:
            vtxt, vattr = "on", A("light_green")
        else:
            vtxt, vattr = "(not set)", A("dark_gray")
        l1 = [(f"{d.label:<20}", A("cyan", bold=True)), (vtxt, vattr)]
        l2 = [(f"     {d.help}", A("dark_gray"))]
        if i == sel:
            l1 = [(t, a | A(rev=True)) for t, a in l1]
            l2 = [(t, a | A(rev=True)) for t, a in l2]
        draw_spans(stdscr, y + 1 + row, x + 1, l1, max_x=x + w - 1)
        draw_spans(stdscr, y + 2 + row, x + 1, l2, max_x=x + w - 1)
        row += 2


def draw_k_enum(stdscr, k, i, wide, aw, ay, ah):
    if not k.action:
        return
    defs = k.flags_for_action(k.action)
    if i >= len(defs) or defs[i].kind.ty != "choice":
        return
    d = defs[i]
    values = d.kind.values
    x, y, w, h = shell(wide, aw, ah, 50, 60)
    y += ay
    draw_box(stdscr, x, y, w, h, f" {d.label} ", "cyan", A("cyan", bold=True))
    sel = min(k.sub_sel, max(0, len(values) - 1))
    avail = h - 2
    view = max(0, sel - avail + 1) if sel >= avail else 0
    for r in range(avail):
        idx = view + r
        if idx >= len(values):
            break
        v = values[idx]
        note = ""
        if v == "jsonpath…":
            note = "opens the JSONPath helper"
        elif v == "custom…":
            note = f"type any value {k.binary_for(k.action)} accepts"
        spans = [(v, A(bold=True))]
        if note:
            spans.append((f"   — {note}", A("dark_gray", italic=True)))
        if idx == sel:
            spans = [(t, a | A(rev=True)) for t, a in spans]
        draw_spans(stdscr, y + 1 + r, x + 1, spans, max_x=x + w - 1)


def draw_k_jsonpath(stdscr, k, i, wide, aw, ay, ah):
    cheat_len = len(JSONPATH_CHEATSHEET)
    w = aw if wide else min(78, max(3, aw - 2))
    h = max(12, min(cheat_len + 16, max(3, ah - 2)))
    x, y, w, h = centered_abs(w, h, aw, ah)
    y += ay
    draw_box(stdscr, x, y, w, h,
             " -o jsonpath='{…}' — pick or type an expression ",
             "light_magenta", A(bold=True))
    ix, iy = x + 1, y + 1
    max_x = x + w - 1
    for c_i, (syntax, meaning) in enumerate(JSONPATH_CHEATSHEET):
        yy = iy + 1 + c_i
        draw_spans(stdscr, yy, ix,
                   [(f"{syntax:<24}", A("light_cyan")), (meaning, A("dark_gray"))],
                   max_x=max_x)
    label_y = iy + 1 + cheat_len
    draw_text(stdscr, label_y, ix, "templates", A("dark_gray"), max_x=max_x)
    list_y = label_y + 1
    list_h = max(4, min(8, y + h - 4 - list_y))
    sel = min(k.sub_sel, len(JSONPATH_TEMPLATES) - 1)
    view = max(0, sel - list_h + 1) if sel >= list_h else 0
    for r in range(list_h):
        idx = view + r
        if idx >= len(JSONPATH_TEMPLATES):
            break
        tag, purpose, expr = JSONPATH_TEMPLATES[idx]
        spans = [(f"{tag:<5}", A("yellow")),
                 (f"{purpose:<34}", A("dark_gray")),
                 (expr, A("light_green"))]
        if idx == sel:
            spans = [(t, a | A(rev=True)) for t, a in spans]
        draw_spans(stdscr, list_y + r, ix, spans, max_x=max_x)
    expr_y = min(y + h - 4, list_y + list_h + 1)
    spans = _split_cursor_spans(k.input, k.cursor, prefix="expr ", prefix_attr=A("cyan"))
    draw_spans(stdscr, expr_y, ix, spans, max_x=max_x)
    draw_text(stdscr, min(y + h - 2, expr_y + 2), ix,
              "↑↓/Enter/t: insert · Tab: save · Esc: discard",
              A("dark_gray"), max_x=max_x)


def draw_k_review(stdscr, app, k, wide, aw, ay, ah):
    x, y, w, h = shell(wide, aw, ah, 84, 50)
    y += ay
    word = k.action_word(k.action) if k.action else ""
    tool = k.tool_title().replace(" command builder", "")
    title = f" {tool} {word} — ready " if word else f" {tool} — ready "
    draw_box(stdscr, x, y, w, h, title, "light_cyan", A("light_cyan", bold=True))
    ix, iy = x + 1, y + 1
    max_x = x + w - 1
    binary = k.binary_for(k.action) if k.action else "kubectl"
    if k.kubectl_missing:
        ctx_spans = [(f"⚠ {binary} not found on PATH ", A("yellow")),
                     ("— the command can still be copied, but not run from here",
                      A("dark_gray"))]
    elif binary == "kubectl":
        if k.context:
            ctx_spans = [("runs against context ", A("dark_gray")),
                         (k.context, A("light_green", bold=True)),
                         ("  · from your kubeconfig (kubectl config current-context)",
                          A("dark_gray"))]
        else:
            ctx_spans = [("context: unknown (no current context in the kubeconfig)", A("yellow"))]
    else:
        ctx_spans = [(f"runs the local {binary} CLI", A("dark_gray")),
                     ("  · no kubeconfig context lookup needed", A("dark_gray"))]
    draw_spans(stdscr, iy, ix, ctx_spans, max_x=max_x)

    warns = warnings(k)
    row = iy + 1
    for wrn in warns:
        draw_text(stdscr, row, ix, f"! {wrn}", A("yellow"), max_x=max_x)
        row += 1
    row += 1
    cmd = command_text(k) or ""
    cmd_lines = _wrap_line(f"$ {cmd}", max(1, w - 2))
    for i, ln in enumerate(cmd_lines):
        if row + i < y + h - 3:
            attr = A("green", bold=True) if ln.startswith("$ ") else 0
            draw_text(stdscr, row + i, ix, ln, attr, max_x=max_x)

    hint_y = y + h - 3
    if app.message:
        draw_text(stdscr, hint_y + 1, ix, f"✓ {app.message}", A("green"), max_x=max_x)
    else:
        run_note = "on the context above" if binary == "kubectl" else "here"
        draw_text(stdscr, hint_y, ix,
                  f"c/Enter: copy to clipboard  r: run it {run_note}  "
                  "e: edit options  Esc: back  q: menu",
                  A("dark_gray"), max_x=max_x)


# ---- helm ------------------------------------------------------------------

def draw_helm(stdscr, app):
    ah, aw = stdscr.getmaxyx()
    spans = [
        (" crdforge ", A("cyan", bold=True)),
        ("│ ", 0),
        ("helm chart builder", A("light_cyan", bold=True)),
        (f"  · {app.helm_dir}", A("dark_gray")),
    ]
    draw_spans(stdscr, 0, 0, spans, max_x=aw)
    area_y, area_h = 1, max(0, ah - 2)
    left_w = aw * 46 // 100
    right_x, right_w = left_w, aw - left_w
    draw_box(stdscr, 0, area_y, left_w, area_h, " chart files ", "cyan",
             A("cyan", bold=True))
    ents = app.helm_entries()
    sel = min(app.helm_sel, max(0, len(ents) - 1))
    list_top = area_y + 1
    list_h = max(0, area_h - 2)
    view = max(0, int(getattr(app, "helm_view", 0) or 0))
    if list_h > 0:
        if sel < view:
            view = sel
        elif sel >= view + list_h:
            view = sel - list_h + 1
        view = max(0, min(view, max(0, len(ents) - list_h)))
    else:
        view = 0
    app.helm_view = view
    for i in range(list_h):
        idx = view + i
        if idx >= len(ents):
            break
        e = ents[idx]
        if e[0] == "doc":
            label = f"template: {e[2]} {e[3]}"
            color = "light_green"
        elif e[0] == "tpl":
            label = f"tpl: {e[1]}"
            color = "light_magenta"
        elif e[0] == "newtpl":
            label = e[1]
            color = "dark_gray"
        else:
            label = e[1]
            color = "yellow"
        sp = [(f" {label}", A(color))]
        if idx == sel:
            sp = [(t, a | A(rev=True)) for t, a in sp]
        draw_spans(stdscr, list_top + i, 0, sp, max_x=left_w - 1)

    pv_title = " rendered preview "
    pv = ""
    if sel < len(ents):
        e = ents[sel]
        if e[0] == "values":
            pv_title = " values.yaml "
            pv = app.helm_values
        elif e[0] == "chart":
            pv_title = " Chart.yaml "
            pv = app.helm_chart
        elif e[0] == "release":
            pv_title = " Release "
            pv = app.helm_release_text
        elif e[0] == "tpl":
            pv_title = f" {e[1]} "
            pv = app.helm_tpl_files.get(e[1], "")
        elif e[0] == "doc":
            pv_title = " rendered template "
            try:
                crd, values = app.staged[e[1]]
                raw = getattr(app, "helm_raw", {}).get(id(values))
                if raw is None:
                    text, _ = emit.render_docs([(crd, values)], False)
                else:
                    text = raw
                pv = app._expand(text)
            except Exception:
                pv = app.render_all()
        elif e[0] == "newtpl":
            pv_title = " new .tpl "
            pv = "Press Enter to create a new .tpl file."
        else:
            raw = app.render_all()
            pv = app._expand(raw) if app.helm_mode else raw
    else:
        raw = app.render_all()
        pv = app._expand(raw) if app.helm_mode else raw
    draw_box(stdscr, right_x, area_y, right_w, area_h, pv_title,
             "light_green", A("light_green", bold=True))
    wrapped = []
    for ln in pv.splitlines():
        wrapped.extend(_wrap_line(ln, max(1, right_w - 2)))
    for i in range(max(0, area_h - 2)):
        if i < len(wrapped):
            draw_text(stdscr, area_y + 1 + i, right_x + 1, wrapped[i], 0,
                      max_x=right_x + right_w - 1)

    fy = ah - 1
    if app.message:
        draw_text(stdscr, fy, 0, f" {app.message}", A("yellow"), max_x=aw)
    else:
        draw_text(stdscr, fy, 0,
                  "↑↓ select · Enter edit · a add CRD · n new .tpl · d delete · g write chart · A apply · F1 keys · q menu",
                  A("dark_gray"), max_x=aw)


# ---- modals ---------------------------------------------------------------

def draw_modal(stdscr, app):
    m = app.modal
    if m is None:
        return
    ah, aw = stdscr.getmaxyx()
    if isinstance(m, TextModal):
        line_numbers_on = bool(getattr(app, "line_numbers", True))
        desc_h = len(m.desc)
        vlines = max(1, m.input.count("\n") + 1) if m.multiline else 1
        show = min(vlines, 10)
        extra = 3 if m.cel else 0
        ac_vis = min(len(getattr(m, "autocomplete", []) or []), 8)
        h = min(desc_h + 7 + extra + show - 1 + ac_vis + 4, max(3, ah - 2))
        w = min(70, max(3, aw - 2))
        x, y, w, h = centered_abs(w, h, aw, ah)
        if m.cel:
            title = f" {m.title} — CEL expression "
            border = "light_magenta"
        elif m.multiline:
            title = f" {m.title} — multi-line (block) value "
            border = "light_yellow"
        else:
            title = f" {m.title} "
            border = "cyan"
        draw_box(stdscr, x, y, w, h, title, border, A(bold=True))
        ix, iy = x + 1, y + 1
        max_x = x + w - 1
        for i, ln in enumerate(m.desc):
            if i < h - 2:
                draw_text(stdscr, iy + i, ix, ln, 0, max_x=max_x)
        info_y = iy + desc_h
        draw_text(stdscr, info_y, ix, m.info, A("dark_gray"), max_x=max_x)
        input_y = info_y + 1
        if m.multiline:
            ilines = _multiline_input_lines(m.input, m.cursor, w - 2,
                                            line_numbers=line_numbers_on)
            for i, spans in enumerate(ilines[:show]):
                draw_spans(stdscr, input_y + i, ix, spans, max_x=max_x)
        else:
            if m.cel:
                spans = [("> ", A("light_magenta")), (" ", 0)]
                c = min(m.cursor, len(m.input))
                spans += [(m.input[:c], 0),
                          (m.input[c] if c < len(m.input) else " ", A(rev=True)),
                          (m.input[c + 1:] if c < len(m.input) else "", 0)]
            else:
                spans = _split_cursor_spans(m.input, m.cursor, prefix="> ", prefix_attr=A("cyan"))
            draw_spans(stdscr, input_y, ix, spans, max_x=max_x)
        preview_lines = []
        if getattr(app, "helm_mode", False) and "{{" in m.input:
            try:
                pv = app._expand(m.input)
            except Exception:
                pv = m.input
            raw_lines = pv.split("\n")
            while raw_lines and raw_lines[0] == "":
                raw_lines.pop(0)
            while raw_lines and raw_lines[-1] == "":
                raw_lines.pop()
            if not raw_lines:
                raw_lines = ["(empty)"]
            shown = []
            for ln in raw_lines:
                for wl in _wrap_line(ln, max(1, w - 10)):
                    shown.append(wl)
                if len(shown) >= 3:
                    break
            if shown:
                preview_lines.append("render: " + shown[0])
                for extra_ln in shown[1:3]:
                    preview_lines.append("        " + extra_ln)
        for i, ln in enumerate(preview_lines):
            draw_text(stdscr, input_y + show + i, ix, ln, A("light_green"), max_x=max_x)
        err_y = input_y + show + len(preview_lines)
        if m.error:
            draw_text(stdscr, err_y, ix, m.error, A("red"), max_x=max_x)
        ac_y = err_y + (1 if m.error else 0)
        ac = getattr(m, "autocomplete", None) or []
        if ac:
            vis = min(len(ac), ac_vis if ac_vis > 0 else 1)
            view = 0
            if m.ac_sel >= vis:
                view = m.ac_sel - vis + 1
            view = min(view, max(0, len(ac) - vis))
            for i in range(vis):
                c = ac[view + i]
                attr = A(rev=True) if (view + i) == m.ac_sel else A("light_cyan")
                mark = "▸ " if (view + i) == m.ac_sel else "  "
                draw_text(stdscr, ac_y + i, ix, f"{mark}{c}", attr, max_x=max_x)
            ac_y += vis + 1
        base = ac_y
        if m.cel:
            draw_text(stdscr, base, ix,
                      "vars: object · oldObject · request · namespaceObject · params · variables · authorizer",
                      A("dark_gray"), max_x=max_x)
            draw_text(stdscr, base + 1, ix, "Tab: insert snippet", A("dark_gray"), max_x=max_x)
            footer_y = base + 2
        else:
            footer_y = base + 1
        if footer_y < y + h - 1:
            ac_now = getattr(m, "autocomplete", None) or []
            end_prompt = getattr(m, "end_prompt", None)
            if end_prompt:
                total = max(1, int(end_prompt.get("total", 1) or 1))
                target = int(end_prompt.get("buf") or 0) or (end_prompt.get("line", 0) + 1)
                target = max(1, min(total, target))
                footer = (f"end line [{target}/{total}] · ↑↓ move · "
                          "type line · Enter: place · Esc: keep")
            elif getattr(m, "indent_tab", False) and m.multiline:
                from . import config as config_mod
                if ac_now:
                    footer = (f"{m.ac_sel + 1}/{len(ac_now)} ↑↓ · Tab accept · "
                              "Ctrl+Space: suggestions · Ctrl+S")
                else:
                    footer = (f"Enter: new line · Tab: indent {config_mod.get('indent')} · "
                              "F2: lines · Ctrl+Space · Ctrl+S")
            elif m.multiline:
                if ac_now:
                    footer = (f"{m.ac_sel + 1}/{len(ac_now)} ↑↓ · Tab accept · "
                              "Enter: new line · Esc: cancel")
                else:
                    footer = "Enter: new line · ↑↓: move · Tab: save · F2: lines · Esc"
            else:
                footer = "Enter: save (empty clears) · Esc: cancel · starts with |: multi-line"
            draw_text(stdscr, min(y + h - 2, footer_y), ix, footer, A("dark_gray"), max_x=max_x)

    elif isinstance(m, EnumModal):
        desc_h = len(m.desc)
        details = getattr(m, "details", None) or []
        extra = 3 if details else 0
        h = min(desc_h + len(m.values) + 7 + extra, max(3, ah - 2))
        w = min(70, max(3, aw - 2))
        x, y, w, h = centered_abs(w, h, aw, ah)
        draw_box(stdscr, x, y, w, h, f" {m.title} ", "cyan", A(bold=True))
        ix, iy = x + 1, y + 1
        max_x = x + w - 1
        for i, ln in enumerate(m.desc):
            if 0 <= i < h - 2:
                draw_text(stdscr, iy + i, ix, ln, 0, max_x=max_x)
        list_y = iy + desc_h
        avail = max(0, (y + h - 2) - list_y - extra)
        for i, v in enumerate(m.values):
            if i >= avail:
                break
            attr = A(rev=True) if i == m.selected else 0
            draw_text(stdscr, list_y + i, ix, v, attr, max_x=max_x)
        if details and m.values:
            sel = max(0, min(m.selected, len(details) - 1))
            detail = details[sel]
            wrapped = _wrap_line(detail, max(1, w - 4))[:2]
            for j, ln in enumerate(wrapped):
                draw_text(stdscr, y + h - 4 + j, ix, ln, A("light_cyan"), max_x=max_x)
        draw_text(stdscr, y + h - 2, ix, "↑↓ move · Enter: choose · t: template / custom · Esc: cancel",
                  A("dark_gray"), max_x=max_x)

    elif isinstance(m, ListModal):
        line_numbers_on = bool(getattr(app, "line_numbers", True))
        desc_h = len(m.desc)
        in_stage = m.stage[0] != "idle"
        list_h = max(len(m.items), 4)
        if in_stage and m.multiline:
            show = min(max(1, m.input.count("\n") + 1), 10)
        else:
            show = 1
        sug = getattr(m, "suggestions", None) or []
        sug_vis = min(len(sug), 6) if in_stage and sug else 0
        h = min(desc_h + list_h + 7 + (1 if in_stage else 0) + show - 1 + sug_vis,
                max(3, ah - 2))
        w = min(70, max(3, aw - 2))
        x, y, w, h = centered_abs(w, h, aw, ah)
        draw_box(stdscr, x, y, w, h, f" {m.title} ", "cyan", A(bold=True))
        ix, iy = x + 1, y + 1
        max_x = x + w - 1
        for i, ln in enumerate(m.desc):
            if i < h - 2:
                draw_text(stdscr, iy + i, ix, ln, 0, max_x=max_x)
        list_y = iy + desc_h
        if not m.items:
            draw_text(stdscr, list_y, ix, "(empty)", A("dark_gray"), max_x=max_x)
        else:
            for i, (k, v) in enumerate(m.items):
                if i >= list_h or list_y + i >= y + h - 4:
                    break
                vv = v.replace("\n", " ⏎ ")
                label = f"{k}: {vv}" if m.kv else vv
                attr = A(rev=True) if i == m.selected else 0
                draw_text(stdscr, list_y + i, ix, label, attr, max_x=max_x)
        hint_y = list_y + list_h
        if hint_y < y + h - 1:
            if in_stage:
                hint = f" {stage_label(m)}"
            else:
                hint = " a: add · e: edit · d: delete · ↑↓: select · Esc: done "
            draw_text(stdscr, hint_y, ix, hint, A("dark_gray"), max_x=max_x)
        if in_stage:
            input_y = hint_y + 1
            if input_y < y + h - 1:
                if m.multiline:
                    ilines = _multiline_input_lines(m.input, m.cursor, w - 2,
                                                    line_numbers=line_numbers_on)
                    for i, spans in enumerate(ilines[:show]):
                        if input_y + i < y + h - 1:
                            draw_spans(stdscr, input_y + i, ix, spans, max_x=max_x)
                else:
                    spans = _split_cursor_spans(m.input, m.cursor, prefix="> ",
                                                prefix_attr=A("cyan"))
                    draw_spans(stdscr, input_y, ix, spans, max_x=max_x)
            ac_y = input_y + show
            if sug_vis:
                view = 0
                if m.sug_sel >= sug_vis:
                    view = m.sug_sel - sug_vis + 1
                view = min(view, max(0, len(sug) - sug_vis))
                for i in range(sug_vis):
                    c = sug[view + i]
                    attr = A(rev=True) if (view + i) == m.sug_sel else A("light_cyan")
                    draw_text(stdscr, ac_y + i, ix, f"  {c}", attr, max_x=max_x)
                ac_y += sug_vis
            footer_y = ac_y + 1
            if footer_y < y + h - 1:
                if m.multiline:
                    footer = "Enter: new line · ↑↓: move · Tab: save · Esc: discard"
                elif sug_vis:
                    footer = "↑↓: choose · Tab: insert suggestion · Enter: confirm · Esc: cancel"
                else:
                    footer = "Enter: confirm · Esc: discard · starts with |: multi-line"
                draw_text(stdscr, min(y + h - 2, footer_y), ix, footer,
                          A("dark_gray"), max_x=max_x)
