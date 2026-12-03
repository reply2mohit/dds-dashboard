"""Accounts + MCP keys database.

Uses DATABASE_URL (Postgres in the cloud). Without it, falls back to a local
SQLite file (mcp_server/dds_mcp.db) so local development needs no setup.
"""
import os
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import (Boolean, Column, DateTime, ForeignKey, Integer, MetaData,
                        String, Table, create_engine)

_url = os.environ.get("DATABASE_URL") or f"sqlite:///{Path(__file__).parent / 'dds_mcp.db'}"
if _url.startswith("postgres://"):  # Railway/Heroku style
    _url = "postgresql://" + _url[len("postgres://"):]

engine = create_engine(_url, pool_pre_ping=True)
metadata = MetaData()

users = Table(
    "users", metadata,
    Column("id", Integer, primary_key=True),
    Column("email", String(255), unique=True, nullable=False),
    Column("password_hash", String(255), nullable=False),
    Column("is_admin", Boolean, nullable=False, default=False),
    Column("approved", Boolean, nullable=False, default=False),
    Column("created_at", DateTime, nullable=False),
)

mcp_tokens = Table(
    "mcp_tokens", metadata,
    Column("id", Integer, primary_key=True),
    Column("user_id", Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True),
    Column("name", String(100), nullable=False),
    Column("token_hash", String(64), unique=True, nullable=False),  # SHA-256 hex; raw key is never stored
    Column("prefix", String(16), nullable=False),                   # first chars, to recognise a key in the UI
    Column("created_at", DateTime, nullable=False),
    Column("last_used_at", DateTime),
    Column("revoked_at", DateTime),
)

_ready = False


def init() -> None:
    """Create tables if missing (idempotent)."""
    global _ready
    if not _ready:
        metadata.create_all(engine)
        _ready = True


def now() -> datetime:
    """Naive UTC timestamp (works the same on SQLite and Postgres)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)
