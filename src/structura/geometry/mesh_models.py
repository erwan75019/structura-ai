"""Immutable result models for triangular mesh quality analysis."""

from dataclasses import dataclass
from enum import StrEnum
from math import isfinite

import numpy as np

from structura.bim.models import StoreyReference
from structura.geometry.models import (
    CoordinateSpace,
    FloatArray,
    GeometryIssue,
    IntegerArray,
)


@dataclass(frozen=True, slots=True)
class MeshTolerance:
    """Scale-aware length tolerances used to classify mesh degeneracies."""

    absolute_m: float = 1.0e-9
    relative: float = 1.0e-9

    def __post_init__(self) -> None:
        """Reject tolerance values that cannot define a stable threshold."""
        if not isfinite(self.absolute_m) or self.absolute_m <= 0.0:
            raise ValueError("absolute_m must be a finite value greater than zero")
        if not isfinite(self.relative) or self.relative < 0.0:
            raise ValueError("relative must be a finite value greater than or equal to zero")

    def length_epsilon(self, dimensions_m: FloatArray) -> float:
        """Return the larger absolute or extent-relative length threshold."""
        extent = float(np.max(dimensions_m))
        return max(self.absolute_m, self.relative * extent)

    def area_epsilon(self, maximum_edge_lengths_m: FloatArray) -> FloatArray:
        """Return per-triangle area thresholds from local edge scales."""
        return np.maximum(
            self.absolute_m**2,
            self.relative * np.square(maximum_edge_lengths_m),
        )

    def volume_epsilon(self, dimensions_m: FloatArray) -> float:
        """Return an absolute and scale-relative signed-volume threshold."""
        extent = float(np.max(dimensions_m))
        return max(self.absolute_m**3, self.relative * extent**3)

    def to_dict(self) -> dict[str, float]:
        """Return a JSON-serializable representation."""
        return {"absolute_m": self.absolute_m, "relative": self.relative}


class VolumeReliabilityIssue(StrEnum):
    """Explain why a diagnostic signed volume is not a physical volume."""

    OPEN_SHELL = "open_shell"
    NON_MANIFOLD_EDGES = "non_manifold_edges"
    NON_MANIFOLD_VERTICES = "non_manifold_vertices"
    INCONSISTENT_WINDING = "inconsistent_winding"
    DEGENERATE_FACES = "degenerate_faces"
    DUPLICATE_FACES = "duplicate_faces"
    MULTIPLE_COMPONENTS = "multiple_components"
    NEGLIGIBLE_VOLUME = "negligible_volume"


@dataclass(frozen=True, slots=True)
class AxisAlignedBoundingBox:
    """Axis-aligned bounds expressed in metres."""

    minimum_m: FloatArray
    maximum_m: FloatArray
    dimensions_m: FloatArray

    def to_dict(self) -> dict[str, object]:
        """Return a JSON-serializable representation."""
        return {
            "minimum_m": self.minimum_m.tolist(),
            "maximum_m": self.maximum_m.tolist(),
            "dimensions_m": self.dimensions_m.tolist(),
        }


@dataclass(frozen=True, slots=True)
class ConnectedComponentReport:
    """Topology and volume diagnostics for one edge-connected face component."""

    index: int
    face_indices: tuple[int, ...]
    vertex_indices: tuple[int, ...]
    boundary_edge_count: int
    non_manifold_edge_count: int
    watertight: bool
    winding_consistent: bool
    signed_volume_m3: float
    volume_m3: float | None
    volume_epsilon_m3: float = 0.0
    volume_reliable: bool = False
    volume_reliability_issues: tuple[VolumeReliabilityIssue, ...] = ()
    degenerate_face_count: int = 0
    duplicate_face_count: int = 0
    non_manifold_vertex_count: int = 0

    def to_dict(self) -> dict[str, object]:
        """Return a JSON-serializable representation."""
        return {
            "index": self.index,
            "face_indices": list(self.face_indices),
            "vertex_indices": list(self.vertex_indices),
            "boundary_edge_count": self.boundary_edge_count,
            "non_manifold_edge_count": self.non_manifold_edge_count,
            "watertight": self.watertight,
            "winding_consistent": self.winding_consistent,
            "signed_volume_m3": self.signed_volume_m3,
            "volume_m3": self.volume_m3,
            "volume_epsilon_m3": self.volume_epsilon_m3,
            "volume_reliable": self.volume_reliable,
            "volume_reliability_issues": [issue.value for issue in self.volume_reliability_issues],
            "degenerate_face_count": self.degenerate_face_count,
            "duplicate_face_count": self.duplicate_face_count,
            "non_manifold_vertex_count": self.non_manifold_vertex_count,
        }


