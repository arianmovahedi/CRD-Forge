"""Database layer: SQLAlchemy ORM with SQLite by default and PostgreSQL support.

Set ``database_url`` in config.toml or ``CRDFORGE_DATABASE_URL`` to use
PostgreSQL, for example ``postgresql://crdforge:secret@postgres:5432/crdforge``.
"""
from __future__ import annotations

import os
import threading
import time
import uuid
from contextlib import contextmanager

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool

from . import config as config_mod
from .models import Base

_ENGINES = {}
_FACTORIES = {}
_LOCK = threading.Lock()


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


def raw_database_url(config=None):
    """Return the configured URL or the default SQLite file URL."""
    env = os.environ.get("CRDFORGE_DATABASE_URL")
    if env:
        return env.strip()
    cfg = config if isinstance(config, dict) else config_mod.load_safe()
    configured = str(cfg.get("database_url") or "").strip()
    if configured:
        return configured
    return "sqlite:///" + sqlite_path(cfg)


def database_url(config=None):
    """Return a SQLAlchemy database URL."""
    url = raw_database_url(config)
    if url.startswith("postgres://"):
        return "postgresql+psycopg://" + url[len("postgres://"):]
    if url.startswith("postgresql://"):
        return "postgresql+psycopg://" + url[len("postgresql://"):]
    return url


def backend(config=None):
    url = raw_database_url(config)
    return "postgres" if url.startswith(("postgres://", "postgresql://", "postgresql+")) else "sqlite"


def _target_url(config=None, path=None):
    if path:
        target = str(path).strip()
        if target.startswith(("sqlite:", "postgres://", "postgresql")):
            url = target
            if url.startswith("postgres://"):
                return "postgresql+psycopg://" + url[len("postgres://"):]
            if url.startswith("postgresql://"):
                return "postgresql+psycopg://" + url[len("postgresql://"):]
            return url
        return "sqlite:///" + os.path.abspath(os.path.expanduser(target))
    return database_url(config)


def get_engine(config=None, path=None):
    """Create and cache one SQLAlchemy engine per database URL."""
    url = _target_url(config, path)
    with _LOCK:
        engine = _ENGINES.get(url)
        if engine is not None:
            return engine
        kwargs = {"pool_pre_ping": True}
        if url.startswith("sqlite:"):
            kwargs["poolclass"] = NullPool
            kwargs["connect_args"] = {"check_same_thread": False, "timeout": 10}
        engine = create_engine(url, **kwargs)
        Base.metadata.create_all(engine)
        _ENGINES[url] = engine
        _FACTORIES[url] = sessionmaker(bind=engine, expire_on_commit=False)
        return engine


def session_factory(config=None, path=None):
    get_engine(config=config, path=path)
    url = _target_url(config, path)
    with _LOCK:
        return _FACTORIES[url]


@contextmanager
def session_scope(config=None, path=None):
    """Yield a SQLAlchemy Session and commit or roll back on exit."""
    factory = session_factory(config=config, path=path)
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def dispose(config=None, path=None):
    """Close and remove cached engines for one database target."""
    url = _target_url(config, path)
    with _LOCK:
        engine = _ENGINES.pop(url, None)
        _FACTORIES.pop(url, None)
    if engine is not None:
        engine.dispose()


def new_id(prefix="id"):
    return f"{prefix}-{uuid.uuid4().hex[:12]}"


def now():
    return time.time()
