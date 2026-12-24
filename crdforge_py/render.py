"""Rendering with curses: menu, tree browser, generate/done, modals, kubectl.

Python port of src/tui/render.rs.
"""
from __future__ import annotations

import textwrap

from . import emit, schema
from . import term as curses
from .app import (HIDDEN, HELP, HOVER, RENDER, SCREEN_BROWSER, SCREEN_CLUSTER,
                  SCREEN_CONTEXTS, SCREEN_DONE, SCREEN_GENERATE, SCREEN_HELM,
                  SCREEN_KUBECTL, SCREEN_LOGS, SCREEN_MENU, path_str)
from .editors import EnumModal, ListModal, TextModal, stage_label
from .keys import (BACKSPACE, DELETE, DOWN, END, ENTER, ESC, HOME, LEFT,
                   PAGEDOWN, PAGEUP, RIGHT, TAB, UP)
from .kubectl import (ACTIONS, CUSTOM_CHOICE, JSONPATH_CHEATSHEET,
                      JSONPATH_TEMPLATES, KIND_OTHER,
                      command_text, command_text_live, flags_for, kinds_for,
                      warnings)
from .schema import FieldKind, section_of, sections

HINT_BROWSER = ("↑↓ move · Enter edit · ← collapse · / search · x unset · d del · "
                "y copy · p paste · u undo · U redo · i import · k secret · "
                "v view · o add doc · s docs · c comments · g gen · q quit")
HINT_HELM = ("↑↓ move · Enter edit · t raw template · H values · C chart · R release · "
             "A apply chart · o add template & return · Esc add & return · "
             "v view · g write chart · q quit")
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


def _multiline_input_lines(text, cursor, width):
    lines = text.split("\n") if text else [""]
    # cursor char index to (line, col)
    before = text[:cursor]
    cur_line = before.count("\n")
    line_start = before.rfind("\n") + 1
    col = cursor - line_start
    total = len(lines)
    show = 10
    start = 0 if total <= show else min(max(0, cur_line - (show - 1)), total - show)
    end = min(start + show, total)
    out = []
    for i in range(start, end):
        ln = lines[i]
        if i == cur_line:
            c = min(col, len(ln))
            at = ln[c] if c < len(ln) else " "
            after = ln[c + 1:] if c < len(ln) else ""
            out.append([(ln[:c], 0), (at, A(rev=True)), (after, 0)])
        else:
            out.append([(ln, 0)])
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
    if app.screen == SCREEN_MENU:
        draw_menu(stdscr, app)
        draw_modal(stdscr, app)
        draw_docs_picker(stdscr, app)
    elif app.screen == SCREEN_BROWSER:
        draw_browser(stdscr, app)
        draw_modal(stdscr, app)
        draw_docs_picker(stdscr, app)
    elif app.screen == SCREEN_GENERATE:
        draw_generate(stdscr, app)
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


# ---- menu -----------------------------------------------------------------

def draw_menu(stdscr, app):
    ah, aw = stdscr.getmaxyx()
    x, y, w, h = shell(app.wide, aw, ah, 74, 78)
    secs = sections()
    queued = "" if not app.staged else f"  · {len(app.staged) + 1} documents queued"
    if app.menu_page == "section" and app.menu_section is not None \
            and 0 <= app.menu_section < len(secs):
        title = f" crdforge │ {secs[app.menu_section][0]}{queued}"
    elif app.menu_page == "crds":
        title = f" crdforge │ CRDs — choose an ecosystem{queued}"
    elif app.menu_page == "cli":
        title = f" crdforge │ CLI Tools{queued}"
    else:
        ctx = app.kube_context or (app.contexts_info or {}).get("current") or ""
        tag = f" · ctx: {ctx}" if ctx else ""
        title = f" crdforge — CRDs · Helm · CLI Tools · Cluster{tag}{queued}"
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
                [("kubectl command builder", A("light_cyan", bold=True))],
                [("  interactively assemble kubectl commands", A("dark_gray"))],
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
    else:
        hint = ("↑↓ select area · Enter open · x contexts · l logs · i import · "
                "/ search all · f layout · q quit")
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
        footer = " Enter: save native file · Esc: back · ↑↓: scroll preview "
    else:
        footer = (" Enter: save file · A: apply to context · D: diff · "
                  "Esc: back · ↑↓: scroll preview ")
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
    hint = "r: back to editor · g: generate · q: quit"
    if out_lines:
        hint = "↑↓/PgUp/PgDn: scroll · " + hint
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
    hint = "↑↓ select · Enter: use this context · r: reload · Esc: back · q: quit"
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


