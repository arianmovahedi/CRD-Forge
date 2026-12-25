"""Small terminal screen + input layer (ANSI escape output, raw input).

Replaces curses with a direct VT100 writer so the TUI renders the same
sequences as the original ratatui implementation.
"""
from __future__ import annotations

import errno
import fcntl
import os
import select
import struct
import sys
import termios
import time
import tty


class error(Exception):
    pass


COLOR_BLACK = 0
COLOR_RED = 1
COLOR_GREEN = 2
COLOR_YELLOW = 3
COLOR_BLUE = 4
COLOR_MAGENTA = 5
COLOR_CYAN = 6
COLOR_WHITE = 7

A_BOLD = 1 << 0
A_REVERSE = 1 << 1
A_DIM = 1 << 2
A_ITALIC = 1 << 3
_PAIR_SHIFT = 8

_PAIR_FG = {}


def has_colors():
    return True


def start_color():
    pass


def use_default_colors():
    pass


def init_pair(idx, fg, bg):
    _PAIR_FG[idx] = fg


def color_pair(idx):
    return idx << _PAIR_SHIFT


class Screen:
    def __init__(self):
        self.fd = sys.stdin.fileno()
        self.out_fd = sys.stdout.fileno()
        self.buf = []
        self.rows = 24
        self.cols = 80
        self._size()
        self._saved = None
        self._alloc()

    def _size(self):
        try:
            data = fcntl.ioctl(self.out_fd, termios.TIOCGWINSZ,
                               struct.pack("HHHH", 0, 0, 0, 0))
            rows, cols = struct.unpack("HHHH", data)[:2]
            if rows > 0 and cols > 0:
                self.rows, self.cols = rows, cols
        except OSError:
            pass

    def _alloc(self):
        self.grid = [[(" ", 0) for _ in range(self.cols)] for _ in range(self.rows)]
        self.prev = [[(" ", 0) for _ in range(self.cols)] for _ in range(self.rows)]

    def getmaxyx(self):
        old = (self.rows, self.cols)
        self._size()
        if old != (self.rows, self.cols):
            self._alloc()
        return self.rows, self.cols

    def write(self, text):
        self.buf.append(text)

    def flush(self):
        data = "".join(self.buf).encode("utf-8", "replace")
        self.buf = []
        try:
            os.write(self.out_fd, data)
        except OSError:
            pass

    def refresh(self):
        rows, cols = self.getmaxyx()
        out = []
        for y in range(rows):
            row = self.grid[y]
            if row == self.prev[y]:
                continue
            out.append(f"\x1b[{y + 1};1H")
            run_attr = None
            run = []
            for ch, attr in row:
                if attr != run_attr:
                    if run:
                        out.append(self._attr_code(run_attr))
                        out.append("".join(run))
                    run_attr = attr
                    run = [ch]
                else:
                    run.append(ch)
            if run:
                out.append(self._attr_code(run_attr))
                out.append("".join(run))
            out.append("\x1b[0m")
            self.prev[y] = list(row)
        if out:
            self.buf.append("".join(out))
        self.flush()

    def erase(self):
        rows, cols = self.getmaxyx()
        self.grid = [[(" ", 0) for _ in range(cols)] for _ in range(rows)]

    def clear(self):
        self.erase()
        self.prev = [[(" ", 0) for _ in range(self.cols)] for _ in range(self.rows)]
        self.buf.append("\x1b[2J\x1b[H")

    def _attr_code(self, attr):
        codes = []
        if attr & A_BOLD:
            codes.append("1")
        if attr & A_DIM:
            codes.append("2")
        if attr & A_ITALIC:
            codes.append("3")
        if attr & A_REVERSE:
            codes.append("7")
        pair = attr >> _PAIR_SHIFT
        fg = _PAIR_FG.get(pair)
        if fg is not None and 0 <= fg <= 7:
            codes.append(str(30 + fg))
        return "\x1b[0" + (";" + ";".join(codes) if codes else "") + "m"

    def addstr(self, y, x, text, attr=0):
        rows, cols = self.getmaxyx()
        if y < 0 or y >= rows or x < 0 or x >= cols:
            return
        text = text.replace("\r", "").replace("\n", " ")
        max_len = cols - x
        if y == rows - 1:
            max_len = max(0, max_len - 1)
        text = text[:max_len]
        if not text:
            return
        row = self.grid[y]
        for i, ch in enumerate(text):
            row[x + i] = (ch, attr)

    def enter(self):
        if self._saved is None:
            self._saved = termios.tcgetattr(self.fd)
        try:
            tty.setraw(self.fd)
        except termios.error:
            pass
        self._alloc()
        self.buf.append("\x1b[?1049h\x1b[?25l\x1b[2J\x1b[H")
        self.flush()

    def leave(self):
        self.buf.append("\x1b[0m\x1b[?25h\x1b[?1049l")
        self.flush()
        if self._saved is not None:
            try:
                termios.tcsetattr(self.fd, termios.TCSADRAIN, self._saved)
            except termios.error:
                pass
            self._saved = None

    def suspend(self):
        if self._saved is not None:
            try:
                termios.tcsetattr(self.fd, termios.TCSADRAIN, self._saved)
            except termios.error:
                pass
        self.buf.append("\x1b[0m\x1b[?25h\x1b[?1049l")
        self.flush()

    def resume(self):
        self.prev = [[(" ", 0) for _ in range(self.cols)] for _ in range(self.rows)]
        self.buf.append("\x1b[?1049h\x1b[?25l\x1b[2J\x1b[H")
        self.flush()
        try:
            tty.setraw(self.fd)
        except termios.error:
            pass


