from sqlalchemy import Column, DateTime, Integer, String, Table
from sqlalchemy.dialects.postgresql import UUID

from work_assistant.shared_kernel.infrastructure.db import schema_metadata

metadata = schema_metadata("{{module}}")

{{module}} = Table(
    "{{module}}",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("title", String(200), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("version", Integer, nullable=False),
)