def draw_cluster(stdscr, app):
    ah, aw = stdscr.getmaxyx()
    x, y, w, h = shell(app.wide, aw, ah, 86, 86)
    data = app.cluster_data or {}
    title = f" Cluster dashboard — {data.get('context') or app.context_label()} "
    draw_box(stdscr, x, y, w, h, title, "cyan", A("cyan", bold=True))
    lines = []
    if data.get("error"):
        lines.append(("! " + str(data["error"]), A("red")))
    lines.append((f"Kubernetes version: {data.get('version', 'unknown')}", 0))
    ns = data.get("namespaces") or []
    lines.append((f"Namespaces: {data.get('namespace_count', len(ns))}", A("light_cyan", bold=True)))
    if ns:
        lines.append(("  " + ", ".join(ns[:12]) + (f" … (+{len(ns) - 12})" if len(ns) > 12 else ""), A("dark_gray")))
    nodes = data.get("nodes") or []
    lines.append((f"Nodes: {data.get('node_count', len(nodes))}  ·  ready: {data.get('ready_nodes', 0)}", A("light_cyan", bold=True)))
    for n in nodes[:12]:
        mark = "● ready" if n.get("ready") else "○ not ready"
        attr = A("green") if n.get("ready") else A("red")
        extra = f"  {n.get('kubelet') or ''}".rstrip()
        lines.append((f"  {mark}  {n.get('name', '')}{extra}", attr))
    pods = data.get("pods") or {}
    if pods:
        lines.append((f"Pods: {pods.get('total', 0)} total  ·  running {pods.get('running', 0)}  ·  "
                      f"pending {pods.get('pending', 0)}  ·  failed {pods.get('failed', 0)}  ·  "
                      f"succeeded {pods.get('succeeded', 0)}", A("light_cyan", bold=True)))
    lines.append(("Node usage (kubectl top nodes):", A("light_cyan", bold=True)))
    usage = data.get("usage") or []
    if usage:
        for u in usage[:12]:
            lines.append(("  " + u, 0))
    else:
        lines.append(("  (metrics unavailable: " + str(data.get("usage_error") or "no data") + ")", A("dark_gray")))
    lines.append(("", 0))
    lines.append(("l: log reader · c: contexts · r: refresh · Esc: back", A("dark_gray")))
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
                  "l: logs · c: contexts · r: refresh · ↑↓ scroll · Esc: menu",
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
        body_top = y + 2
        body_h = max(0, h - 4)
        scroll = max(0, st.get("scroll", 0))
        for i in range(body_h):
            idx = scroll + i
            if idx >= len(lines):
                break
            draw_text(stdscr, body_top + i, x + 2, lines[idx], 0, max_x=x + w - 2)
        draw_text(stdscr, footer_y, x + 1,
                  "↑↓/PgUp/PgDn: scroll · r: reload · b/Esc: pod list · q: quit",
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
                  "↑↓ pick pod · Enter: read logs · r: reload pods · Esc: back · q: quit",
                  A("dark_gray"), max_x=x + w - 1)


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
    for i in range(list_h):
        if i >= len(ents):
            break
        e = ents[i]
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
        if i == sel:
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
                  "↑↓ select · Enter edit/open · a add CRD · n new .tpl · d delete · g generate (asks dir) · q menu",
                  A("dark_gray"), max_x=aw)


# ---- modals ---------------------------------------------------------------

def draw_modal(stdscr, app):
    m = app.modal
    if m is None:
        return
    ah, aw = stdscr.getmaxyx()
    if isinstance(m, TextModal):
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
            ilines = _multiline_input_lines(m.input, m.cursor, w - 2)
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
                draw_text(stdscr, ac_y + i, ix, f"  {c}", attr, max_x=max_x)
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
            if getattr(m, "indent_tab", False) and m.multiline:
                from . import config as config_mod
                footer = (f"Enter: new line (auto-indent) · Tab: indent {config_mod.get('indent')} "
                          "spaces · Ctrl+S: save · Esc: cancel")
            elif m.multiline:
                footer = "Enter: new line · ↑↓: move · Tab: save · Esc: cancel"
            else:
                footer = "Enter: save (empty clears) · Esc: cancel · starts with |: multi-line"
            draw_text(stdscr, min(y + h - 2, footer_y), ix, footer, A("dark_gray"), max_x=max_x)

    elif isinstance(m, EnumModal):
        desc_h = len(m.desc)
        h = min(desc_h + len(m.values) + 7, max(3, ah - 2))
        w = min(70, max(3, aw - 2))
        x, y, w, h = centered_abs(w, h, aw, ah)
        draw_box(stdscr, x, y, w, h, f" {m.title} ", "cyan", A(bold=True))
        ix, iy = x + 1, y + 1
        max_x = x + w - 1
        for i, ln in enumerate(m.desc):
            if 0 <= i < h - 2:
                draw_text(stdscr, iy + i, ix, ln, 0, max_x=max_x)
        list_y = iy + desc_h
        avail = max(0, (y + h - 2) - list_y)
        for i, v in enumerate(m.values):
            if i >= avail:
                break
            attr = A(rev=True) if i == m.selected else 0
            draw_text(stdscr, list_y + i, ix, v, attr, max_x=max_x)
        draw_text(stdscr, y + h - 2, ix, "↑↓ move · Enter: choose · t: template / custom · Esc: cancel",
                  A("dark_gray"), max_x=max_x)

    elif isinstance(m, ListModal):
        desc_h = len(m.desc)
        in_stage = m.stage[0] != "idle"
        list_h = max(len(m.items), 4)
        if in_stage and m.multiline:
            show = min(max(1, m.input.count("\n") + 1), 10)
        else:
            show = 1
        h = min(desc_h + list_h + 7 + (1 if in_stage else 0) + show - 1,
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
                    ilines = _multiline_input_lines(m.input, m.cursor, w - 2)
                    for i, spans in enumerate(ilines[:show]):
                        if input_y + i < y + h - 1:
                            draw_spans(stdscr, input_y + i, ix, spans, max_x=max_x)
                else:
                    spans = _split_cursor_spans(m.input, m.cursor, prefix="> ",
                                                prefix_attr=A("cyan"))
                    draw_spans(stdscr, input_y, ix, spans, max_x=max_x)
            footer_y = input_y + show + 1
            if footer_y < y + h - 1:
                if m.multiline:
                    footer = "Enter: new line · ↑↓: move · Tab: save · Esc: discard"
                else:
                    footer = "Enter: confirm · Esc: discard · starts with |: multi-line"
                draw_text(stdscr, min(y + h - 2, footer_y), ix, footer,
                          A("dark_gray"), max_x=max_x)
