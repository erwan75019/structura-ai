"""Behavioral and integration tests for IFC geometry extraction."""

import json
from pathlib import Path
from types import SimpleNamespace

import ifcopenshell
import ifcopenshell.geom
import numpy as np

from structura.geometry import (
    CoordinateSpace,
    GeometryAnalysis,
    GeometryEngine,
    GeometryMesh,
)
from structura.geometry.extractor import GeometryExtractor, ShapeData


def _mesh_by_class(analysis: GeometryAnalysis, ifc_class: str) -> GeometryMesh:
    """Return the first mesh of an IFC class from a geometry analysis."""
    return next(mesh for mesh in analysis.meshes if mesh.ifc_class == ifc_class)


def test_extracts_supported_meshes_metadata_and_statistics(geometry_ifc_path: Path) -> None:
    """All supported represented products retain mesh and IFC metadata."""
    analysis = GeometryEngine().extract(geometry_ifc_path)

    assert analysis.coordinate_space is CoordinateSpace.WORLD
    assert analysis.length_unit == "METRE"
    assert analysis.source_length_unit == "METRE"
    assert analysis.source_unit_scale_to_metre == 1.0
    assert analysis.statistics.candidate_elements == 7
    assert analysis.statistics.extracted_elements == 6
    assert analysis.statistics.elements_without_geometry == 1
    assert analysis.statistics.failed_elements == 0
    assert analysis.statistics.total_vertices == 48
    assert analysis.statistics.total_triangles == 72
    assert analysis.statistics.by_ifc_class["IfcWall"].candidates == 2
    assert analysis.statistics.by_ifc_class["IfcWall"].extracted == 1
    assert {mesh.ifc_class for mesh in analysis.meshes} == {
        "IfcWall",
        "IfcDoor",
        "IfcWindow",
        "IfcBeam",
        "IfcColumn",
        "IfcSlab",
    }

    wall = _mesh_by_class(analysis, "IfcWall")
    assert wall.global_id
    assert wall.name == "Geometry Wall"
    assert wall.predefined_type == "SOLIDWALL"
    assert wall.storey is not None
    assert wall.storey.name == "Geometry Storey"
    assert wall.vertices.shape == (8, 3)
    assert wall.vertices.dtype == np.float64
    assert wall.faces.shape == (12, 3)
    assert wall.faces.dtype == np.int64
    assert wall.local_to_world.shape == (4, 4)
    assert analysis.issues[0].kind.value == "no_geometry"
    assert analysis.issues[0].name == "Wall Without Geometry"


def test_local_and_world_coordinates_use_the_ifc_placement(geometry_ifc_path: Path) -> None:
    """World coordinates equal the local vertices transformed by the IFC placement."""
    engine = GeometryEngine()
    local = engine.extract(geometry_ifc_path, coordinate_space=CoordinateSpace.LOCAL)
    world = engine.extract(geometry_ifc_path, coordinate_space=CoordinateSpace.WORLD)
    local_wall = _mesh_by_class(local, "IfcWall")
    world_wall = _mesh_by_class(world, "IfcWall")

    transformed = (
        local_wall.local_to_world[:3, :3] @ local_wall.vertices.T
    ).T + local_wall.local_to_world[:3, 3]

    np.testing.assert_allclose(world_wall.vertices, transformed, atol=1e-9)
    np.testing.assert_allclose(local_wall.vertices.min(axis=0), (0.0, 0.0, 0.0), atol=1e-9)
    np.testing.assert_allclose(local_wall.vertices.max(axis=0), (2.0, 0.2, 3.0), atol=1e-9)
    np.testing.assert_allclose(world_wall.vertices.min(axis=0), (9.8, 20.0, 30.0), atol=1e-9)
    np.testing.assert_allclose(world_wall.vertices.max(axis=0), (10.0, 22.0, 33.0), atol=1e-9)


