"""Programmatic Alembic migration helpers used by the CLI and tests."""
from __future__ import annotations

import io
import os
from contextlib import redirect_stdout

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect
from sqlalchemy.pool import NullPool

from . import db
from .models import Base

_HERE = os.path.dirname(os.path.abspath(__file__))
_SCRIPTS = os.path.join(_HERE, "migrations")


def alembic_config(config=None, path=None):
    """Return an Alembic Config that points at the package migrations."""
    cfg = Config()
    cfg.set_main_option("script_location", _SCRIPTS)
    cfg.set_main_option("sqlalchemy.url", db._target_url(config, path))
    return cfg


def _table_state(config=None, path=None):
    url = db._target_url(config, path)
    kwargs = {"poolclass": NullPool}
    if url.startswith("sqlite:"):
        kwargs["connect_args"] = {"check_same_thread": False, "timeout": 10}
    engine = create_engine(url, **kwargs)
    try:
        return set(inspect(engine).get_table_names())
    finally:
        engine.dispose()


def upgrade(config=None, path=None, revision="head"):
    """Upgrade the database. Existing legacy tables are stamped at head."""
    tables = _table_state(config, path)
    if tables - {"alembic_version"} and "alembic_version" not in tables:
        engine = create_engine(db._target_url(config, path))
        try:
            with engine.begin() as conn:
                Base.metadata.create_all(bind=conn)
        finally:
            engine.dispose()
        command.stamp(alembic_config(config, path), "head")
        return "stamped existing database at head"
    cfg = alembic_config(config, path)
    command.upgrade(cfg, revision)
    return f"upgraded to {revision}"


def current(config=None, path=None):
    cfg = alembic_config(config, path)
    buf = io.StringIO()
    cfg.stdout = buf
    command.current(cfg, verbose=True)
    return buf.getvalue().strip()


def stamp(config=None, path=None, revision="head"):
    command.stamp(alembic_config(config, path), revision)
    return f"stamped {revision}"


def history(config=None, path=None, limit=20):
    cfg = alembic_config(config, path)
    buf = io.StringIO()
    cfg.stdout = buf
    command.history(cfg, limit=limit)
    return buf.getvalue().strip()
