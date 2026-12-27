"""Shared documentation data model for `crdforge doc` and `crdforge doc --web`.

Every page has a category, title, summary, Markdown body, a terminal-style
animated demo, and an optional interactive widget used by the web page.
"""
from __future__ import annotations

import textwrap

# ---- helpers --------------------------------------------------------------


def page(pid, category, title, summary, body, demo=None, widget=None):
    """Build one documentation page dictionary."""
    return {
        "id": pid,
        "category": category,
        "title": title,
        "summary": summary,
        "body": textwrap.dedent(body).strip(),
        "demo": demo or {},
        "widget": widget,
    }


def demo(title, *frames):
    """Build a terminal demo.

    Each frame is a `(key_label, lines)` tuple. A line that starts with the
    marker `▸` is drawn as the selected row. A line starting with `$ ` is a
    shell command. A line starting with `# ` is a dim comment.
    """
    if len(frames) == 1 and isinstance(frames[0], (list, tuple)) and frames[0] \
            and isinstance(frames[0][0], (list, tuple)):
        frames = frames[0]
    out = []
    for key, lines in frames:
        out.append({"key": key, "lines": list(lines)})
    return {"title": title, "frames": out}


def tui(kind="cluster", screen="browser", highlight=None, preset=None,
        start_expanded=None):
    """Interactive mini TUI widget driven by the real bundled schema."""
    return {
        "type": "tui",
        "kind": kind,
        "screen": screen,
        "highlight": highlight,
        "preset": preset or {},
        "start_expanded": start_expanded or [],
    }


def config_widget(focus=None):
    """Live config editor widget. `focus` scrolls to and highlights a key."""
    return {"type": "config", "focus": focus}


def kubectl_widget(focus=None, preset=None):
    """Interactive kubectl command builder widget."""
    return {"type": "kubectl", "focus": focus, "preset": preset or {}}


def helm_widget(template=None, values=None, focus=None):
    """Interactive Helm template playground widget."""
    return {
        "type": "helm",
        "template": template,
        "values": values,
        "focus": focus,
    }


def search_widget(query=""):
    """Live kind search widget backed by registry.json."""
    return {"type": "search", "query": query}


# ---- Markdown -> terminal lines ------------------------------------------

_WRAP_STYLES = {
    "h1": ("title", 1),
    "h2": ("sub", 1),
    "text": ("text", 0),
    "bullet": ("text", 2),
    "code": ("code", 2),
    "note": ("note", 2),
    "table": ("table", 2),
}


def _inline(s):
    """Strip Markdown inline markers for terminal output."""
    out = []
    i = 0
    while i < len(s):
        if s.startswith("**", i):
            j = s.find("**", i + 2)
            if j != -1:
                out.append(s[i + 2:j])
                i = j + 2
                continue
        if s[i] == "`":
            j = s.find("`", i + 1)
            if j != -1:
                out.append(s[i + 1:j])
                i = j + 1
                continue
        if s[i] == "[":
            j = s.find("](", i)
            k = s.find(")", j + 2) if j != -1 else -1
            if j != -1 and k != -1:
                out.append(f"{s[i + 1:j]} ({s[j + 2:k]})")
                i = k + 1
                continue
        out.append(s[i])
        i += 1
    return "".join(out)


def render_markdown(md, width=78):
    """Render a Markdown string to a list of `(text, style)` lines."""
    width = max(20, int(width))
    lines = []
    in_code = False
    code_buf = []
    for raw in md.splitlines():
        if raw.strip().startswith("```"):
            if in_code:
                for cl in code_buf:
                    lines.append((cl, "code"))
                lines.append(("", "text"))
                code_buf = []
                in_code = False
            else:
                in_code = True
            continue
        if in_code:
            code_buf.append(raw.rstrip())
            continue
        if not raw.strip():
            if lines and lines[-1][0] != "":
                lines.append(("", "text"))
            continue
        if raw.startswith("# "):
            txt = _inline(raw[2:].strip())
            for wl in textwrap.wrap(txt, width) or [""]:
                lines.append((wl, "h1"))
            lines.append(("", "text"))
        elif raw.startswith("## "):
            txt = _inline(raw[3:].strip())
            for wl in textwrap.wrap(txt, width) or [""]:
                lines.append((wl, "h2"))
        elif raw.startswith("### "):
            txt = _inline(raw[4:].strip())
            for wl in textwrap.wrap(txt, width) or [""]:
                lines.append((wl, "h2"))
        elif raw.lstrip().startswith("> "):
            txt = _inline(raw.lstrip()[2:].strip())
            for wl in textwrap.wrap(txt, width - 2) or [""]:
                lines.append(("! " + wl, "note"))
        elif raw.lstrip().startswith(("- ", "* ")):
            txt = _inline(raw.lstrip()[2:].strip())
            wrapped = textwrap.wrap(txt, width - 4) or [""]
            lines.append(("  • " + wrapped[0], "bullet"))
            for wl in wrapped[1:]:
                lines.append(("    " + wl, "bullet"))
        elif raw.lstrip().startswith("|"):
            cells = [c.strip() for c in raw.strip().strip("|").split("|")]
            if all(set(c) <= set("-: ") for c in cells):
                continue
            lines.append(("  " + "  ".join(_inline(c) for c in cells), "table"))
        else:
            txt = _inline(raw.strip())
            for wl in textwrap.wrap(txt, width) or [""]:
                lines.append((wl, "text"))
    if in_code and code_buf:
        for cl in code_buf:
            lines.append((cl, "code"))
    while lines and lines[-1][0] == "":
        lines.pop()
    return lines


# ---- page index -----------------------------------------------------------

from .docpages import RAW_PAGES  # noqa: E402

_RAW_PAGES = [page(*p) for p in RAW_PAGES]
CATEGORIES = []
for _p in _RAW_PAGES:
    if _p["category"] not in CATEGORIES:
        CATEGORIES.append(_p["category"])

# Group every category together, in first-seen order.  This keeps one section
# per category in the terminal page list and in the web navigation.
PAGES = []
for _cat in CATEGORIES:
    PAGES.extend(p for p in _RAW_PAGES if p["category"] == _cat)
_BY_ID = {p["id"]: p for p in PAGES}


def by_id(pid):
    return _BY_ID.get(pid)


def in_category(category):
    return [p for p in PAGES if p["category"] == category]


def search(query):
    """Simple case-insensitive search over titles, summaries and bodies."""
    q = query.strip().lower()
    if not q:
        return list(PAGES)
    out = []
    for p in PAGES:
        hay = " ".join((p["title"], p["summary"], p["body"],
                        p["category"])).lower()
        if q in hay:
            out.append(p)
    return out