def test_normalizes_metres_and_millimetres_to_identical_si_geometry(
    geometry_ifc_path: Path,
    millimetre_geometry_ifc_path: Path,
) -> None:
    """IfcOpenShell output is normalized to metres regardless of project units."""
    engine = GeometryEngine()
    metres = engine.extract(geometry_ifc_path)
    millimetres = engine.extract(millimetre_geometry_ifc_path)
    metres_wall = _mesh_by_class(metres, "IfcWall")
    millimetres_wall = _mesh_by_class(millimetres, "IfcWall")

    assert millimetres.source_length_unit == "MILLIMETRE"
    assert millimetres.source_unit_scale_to_metre == 0.001
    assert millimetres.length_unit == "METRE"
    np.testing.assert_allclose(millimetres_wall.vertices, metres_wall.vertices, atol=1e-9)
    np.testing.assert_allclose(
        millimetres_wall.local_to_world,
        metres_wall.local_to_world,
        atol=1e-9,
    )


def test_isolates_individual_geometry_failures(geometry_ifc_path: Path) -> None:
    """A failed element does not prevent extraction of the remaining products."""

    def shape_factory(
        settings: ifcopenshell.geom.settings,
        entity: ifcopenshell.entity_instance,
    ) -> ShapeData:
        if entity.is_a("IfcDoor"):
            raise RuntimeError("simulated tessellation failure")
        return ifcopenshell.geom.create_shape(settings, entity)

    extractor = GeometryExtractor(shape_factory=shape_factory)
    analysis = GeometryEngine(extractor=extractor).extract(geometry_ifc_path)

    assert analysis.statistics.extracted_elements == 5
    assert analysis.statistics.elements_without_geometry == 1
    assert analysis.statistics.failed_elements == 1
    assert {mesh.ifc_class for mesh in analysis.meshes}.isdisjoint({"IfcDoor"})
    failure = next(issue for issue in analysis.issues if issue.kind.value == "extraction_failed")
    assert failure.ifc_class == "IfcDoor"
    assert "simulated tessellation failure" in failure.message


def test_incomplete_surface_styles_fall_back_without_losing_geometry(
    geometry_ifc_path: Path,
) -> None:
    """Optional render styles cannot turn valid tessellation into a geometry failure."""

    def shape_factory(
        settings: ifcopenshell.geom.settings,
        entity: ifcopenshell.entity_instance,
    ) -> ShapeData:
        shape = ifcopenshell.geom.create_shape(settings, entity)
        broken_geometry = SimpleNamespace(
            verts=shape.geometry.verts,
            faces=shape.geometry.faces,
            materials=(object(),),
            material_ids=(0,) * (len(shape.geometry.faces) // 3),
        )
        return SimpleNamespace(
            geometry=broken_geometry,
            transformation=shape.transformation,
        )

    analysis = GeometryEngine(extractor=GeometryExtractor(shape_factory=shape_factory)).extract(
        geometry_ifc_path
    )

    assert analysis.statistics.extracted_elements == 6
    assert analysis.statistics.failed_elements == 0
    assert all(mesh.materials == () for mesh in analysis.meshes)
    assert all(set(mesh.face_material_indices) == {-1} for mesh in analysis.meshes)
    assert all("diffuse material colour" in (mesh.material_issue or "") for mesh in analysis.meshes)


def test_exports_geometry_as_json(geometry_ifc_path: Path, tmp_path: Path) -> None:
    """Geometry arrays and metadata are serialized into a JSON report."""
    engine = GeometryEngine()
    analysis = engine.extract(geometry_ifc_path, coordinate_space=CoordinateSpace.LOCAL)
    output_path = tmp_path / "reports" / "geometry.json"

    exported_path = engine.export_json(analysis, output_path)
    payload = json.loads(exported_path.read_text(encoding="utf-8"))

    assert exported_path == output_path
    assert payload["coordinate_space"] == "local"
    assert payload["length_unit"] == "METRE"
    assert len(payload["meshes"]) == 6
    assert len(payload["meshes"][0]["vertices"]) == 8
    assert len(payload["meshes"][0]["faces"]) == 12


def test_external_buildingsmart_reference_model(external_ifc_path: Path) -> None:
    """The official buildingSMART IFC4 reference model produces valid meshes."""
    analysis = GeometryEngine().extract(external_ifc_path)

    assert analysis.schema == "IFC4"
    assert analysis.source == "Building-Architecture.ifc"
    assert analysis.source_length_unit == "MILLIMETRE"
    assert analysis.statistics.candidate_elements == 7
    assert analysis.statistics.extracted_elements == 7
    assert analysis.statistics.failed_elements == 0
    assert analysis.statistics.total_vertices == 108
    assert analysis.statistics.total_triangles == 185
    assert all(mesh.global_id for mesh in analysis.meshes)