@dataclass(frozen=True, slots=True)
class MeshQualityMetrics:
    """Numerical and topological measurements for one triangular mesh."""

    tolerance: MeshTolerance
    vertex_count: int
    face_count: int
    bounding_box: AxisAlignedBoundingBox
    dimensions_m: FloatArray
    vertex_centroid_m: FloatArray
    triangle_areas_m2: FloatArray
    surface_area_m2: float
    face_normals: FloatArray
    degenerate_face_indices: tuple[int, ...]
    duplicate_face_groups: tuple[tuple[int, ...], ...]
    boundary_edges: IntegerArray
    non_manifold_edges: IntegerArray
    non_manifold_vertex_indices: tuple[int, ...]
    inconsistent_winding_edges: IntegerArray
    watertight: bool
    winding_consistent: bool
    connected_components: tuple[ConnectedComponentReport, ...]
    signed_volume_m3: float
    component_volume_sum_m3: float | None
    volume_m3: float | None
    volume_reliable: bool
    volume_reliability_issues: tuple[VolumeReliabilityIssue, ...] = ()

    @property
    def connected_component_count(self) -> int:
        """Return the number of edge-connected, non-degenerate face components."""
        return len(self.connected_components)

    def to_dict(self) -> dict[str, object]:
        """Return a deterministic JSON-serializable representation."""
        return {
            "units": {
                "length": "metre",
                "area": "square_metre",
                "volume": "cubic_metre",
            },
            "tolerance": self.tolerance.to_dict(),
            "vertex_count": self.vertex_count,
            "face_count": self.face_count,
            "bounding_box": self.bounding_box.to_dict(),
            "dimensions_m": self.dimensions_m.tolist(),
            "vertex_centroid_m": self.vertex_centroid_m.tolist(),
            "triangle_areas_m2": self.triangle_areas_m2.tolist(),
            "surface_area_m2": self.surface_area_m2,
            "face_normals": self.face_normals.tolist(),
            "degenerate_face_indices": list(self.degenerate_face_indices),
            "duplicate_face_groups": [list(group) for group in self.duplicate_face_groups],
            "boundary_edges": self.boundary_edges.tolist(),
            "non_manifold_edges": self.non_manifold_edges.tolist(),
            "non_manifold_vertex_indices": list(self.non_manifold_vertex_indices),
            "inconsistent_winding_edges": self.inconsistent_winding_edges.tolist(),
            "watertight": self.watertight,
            "winding_consistent": self.winding_consistent,
            "connected_component_count": self.connected_component_count,
            "connected_components": [
                component.to_dict() for component in self.connected_components
            ],
            "signed_volume_m3": self.signed_volume_m3,
            "component_volume_sum_m3": self.component_volume_sum_m3,
            "volume_m3": self.volume_m3,
            "volume_reliable": self.volume_reliable,
            "volume_reliability_issues": [issue.value for issue in self.volume_reliability_issues],
        }


