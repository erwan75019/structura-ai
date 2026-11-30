"""Transactional repository facade for STRUCTURA AI persistence."""

from __future__ import annotations

import json
from typing import Any
from uuid import UUID

from sqlalchemy import Engine, func, select, tuple_
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session, selectinload, sessionmaker

from structura.persistence.config import DatabaseSettings, create_database_engine
from structura.persistence.errors import (
    AnalysisRunNotFoundError,
    ElementNotFoundError,
    InvalidAnalysisStateError,
    PersistenceConflictError,
    PersistenceError,
    ProjectNotFoundError,
    RevisionNotFoundError,
)
from structura.persistence.models import (
    AnalysisArtifactRecord,
    AnalysisRunRecord,
    ElementMetadataRecord,
    ModelRevisionRecord,
    ProjectRecord,
)
from structura.persistence.schemas import (
    AnalysisArtifactInput,
    AnalysisArtifactSnapshot,
    AnalysisRunInput,
    AnalysisRunSnapshot,
    AnalysisStatus,
    AnalysisType,
    ElementMetadataSnapshot,
    Page,
    ProjectInput,
    ProjectSnapshot,
    RevisionInput,
    RevisionSnapshot,
    RevisionSummarySnapshot,
)


class PersistenceStore:
    """Own transaction boundaries and return detached domain snapshots."""

    def __init__(
        self,
        settings: DatabaseSettings | None = None,
        *,
        engine: Engine | None = None,
    ) -> None:
        """Create a store from settings or an existing engine, but never both."""
        if (settings is None) == (engine is None):
            raise ValueError("Provide exactly one of settings or engine")
        self._owns_engine = engine is None
        self._engine = create_database_engine(settings) if settings is not None else engine
        if self._engine is None:  # pragma: no cover - narrowed by the argument invariant
            raise ValueError("A database engine is required")
        self._sessions = sessionmaker(
            bind=self._engine,
            expire_on_commit=False,
            class_=Session,
        )

    def close(self) -> None:
        """Dispose connections when this store created the engine."""
        if self._owns_engine:
            self._engine.dispose()

    def __enter__(self) -> PersistenceStore:
        """Return this store for context-manager use."""
        return self

    def __exit__(self, *_: object) -> None:
        """Release owned database connections."""
        self.close()

    def create_project(self, data: ProjectInput) -> ProjectSnapshot:
        """Persist a new project in a single transaction."""
        try:
            with self._sessions.begin() as session:
                record = ProjectRecord(name=data.name, description=data.description)
                session.add(record)
                session.flush()
                return _project_snapshot(record)
        except IntegrityError as error:
            raise PersistenceConflictError("Project violates a database constraint") from error
        except SQLAlchemyError as error:
            raise PersistenceError("Could not create project") from error

    def get_project(self, project_id: UUID) -> ProjectSnapshot:
        """Return one project or raise a domain-specific not-found error."""
        try:
            with self._sessions() as session:
                record = session.get(ProjectRecord, project_id)
                if record is None:
                    raise ProjectNotFoundError(f"Project {project_id} does not exist")
                return _project_snapshot(record)
        except SQLAlchemyError as error:
            raise PersistenceError("Could not load project") from error

    def list_projects(
        self,
        *,
        limit: int = 50,
        after_id: UUID | None = None,
    ) -> Page[ProjectSnapshot, UUID]:
        """List a bounded project page ordered by stable UUID cursor."""
        _validate_limit(limit)
        try:
            with self._sessions() as session:
                statement = select(ProjectRecord).order_by(ProjectRecord.id).limit(limit + 1)
                if after_id is not None:
                    statement = statement.where(ProjectRecord.id > after_id)
                records = list(session.scalars(statement))
                has_more = len(records) > limit
                page_records = records[:limit]
                return Page(
                    items=tuple(_project_snapshot(record) for record in page_records),
                    next_cursor=page_records[-1].id if has_more else None,
                )
        except SQLAlchemyError as error:
            raise PersistenceError("Could not list projects") from error

    def add_revision(self, project_id: UUID, data: RevisionInput) -> RevisionSnapshot:
        """Atomically append or return an idempotent revision."""
        revision, _ = self.add_revision_with_status(project_id, data)
        return revision

    def add_revision_with_status(
        self,
        project_id: UUID,
        data: RevisionInput,
    ) -> tuple[RevisionSnapshot, bool]:
        """Append a revision and report whether this transaction created it."""
        try:
            with self._sessions.begin() as session:
                project = session.scalar(
                    select(ProjectRecord).where(ProjectRecord.id == project_id).with_for_update()
                )
                if project is None:
                    raise ProjectNotFoundError(f"Project {project_id} does not exist")

                existing = session.scalar(
                    select(ModelRevisionRecord)
                    .options(selectinload(ModelRevisionRecord.elements))
                    .where(
                        ModelRevisionRecord.project_id == project_id,
                        ModelRevisionRecord.source_sha256 == data.source_sha256,
                    )
                )
                if existing is not None:
                    if (
                        existing.size_bytes != data.size_bytes
                        or existing.ifc_schema != data.ifc_schema
                        or existing.element_count != len(data.elements)
                    ):
                        raise PersistenceConflictError(
                            "Existing content hash has different revision metadata"
                        )
                    return _revision_snapshot(existing), False

                current_number = session.scalar(
                    select(func.max(ModelRevisionRecord.revision_number)).where(
                        ModelRevisionRecord.project_id == project_id
                    )
                )
                revision = ModelRevisionRecord(
                    project_id=project_id,
                    revision_number=(current_number or 0) + 1,
                    source_filename=data.source_filename,
                    source_sha256=data.source_sha256,
                    storage_key=data.storage_key,
                    ifc_schema=data.ifc_schema,
                    size_bytes=data.size_bytes,
                    element_count=len(data.elements),
                )
                session.add(revision)
                session.flush()
                revision.elements = [
                    ElementMetadataRecord(
                        entity_id=element.entity_id,
                        global_id=element.global_id,
                        ifc_class=element.ifc_class,
                        name=element.name,
                        predefined_type=element.predefined_type,
                        storey_global_id=element.storey_global_id,
                        storey_name=element.storey_name,
                        metadata_json=dict(element.metadata),
                    )
                    for element in data.elements
                ]
                session.flush()
                return _revision_snapshot(revision), True
        except IntegrityError as error:
            raise PersistenceConflictError(
                "Revision source, storage key, or IFC identities already exist"
            ) from error
        except SQLAlchemyError as error:
            raise PersistenceError("Could not persist model revision") from error

    def get_revision(self, revision_id: UUID) -> RevisionSnapshot:
        """Load one revision with its ordered element metadata."""
        try:
            with self._sessions() as session:
                revision = session.scalar(
                    select(ModelRevisionRecord)
                    .options(selectinload(ModelRevisionRecord.elements))
                    .where(ModelRevisionRecord.id == revision_id)
                )
                if revision is None:
                    raise RevisionNotFoundError(f"Revision {revision_id} does not exist")
                return _revision_snapshot(revision)
        except SQLAlchemyError as error:
            raise PersistenceError("Could not load model revision") from error

    def get_revision_by_sha256(self, project_id: UUID, source_sha256: str) -> RevisionSnapshot:
        """Load an idempotent revision identity by project and content hash."""
        try:
            with self._sessions() as session:
                revision = session.scalar(
                    select(ModelRevisionRecord)
                    .options(selectinload(ModelRevisionRecord.elements))
                    .where(
                        ModelRevisionRecord.project_id == project_id,
                        ModelRevisionRecord.source_sha256 == source_sha256,
                    )
                )
                if revision is None:
                    raise RevisionNotFoundError(
                        f"Project {project_id} has no revision with SHA-256 {source_sha256}"
                    )
                return _revision_snapshot(revision)
        except SQLAlchemyError as error:
            raise PersistenceError("Could not load model revision by content hash") from error

    def list_revisions(
        self,
        project_id: UUID,
        *,
        limit: int = 50,
        after_revision_number: int = 0,
    ) -> Page[RevisionSummarySnapshot, int]:
        """List bounded revision summaries without loading element metadata."""
        _validate_limit(limit)
        if after_revision_number < 0:
            raise ValueError("after_revision_number cannot be negative")
        try:
            with self._sessions() as session:
                if session.get(ProjectRecord, project_id) is None:
                    raise ProjectNotFoundError(f"Project {project_id} does not exist")
                revisions = list(
                    session.scalars(
                        select(ModelRevisionRecord)
                        .where(
                            ModelRevisionRecord.project_id == project_id,
                            ModelRevisionRecord.revision_number > after_revision_number,
                        )
                        .order_by(ModelRevisionRecord.revision_number)
                        .limit(limit + 1)
                    )
                )
                has_more = len(revisions) > limit
                page_records = revisions[:limit]
                return Page(
                    items=tuple(_revision_summary(revision) for revision in page_records),
                    next_cursor=(page_records[-1].revision_number if has_more else None),
                )
        except SQLAlchemyError as error:
            raise PersistenceError("Could not list model revisions") from error

    def get_element(self, revision_id: UUID, global_id: str) -> ElementMetadataSnapshot:
        """Load one element by its revision-scoped IFC GlobalId."""
        try:
            with self._sessions() as session:
                element = session.scalar(
                    select(ElementMetadataRecord).where(
                        ElementMetadataRecord.revision_id == revision_id,
                        ElementMetadataRecord.global_id == global_id,
                    )
                )
                if element is None:
                    raise ElementNotFoundError(
                        f"Element {global_id} does not exist in revision {revision_id}"
                    )
                return _element_snapshot(element)
        except SQLAlchemyError as error:
            raise PersistenceError("Could not load IFC element metadata") from error

    def list_elements(
        self,
        revision_id: UUID,
        *,
        limit: int = 100,
        after_entity_id: int = 0,
        ifc_class: str | None = None,
        storey_global_id: str | None = None,
    ) -> Page[ElementMetadataSnapshot, int]:
        """Filter a bounded, STEP-ID ordered page of IFC element metadata."""
        _validate_limit(limit)
        if after_entity_id < 0:
            raise ValueError("after_entity_id cannot be negative")
        try:
            with self._sessions() as session:
                if session.get(ModelRevisionRecord, revision_id) is None:
                    raise RevisionNotFoundError(f"Revision {revision_id} does not exist")
                statement = select(ElementMetadataRecord).where(
                    ElementMetadataRecord.revision_id == revision_id,
                    ElementMetadataRecord.entity_id > after_entity_id,
                )
                if ifc_class is not None:
                    statement = statement.where(ElementMetadataRecord.ifc_class == ifc_class)
                if storey_global_id is not None:
                    statement = statement.where(
                        ElementMetadataRecord.storey_global_id == storey_global_id
                    )
                records = list(
                    session.scalars(
                        statement.order_by(ElementMetadataRecord.entity_id).limit(limit + 1)
                    )
                )
                has_more = len(records) > limit
                page_records = records[:limit]
                return Page(
                    items=tuple(_element_snapshot(record) for record in page_records),
                    next_cursor=page_records[-1].entity_id if has_more else None,
                )
        except SQLAlchemyError as error:
            raise PersistenceError("Could not list IFC element metadata") from error

    def create_analysis_run(
        self,
        revision_id: UUID,
        data: AnalysisRunInput,
    ) -> AnalysisRunSnapshot:
        """Create a pending, versioned analysis history record."""
        try:
            with self._sessions.begin() as session:
                if session.get(ModelRevisionRecord, revision_id) is None:
                    raise RevisionNotFoundError(f"Revision {revision_id} does not exist")
                run = AnalysisRunRecord(
                    revision_id=revision_id,
                    analysis_type=data.analysis_type.value,
                    status=AnalysisStatus.PENDING.value,
                    engine_version=data.engine_version,
                    output_schema_version=data.output_schema_version,
                    parameters=dict(data.parameters),
                )
                session.add(run)
                session.flush()
                return _analysis_snapshot(run)
        except IntegrityError as error:
            raise PersistenceConflictError("Analysis run violates a database constraint") from error
        except SQLAlchemyError as error:
            raise PersistenceError("Could not create analysis run") from error

    def record_bim_ingestion_analysis(
        self,
        revision_id: UUID,
        data: AnalysisRunInput,
        *,
        summary: dict[str, Any],
    ) -> AnalysisRunSnapshot:
        """Record one successful BIM ingestion run per versioned source analysis.

        Locking the revision serializes concurrent retries. An identical successful
        run is returned instead of creating duplicate ingestion history.
        """
        if data.analysis_type != AnalysisType.BIM:
            raise ValueError("data.analysis_type must be bim")
        _validate_json_object(summary, "summary")
        try:
            with self._sessions.begin() as session:
                revision = session.scalar(
                    select(ModelRevisionRecord)
                    .where(ModelRevisionRecord.id == revision_id)
                    .with_for_update()
                )
                if revision is None:
                    raise RevisionNotFoundError(f"Revision {revision_id} does not exist")

                existing = session.scalar(
                    select(AnalysisRunRecord)
                    .options(selectinload(AnalysisRunRecord.artifacts))
                    .where(
                        AnalysisRunRecord.revision_id == revision_id,
                        AnalysisRunRecord.analysis_type == AnalysisType.BIM.value,
                        AnalysisRunRecord.status == AnalysisStatus.SUCCEEDED.value,
                        AnalysisRunRecord.engine_version == data.engine_version,
                        AnalysisRunRecord.output_schema_version == data.output_schema_version,
                        AnalysisRunRecord.parameters == dict(data.parameters),
                    )
                    .order_by(AnalysisRunRecord.created_at, AnalysisRunRecord.id)
                    .limit(1)
                )
                if existing is not None:
                    return _analysis_snapshot(existing)

                completed_at = session.scalar(select(func.now()))
                run = AnalysisRunRecord(
                    revision_id=revision_id,
                    analysis_type=AnalysisType.BIM.value,
                    status=AnalysisStatus.SUCCEEDED.value,
                    engine_version=data.engine_version,
                    output_schema_version=data.output_schema_version,
                    parameters=dict(data.parameters),
                    summary=dict(summary),
                    started_at=completed_at,
                    finished_at=completed_at,
                )
                run.artifacts = []
                session.add(run)
                session.flush()
                return _analysis_snapshot(run)
        except IntegrityError as error:
            raise PersistenceConflictError("BIM analysis violates a database constraint") from error
        except SQLAlchemyError as error:
            raise PersistenceError("Could not record BIM ingestion analysis") from error

    def start_analysis_run(self, run_id: UUID) -> AnalysisRunSnapshot:
        """Transition a pending analysis to running using database time."""
        try:
            with self._sessions.begin() as session:
                run = _locked_analysis_run(session, run_id)
                _require_analysis_status(run, AnalysisStatus.PENDING)
                started_at = session.scalar(select(func.now()))
                run.status = AnalysisStatus.RUNNING.value
                run.started_at = started_at
                session.flush()
                return _analysis_snapshot(run)
        except SQLAlchemyError as error:
            raise PersistenceError("Could not start analysis run") from error

    def complete_analysis_run(
        self,
        run_id: UUID,
        *,
        summary: dict[str, Any],
        artifacts: tuple[AnalysisArtifactInput, ...] = (),
    ) -> AnalysisRunSnapshot:
        """Atomically mark a running analysis successful and attach artifacts."""
        _validate_json_object(summary, "summary")
        try:
            with self._sessions.begin() as session:
                run = _locked_analysis_run(session, run_id)
                _require_analysis_status(run, AnalysisStatus.RUNNING)
                finished_at = session.scalar(select(func.now()))
                run.status = AnalysisStatus.SUCCEEDED.value
                run.summary = dict(summary)
                run.finished_at = finished_at
                run.artifacts = [
                    AnalysisArtifactRecord(
                        kind=artifact.kind,
                        storage_key=artifact.storage_key,
                        media_type=artifact.media_type,
                        sha256=artifact.sha256,
                        size_bytes=artifact.size_bytes,
                    )
                    for artifact in artifacts
                ]
                session.flush()
                return _analysis_snapshot(run)
        except IntegrityError as error:
            raise PersistenceConflictError("Analysis artifact already exists") from error
        except SQLAlchemyError as error:
            raise PersistenceError("Could not complete analysis run") from error

    def fail_analysis_run(
        self,
        run_id: UUID,
        *,
        error_code: str,
        error_message: str | None = None,
    ) -> AnalysisRunSnapshot:
        """Record a structured terminal failure for a running analysis."""
        normalized_code = error_code.strip()
        if not normalized_code:
            raise ValueError("error_code cannot be empty")
        try:
            with self._sessions.begin() as session:
                run = _locked_analysis_run(session, run_id)
                _require_analysis_status(run, AnalysisStatus.RUNNING)
                finished_at = session.scalar(select(func.now()))
                run.status = AnalysisStatus.FAILED.value
                run.error_code = normalized_code
                run.error_message = error_message.strip() if error_message else None
                run.finished_at = finished_at
                session.flush()
                return _analysis_snapshot(run)
        except SQLAlchemyError as error:
            raise PersistenceError("Could not fail analysis run") from error

    def cancel_analysis_run(self, run_id: UUID) -> AnalysisRunSnapshot:
        """Cancel a pending or running analysis without deleting its history."""
        try:
            with self._sessions.begin() as session:
                run = _locked_analysis_run(session, run_id)
                if run.status not in {
                    AnalysisStatus.PENDING.value,
                    AnalysisStatus.RUNNING.value,
                }:
                    raise InvalidAnalysisStateError(
                        f"Analysis run {run.id} is {run.status}; expected pending or running"
                    )
                cancelled_at = session.scalar(select(func.now()))
                if run.started_at is None:
                    run.started_at = cancelled_at
                run.status = AnalysisStatus.CANCELLED.value
                run.finished_at = cancelled_at
                session.flush()
                return _analysis_snapshot(run)
        except SQLAlchemyError as error:
            raise PersistenceError("Could not cancel analysis run") from error

    def get_analysis_run(self, run_id: UUID) -> AnalysisRunSnapshot:
        """Load a complete analysis history record and its artifacts."""
        try:
            with self._sessions() as session:
                run = session.scalar(
                    select(AnalysisRunRecord)
                    .options(selectinload(AnalysisRunRecord.artifacts))
                    .where(AnalysisRunRecord.id == run_id)
                )
                if run is None:
                    raise AnalysisRunNotFoundError(f"Analysis run {run_id} does not exist")
                return _analysis_snapshot(run)
        except SQLAlchemyError as error:
            raise PersistenceError("Could not load analysis run") from error

    def list_analysis_runs(
        self,
        revision_id: UUID,
        *,
        limit: int = 50,
        after_id: UUID | None = None,
    ) -> Page[AnalysisRunSnapshot, UUID]:
        """List a bounded chronological analysis-history page for one revision."""
        _validate_limit(limit)
        try:
            with self._sessions() as session:
                if session.get(ModelRevisionRecord, revision_id) is None:
                    raise RevisionNotFoundError(f"Revision {revision_id} does not exist")
                statement = (
                    select(AnalysisRunRecord)
                    .options(selectinload(AnalysisRunRecord.artifacts))
                    .where(AnalysisRunRecord.revision_id == revision_id)
                    .order_by(AnalysisRunRecord.created_at, AnalysisRunRecord.id)
                    .limit(limit + 1)
                )
                if after_id is not None:
                    cursor = session.get(AnalysisRunRecord, after_id)
                    if cursor is None or cursor.revision_id != revision_id:
                        raise AnalysisRunNotFoundError(
                            f"Analysis cursor {after_id} does not exist in revision {revision_id}"
                        )
                    statement = statement.where(
                        tuple_(AnalysisRunRecord.created_at, AnalysisRunRecord.id)
                        > (cursor.created_at, cursor.id)
                    )
                records = list(session.scalars(statement))
                has_more = len(records) > limit
                page_records = records[:limit]
                return Page(
                    items=tuple(_analysis_snapshot(run) for run in page_records),
                    next_cursor=page_records[-1].id if has_more else None,
                )
        except SQLAlchemyError as error:
            raise PersistenceError("Could not list analysis history") from error


