"""Create IFC lineage, element metadata, and analysis history tables.

Revision ID: 20261129_0001
Revises: None
Created: 2026-11-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261129_0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create the initial persistence schema in dependency order."""
    op.create_table(
        "projects",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "char_length(btrim(name)) BETWEEN 1 AND 200",
            name=op.f("ck_projects_name_length"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_projects")),
    )
    op.create_table(
        "model_revisions",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("revision_number", sa.Integer(), nullable=False),
        sa.Column("source_filename", sa.Text(), nullable=False),
        sa.Column("source_sha256", sa.Text(), nullable=False),
        sa.Column("storage_key", sa.Text(), nullable=False),
        sa.Column("ifc_schema", sa.Text(), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("element_count", sa.Integer(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "revision_number > 0",
            name=op.f("ck_model_revisions_positive_revision_number"),
        ),
        sa.CheckConstraint(
            "char_length(btrim(source_filename)) BETWEEN 1 AND 255",
            name=op.f("ck_model_revisions_source_filename_length"),
        ),
        sa.CheckConstraint(
            "source_sha256 ~ '^[0-9a-f]{64}$'",
            name=op.f("ck_model_revisions_source_sha256_format"),
        ),
        sa.CheckConstraint(
            "char_length(btrim(storage_key)) > 0",
            name=op.f("ck_model_revisions_storage_key_nonempty"),
        ),
        sa.CheckConstraint(
            "char_length(btrim(ifc_schema)) > 0",
            name=op.f("ck_model_revisions_ifc_schema_nonempty"),
        ),
        sa.CheckConstraint(
            "size_bytes > 0",
            name=op.f("ck_model_revisions_positive_size_bytes"),
        ),
        sa.CheckConstraint(
            "element_count >= 0",
            name=op.f("ck_model_revisions_nonnegative_element_count"),
        ),
        sa.ForeignKeyConstraint(
            ("project_id",),
            ("projects.id",),
            name=op.f("fk_model_revisions_project_id_projects"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_model_revisions")),
        sa.UniqueConstraint(
            "project_id",
            "revision_number",
            name=op.f("project_revision_number"),
        ),
        sa.UniqueConstraint(
            "project_id",
            "source_sha256",
            name=op.f("project_source_sha256"),
        ),
        sa.UniqueConstraint("storage_key", name=op.f("storage_key")),
    )
    op.create_index(
        "ix_model_revisions_project_created",
        "model_revisions",
        ("project_id", "created_at"),
    )
    op.create_table(
        "element_metadata",
        sa.Column(
            "id",
            sa.BigInteger(),
            sa.Identity(always=True),
            nullable=False,
        ),
        sa.Column("revision_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("entity_id", sa.Integer(), nullable=False),
        sa.Column("global_id", sa.Text(), nullable=False),
        sa.Column("ifc_class", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=True),
        sa.Column("predefined_type", sa.Text(), nullable=True),
        sa.Column("storey_global_id", sa.Text(), nullable=True),
        sa.Column("storey_name", sa.Text(), nullable=True),
        sa.Column(
            "metadata",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "entity_id > 0",
            name=op.f("ck_element_metadata_positive_entity_id"),
        ),
        sa.CheckConstraint(
            "global_id ~ '^[0-9A-Za-z_$]{22}$'",
            name=op.f("ck_element_metadata_global_id_format"),
        ),
        sa.CheckConstraint(
            "ifc_class ~ '^Ifc[A-Za-z0-9_]+$'",
            name=op.f("ck_element_metadata_ifc_class_format"),
        ),
        sa.CheckConstraint(
            "storey_global_id IS NULL OR storey_global_id ~ '^[0-9A-Za-z_$]{22}$'",
            name=op.f("ck_element_metadata_storey_global_id_format"),
        ),
        sa.CheckConstraint(
            "jsonb_typeof(metadata) = 'object'",
            name=op.f("ck_element_metadata_metadata_object"),
        ),
        sa.ForeignKeyConstraint(
            ("revision_id",),
            ("model_revisions.id",),
            name=op.f("fk_element_metadata_revision_id_model_revisions"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_element_metadata")),
        sa.UniqueConstraint(
            "revision_id",
            "global_id",
            name=op.f("revision_global_id"),
        ),
        sa.UniqueConstraint(
            "revision_id",
            "entity_id",
            name=op.f("revision_entity_id"),
        ),
        sa.ForeignKeyConstraint(
            ("revision_id", "storey_global_id"),
            ("element_metadata.revision_id", "element_metadata.global_id"),
            name=op.f("same_revision_storey"),
            deferrable=True,
            initially="DEFERRED",
        ),
    )
    op.create_index(
        "ix_element_metadata_revision_class",
        "element_metadata",
        ("revision_id", "ifc_class"),
    )
    op.create_index(
        "ix_element_metadata_revision_storey",
        "element_metadata",
        ("revision_id", "storey_global_id"),
    )
    op.create_table(
        "analysis_runs",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("revision_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("analysis_type", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("engine_version", sa.Text(), nullable=False),
        sa.Column("output_schema_version", sa.Text(), nullable=False),
        sa.Column(
            "parameters",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("summary", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("error_code", sa.Text(), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "analysis_type IN ('bim', 'geometry', 'mesh', 'glb')",
            name=op.f("ck_analysis_runs_analysis_type_value"),
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'running', 'succeeded', 'failed', 'cancelled')",
            name=op.f("ck_analysis_runs_status_value"),
        ),
        sa.CheckConstraint(
            "char_length(btrim(engine_version)) > 0",
            name=op.f("ck_analysis_runs_engine_version_nonempty"),
        ),
        sa.CheckConstraint(
            "char_length(btrim(output_schema_version)) > 0",
            name=op.f("ck_analysis_runs_output_schema_version_nonempty"),
        ),
        sa.CheckConstraint(
            "jsonb_typeof(parameters) = 'object'",
            name=op.f("ck_analysis_runs_parameters_object"),
        ),
        sa.CheckConstraint(
            "summary IS NULL OR jsonb_typeof(summary) = 'object'",
            name=op.f("ck_analysis_runs_summary_object"),
        ),
        sa.CheckConstraint(
            "started_at IS NULL OR started_at >= created_at",
            name=op.f("ck_analysis_runs_started_after_created"),
        ),
        sa.CheckConstraint(
            "finished_at IS NULL OR (started_at IS NOT NULL AND finished_at >= started_at)",
            name=op.f("ck_analysis_runs_finished_after_started"),
        ),
        sa.CheckConstraint(
            "(status = 'pending' AND started_at IS NULL AND finished_at IS NULL "
            "AND error_code IS NULL AND error_message IS NULL) OR "
            "(status = 'running' AND started_at IS NOT NULL AND finished_at IS NULL "
            "AND error_code IS NULL AND error_message IS NULL) OR "
            "(status = 'succeeded' AND started_at IS NOT NULL AND finished_at IS NOT NULL "
            "AND error_code IS NULL AND error_message IS NULL) OR "
            "(status = 'failed' AND started_at IS NOT NULL AND finished_at IS NOT NULL "
            "AND char_length(btrim(error_code)) > 0) OR "
            "(status = 'cancelled' AND started_at IS NOT NULL AND finished_at IS NOT NULL)",
            name=op.f("ck_analysis_runs_status_fields_consistent"),
        ),
        sa.ForeignKeyConstraint(
            ("revision_id",),
            ("model_revisions.id",),
            name=op.f("fk_analysis_runs_revision_id_model_revisions"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_analysis_runs")),
    )
    op.create_index(
        "ix_analysis_runs_revision_created",
        "analysis_runs",
        ("revision_id", "created_at", "id"),
    )
    op.create_index(
        "ix_analysis_runs_pending",
        "analysis_runs",
        ("created_at",),
        postgresql_where=sa.text("status = 'pending'"),
    )
    op.create_table(
        "analysis_artifacts",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("analysis_run_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("storage_key", sa.Text(), nullable=False),
        sa.Column("media_type", sa.Text(), nullable=False),
        sa.Column("sha256", sa.Text(), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "char_length(btrim(kind)) > 0",
            name=op.f("ck_analysis_artifacts_kind_nonempty"),
        ),
        sa.CheckConstraint(
            "char_length(btrim(storage_key)) > 0",
            name=op.f("ck_analysis_artifacts_storage_key_nonempty"),
        ),
        sa.CheckConstraint(
            "char_length(btrim(media_type)) > 0",
            name=op.f("ck_analysis_artifacts_media_type_nonempty"),
        ),
        sa.CheckConstraint(
            "sha256 ~ '^[0-9a-f]{64}$'",
            name=op.f("ck_analysis_artifacts_sha256_format"),
        ),
        sa.CheckConstraint(
            "size_bytes > 0",
            name=op.f("ck_analysis_artifacts_positive_size_bytes"),
        ),
        sa.ForeignKeyConstraint(
            ("analysis_run_id",),
            ("analysis_runs.id",),
            name=op.f("fk_analysis_artifacts_analysis_run_id_analysis_runs"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_analysis_artifacts")),
        sa.UniqueConstraint("storage_key", name=op.f("artifact_storage_key")),
        sa.UniqueConstraint(
            "analysis_run_id",
            "kind",
            "sha256",
            name=op.f("run_kind_sha256"),
        ),
    )
    op.create_index(
        "ix_analysis_artifacts_run",
        "analysis_artifacts",
        ("analysis_run_id",),
    )


def downgrade() -> None:
    """Drop the initial persistence schema in reverse dependency order."""
    op.drop_index("ix_analysis_artifacts_run", table_name="analysis_artifacts")
    op.drop_table("analysis_artifacts")
    op.drop_index("ix_analysis_runs_pending", table_name="analysis_runs")
    op.drop_index("ix_analysis_runs_revision_created", table_name="analysis_runs")
    op.drop_table("analysis_runs")
    op.drop_index("ix_element_metadata_revision_storey", table_name="element_metadata")
    op.drop_index("ix_element_metadata_revision_class", table_name="element_metadata")
    op.drop_table("element_metadata")
    op.drop_index("ix_model_revisions_project_created", table_name="model_revisions")
    op.drop_table("model_revisions")
    op.drop_table("projects")
