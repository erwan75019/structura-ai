"""Synchronous application services executed by FastAPI worker threads."""

from __future__ import annotations

import hashlib
from contextlib import suppress
from dataclasses import dataclass, replace
from pathlib import Path
from typing import BinaryIO
from uuid import UUID

from structura.api.errors import ArtifactWriteError
from structura.api.storage import ArtifactStorage
from structura.bim import BIMEngine
from structura.geometry import (
    CoordinateSpace,
    GeometryEngine,
    GLBExportEngine,
    GLBExportError,
    MeshAnalysisEngine,
    MeshTolerance,
)
from structura.persistence import (
    AnalysisArtifactInput,
    AnalysisRunInput,
    AnalysisRunSnapshot,
    AnalysisType,
    PersistenceStore,
    RevisionInput,
    RevisionSnapshot,
)

_ENGINE_VERSION = "0.1.0"
_OUTPUT_SCHEMA_VERSION = "1"


@dataclass(frozen=True, slots=True)
class IngestionResult:
    """IFC ingestion outcome and its recorded BIM analysis."""

    created: bool
    revision: RevisionSnapshot
    analysis_run: AnalysisRunSnapshot


@dataclass(frozen=True, slots=True)
class AnalysisExecution:
    """JSON analysis result and its durable history record."""

    result: dict[str, object]
    analysis_run: AnalysisRunSnapshot


@dataclass(frozen=True, slots=True)
class GLBExecution:
    """Generated binary artifact and durable analysis history."""

    path: Path
    filename: str
    analysis_run: AnalysisRunSnapshot


