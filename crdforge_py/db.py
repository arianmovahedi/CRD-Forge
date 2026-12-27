"""Database connection layer: SQLite by default, PostgreSQL when configured.

Set ``database_url`` in config.toml or ``CRDFORGE_DATABASE_URL`` to use
PostgreSQL, for example ``postgresql://crdforge:secret@postgres:5432/crdforge``.
"""
from __future__ import annotations

import os
import sqlite3
import time
import uuid

from . import config as config_mod


class ClosingSQLiteConnection(sqlite3.Connection):
    def __exit__(self, exc_type, exc, tb):
        try:
            return super().__exit__(exc_type, exc, tb)
        finally:
            self.close()


class PgConnection:
    """Small wrapper that accepts SQLite-style ``?`` placeholders."""

    backend = "postgres"

    def __init__(self, conn):
        self.conn = conn

    def execute(self, sql, params=()):
        sql = str(sql).replace("?", "%s")
        cur = self.conn.cursor()
        cur.execute(sql, params)
        return cur

    def executescript(self, script):
        for part in str(script).split(";"):
            stmt = part.strip()
            if stmt:
                self.execute(stmt)
        self.conn.commit()

    def commit(self):
        self.conn.commit()

    def rollback(self):
        self.conn.rollback()

    def close(self):
        try:
            self.conn.close()
        except Exception:
            pass

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        try:
            if exc_type:
                self.conn.rollback()
            else:
                self.conn.commit()
        finally:
            self.close()


def sqlite_path(config=None):
    env = os.environ.get("CRDFORGE_DB")
    if env:
        return os.path.abspath(os.path.expanduser(env))
    cfg = config if isinstance(config, dict) else config_mod.load_safe()
    configured = str(cfg.get("users_db") or "").strip()
    if configured:
        return os.path.abspath(os.path.expanduser(configured))
    return os.path.join(os.path.dirname(os.path.abspath(config_mod.config_path())),
                        "users.db")


def database_url(config=None):
    env = os.environ.get("CRDFORGE_DATABASE_URL")
    if env:
        return env.strip()
    cfg = config if isinstance(config, dict) else config_mod.load_safe()
    configured = str(cfg.get("database_url") or "").strip()
    if configured:
        return configured
    return "sqlite:///" + sqlite_path(cfg)


def backend(config=None):
    url = database_url(config)
    return "postgres" if url.startswith(("postgres://", "postgresql://")) else "sqlite"


def connect(config=None, path=None, url=None):
    """Return a connection with portable SQLite-like placeholder support."""
    cfg = config if isinstance(config, dict) else config_mod.load_safe()
    target_url = (url or "").strip() or database_url(cfg)
    if target_url.startswith(("postgres://", "postgresql://")):
        try:
            import psycopg
            from psycopg.rows import dict_row
        except ImportError as exc:
            raise RuntimeError(
                "PostgreSQL needs the psycopg package: pip install 'psycopg[binary]'") from exc
        pg_url = target_url.replace("postgres://", "postgresql://", 1)
        return PgConnection(psycopg.connect(pg_url, row_factory=dict_row))

    if path:
        target = os.path.abspath(os.path.expanduser(str(path)))
    elif target_url.startswith("sqlite:///"):
        target = os.path.abspath(os.path.expanduser(target_url[len("sqlite:///"):]))
    else:
        target = sqlite_path(cfg)
    parent = os.path.dirname(target)
    if parent:
        os.makedirs(parent, exist_ok=True)
    conn = sqlite3.connect(target, timeout=10, factory=ClosingSQLiteConnection)
    conn.row_factory = sqlite3.Row
    conn.backend = "sqlite"
    return conn


def new_id(prefix="id"):
    return f"{prefix}-{uuid.uuid4().hex[:12]}"


def now():
    return time.time()
