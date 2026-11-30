"""SQLAlchemy mappings for IFC lineage, metadata, and analysis history."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Identity,
    Index,
    Integer,
    MetaData,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PostgreSQLUUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

NAMING_CONVENTION = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_N_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    """Base mapping with deterministic constraint names for Alembic."""

    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class ProjectRecord(Base):
    """A user-managed digital-twin project."""

    __tablename__ = "projects"
    __table_args__ = (
        CheckConstraint(
            "char_length(btrim(name)) BETWEEN 1 AND 200",
            name="name_length",
        ),
    )

    id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        primary_key=True,
        default=uuid4,
    )
    name: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )
    revisions: Mapped[list[ModelRevisionRecord]] = relationship(
        back_populates="project",
        passive_deletes=True,
    )


class ModelRevisionRecord(Base):
    """An immutable IFC source revision belonging to one project."""

    __tablename__ = "model_revisions"
    __table_args__ = (
        CheckConstraint("revision_number > 0", name="positive_revision_number"),
        CheckConstraint(
            "char_length(btrim(source_filename)) BETWEEN 1 AND 255",
            name="source_filename_length",
        ),
        CheckConstraint(
            "source_sha256 ~ '^[0-9a-f]{64}$'",
            name="source_sha256_format",
        ),
        CheckConstraint("char_length(btrim(storage_key)) > 0", name="storage_key_nonempty"),
        CheckConstraint("char_length(btrim(ifc_schema)) > 0", name="ifc_schema_nonempty"),
        CheckConstraint("size_bytes > 0", name="positive_size_bytes"),
        CheckConstraint("element_count >= 0", name="nonnegative_element_count"),
        UniqueConstraint("project_id", "revision_number", name="project_revision_number"),
        UniqueConstraint("project_id", "source_sha256", name="project_source_sha256"),
        UniqueConstraint("storage_key", name="storage_key"),
        Index("ix_model_revisions_project_created", "project_id", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        primary_key=True,
        default=uuid4,
    )
    project_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey("projects.id", ondelete="RESTRICT"),
        nullable=False,
    )
    revision_number: Mapped[int] = mapped_column(Integer, nullable=False)
    source_filename: Mapped[str] = mapped_column(Text, nullable=False)
    source_sha256: Mapped[str] = mapped_column(Text, nullable=False)
    storage_key: Mapped[str] = mapped_column(Text, nullable=False)
    ifc_schema: Mapped[str] = mapped_column(Text, nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    element_count: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    project: Mapped[ProjectRecord] = relationship(back_populates="revisions")
    elements: Mapped[list[ElementMetadataRecord]] = relationship(
        back_populates="revision",
        passive_deletes=True,
        order_by="ElementMetadataRecord.entity_id",
    )
    analysis_runs: Mapped[list[AnalysisRunRecord]] = relationship(
        back_populates="revision",
        passive_deletes=True,
    )


class ElementMetadataRecord(Base):
    """Normalized IFC identity and metadata scoped to one model revision."""

    __tablename__ = "element_metadata"
    __table_args__ = (
        CheckConstraint("entity_id > 0", name="positive_entity_id"),
        CheckConstraint(
            "global_id ~ '^[0-9A-Za-z_$]{22}$'",
            name="global_id_format",
        ),
        CheckConstraint(
            "ifc_class ~ '^Ifc[A-Za-z0-9_]+$'",
            name="ifc_class_format",
        ),
        CheckConstraint(
            "storey_global_id IS NULL OR storey_global_id ~ '^[0-9A-Za-z_$]{22}$'",
            name="storey_global_id_format",
        ),
        UniqueConstraint("revision_id", "global_id", name="revision_global_id"),
        UniqueConstraint("revision_id", "entity_id", name="revision_entity_id"),
        ForeignKeyConstraint(
            ("revision_id", "storey_global_id"),
            ("element_metadata.revision_id", "element_metadata.global_id"),
            name="same_revision_storey",
            deferrable=True,
            initially="DEFERRED",
        ),
        CheckConstraint("jsonb_typeof(metadata) = 'object'", name="metadata_object"),
        Index("ix_element_metadata_revision_class", "revision_id", "ifc_class"),
        Index("ix_element_metadata_revision_storey", "revision_id", "storey_global_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    revision_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey("model_revisions.id", ondelete="RESTRICT"),
        nullable=False,
    )
    entity_id: Mapped[int] = mapped_column(Integer, nullable=False)
    global_id: Mapped[str] = mapped_column(Text, nullable=False)
    ifc_class: Mapped[str] = mapped_column(Text, nullable=False)
    name: Mapped[str | None] = mapped_column(Text)
    predefined_type: Mapped[str | None] = mapped_column(Text)
    storey_global_id: Mapped[str | None] = mapped_column(Text)
    storey_name: Mapped[str | None] = mapped_column(Text)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(
        "metadata",
        JSONB,
        nullable=False,
        default=dict,
        server_default="{}",
    )
    revision: Mapped[ModelRevisionRecord] = relationship(back_populates="elements")


class AnalysisRunRecord(Base):
    """Versioned execution history for one BIM or geometry analysis."""

    __tablename__ = "analysis_runs"
    __table_args__ = (
        CheckConstraint(
            "analysis_type IN ('bim', 'geometry', 'mesh', 'glb')",
            name="analysis_type_value",
        ),
        CheckConstraint(
            "status IN ('pending', 'running', 'succeeded', 'failed', 'cancelled')",
            name="status_value",
        ),
        CheckConstraint("char_length(btrim(engine_version)) > 0", name="engine_version_nonempty"),
        CheckConstraint(
            "char_length(btrim(output_schema_version)) > 0",
            name="output_schema_version_nonempty",
        ),
        CheckConstraint("jsonb_typeof(parameters) = 'object'", name="parameters_object"),
        CheckConstraint(
            "summary IS NULL OR jsonb_typeof(summary) = 'object'",
            name="summary_object",
        ),
        CheckConstraint(
            "started_at IS NULL OR started_at >= created_at",
            name="started_after_created",
        ),
        CheckConstraint(
            "finished_at IS NULL OR (started_at IS NOT NULL AND finished_at >= started_at)",
            name="finished_after_started",
        ),
        CheckConstraint(
            "(status = 'pending' AND started_at IS NULL AND finished_at IS NULL "
            "AND error_code IS NULL AND error_message IS NULL) OR "
            "(status = 'running' AND started_at IS NOT NULL AND finished_at IS NULL "
            "AND error_code IS NULL AND error_message IS NULL) OR "
            "(status = 'succeeded' AND started_at IS NOT NULL AND finished_at IS NOT NULL "
            "AND error_code IS NULL AND error_message IS NULL) OR "
            "(status = 'failed' AND started_at IS NOT NULL AND finished_at IS NOT NULL "
            "AND char_length(btrim(error_code)) > 0) OR "
            "(status = 'cancelled' AND started_at IS NOT NULL AND finished_at IS NOT NULL)",
            name="status_fields_consistent",
        ),
        Index("ix_analysis_runs_revision_created", "revision_id", "created_at", "id"),
        Index(
            "ix_analysis_runs_pending",
            "created_at",
            postgresql_where=text("status = 'pending'"),
        ),
    )

    id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        primary_key=True,
        default=uuid4,
    )
    revision_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey("model_revisions.id", ondelete="RESTRICT"),
        nullable=False,
    )
    analysis_type: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="pending")
    engine_version: Mapped[str] = mapped_column(Text, nullable=False)
    output_schema_version: Mapped[str] = mapped_column(Text, nullable=False)
    parameters: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        server_default="{}",
    )
    summary: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    error_code: Mapped[str | None] = mapped_column(Text)
    error_message: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revision: Mapped[ModelRevisionRecord] = relationship(back_populates="analysis_runs")
    artifacts: Mapped[list[AnalysisArtifactRecord]] = relationship(
        back_populates="analysis_run",
        passive_deletes=True,
        order_by="AnalysisArtifactRecord.kind",
    )


class AnalysisArtifactRecord(Base):
    """Content-addressed external output produced by an analysis run."""

    __tablename__ = "analysis_artifacts"
    __table_args__ = (
        CheckConstraint("char_length(btrim(kind)) > 0", name="kind_nonempty"),
        CheckConstraint("char_length(btrim(storage_key)) > 0", name="storage_key_nonempty"),
        CheckConstraint("char_length(btrim(media_type)) > 0", name="media_type_nonempty"),
        CheckConstraint("sha256 ~ '^[0-9a-f]{64}$'", name="sha256_format"),
        CheckConstraint("size_bytes > 0", name="positive_size_bytes"),
        UniqueConstraint("storage_key", name="artifact_storage_key"),
        UniqueConstraint(
            "analysis_run_id",
            "kind",
            "sha256",
            name="run_kind_sha256",
        ),
        Index("ix_analysis_artifacts_run", "analysis_run_id"),
    )

    id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        primary_key=True,
        default=uuid4,
    )
    analysis_run_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey("analysis_runs.id", ondelete="RESTRICT"),
        nullable=False,
    )
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    storage_key: Mapped[str] = mapped_column(Text, nullable=False)
    media_type: Mapped[str] = mapped_column(Text, nullable=False)
    sha256: Mapped[str] = mapped_column(Text, nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    analysis_run: Mapped[AnalysisRunRecord] = relationship(back_populates="artifacts")
