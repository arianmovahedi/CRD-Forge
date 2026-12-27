"""Terminal documentation browser for `crdforge doc`.

Shows a TUI-style two-pane screen: categories and pages on the left, the
selected page on the right. Falls back to plain text when stdout is not a
terminal.
"""
from __future__ import annotations

import sys

from . import config as config_mod
from . import docdata, render
from . import term as curses
from .keys import (BACKSPACE, DOWN, END, ENTER, ESC, HOME, LEFT, PAGEDOWN,
                   PAGEUP, RIGHT, TAB, UP)
from .term import KeyReader, Screen, translate_char

HINT = ("↑↓ list · Enter/Tab read · ← list · PgUp/PgDn scroll · "
        "/ search · w web · q quit")

_STYLE = {
    "title": ("yellow", True, False),
    "h1": ("cyan", True, False),
    "h2": ("yellow", True, False),
    "text": (None, False, False),
    "bullet": (None, False, False),
    "code": ("green", False, False),
    "note": ("yellow", False, False),
    "table": ("cyan", False, False),
}


def _attr(style):
    color, bold, rev = _STYLE.get(style, (None, False, False))
    return render.A(color, bold=bold, rev=rev)


def _page_lines(page, width):
    """Build the scrollable lines for one page as `(text, style)` pairs."""
    out = [(page["title"], "title"), ("", "text")]
    for wl in _wrap(page["summary"], width):
        out.append((wl, "note"))
    out.append(("", "text"))
    out.extend(docdata.render_markdown(page["body"], width))
    dm = page.get("demo") or {}
    frames = dm.get("frames") or []
    if frames:
        out.append(("", "text"))
        out.append(("Example session: " + dm.get("title", ""), "h2"))
        last = frames[-1]
        for line in last.get("lines", []):
            out.append((line, "demo"))
        if last.get("key"):
            out.append(("  last key: " + last["key"], "dim"))
    if page.get("widget"):
        out.append(("", "text"))
        out.append(("Interactive demo: run `crdforge doc --web` and open this page.",
                    "note"))
    return out


def _wrap(text, width):
    width = max(10, width)
    words = text.split()
    lines = []
    cur = ""
    for w in words:
        if not cur:
            cur = w
        elif len(cur) + 1 + len(w) <= width:
            cur += " " + w
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines or [""]


def _draw_line(screen, y, x, text, style, max_x):
    if y < 0 or x < 0 or y >= screen.rows:
        return
    if style == "demo":
        if text.startswith("▸"):
            attr = render.A("cyan", bold=True, rev=True)
        elif text.startswith("$ "):
            attr = render.A("green")
        elif text.startswith("#"):
            attr = render.A("dark_gray", dim=True)
        else:
            attr = render.A()
    elif style == "dim":
        attr = render.A("dark_gray", dim=True)
    else:
        attr = _attr(style)
    avail = max(0, max_x - x + 1)
    # account for double-width box characters in demos: keep simple slice
    screen.addstr(y, x, text[:avail], attr)


