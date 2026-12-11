from sqlalchemy import Boolean, Column, DateTime, Index, Integer, String, Table, Text
from sqlalchemy import false as sa_false
from sqlalchemy.dialects.postgresql import JSONB, UUID

from work_assistant.shared_kernel.infrastructure.db import schema_metadata

metadata = schema_metadata("integrations")

#: MCP connections. Secret *values* are in the Keychain, never here (SEC-NFR-02).
mcp_connections = Table(
    "mcp_connections",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("name", String(40), nullable=False, unique=True),
    Column("transport", String(10), nullable=False),
    Column("command", Text, nullable=True),
    Column("args", JSONB, nullable=False),
    Column("cwd", Text, nullable=True),
    Column("url", Text, nullable=True),
    Column("env_names", JSONB, nullable=False),
    Column("header_names", JSONB, nullable=False),
    Column("oauth_enabled", Boolean, nullable=False),
    Column("oauth_client_id", String(200), nullable=True),
    #: Scopes granted at the last sign-in (M2-D14). Tokens are in the Keychain.
    Column("oauth_scopes", Text, nullable=True),
    #: ``gh``: the bearer token comes from ``gh auth token`` (S2.6); never stored.
    Column("token_source", String(10), nullable=True),
    #: Runs may use only tools that read (M2-D17).
    Column("read_only", Boolean, nullable=False, server_default=sa_false()),
    Column("source_kind", String(30), nullable=False),
    Column("source_path", Text, nullable=True),
    Column("source_name", Text, nullable=True),
    Column("enabled", Boolean, nullable=False),
    Column("health_status", String(20), nullable=False),
    Column("checked_at", DateTime(timezone=True), nullable=True),
    Column("tools", JSONB, nullable=False),  # [{"name", "description", "read_only"}]
    Column("error", Text, nullable=True),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    Column("version", Integer, nullable=False),
    Index("ix_mcp_connections_source", "source_kind", "source_path", "source_name"),
)
