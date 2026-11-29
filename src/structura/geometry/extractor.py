"""IfcOpenShell tessellation and coordinate transformation."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol, cast

import ifcopenshell
import ifcopenshell.geom
import numpy as np
from ifcopenshell.util.element import get_container

from structura.bim.models import StoreyReference
from structura.geometry.models import (
    CoordinateSpace,
    GeometryIssue,
    GeometryIssueKind,
    GeometryMesh,
)

SUPPORTED_GEOMETRY_CLASSES: tuple[str, ...] = (
    "IfcWall",
    "IfcDoor",
    "IfcWindow",
    "IfcBeam",
    "IfcColumn",
    "IfcSlab",
)


class _GeometryBuffer(Protocol):
    """Structural type for IfcOpenShell tessellation buffers."""

    verts: object
    faces: object


class _Transformation(Protocol):
    """Structural type for an IfcOpenShell shape transformation."""

    matrix: object


class ShapeData(Protocol):
    """Structural subset of an IfcOpenShell shape used by this engine."""

    geometry: _GeometryBuffer
    transformation: _Transformation


ShapeFactory = Callable[[ifcopenshell.geom.settings, ifcopenshell.entity_instance], ShapeData]


@dataclass(frozen=True, slots=True)
class GeometryExtractionBatch:
    """Internal extraction result used to build aggregate statistics."""

    candidate_ifc_classes: tuple[str, ...]
    meshes: tuple[GeometryMesh, ...]
    issues: tuple[GeometryIssue, ...]


class GeometryExtractor:
    """Tessellate supported IFC products while isolating element failures."""

    def __init__(self, shape_factory: ShapeFactory | None = None) -> None:
        self._shape_factory = shape_factory or self._create_shape

    def extract(
        self,
        model: ifcopenshell.file,
        coordinate_space: CoordinateSpace,
    ) -> GeometryExtractionBatch:
        """Extract meshes and issues for all supported products."""
        settings = self._settings()
        candidates = self._candidates(model)
        meshes: list[GeometryMesh] = []
        issues: list[GeometryIssue] = []

        for entity in candidates:
            if getattr(entity, "Representation", None) is None:
                issues.append(
                    self._issue(
                        entity,
                        kind=GeometryIssueKind.NO_GEOMETRY,
                        message="Element has no geometric representation",
                    )
                )
                continue
            try:
                meshes.append(self._extract_mesh(settings, entity, coordinate_space))
            except Exception as error:
                issues.append(
                    self._issue(
                        entity,
                        kind=GeometryIssueKind.EXTRACTION_FAILED,
                        message=f"{type(error).__name__}: {error}",
                    )
                )

        return GeometryExtractionBatch(
            candidate_ifc_classes=tuple(entity.is_a() for entity in candidates),
            meshes=tuple(meshes),
            issues=tuple(issues),
        )

    def _extract_mesh(
        self,
        settings: ifcopenshell.geom.settings,
        entity: ifcopenshell.entity_instance,
        coordinate_space: CoordinateSpace,
    ) -> GeometryMesh:
        """Tessellate and normalize one represented IFC product."""
        shape = self._shape_factory(settings, entity)
        geometry = shape.geometry
        vertices = np.asarray(geometry.verts, dtype=np.float64)
        faces = np.asarray(geometry.faces, dtype=np.int64)
        if vertices.size == 0 or vertices.size % 3 != 0:
            raise ValueError("Tessellation returned an invalid vertex buffer")
        if faces.size == 0 or faces.size % 3 != 0:
            raise ValueError("Tessellation returned an invalid triangular face buffer")
        vertices = vertices.reshape((-1, 3)).copy()
        faces = faces.reshape((-1, 3)).copy()
        local_to_world = self._transformation_matrix(shape)
        self._validate_arrays(vertices, faces, local_to_world)
        if coordinate_space is CoordinateSpace.WORLD:
            vertices = self._to_world(vertices, local_to_world)
        vertices.setflags(write=False)
        faces.setflags(write=False)
        local_to_world.setflags(write=False)

        return GeometryMesh(
            entity_id=entity.id(),
            global_id=self._global_id(entity),
            name=self._optional_string(getattr(entity, "Name", None)),
            ifc_class=entity.is_a(),
            predefined_type=self._optional_string(getattr(entity, "PredefinedType", None)),
            storey=self._storey_for(entity),
            coordinate_space=coordinate_space,
            vertices=vertices,
            faces=faces,
            local_to_world=local_to_world,
        )

    @staticmethod
    def _settings() -> ifcopenshell.geom.settings:
        """Create deterministic tessellation settings with metre output."""
        settings = ifcopenshell.geom.settings()
        settings.set("use-world-coords", False)
        settings.set("convert-back-units", False)
        settings.set("weld-vertices", True)
        settings.set("no-normals", True)
        return settings

    @staticmethod
    def _create_shape(
        settings: ifcopenshell.geom.settings,
        entity: ifcopenshell.entity_instance,
    ) -> ShapeData:
        """Call the IfcOpenShell geometry boundary."""
        return cast(ShapeData, ifcopenshell.geom.create_shape(settings, entity))

    @staticmethod
    def _candidates(model: ifcopenshell.file) -> tuple[ifcopenshell.entity_instance, ...]:
        """Return supported products in deterministic class and STEP-ID order."""
        return tuple(
            entity
            for ifc_class in SUPPORTED_GEOMETRY_CLASSES
            for entity in sorted(model.by_type(ifc_class), key=lambda item: item.id())
        )

    @staticmethod
    def _transformation_matrix(shape: ShapeData) -> np.ndarray:
        """Convert IfcOpenShell's column-major transform into a NumPy matrix."""
        values = shape.transformation.matrix
        matrix = np.asarray(values, dtype=np.float64)
        if matrix.size != 16:
            raise ValueError("Tessellation returned an invalid transformation matrix")
        return matrix.reshape((4, 4), order="F").copy()

    @staticmethod
    def _validate_arrays(
        vertices: np.ndarray,
        faces: np.ndarray,
        local_to_world: np.ndarray,
    ) -> None:
        """Reject non-finite coordinates and invalid triangle indices."""
        if not np.isfinite(vertices).all() or not np.isfinite(local_to_world).all():
            raise ValueError("Tessellation returned non-finite coordinates")
        if faces.min() < 0 or faces.max() >= len(vertices):
            raise ValueError("Tessellation returned out-of-range triangle indices")

    @staticmethod
    def _to_world(vertices: np.ndarray, local_to_world: np.ndarray) -> np.ndarray:
        """Transform local vertices into world coordinates using affine placement."""
        return (vertices @ local_to_world[:3, :3].T + local_to_world[:3, 3]).astype(
            np.float64, copy=False
        )

    def _issue(
        self,
        entity: ifcopenshell.entity_instance,
        *,
        kind: GeometryIssueKind,
        message: str,
    ) -> GeometryIssue:
        """Build a metadata-rich issue for one IFC product."""
        return GeometryIssue(
            entity_id=entity.id(),
            global_id=self._global_id(entity),
            name=self._optional_string(getattr(entity, "Name", None)),
            ifc_class=entity.is_a(),
            kind=kind,
            message=message,
        )

    def _storey_for(self, entity: ifcopenshell.entity_instance) -> StoreyReference | None:
        """Resolve the nearest containing IfcBuildingStorey."""
        storey = get_container(entity, ifc_class="IfcBuildingStorey")
        if storey is None:
            return None
        return StoreyReference(
            global_id=self._global_id(storey),
            name=self._optional_string(getattr(storey, "Name", None)),
        )

    @staticmethod
    def _global_id(entity: ifcopenshell.entity_instance) -> str:
        """Return an IFC GlobalId already guaranteed by BIM validation."""
        value = getattr(entity, "GlobalId", None)
        if not isinstance(value, str) or not value:
            raise ValueError(f"{entity.is_a()} STEP entity #{entity.id()} has no GlobalId")
        return value

    @staticmethod
    def _optional_string(value: object) -> str | None:
        """Normalize optional IFC strings and enumerations."""
        return str(value) if value is not None else None