def _project_snapshot(record: ProjectRecord) -> ProjectSnapshot:
    """Detach a project record from its SQLAlchemy session."""
    return ProjectSnapshot(
        id=record.id,
        name=record.name,
        description=record.description,
        created_at=record.created_at,
        updated_at=record.updated_at,
    )


def _revision_summary(record: ModelRevisionRecord) -> RevisionSummarySnapshot:
    """Detach a revision summary without touching its element relationship."""
    return RevisionSummarySnapshot(
        id=record.id,
        project_id=record.project_id,
        revision_number=record.revision_number,
        source_filename=record.source_filename,
        source_sha256=record.source_sha256,
        storage_key=record.storage_key,
        ifc_schema=record.ifc_schema,
        size_bytes=record.size_bytes,
        element_count=record.element_count,
        created_at=record.created_at,
    )


def _revision_snapshot(record: ModelRevisionRecord) -> RevisionSnapshot:
    """Detach a revision and its ordered elements from SQLAlchemy."""
    if len(record.elements) != record.element_count:
        raise PersistenceError(
            f"Revision {record.id} element count does not match persisted metadata"
        )
    return RevisionSnapshot(
        id=record.id,
        project_id=record.project_id,
        revision_number=record.revision_number,
        source_filename=record.source_filename,
        source_sha256=record.source_sha256,
        storage_key=record.storage_key,
        ifc_schema=record.ifc_schema,
        size_bytes=record.size_bytes,
        created_at=record.created_at,
        elements=tuple(_element_snapshot(element) for element in record.elements),
    )