class APIService:
    """Coordinate persistence, artifact storage, and existing analysis engines."""

    def __init__(
        self,
        store: PersistenceStore,
        storage: ArtifactStorage,
        *,
        maximum_upload_bytes: int,
    ) -> None:
        self._store = store
        self._storage = storage
        self._maximum_upload_bytes = maximum_upload_bytes

    @property
    def store(self) -> PersistenceStore:
        """Expose the bounded persistence facade to thin read-only routes."""
        return self._store

    def ingest_ifc(
        self,
        project_id: UUID,
        stream: BinaryIO,
        *,
        filename: str | None,
        content_type: str | None,
    ) -> IngestionResult:
        """Validate, analyze, content-address, and persist one IFC upload."""
        self._store.get_project(project_id)
        staged = self._storage.stage_ifc(
            stream,
            filename=filename,
            content_type=content_type,
            maximum_bytes=self._maximum_upload_bytes,
        )
        try:
            analysis = BIMEngine().analyze(staged.path)
            storage_key = self._storage.revision_key(project_id, staged.sha256)
            self._storage.promote(staged, storage_key)
            analyzed_revision = RevisionInput.from_analysis(
                analysis,
                source_sha256=staged.sha256,
                storage_key=storage_key,
                size_bytes=staged.size_bytes,
            )
            revision, created = self._store.add_revision_with_status(
                project_id,
                RevisionInput(
                    source_filename=staged.source_filename,
                    source_sha256=analyzed_revision.source_sha256,
                    storage_key=analyzed_revision.storage_key,
                    ifc_schema=analyzed_revision.ifc_schema,
                    size_bytes=analyzed_revision.size_bytes,
                    elements=analyzed_revision.elements,
                ),
            )
            completed = self._store.record_bim_ingestion_analysis(
                revision.id,
                AnalysisRunInput(
                    AnalysisType.BIM,
                    _ENGINE_VERSION,
                    _OUTPUT_SCHEMA_VERSION,
                    {"source_sha256": staged.sha256},
                ),
                summary={
                    "schema": analysis.schema,
                    "statistics": analysis.statistics.to_dict(),
                },
            )
            return IngestionResult(created, revision, completed)
        finally:
            self._storage.cleanup_stage(staged)

    def extract_geometry(
        self,
        revision_id: UUID,
        coordinate_space: CoordinateSpace,
    ) -> AnalysisExecution:
        """Extract revision geometry and preserve result provenance."""
        revision, source = self._revision_source(revision_id)
        run = self._start_analysis(
            revision_id,
            AnalysisType.GEOMETRY,
            {"coordinate_space": coordinate_space.value},
        )
        try:
            analysis = replace(
                GeometryEngine().extract(source, coordinate_space=coordinate_space),
                source=revision.source_filename,
            )
            completed = self._store.complete_analysis_run(
                run.id,
                summary=analysis.statistics.to_dict(),
            )
            return AnalysisExecution(analysis.to_dict(), completed)
        except Exception as error:
            self._record_failure(run.id, error)
            raise

    def analyze_mesh(
        self,
        revision_id: UUID,
        coordinate_space: CoordinateSpace,
        tolerance: MeshTolerance,
    ) -> AnalysisExecution:
        """Analyze revision mesh quality with explicit SI tolerances."""
        revision, source = self._revision_source(revision_id)
        parameters = {
            "coordinate_space": coordinate_space.value,
            "absolute_tolerance_m": tolerance.absolute_m,
            "relative_tolerance": tolerance.relative,
        }
        run = self._start_analysis(revision_id, AnalysisType.MESH, parameters)
        try:
            report = replace(
                MeshAnalysisEngine(tolerance=tolerance).analyze(
                    source,
                    coordinate_space=coordinate_space,
                ),
                source=revision.source_filename,
            )
            completed = self._store.complete_analysis_run(
                run.id,
                summary=report.statistics.to_dict(),
            )
            return AnalysisExecution(report.to_dict(), completed)
        except Exception as error:
            self._record_failure(run.id, error)
            raise

    def generate_glb(self, revision_id: UUID) -> GLBExecution:
        """Generate a deterministic GLB and record its content lineage."""
        _, source = self._revision_source(revision_id)
        run = self._start_analysis(revision_id, AnalysisType.GLB, {})
        filename = f"revision-{revision_id}.glb"
        output_path: Path | None = None
        try:
            storage_key = self._storage.analysis_key(revision_id, run.id, filename)
            output_path = self._storage.resolve(storage_key)
            output_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            report = GLBExportEngine().export(source, output_path)
            digest = _sha256_file(output_path)
            completed = self._store.complete_analysis_run(
                run.id,
                summary={
                    "byte_size": report.byte_size,
                    "ifc_origin_metres": list(report.ifc_origin_metres),
                    "statistics": report.statistics.to_dict(),
                },
                artifacts=(
                    AnalysisArtifactInput(
                        kind="glb",
                        storage_key=storage_key,
                        media_type="model/gltf-binary",
                        sha256=digest,
                        size_bytes=report.byte_size,
                    ),
                ),
            )
            return GLBExecution(output_path, filename, completed)
        except Exception as error:
            if output_path is not None:
                with suppress(OSError):
                    output_path.unlink(missing_ok=True)
            self._record_failure(run.id, error)
            if isinstance(error, OSError) or (
                isinstance(error, GLBExportError) and isinstance(error.__cause__, OSError)
            ):
                raise ArtifactWriteError() from error
            raise

    def _revision_source(self, revision_id: UUID) -> tuple[RevisionSnapshot, Path]:
        """Load revision lineage and resolve its portable source artifact key."""
        revision = self._store.get_revision(revision_id)
        path = self._storage.resolve(revision.storage_key, require_file=True)
        return revision, path

    def _start_analysis(
        self,
        revision_id: UUID,
        analysis_type: AnalysisType,
        parameters: dict[str, object],
    ) -> AnalysisRunSnapshot:
        """Create and atomically start one versioned analysis run."""
        pending = self._store.create_analysis_run(
            revision_id,
            AnalysisRunInput(
                analysis_type,
                _ENGINE_VERSION,
                _OUTPUT_SCHEMA_VERSION,
                parameters,
            ),
        )
        return self._store.start_analysis_run(pending.id)

    def _record_failure(self, run_id: UUID, error: Exception) -> None:
        """Persist a safe structured failure without exposing paths or internals."""
        self._store.fail_analysis_run(
            run_id,
            error_code=type(error).__name__.upper(),
            error_message="Analysis engine execution failed",
        )


def _sha256_file(path: Path) -> str:
    """Hash a generated artifact without retaining it in memory."""
    digest = hashlib.sha256()
    with path.open("rb") as source:
        while chunk := source.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()
