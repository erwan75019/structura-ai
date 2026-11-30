"""Validated input and immutable output types for persistence operations."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from pathlib import Path
from typing import Any, Generic, TypeVar
from uuid import UUID

from structura.bim.models import BIMAnalysis, BIMElement

_SHA256_PATTERN = re.compile(r"[0-9a-f]{64}")
_IFC_GLOBAL_ID_PATTERN = re.compile(r"[0-9A-Za-z_$]{22}")
_IFC_CLASS_PATTERN = re.compile(r"Ifc[A-Za-z0-9_]+")
ItemT = TypeVar("ItemT")
CursorT = TypeVar("CursorT")


class AnalysisType(StrEnum):
    """Analysis engines recorded in revision history."""

    BIM = "bim"
    GEOMETRY = "geometry"
    MESH = "mesh"
    GLB = "glb"


class AnalysisStatus(StrEnum):
    """Durable analysis lifecycle states."""

    PENDING = "pending"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass(frozen=True, slots=True)
class Page(Generic[ItemT, CursorT]):
    """Bounded cursor page returned by list queries."""

    items: tuple[ItemT, ...]
    next_cursor: CursorT | None


def _nonempty(value: str, field_name: str, *, maximum: int | None = None) -> str:
    normalized = value.strip()
    if not normalized:
        raise ValueError(f"{field_name} cannot be empty")
    if maximum is not None and len(normalized) > maximum:
        raise ValueError(f"{field_name} cannot exceed {maximum} characters")
    return normalized


def _validate_json_object(value: dict[str, Any], field_name: str) -> None:
    """Require a finite JSON object rather than an arbitrary JSON value."""
    if not isinstance(value, dict):
        raise ValueError(f"{field_name} must be a JSON object")
    try:
        json.dumps(value, allow_nan=False)
    except (TypeError, ValueError) as error:
        raise ValueError(f"{field_name} must contain finite JSON-compatible values") from error


@dataclass(frozen=True, slots=True)
class ProjectInput:
    """Data required to create a project."""

    name: str
    description: str | None = None

    def __post_init__(self) -> None:
        """Normalize and validate project text fields."""
        object.__setattr__(self, "name", _nonempty(self.name, "name", maximum=200))
        if self.description is not None:
            description = self.description.strip()
            object.__setattr__(self, "description", description or None)


@dataclass(frozen=True, slots=True)
class ElementMetadataInput:
    """IFC element identity and metadata to persist with a revision."""

    entity_id: int
    global_id: str
    ifc_class: str
    name: str | None = None
    predefined_type: str | None = None
    storey_global_id: str | None = None
    storey_name: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        """Enforce identities compatible with the database constraints."""
        if self.entity_id <= 0:
            raise ValueError("entity_id must be greater than zero")
        if _IFC_GLOBAL_ID_PATTERN.fullmatch(self.global_id) is None:
            raise ValueError("global_id must be a 22-character IFC GlobalId")
        if _IFC_CLASS_PATTERN.fullmatch(self.ifc_class) is None:
            raise ValueError("ifc_class must be a valid IFC class name")
        if (
            self.storey_global_id is not None
            and _IFC_GLOBAL_ID_PATTERN.fullmatch(self.storey_global_id) is None
        ):
            raise ValueError("storey_global_id must be a 22-character IFC GlobalId")
        _validate_json_object(self.metadata, "metadata")

    @classmethod
    def from_bim_element(cls, element: BIMElement) -> ElementMetadataInput:
        """Create a persistence input without losing BIM/storey identity."""
        return cls(
            entity_id=element.entity_id,
            global_id=element.global_id,
            ifc_class=element.ifc_class,
            name=element.name,
            predefined_type=element.predefined_type,
            storey_global_id=element.storey.global_id if element.storey is not None else None,
            storey_name=element.storey.name if element.storey is not None else None,
        )


@dataclass(frozen=True, slots=True)
class RevisionInput:
    """Immutable source lineage and normalized IFC metadata for one revision."""

    source_filename: str
    source_sha256: str
    storage_key: str
    ifc_schema: str
    size_bytes: int
    elements: tuple[ElementMetadataInput, ...]

    def __post_init__(self) -> None:
        """Validate lineage and reject ambiguous per-revision identities."""
        object.__setattr__(
            self,
            "source_filename",
            _nonempty(self.source_filename, "source_filename", maximum=255),
        )
        object.__setattr__(self, "storage_key", _nonempty(self.storage_key, "storage_key"))
        object.__setattr__(self, "ifc_schema", _nonempty(self.ifc_schema, "ifc_schema"))
        if _SHA256_PATTERN.fullmatch(self.source_sha256) is None:
            raise ValueError("source_sha256 must be a lowercase hexadecimal SHA-256 digest")
        if self.size_bytes <= 0:
            raise ValueError("size_bytes must be greater than zero")

        global_ids = [element.global_id for element in self.elements]
        entity_ids = [element.entity_id for element in self.elements]
        if len(global_ids) != len(set(global_ids)):
            raise ValueError("elements contain duplicate IFC GlobalIds")
        if len(entity_ids) != len(set(entity_ids)):
            raise ValueError("elements contain duplicate IFC entity IDs")

        elements_by_global_id = {element.global_id: element for element in self.elements}
        for element in self.elements:
            if element.storey_global_id is None:
                continue
            storey = elements_by_global_id.get(element.storey_global_id)
            if storey is None:
                raise ValueError("storey_global_id must reference an element in this revision")
            if storey.ifc_class != "IfcBuildingStorey":
                raise ValueError("storey_global_id must reference an IfcBuildingStorey")

    @classmethod
    def from_analysis(
        cls,
        analysis: BIMAnalysis,
        *,
        source_sha256: str,
        storage_key: str,
        size_bytes: int,
    ) -> RevisionInput:
        """Map a BIM analysis to a revision while retaining its source lineage."""
        return cls(
            source_filename=Path(analysis.source).name,
            source_sha256=source_sha256,
            storage_key=storage_key,
            ifc_schema=analysis.schema,
            size_bytes=size_bytes,
            elements=tuple(
                ElementMetadataInput.from_bim_element(item) for item in analysis.elements
            ),
        )


@dataclass(frozen=True, slots=True)
class ProjectSnapshot:
    """Detached representation of a persisted project."""

    id: UUID
    name: str
    description: str | None
    created_at: datetime
    updated_at: datetime

    def to_dict(self) -> dict[str, object]:
        """Return a JSON-compatible project representation."""
        return {
            "id": str(self.id),
            "name": self.name,
            "description": self.description,
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
        }


@dataclass(frozen=True, slots=True)
class ElementMetadataSnapshot:
    """Detached representation of persisted IFC element metadata."""

    entity_id: int
    global_id: str
    ifc_class: str
    name: str | None
    predefined_type: str | None
    storey_global_id: str | None
    storey_name: str | None
    metadata: dict[str, Any]

    def to_dict(self) -> dict[str, object]:
        """Return a JSON-compatible element representation."""
        return {
            "entity_id": self.entity_id,
            "global_id": self.global_id,
            "ifc_class": self.ifc_class,
            "name": self.name,
            "predefined_type": self.predefined_type,
            "storey_global_id": self.storey_global_id,
            "storey_name": self.storey_name,
            "metadata": self.metadata,
        }


@dataclass(frozen=True, slots=True)
class RevisionSnapshot:
    """Detached representation of a persisted model revision and its elements."""

    id: UUID
    project_id: UUID
    revision_number: int
    source_filename: str
    source_sha256: str
    storage_key: str
    ifc_schema: str
    size_bytes: int
    created_at: datetime
    elements: tuple[ElementMetadataSnapshot, ...]

    @property
    def element_count(self) -> int:
        """Return the number of stored elements."""
        return len(self.elements)

    def to_dict(self) -> dict[str, object]:
        """Return a JSON-compatible revision representation."""
        return {
            "id": str(self.id),
            "project_id": str(self.project_id),
            "revision_number": self.revision_number,
            "source_filename": self.source_filename,
            "source_sha256": self.source_sha256,
            "storage_key": self.storage_key,
            "ifc_schema": self.ifc_schema,
            "size_bytes": self.size_bytes,
            "element_count": self.element_count,
            "created_at": self.created_at.isoformat(),
            "elements": [element.to_dict() for element in self.elements],
        }


@dataclass(frozen=True, slots=True)
class RevisionSummarySnapshot:
    """Bounded-list representation that does not load element rows."""

    id: UUID
    project_id: UUID
    revision_number: int
    source_filename: str
    source_sha256: str
    storage_key: str
    ifc_schema: str
    size_bytes: int
    element_count: int
    created_at: datetime

    def to_dict(self) -> dict[str, object]:
        """Return a JSON-compatible revision summary."""
        return {
            "id": str(self.id),
            "project_id": str(self.project_id),
            "revision_number": self.revision_number,
            "source_filename": self.source_filename,
            "source_sha256": self.source_sha256,
            "storage_key": self.storage_key,
            "ifc_schema": self.ifc_schema,
            "size_bytes": self.size_bytes,
            "element_count": self.element_count,
            "created_at": self.created_at.isoformat(),
        }


@dataclass(frozen=True, slots=True)
class AnalysisRunInput:
    """Provenance required to enqueue an analysis run."""

    analysis_type: AnalysisType
    engine_version: str
    output_schema_version: str
    parameters: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        """Normalize versions and validate structured parameters."""
        if not isinstance(self.analysis_type, AnalysisType):
            raise ValueError("analysis_type must be a supported AnalysisType")
        object.__setattr__(
            self,
            "engine_version",
            _nonempty(self.engine_version, "engine_version"),
        )
        object.__setattr__(
            self,
            "output_schema_version",
            _nonempty(self.output_schema_version, "output_schema_version"),
        )
        _validate_json_object(self.parameters, "parameters")


@dataclass(frozen=True, slots=True)
class AnalysisArtifactInput:
    """Content lineage for one external analysis artifact."""

    kind: str
    storage_key: str
    media_type: str
    sha256: str
    size_bytes: int

    def __post_init__(self) -> None:
        """Validate artifact identity before starting a transaction."""
        object.__setattr__(self, "kind", _nonempty(self.kind, "kind"))
        object.__setattr__(self, "storage_key", _nonempty(self.storage_key, "storage_key"))
        object.__setattr__(self, "media_type", _nonempty(self.media_type, "media_type"))
        if _SHA256_PATTERN.fullmatch(self.sha256) is None:
            raise ValueError("sha256 must be a lowercase hexadecimal SHA-256 digest")
        if self.size_bytes <= 0:
            raise ValueError("size_bytes must be greater than zero")


@dataclass(frozen=True, slots=True)
class AnalysisArtifactSnapshot:
    """Detached record for an externally stored analysis result."""

    id: UUID
    analysis_run_id: UUID
    kind: str
    storage_key: str
    media_type: str
    sha256: str
    size_bytes: int
    created_at: datetime

    def to_dict(self) -> dict[str, object]:
        """Return a JSON-compatible artifact representation."""
        return {
            "id": str(self.id),
            "analysis_run_id": str(self.analysis_run_id),
            "kind": self.kind,
            "storage_key": self.storage_key,
            "media_type": self.media_type,
            "sha256": self.sha256,
            "size_bytes": self.size_bytes,
            "created_at": self.created_at.isoformat(),
        }


@dataclass(frozen=True, slots=True)
class AnalysisRunSnapshot:
    """Detached analysis history record with artifact lineage."""

    id: UUID
    revision_id: UUID
    analysis_type: AnalysisType
    status: AnalysisStatus
    engine_version: str
    output_schema_version: str
    parameters: dict[str, Any]
    summary: dict[str, Any] | None
    error_code: str | None
    error_message: str | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    artifacts: tuple[AnalysisArtifactSnapshot, ...]

    def to_dict(self) -> dict[str, object]:
        """Return a JSON-compatible analysis history representation."""
        return {
            "id": str(self.id),
            "revision_id": str(self.revision_id),
            "analysis_type": self.analysis_type.value,
            "status": self.status.value,
            "engine_version": self.engine_version,
            "output_schema_version": self.output_schema_version,
            "parameters": self.parameters,
            "summary": self.summary,
            "error_code": self.error_code,
            "error_message": self.error_message,
            "created_at": self.created_at.isoformat(),
            "started_at": self.started_at.isoformat() if self.started_at else None,
            "finished_at": self.finished_at.isoformat() if self.finished_at else None,
            "artifacts": [artifact.to_dict() for artifact in self.artifacts],
        }