def _element_snapshot(record: ElementMetadataRecord) -> ElementMetadataSnapshot:
    """Detach one normalized IFC metadata row."""
    return ElementMetadataSnapshot(
        entity_id=record.entity_id,
        global_id=record.global_id,
        ifc_class=record.ifc_class,
        name=record.name,
        predefined_type=record.predefined_type,
        storey_global_id=record.storey_global_id,
        storey_name=record.storey_name,
        metadata=dict(record.metadata_json),
    )


def _analysis_snapshot(record: AnalysisRunRecord) -> AnalysisRunSnapshot:
    """Detach an analysis run and its external artifact lineage."""
    return AnalysisRunSnapshot(
        id=record.id,
        revision_id=record.revision_id,
        analysis_type=AnalysisType(record.analysis_type),
        status=AnalysisStatus(record.status),
        engine_version=record.engine_version,
        output_schema_version=record.output_schema_version,
        parameters=dict(record.parameters),
        summary=dict(record.summary) if record.summary is not None else None,
        error_code=record.error_code,
        error_message=record.error_message,
        created_at=record.created_at,
        started_at=record.started_at,
        finished_at=record.finished_at,
        artifacts=tuple(
            AnalysisArtifactSnapshot(
                id=artifact.id,
                analysis_run_id=artifact.analysis_run_id,
                kind=artifact.kind,
                storage_key=artifact.storage_key,
                media_type=artifact.media_type,
                sha256=artifact.sha256,
                size_bytes=artifact.size_bytes,
                created_at=artifact.created_at,
            )
            for artifact in record.artifacts
        ),
    )


