"""SQLAlchemy ORM models for all crdforge tables."""
from __future__ import annotations

from sqlalchemy import Float, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"

    username: Mapped[str] = mapped_column(String, primary_key=True)
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)
    role: Mapped[str] = mapped_column(String, nullable=False)
    address: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    home: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    disabled: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    created_at: Mapped[float] = mapped_column(Float, nullable=False)
    updated_at: Mapped[float] = mapped_column(Float, nullable=False)


class UserConfig(Base):
    __tablename__ = "user_configs"

    username: Mapped[str] = mapped_column(String, primary_key=True)
    config_toml: Mapped[str] = mapped_column(Text, nullable=False)
    updated_at: Mapped[float] = mapped_column(Float, nullable=False)


class LoginSession(Base):
    __tablename__ = "sessions"

    token: Mapped[str] = mapped_column(String, primary_key=True)
    username: Mapped[str] = mapped_column(String, nullable=False)
    created_at: Mapped[float] = mapped_column(Float, nullable=False)
    expires_at: Mapped[float] = mapped_column(Float, nullable=False)


class Group(Base):
    __tablename__ = "groups"

    name: Mapped[str] = mapped_column(String, primary_key=True)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    sections: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    tools: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    workspace: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    created_at: Mapped[float] = mapped_column(Float, nullable=False)
    updated_at: Mapped[float] = mapped_column(Float, nullable=False)


class GroupMember(Base):
    __tablename__ = "group_members"

    group_name: Mapped[str] = mapped_column(String, primary_key=True)
    username: Mapped[str] = mapped_column(String, primary_key=True)
    created_at: Mapped[float] = mapped_column(Float, nullable=False)


class Template(Base):
    __tablename__ = "templates"

    name: Mapped[str] = mapped_column(String, primary_key=True)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    body: Mapped[str] = mapped_column(Text, nullable=False)
    group_name: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    created_by: Mapped[str] = mapped_column(String, nullable=False, default="", server_default="")
    created_at: Mapped[float] = mapped_column(Float, nullable=False)
    updated_at: Mapped[float] = mapped_column(Float, nullable=False)


class ChangeRequest(Base):
    __tablename__ = "change_requests"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    path: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    manifest: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    message: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    group_name: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    requester: Mapped[str] = mapped_column(String, nullable=False, default="", server_default="")
    status: Mapped[str] = mapped_column(String, nullable=False, default="pending", server_default="pending")
    reviewer: Mapped[str] = mapped_column(String, nullable=False, default="", server_default="")
    review_note: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    created_at: Mapped[float] = mapped_column(Float, nullable=False)
    updated_at: Mapped[float] = mapped_column(Float, nullable=False)


class AuditLog(Base):
    __tablename__ = "audit_log"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    ts: Mapped[float] = mapped_column(Float, nullable=False)
    actor: Mapped[str] = mapped_column(String, nullable=False, default="", server_default="")
    action: Mapped[str] = mapped_column(String, nullable=False, default="", server_default="")
    target: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    detail: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")


class ManifestNote(Base):
    __tablename__ = "manifest_notes"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    path: Mapped[str] = mapped_column(Text, nullable=False)
    author: Mapped[str] = mapped_column(String, nullable=False, default="", server_default="")
    note: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[float] = mapped_column(Float, nullable=False)
    updated_at: Mapped[float] = mapped_column(Float, nullable=False)


class Setting(Base):
    __tablename__ = "settings"

    key: Mapped[str] = mapped_column(String, primary_key=True)
    value: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    updated_at: Mapped[float] = mapped_column(Float, nullable=False)


class AdminSession(Base):
    __tablename__ = "admin_sessions"

    token: Mapped[str] = mapped_column(String, primary_key=True)
    created_at: Mapped[float] = mapped_column(Float, nullable=False)
    expires_at: Mapped[float] = mapped_column(Float, nullable=False)


class RolePreset(Base):
    __tablename__ = "role_presets"

    name: Mapped[str] = mapped_column(String, primary_key=True)
    label: Mapped[str] = mapped_column(String, nullable=False, default="", server_default="")
    description: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    sections: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    tools: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    groups: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    created_at: Mapped[float] = mapped_column(Float, nullable=False)
    updated_at: Mapped[float] = mapped_column(Float, nullable=False)


class ApiToken(Base):
    __tablename__ = "api_tokens"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    name: Mapped[str] = mapped_column(String, nullable=False)
    username: Mapped[str] = mapped_column(String, nullable=False)
    token_hash: Mapped[str] = mapped_column(String, nullable=False)
    scopes: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    created_at: Mapped[float] = mapped_column(Float, nullable=False)
    expires_at: Mapped[float] = mapped_column(Float, nullable=False)
    last_used_at: Mapped[float] = mapped_column(Float, nullable=False, default=0, server_default="0")
    revoked_at: Mapped[float] = mapped_column(Float, nullable=False, default=0, server_default="0")


class ApplyVersion(Base):
    __tablename__ = "apply_versions"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    path: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    actor: Mapped[str] = mapped_column(String, nullable=False, default="", server_default="")
    manifest: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    context: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    detail: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    created_at: Mapped[float] = mapped_column(Float, nullable=False)


class TeamQuota(Base):
    __tablename__ = "team_quotas"

    group_name: Mapped[str] = mapped_column(String, primary_key=True)
    cpu: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    memory: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    storage: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    namespaces: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    updated_at: Mapped[float] = mapped_column(Float, nullable=False)