@dataclass(frozen=True, slots=True)
class ElementMeshQualityReport:
    """Mesh quality metrics joined to the originating IFC element metadata."""

    entity_id: int
    global_id: str
    name: str | None
    ifc_class: str
    predefined_type: str | None
    storey: StoreyReference | None
    coordinate_space: CoordinateSpace
    metrics: MeshQualityMetrics

    def to_dict(self) -> dict[str, object]:
        """Return a JSON-serializable representation."""
        return {
            "entity_id": self.entity_id,
            "global_id": self.global_id,
            "name": self.name,
            "ifc_class": self.ifc_class,
            "predefined_type": self.predefined_type,
            "storey": self.storey.to_dict() if self.storey is not None else None,
            "coordinate_space": self.coordinate_space.value,
            "metrics": self.metrics.to_dict(),
        }


@dataclass(frozen=True, slots=True)
class MeshIssue:
    """A non-fatal validation failure for one extracted IFC mesh."""

    entity_id: int
    global_id: str
    name: str | None
    ifc_class: str
    message: str

    def to_dict(self) -> dict[str, object]:
        """Return a JSON-serializable representation."""
        return {
            "entity_id": self.entity_id,
            "global_id": self.global_id,
            "name": self.name,
            "ifc_class": self.ifc_class,
            "message": self.message,
        }


@dataclass(frozen=True, slots=True)
class MeshQualityStatistics:
    """Global statistics across all successfully analyzed IFC element meshes."""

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

    def to_dict(self) -> dict[str, object]:
        """Return a JSON-serializable representation."""
        return {
            "candidate_elements": self.candidate_elements,
            "extracted_geometry_elements": self.extracted_geometry_elements,
            "analyzed_elements": self.analyzed_elements,
            "geometry_elements_without_geometry": self.geometry_elements_without_geometry,
            "geometry_failed_elements": self.geometry_failed_elements,
            "mesh_failed_elements": self.mesh_failed_elements,
            "total_vertices": self.total_vertices,
            "total_triangles": self.total_triangles,
            "total_surface_area_m2": self.total_surface_area_m2,
            "watertight_elements": self.watertight_elements,
            "winding_consistent_elements": self.winding_consistent_elements,
            "elements_with_degenerate_faces": self.elements_with_degenerate_faces,
            "elements_with_duplicate_faces": self.elements_with_duplicate_faces,
            "elements_with_non_manifold_edges": self.elements_with_non_manifold_edges,
            "elements_with_non_manifold_vertices": self.elements_with_non_manifold_vertices,
            "total_connected_components": self.total_connected_components,
            "reliable_volume_elements": self.reliable_volume_elements,
            "reliable_volume_sum_m3": self.reliable_volume_sum_m3,
        }


@dataclass(frozen=True, slots=True)
class MeshAnalysisReport:
    """Complete IFC mesh quality report with extraction provenance."""

    source: str
    schema: str
    coordinate_space: CoordinateSpace
    length_unit: str
    area_unit: str
    volume_unit: str
    source_length_unit: str
    source_unit_scale_to_metre: float
    tolerance: MeshTolerance
    elements: tuple[ElementMeshQualityReport, ...]
    geometry_issues: tuple[GeometryIssue, ...]
    mesh_issues: tuple[MeshIssue, ...]
    statistics: MeshQualityStatistics

    def to_dict(self) -> dict[str, object]:
        """Return a JSON-serializable representation."""
        return {
            "source": self.source,
            "schema": self.schema,
            "coordinate_space": self.coordinate_space.value,
            "units": {
                "length": "metre",
                "area": "square_metre",
                "volume": "cubic_metre",
            },
            "length_unit": self.length_unit,
            "area_unit": self.area_unit,
            "volume_unit": self.volume_unit,
            "source_length_unit": self.source_length_unit,
            "source_unit_scale_to_metre": self.source_unit_scale_to_metre,
            "tolerance": self.tolerance.to_dict(),
            "statistics": self.statistics.to_dict(),
            "elements": [element.to_dict() for element in self.elements],
            "geometry_issues": [issue.to_dict() for issue in self.geometry_issues],
            "mesh_issues": [issue.to_dict() for issue in self.mesh_issues],
        }