def _locked_analysis_run(session: Session, run_id: UUID) -> AnalysisRunRecord:
    """Load and lock one analysis run for an atomic state transition."""
    run = session.scalar(
        select(AnalysisRunRecord)
        .options(selectinload(AnalysisRunRecord.artifacts))
        .where(AnalysisRunRecord.id == run_id)
        .with_for_update()
    )
    if run is None:
        raise AnalysisRunNotFoundError(f"Analysis run {run_id} does not exist")
    return run


def _require_analysis_status(record: AnalysisRunRecord, expected: AnalysisStatus) -> None:
    """Reject nondeterministic or repeated lifecycle transitions."""
    if record.status != expected.value:
        raise InvalidAnalysisStateError(
            f"Analysis run {record.id} is {record.status}; expected {expected.value}"
        )


def _validate_limit(limit: int) -> None:
    """Keep all public list queries predictably bounded."""
    if not 1 <= limit <= 200:
        raise ValueError("limit must be between 1 and 200")


def _validate_json_object(value: dict[str, Any], field_name: str) -> None:
    """Validate a finite JSON object at a mutation boundary."""
    if not isinstance(value, dict):
        raise ValueError(f"{field_name} must be a JSON object")
    try:
        json.dumps(value, allow_nan=False)
    except (TypeError, ValueError) as error:
        raise ValueError(f"{field_name} must contain finite JSON-compatible values") from error
