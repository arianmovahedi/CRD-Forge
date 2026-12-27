"""Terminal event loop: screen setup and key translation.

Python port of src/tui/mod.rs.
"""
from __future__ import annotations

import subprocess
import sys

from . import render
from .app import App, SCREEN_MENU
from .term import KeyReader, Screen, translate_char


def _make_shell(screen, reader):
    def run_shell(cmd):
        screen.suspend()
        try:
            subprocess.run(["sh", "-c", cmd], check=False)
        except OSError as e:
            print(f"could not run the command: {e}")
        print("\n[crdforge] press Enter to return… ", end="", flush=True)
        try:
            sys.stdin.readline()
        except KeyboardInterrupt:
            pass
        reader.buf = b""
        screen.resume()
    return run_shell


def run_inner(edit_file, edit_chart=None, role=None):
    screen = Screen()
    reader = KeyReader(screen.fd)
    render.init_colors()
    app = App(role=role,
              show_role_prompt=(edit_file is None and edit_chart is None))
    app.run_shell = _make_shell(screen, reader)
    if edit_file is not None:
        try:
            app.edit_file(edit_file)
        except Exception as e:
            app.say(str(e))
            app.screen = SCREEN_MENU
    elif edit_chart is not None:
        try:
            app.edit_chart(edit_chart)
        except Exception as e:
            app.say(str(e))
            app.screen = SCREEN_MENU

    screen.enter()
    try:
        while not app.quit:
            app.expire_message()
            app.tick()
            render.draw(screen, app)
            screen.refresh()
            raw = reader.poll(0.1)
            if raw is None:
                continue
            key = translate_char(raw) if len(raw) == 1 else raw
            if key is not None:
                app.on_key(key)
            if app.needs_clear:
                screen.clear()
                app.needs_clear = False
    finally:
        screen.leave()
    return app


def run(role=None):
    run_inner(None, role=role)


def run_with_file(path):
    run_inner(str(path))


def run_with_chart(path):
    run_inner(None, str(path))
