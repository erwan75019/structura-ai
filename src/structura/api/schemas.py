"""Pydantic request and response contracts for the public REST API."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from structura.geometry import (
    CoordinateSpace,
    GeometryIssueKind,
    VolumeReliabilityIssue,
)
from structura.persistence import (
    AnalysisRunSnapshot,
    AnalysisStatus,
    AnalysisType,
    ElementMetadataSnapshot,
    ProjectSnapshot,
    RevisionSnapshot,
    RevisionSummarySnapshot,
)


class StrictModel(BaseModel):
    """Base contract that rejects undocumented request fields."""

    model_config = ConfigDict(extra="forbid")


class ProjectCreateRequest(StrictModel):
    """Project creation payload."""

    name: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=4000)

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        """Normalize project names and reject whitespace-only input."""
        normalized = value.strip()
        if not normalized:
            raise ValueError("name cannot be empty")
        return normalized

    @field_validator("description")
    @classmethod
    def normalize_description(cls, value: str | None) -> str | None:
        """Normalize optional descriptions without inventing content."""
        if value is None:
            return None
        normalized = value.strip()
        return normalized or None


class ProjectResponse(StrictModel):
    """Persisted project representation."""

    id: UUID
    name: str
    description: str | None
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_snapshot(cls, snapshot: ProjectSnapshot) -> ProjectResponse:
        """Map a detached persistence snapshot to the HTTP contract."""
        return cls.model_validate(snapshot.to_dict())


class ProjectPageResponse(StrictModel):
    """Bounded cursor page of projects."""

    items: list[ProjectResponse]
    next_cursor: UUID | None


class ElementResponse(StrictModel):
    """Revision-scoped normalized IFC element metadata."""

    entity_id: int
    global_id: str
    ifc_class: str
    name: str | None
    predefined_type: str | None
    storey_global_id: str | None
    storey_name: str | None
    metadata: dict[str, Any]

    @classmethod
    def from_snapshot(cls, snapshot: ElementMetadataSnapshot) -> ElementResponse:
        """Map normalized IFC metadata to its public representation."""
        return cls.model_validate(snapshot.to_dict())


class RevisionSummaryResponse(StrictModel):
    """Model revision lineage without its potentially large element list."""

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

    @classmethod
    def from_snapshot(
        cls,
        snapshot: RevisionSnapshot | RevisionSummarySnapshot,
    ) -> RevisionSummaryResponse:
        """Map either detailed or summary persistence data without elements."""
        data = snapshot.to_dict()
        data.pop("elements", None)
        return cls.model_validate(data)


class RevisionDetailResponse(RevisionSummaryResponse):
    """Model revision lineage with all normalized IFC elements."""

    elements: list[ElementResponse]

    @classmethod
    def from_snapshot(cls, snapshot: RevisionSnapshot) -> RevisionDetailResponse:
        """Map a complete revision snapshot."""
        return cls.model_validate(snapshot.to_dict())


class RevisionPageResponse(StrictModel):
    """Bounded revision-summary page."""

    items: list[RevisionSummaryResponse]
    next_cursor: int | None


class AnalysisArtifactResponse(StrictModel):
    """External output lineage produced by one analysis run."""

    id: UUID
    analysis_run_id: UUID
    kind: str
    storage_key: str
    media_type: str
    sha256: str
    size_bytes: int
    created_at: datetime


class AnalysisRunResponse(StrictModel):
    """Versioned analysis lifecycle and result provenance."""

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
    artifacts: list[AnalysisArtifactResponse]

    @classmethod
    def from_snapshot(cls, snapshot: AnalysisRunSnapshot) -> AnalysisRunResponse:
        """Map a detached analysis snapshot to a validated response."""
        return cls.model_validate(snapshot.to_dict())


class AnalysisRunPageResponse(StrictModel):
    """Bounded chronological page of revision analysis history."""

    items: list[AnalysisRunResponse]
    next_cursor: UUID | None


class UploadResponse(StrictModel):
    """Validated IFC ingestion result and BIM-analysis lineage."""

    created: bool
    revision: RevisionSummaryResponse
    analysis_run: AnalysisRunResponse


class StoreyResponse(StrictModel):
    """IFC building-storey identity associated with an element."""

    global_id: str
    name: str | None


class GeometryIssueResponse(StrictModel):
    """Non-fatal geometry extraction issue for one IFC element."""

    entity_id: int
    global_id: str
    name: str | None
    ifc_class: str
    kind: GeometryIssueKind
    message: str


class GeometryMaterialResponse(StrictModel):
    """Normalized IFC surface material."""

    name: str | None
    base_color_rgba: tuple[float, float, float, float]
    source_style_id: int | None


class GeometryMeshResponse(StrictModel):
    """Triangular mesh preserving its IFC metadata and transform."""

    entity_id: int
    global_id: str
    name: str | None
    ifc_class: str
    predefined_type: str | None
    storey: StoreyResponse | None
    coordinate_space: CoordinateSpace
    vertices: list[list[float]]
    faces: list[list[int]]
    local_to_world: list[list[float]]
    materials: list[GeometryMaterialResponse]
    face_material_indices: list[int]
    material_issue: str | None


class ClassGeometryStatisticsResponse(StrictModel):
    """Geometry extraction counts for one IFC class."""

    candidates: int
    extracted: int
    without_geometry: int
    failed: int


class GeometryStatisticsResponse(StrictModel):
    """Aggregate geometry extraction statistics."""

    candidate_elements: int
    extracted_elements: int
    elements_without_geometry: int
    failed_elements: int
    total_vertices: int
    total_triangles: int
    by_ifc_class: dict[str, ClassGeometryStatisticsResponse]


class GeometryResultResponse(StrictModel):
    """Complete geometry extraction result in normalized SI units."""

    source: str
    ifc_schema: str = Field(alias="schema")
    coordinate_space: CoordinateSpace
    length_unit: str
    source_length_unit: str
    source_unit_scale_to_metre: float
    statistics: GeometryStatisticsResponse
    meshes: list[GeometryMeshResponse]
    issues: list[GeometryIssueResponse]


class GeometryAnalysisResponse(StrictModel):
    """Geometry result plus durable run lineage."""

    run: AnalysisRunResponse
    result: GeometryResultResponse


class MeshToleranceResponse(StrictModel):
    """Scale-aware numerical tolerances expressed in metres."""

    absolute_m: float
    relative: float


class UnitSystemResponse(StrictModel):
    """Physical units used by a mesh report."""

    length: str
    area: str
    volume: str


class BoundingBoxResponse(StrictModel):
    """Axis-aligned bounds in metres."""

    minimum_m: list[float]
    maximum_m: list[float]
    dimensions_m: list[float]


class ConnectedComponentResponse(StrictModel):
    """Topology and volume diagnostics for one face component."""

    index: int
    face_indices: list[int]
    vertex_indices: list[int]
    boundary_edge_count: int
    non_manifold_edge_count: int
    watertight: bool
    winding_consistent: bool
    signed_volume_m3: float
    volume_m3: float | None
    volume_epsilon_m3: float
    volume_reliable: bool
    volume_reliability_issues: list[VolumeReliabilityIssue]
    degenerate_face_count: int
    duplicate_face_count: int
    non_manifold_vertex_count: int


class MeshMetricsResponse(StrictModel):
    """Numerical and topological measurements for one triangular mesh."""

    units: UnitSystemResponse
    tolerance: MeshToleranceResponse
    vertex_count: int
    face_count: int
    bounding_box: BoundingBoxResponse
    dimensions_m: list[float]
    vertex_centroid_m: list[float]
    triangle_areas_m2: list[float]
    surface_area_m2: float
    face_normals: list[list[float]]
    degenerate_face_indices: list[int]
    duplicate_face_groups: list[list[int]]
    boundary_edges: list[list[int]]
    non_manifold_edges: list[list[int]]
    non_manifold_vertex_indices: list[int]
    inconsistent_winding_edges: list[list[int]]
    watertight: bool
    winding_consistent: bool
    connected_component_count: int
    connected_components: list[ConnectedComponentResponse]
    signed_volume_m3: float
    component_volume_sum_m3: float | None
    volume_m3: float | None
    volume_reliable: bool
    volume_reliability_issues: list[VolumeReliabilityIssue]


class MeshElementResponse(StrictModel):
    """Mesh quality joined to its originating IFC metadata."""

    entity_id: int
    global_id: str
    name: str | None
    ifc_class: str
    predefined_type: str | None
    storey: StoreyResponse | None
    coordinate_space: CoordinateSpace
    metrics: MeshMetricsResponse


class MeshIssueResponse(StrictModel):
    """Non-fatal quality-analysis failure for one mesh."""

    entity_id: int
    global_id: str
    name: str | None
    ifc_class: str
    message: str


class MeshStatisticsResponse(StrictModel):
    """Aggregate quality statistics across analyzed IFC elements."""

    candidate_elements: int
    extracted_geometry_elements: int
    analyzed_elements: int
    geometry_elements_without_geometry: int
    geometry_failed_elements: int
    mesh_failed_elements: int
    total_vertices: int
    total_triangles: int
    total_surface_area_m2: float
    watertight_elements: int
    winding_consistent_elements: int
    elements_with_degenerate_faces: int
    elements_with_duplicate_faces: int
    elements_with_non_manifold_edges: int
    elements_with_non_manifold_vertices: int
    total_connected_components: int
    reliable_volume_elements: int
    reliable_volume_sum_m3: float


class MeshResultResponse(StrictModel):
    """Complete IFC mesh-quality result with SI provenance."""

    source: str
    ifc_schema: str = Field(alias="schema")
    coordinate_space: CoordinateSpace
    units: UnitSystemResponse
    length_unit: str
    area_unit: str
    volume_unit: str
    source_length_unit: str
    source_unit_scale_to_metre: float
    tolerance: MeshToleranceResponse
    statistics: MeshStatisticsResponse
    elements: list[MeshElementResponse]
    geometry_issues: list[GeometryIssueResponse]
    mesh_issues: list[MeshIssueResponse]


class MeshAnalysisResponse(StrictModel):
    """Mesh-quality result plus durable run lineage."""

    run: AnalysisRunResponse
    result: MeshResultResponse


class HealthResponse(StrictModel):
    """Liveness response independent of model processing."""

    status: str
    version: str


class ErrorBody(StrictModel):
    """Stable machine-readable error payload."""

    code: str
    message: str
    request_id: str
    details: Any | None = None


class ErrorResponse(StrictModel):
    """Envelope used by every expected API failure."""

    error: ErrorBody