class KeyReader:
    def __init__(self, fd):
        self.fd = fd
        self.buf = b""
        self.esc_time = 0.0

    def _read_available(self):
        try:
            data = os.read(self.fd, 4096)
        except OSError as e:
            if e.errno in (errno.EAGAIN, errno.EINTR, errno.EWOULDBLOCK):
                return
            raise
        if data:
            if not self.buf:
                self.esc_time = time.monotonic()
            self.buf += data

    def poll(self, timeout):
        if not self.buf:
            r, _, _ = select.select([self.fd], [], [], timeout)
            if r:
                self._read_available()
        if not self.buf:
            return None
        if self.buf == b"\x1b":
            if time.monotonic() - self.esc_time < 0.04:
                return None
            self.buf = b""
            return "\x1b"
        b0 = self.buf[0]
        if b0 == 0x1B:
            # escape sequence: wait until we see a final byte
            if len(self.buf) == 1:
                return None
            if self.buf[1:2] in (b"[", b"O"):
                seq = self.buf[2:]
                # find final byte in @..~
                for i, c in enumerate(seq):
                    if 0x40 <= c <= 0x7E:
                        raw = self.buf[:i + 3]
                        self.buf = self.buf[i + 3:]
                        return _map_escape(raw)
                return None
            # two-byte escape (Alt+key): drop both
            self.buf = self.buf[2:]
            return None
        if b0 >= 0x80:
            need = 2
            if b0 & 0xE0 == 0xC0:
                need = 2
            elif b0 & 0xF0 == 0xE0:
                need = 3
            elif b0 & 0xF8 == 0xF0:
                need = 4
            if len(self.buf) < need:
                return None
            raw = self.buf[:need]
            self.buf = self.buf[need:]
            return raw.decode("utf-8", "replace")
        raw = bytes([b0])
        self.buf = self.buf[1:]
        return raw.decode("ascii")


def _map_escape(raw):
    # raw is ESC [ ... final or ESC O final
    body = raw[2:-1].decode("ascii", "replace")
    final = chr(raw[-1])
    if final == "A":
        return "<UP>"
    if final == "B":
        return "<DOWN>"
    if final == "C":
        return "<RIGHT>"
    if final == "D":
        return "<LEFT>"
    if final == "H":
        return "<HOME>"
    if final == "F":
        return "<END>"
    if final == "P":
        return "<F1>"
    if final == "Q":
        return "<F2>"
    if final == "R":
        return "<F3>"
    if final == "S":
        return "<F4>"
    if final == "~":
        code = body.split(";")[0]
        return {
            "1": "<HOME>", "7": "<HOME>",
            "4": "<END>", "8": "<END>",
            "5": "<PGUP>", "6": "<PGDN>",
            "3": "<DEL>", "2": "<HOME>",
            "11": "<F1>", "12": "<F2>",
            "13": "<F3>", "14": "<F4>",
        }.get(code)
    return None


def translate_char(ch):
    if ch == "\x1b":
        return "<ESC>"
    if ch in ("\r", "\n"):
        return "<ENTER>"
    if ch == "\t":
        return "<TAB>"
    if ch in ("\x7f", "\x08"):
        return "<BS>"
    if ch == "\x03":
        return "<CTRL_C>"
    if ch == "\x13":
        return "<CTRL_S>"
    if ch == "\x00":
        return "<CTRL_SPACE>"
    if len(ch) == 1 and ord(ch) < 32:
        return None
    return ch