def _draw(screen, state):
    rows, cols = screen.getmaxyx()
    screen.erase()
    left_w = min(32, max(22, cols // 3))
    right_x = left_w + 1
    right_w = max(20, cols - right_x - 1)
    top = 1
    footer_y = rows - 2
    list_h = max(1, footer_y - top)

    # header
    hdr = " crdforge docs"
    if state["searching"]:
        hdr += "   /" + state["query"]
        if state["results"]:
            hdr += f"   ({len(state['results'])} pages)"
        hdr += "   Enter: open · Esc: cancel"
    else:
        hdr += "   " + state["page"]["category"] + " / " + state["page"]["title"]
    attr_h = render.A("cyan", bold=True, rev=True)
    screen.addstr(0, 0, hdr.ljust(cols), attr_h)

    # left list entries
    entries = state["entries"]
    sel_row = state["sel_row"]
    if sel_row < state["list_top"]:
        state["list_top"] = sel_row
    if sel_row >= state["list_top"] + list_h:
        state["list_top"] = sel_row - list_h + 1
    lt = state["list_top"]
    for i in range(list_h):
        y = top + i
        idx = lt + i
        if idx >= len(entries):
            break
        kind, label, _pi, color = entries[idx]
        if kind == "cat":
            txt = " " + label
            screen.addstr(y, 0, txt.ljust(left_w), render.A(color or "cyan",
                                                            bold=True))
        else:
            selected = idx == sel_row
            mark = "▸ " if selected else "  "
            txt = (mark + label)[:left_w]
            if selected and state["focus"] == "list":
                a = render.A("cyan", bold=True, rev=True)
            elif selected:
                a = render.A("cyan", bold=True)
            else:
                a = render.A()
            screen.addstr(y, 0, txt.ljust(left_w), a)
        screen.addstr(y, left_w, "│", render.A("dark_gray", dim=True))

    # right pane
    lines = state["content"]
    scroll = state["text_scroll"]
    if scroll > max(0, len(lines) - list_h):
        scroll = max(0, len(lines) - list_h)
        state["text_scroll"] = scroll
    for i in range(list_h):
        li = scroll + i
        if li >= len(lines):
            break
        txt, style = lines[li]
        _draw_line(screen, top + i, right_x, txt, style, cols - 1)

    # scrollbar hint
    if len(lines) > list_h:
        frac = scroll / max(1, len(lines) - list_h)
        track_y = top + int(frac * (list_h - 1))
        screen.addstr(track_y, cols - 1, "█", render.A("cyan", dim=True))

    # footer
    screen.addstr(footer_y + 1, 0, " " * cols, render.A())
    screen.addstr(footer_y + 1, 0, " " + HINT, render.A("dark_gray", dim=True))
    screen.refresh()


def _build_entries(pages, results=None):
    """Return (entries, page_row_map, row_for_page)."""
    entries = []
    row_for_page = {}
    if results is not None:
        for pi in results:
            p = pages[pi]
            row_for_page[pi] = len(entries)
            entries.append(("page", p["title"], pi, None))
        return entries, row_for_page
    current_cat = None
    for pi, p in enumerate(pages):
        if p["category"] != current_cat:
            current_cat = p["category"]
            entries.append(("cat", current_cat, None,
                            render_CAT_COLORS.get(current_cat)))
        row_for_page[pi] = len(entries)
        entries.append(("page", p["title"], pi, None))
    return entries, row_for_page


render_CAT_COLORS = {
    "Start here": "light_green",
    "CLI commands": "light_blue",
    "TUI screens": "yellow",
    "Browser keys": "light_cyan",
    "Editors": "magenta",
    "Kubectl builder": "light_red",
    "CLI Tools": "light_magenta",
    "Helm builder": "light_yellow",
    "Configuration": "green",
    "Modify crdforge": "cyan",
    "Containers and deployment": "light_green",
}


def _run_ui(start_page=0):
    screen = Screen()
    reader = KeyReader(screen.fd)
    render.init_colors()
    pages = docdata.PAGES
    row_for_page = {}
    state = {
        "page_idx": max(0, min(start_page, len(pages) - 1)),
        "focus": "list",
        "text_scroll": 0,
        "list_top": 0,
        "sel_row": 0,
        "entries": [],
        "content": [],
        "searching": False,
        "query": "",
        "results": None,
    }

    def refresh_content():
        rows, cols = screen.getmaxyx()
        left_w = min(32, max(22, cols // 3))
        right_w = max(20, cols - left_w - 2)
        state["page"] = pages[state["page_idx"]]
        state["content"] = _page_lines(state["page"], right_w)

    def rebuild(results=None):
        nonlocal row_for_page
        state["entries"], row_for_page = _build_entries(pages, results)
        state["sel_row"] = row_for_page.get(state["page_idx"], 0)

    refresh_content()
    rebuild()
    want_web = False
    query_pages = pages
    screen.enter()
    try:
        while True:
            _draw(screen, state)
            raw = reader.poll(0.1)
            if raw is None:
                continue
            key = translate_char(raw) if len(raw) == 1 else raw
            if key is None:
                continue
            rows, cols = screen.getmaxyx()
            left_w = min(32, max(22, cols // 3))
            right_w = max(20, cols - left_w - 2)
            footer_y = rows - 2
            list_h = max(1, footer_y - 1)

            if state["searching"]:
                if key == ESC:
                    state["searching"] = False
                    state["query"] = ""
                    state["results"] = None
                    rebuild()
                    refresh_content()
                elif key == ENTER:
                    state["searching"] = False
                    if state["results"]:
                        state["focus"] = "text"
                        state["text_scroll"] = 0
                elif key == BACKSPACE:
                    state["query"] = state["query"][:-1]
                    state["results"] = [pages.index(p) for p in
                                        docdata.search(state["query"])]
                    state["page_idx"] = state["results"][0] if state["results"] else state["page_idx"]
                    rebuild(state["results"])
                    refresh_content()
                elif key == UP and state["results"]:
                    cur = state["results"].index(state["page_idx"]) if state["page_idx"] in state["results"] else 0
                    cur = (cur - 1) % len(state["results"])
                    state["page_idx"] = state["results"][cur]
                    rebuild(state["results"])
                    refresh_content()
                elif key == DOWN and state["results"]:
                    cur = state["results"].index(state["page_idx"]) if state["page_idx"] in state["results"] else 0
                    cur = (cur + 1) % len(state["results"])
                    state["page_idx"] = state["results"][cur]
                    rebuild(state["results"])
                    refresh_content()
                elif isinstance(key, str) and len(key) == 1 and key.isprintable():
                    state["query"] += key
                    state["results"] = [pages.index(p) for p in
                                        docdata.search(state["query"])]
                    if state["results"]:
                        state["page_idx"] = state["results"][0]
                    rebuild(state["results"])
                    refresh_content()
                continue

            if key == "q":
                break
            if key == "w":
                want_web = True
                break
            if key == "/":
                state["searching"] = True
                state["query"] = ""
                state["results"] = None
                rebuild()
                continue
            if state["focus"] == "list":
                if key in (UP, DOWN):
                    entries = state["entries"]
                    d = -1 if key == UP else 1
                    r = state["sel_row"] + d
                    while 0 <= r < len(entries):
                        if entries[r][0] == "page":
                            state["sel_row"] = r
                            state["page_idx"] = entries[r][2]
                            state["text_scroll"] = 0
                            refresh_content()
                            break
                        r += d
                elif key in (PAGEUP, PAGEDOWN):
                    entries = state["entries"]
                    d = -10 if key == PAGEUP else 10
                    r = max(0, min(len(entries) - 1, state["sel_row"] + d))
                    while 0 <= r < len(entries) and entries[r][0] != "page":
                        r += 1 if d > 0 else -1
                    if 0 <= r < len(entries):
                        state["sel_row"] = r
                        state["page_idx"] = entries[r][2]
                        state["text_scroll"] = 0
                        refresh_content()
                elif key in (ENTER, TAB, RIGHT):
                    state["focus"] = "text"
                elif key == HOME:
                    state["sel_row"] = row_for_page.get(0, 0) if state["entries"] and state["entries"][0][0] == "page" else next(
                        (i for i, e in enumerate(state["entries"]) if e[0] == "page"), 0)
                    state["page_idx"] = state["entries"][state["sel_row"]][2]
                    state["text_scroll"] = 0
                    refresh_content()
                elif key == END:
                    for i in range(len(state["entries"]) - 1, -1, -1):
                        if state["entries"][i][0] == "page":
                            state["sel_row"] = i
                            state["page_idx"] = state["entries"][i][2]
                            state["text_scroll"] = 0
                            refresh_content()
                            break
            else:
                max_scroll = max(0, len(state["content"]) - list_h)
                if key == UP:
                    state["text_scroll"] = max(0, state["text_scroll"] - 1)
                elif key == DOWN:
                    state["text_scroll"] = min(max_scroll, state["text_scroll"] + 1)
                elif key == PAGEUP:
                    state["text_scroll"] = max(0, state["text_scroll"] - list_h)
                elif key == PAGEDOWN:
                    state["text_scroll"] = min(max_scroll, state["text_scroll"] + list_h)
                elif key == HOME:
                    state["text_scroll"] = 0
                elif key == END:
                    state["text_scroll"] = max_scroll
                elif key == LEFT:
                    state["focus"] = "list"
                elif key == TAB:
                    state["focus"] = "list"
    finally:
        screen.leave()
    return want_web


def _plain(page_id=None):
    page = docdata.by_id(page_id) if page_id else docdata.PAGES[0]
    if page is None:
        print(f"unknown page: {page_id}", file=sys.stderr)
        return 1
    width = 78
    print(page["title"])
    print("=" * len(page["title"]))
    print(page["summary"])
    print()
    for text, style in docdata.render_markdown(page["body"], width):
        if style in ("code",):
            print("  " + text)
        elif style in ("h1", "h2"):
            print(text.upper() if style == "h1" else text)
        else:
            print(text)
    dm = page.get("demo") or {}
    frames = dm.get("frames") or []
    if frames:
        print()
        print("Example session: " + dm.get("title", ""))
        for line in frames[-1].get("lines", []):
            print("  " + line)
    print()
    print("Pages: " + ", ".join(p["id"] for p in docdata.PAGES))
    print("Use 'crdforge doc --web' for the interactive version.")
    return 0


def run(page_id=None, list_pages=False):
    """Run the terminal docs browser. Returns a process exit code."""
    if list_pages:
        for p in docdata.PAGES:
            print(f"{p['id']:<22} {p['category']:<18} {p['title']}")
        return 0
    if not (sys.stdout.isatty() and sys.stdin.isatty()):
        return _plain(page_id)
    start = 0
    if page_id:
        for i, p in enumerate(docdata.PAGES):
            if p["id"] == page_id:
                start = i
                break
        else:
            print(f"unknown page: {page_id}", file=sys.stderr)
            return 1
    want_web = _run_ui(start)
    if want_web:
        from . import web
        cfg = config_mod.load_safe()
        web.run(port=cfg.get("web_port", 8999), open_browser=True)
    return 0
