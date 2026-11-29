"""Typed result models for IFC geometry extraction."""

from dataclasses import dataclass
from enum import StrEnum

import numpy as np
from numpy.typing import NDArray

from structura.bim.models import StoreyReference

FloatArray = NDArray[np.float64]
IntegerArray = NDArray[np.int64]


class CoordinateSpace(StrEnum):
    """Coordinate system used for exported vertices."""

    LOCAL = "local"
    WORLD = "world"


class GeometryIssueKind(StrEnum):
    """Classify non-fatal per-element geometry issues."""

    NO_GEOMETRY = "no_geometry"
    EXTRACTION_FAILED = "extraction_failed"


@dataclass(frozen=True, slots=True)
class GeometryIssue:
    """A non-fatal issue associated with one IFC product."""

    entity_id: int
    global_id: str
    name: str | None
    ifc_class: str
    kind: GeometryIssueKind
    message: str

    def to_dict(self) -> dict[str, object]:
        """Return a JSON-serializable representation."""
        return {
            "entity_id": self.entity_id,
            "global_id": self.global_id,
            "name": self.name,
            "ifc_class": self.ifc_class,
            "kind": self.kind.value,
            "message": self.message,
        }


@dataclass(frozen=True, slots=True)
class GeometryMaterial:
    """IfcOpenShell surface style normalized for downstream renderers."""

    name: str | None
    base_color_rgba: tuple[float, float, float, float]
    source_style_id: int | None

    def to_dict(self) -> dict[str, object]:
        """Return a JSON-serializable representation."""
        return {
            "name": self.name,
            "base_color_rgba": list(self.base_color_rgba),
            "source_style_id": self.source_style_id,
        }


@dataclass(frozen=True, slots=True)
class GeometryMesh:
    """Triangulated geometry tied to its IFC metadata."""

    entity_id: int
    global_id: str
    name: str | None
    ifc_class: str
    predefined_type: str | None
    storey: StoreyReference | None
    coordinate_space: CoordinateSpace
    vertices: FloatArray
    faces: IntegerArray
    local_to_world: FloatArray
    materials: tuple[GeometryMaterial, ...] = ()
    face_material_indices: tuple[int, ...] = ()
    material_issue: str | None = None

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
            "vertices": self.vertices.tolist(),
            "faces": self.faces.tolist(),
            "local_to_world": self.local_to_world.tolist(),
            "materials": [material.to_dict() for material in self.materials],
            "face_material_indices": list(self.face_material_indices),
            "material_issue": self.material_issue,
        }


@dataclass(frozen=True, slots=True)
class ClassGeometryStatistics:
    """Extraction counts for one concrete IFC class."""

    candidates: int
    extracted: int
    without_geometry: int
    failed: int

    def to_dict(self) -> dict[str, int]:
        """Return a JSON-serializable representation."""
        return {
            "candidates": self.candidates,
            "extracted": self.extracted,
            "without_geometry": self.without_geometry,
            "failed": self.failed,
        }


@dataclass(frozen=True, slots=True)
class GeometryStatistics:
    """Aggregate geometry extraction statistics."""

    candidate_elements: int
    extracted_elements: int
    elements_without_geometry: int
    failed_elements: int
    total_vertices: int
    total_triangles: int
    by_ifc_class: dict[str, ClassGeometryStatistics]

    def to_dict(self) -> dict[str, object]:
        """Return a JSON-serializable representation."""
        return {
            "candidate_elements": self.candidate_elements,
            "extracted_elements": self.extracted_elements,
            "elements_without_geometry": self.elements_without_geometry,
            "failed_elements": self.failed_elements,
            "total_vertices": self.total_vertices,
            "total_triangles": self.total_triangles,
            "by_ifc_class": {
                ifc_class: statistics.to_dict()
                for ifc_class, statistics in self.by_ifc_class.items()
            },
        }


@dataclass(frozen=True, slots=True)
class GeometryAnalysis:
    """Complete geometry extraction result for one IFC file."""

    source: str
    schema: str
    coordinate_space: CoordinateSpace
    length_unit: str
    source_length_unit: str
    source_unit_scale_to_metre: float
    meshes: tuple[GeometryMesh, ...]
    issues: tuple[GeometryIssue, ...]
    statistics: GeometryStatistics

    def to_dict(self) -> dict[str, object]:
        """Return a JSON-serializable representation."""
        return {
            "source": self.source,
            "schema": self.schema,
            "coordinate_space": self.coordinate_space.value,
            "length_unit": self.length_unit,
            "source_length_unit": self.source_length_unit,
            "source_unit_scale_to_metre": self.source_unit_scale_to_metre,
            "statistics": self.statistics.to_dict(),
            "meshes": [mesh.to_dict() for mesh in self.meshes],
            "issues": [issue.to_dict() for issue in self.issues],
        }
