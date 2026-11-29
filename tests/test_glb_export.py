"""Contract and integration tests for deterministic IFC-to-GLB export."""

from __future__ import annotations

import struct
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
from numpy.typing import NDArray
from pygltflib import GLTF2, Primitive

from structura.bim.exceptions import IFCFileNotFoundError
from structura.geometry import GeometryEngine, GLBExportEngine, GLBExportError
from structura.geometry.models import CoordinateSpace

_GLB_MAGIC = 0x46546C67
_GLB_VERSION = 2
_JSON_CHUNK = 0x4E4F534A
_BIN_CHUNK = 0x004E4942
_FLOAT = 5126
_UNSIGNED_BYTE = 5121
_UNSIGNED_SHORT = 5123
_UNSIGNED_INT = 5125
_COMPONENT_DTYPES: dict[int, np.dtype[object]] = {
    _FLOAT: np.dtype("<f4"),
    _UNSIGNED_BYTE: np.dtype("u1"),
    _UNSIGNED_SHORT: np.dtype("<u2"),
    _UNSIGNED_INT: np.dtype("<u4"),
}
_TYPE_WIDTHS = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}


def _load_glb(path: Path) -> GLTF2:
    """Load a GLB after independently checking its binary envelope."""
    payload = path.read_bytes()
    magic, version, declared_length = struct.unpack_from("<III", payload)
    assert magic == _GLB_MAGIC
    assert version == _GLB_VERSION
    assert declared_length == len(payload)

    json_length, json_kind = struct.unpack_from("<II", payload, 12)
    assert json_kind == _JSON_CHUNK
    assert json_length % 4 == 0
    binary_header_offset = 20 + json_length
    binary_length, binary_kind = struct.unpack_from("<II", payload, binary_header_offset)
    assert binary_kind == _BIN_CHUNK
    assert binary_length % 4 == 0
    assert binary_header_offset + 8 + binary_length == len(payload)

    document = GLTF2().load_binary(str(path))
    assert document.asset.version == "2.0"
    assert document.binary_blob() is not None
    assert len(document.buffers) == 1
    assert document.buffers[0].byteLength <= len(document.binary_blob())
    return document


def _accessor_array(document: GLTF2, accessor_index: int) -> NDArray[np.generic]:
    """Decode one dense accessor, including an optional interleaved byte stride."""
    accessor = document.accessors[accessor_index]
    assert accessor.bufferView is not None
    view = document.bufferViews[accessor.bufferView]
    assert view.buffer == 0
    component_dtype = _COMPONENT_DTYPES[accessor.componentType]
    width = _TYPE_WIDTHS[accessor.type]
    item_size = component_dtype.itemsize * width
    stride = view.byteStride or item_size
    offset = (view.byteOffset or 0) + (accessor.byteOffset or 0)
    blob = document.binary_blob()
    assert blob is not None

    if stride == item_size:
        values = np.frombuffer(
            blob,
            dtype=component_dtype,
            count=accessor.count * width,
            offset=offset,
        )
        return values.reshape((accessor.count, width))

    rows = [
        np.frombuffer(blob, dtype=component_dtype, count=width, offset=offset + row * stride)
        for row in range(accessor.count)
    ]
    return np.stack(rows)


def _structura_metadata(item: object) -> dict[str, object]:
    """Return the namespaced STRUCTURA metadata attached to a glTF object."""
    extras = getattr(item, "extras", None)
    assert isinstance(extras, dict)
    metadata = extras.get("structura")
    assert isinstance(metadata, dict)
    return metadata


def _element_nodes(document: GLTF2) -> dict[str, tuple[int, object]]:
    """Index element nodes by their stable IFC GlobalId metadata."""
    result: dict[str, tuple[int, object]] = {}
    for index, node in enumerate(document.nodes):
        extras = node.extras
        if not isinstance(extras, dict) or not isinstance(extras.get("structura"), dict):
            continue
        metadata = extras["structura"]
        global_id = metadata.get("ifcGlobalId")
        if not isinstance(global_id, str) or metadata.get("ifcClass") == "IfcBuildingStorey":
            continue
        assert global_id not in result
        result[global_id] = (index, node)
    return result


def _primitive_triangles(document: GLTF2, primitive: Primitive) -> NDArray[np.int64]:
    """Return a primitive's triangle indices, handling indexed and array draws."""
    position_index = primitive.attributes.POSITION
    assert position_index is not None
    position_count = document.accessors[position_index].count
    if primitive.indices is None:
        indices = np.arange(position_count, dtype=np.int64)
    else:
        indices = _accessor_array(document, primitive.indices).reshape(-1).astype(np.int64)
    assert indices.size % 3 == 0
    return indices.reshape((-1, 3))


def _triangle_count(document: GLTF2) -> int:
    """Count all exported triangles across all mesh primitives."""
    return sum(
        len(_primitive_triangles(document, primitive))
        for mesh in document.meshes
        for primitive in mesh.primitives
    )


def _assert_normals_and_materials(document: GLTF2) -> None:
    """Validate render normals and PBR material assignments for every primitive."""
    assert document.materials
    for material in document.materials:
        assert material.name
        assert material.pbrMetallicRoughness is not None
        color = material.pbrMetallicRoughness.baseColorFactor
        assert color is not None and len(color) == 4
        assert all(np.isfinite(color_component) for color_component in color)
        assert all(0.0 <= color_component <= 1.0 for color_component in color)
        assert _structura_metadata(material)

    for mesh in document.meshes:
        for primitive in mesh.primitives:
            position_index = primitive.attributes.POSITION
            normal_index = primitive.attributes.NORMAL
            assert position_index is not None
            assert normal_index is not None
            assert primitive.material is not None
            assert 0 <= primitive.material < len(document.materials)

            positions = _accessor_array(document, position_index).astype(np.float64)
            normals = _accessor_array(document, normal_index).astype(np.float64)
            assert positions.shape == normals.shape
            np.testing.assert_allclose(np.linalg.norm(normals, axis=1), 1.0, atol=1.0e-6)

            triangles = _primitive_triangles(document, primitive)
            edges_a = positions[triangles[:, 1]] - positions[triangles[:, 0]]
            edges_b = positions[triangles[:, 2]] - positions[triangles[:, 0]]
            face_normals = np.cross(edges_a, edges_b)
            magnitudes = np.linalg.norm(face_normals, axis=1)
            non_degenerate = magnitudes > 1.0e-12
            face_normals[non_degenerate] /= magnitudes[non_degenerate, None]
            corner_normals = normals[triangles[:, 0]]
            alignment = np.einsum("ij,ij->i", face_normals, corner_normals)
            assert np.all(alignment[non_degenerate] > 1.0 - 1.0e-6)


def test_export_is_a_valid_deterministic_glb_round_trip(
    geometry_ifc_path: Path,
    tmp_path: Path,
) -> None:
    """Equivalent exports have identical bytes and survive a GLB parse round-trip."""
    first_path = tmp_path / "first.glb"
    second_path = tmp_path / "second.glb"
    engine = GLBExportEngine()

    first_report = engine.export(geometry_ifc_path, first_path)
    second_report = engine.export(geometry_ifc_path, second_path)
    document = _load_glb(first_path)

    assert first_path.read_bytes() == second_path.read_bytes()
    assert first_report.output_path == first_path
    assert second_report.output_path == second_path
    assert first_report.statistics.exported_elements == 6
    assert first_report.statistics.total_triangles == 72
    assert len(document.scenes) == 1
    assert document.scene == 0
    assert len(document.scenes[0].nodes) == 1
    assert _triangle_count(document) == 72


def test_global_ids_have_a_stable_one_to_one_node_mapping(
    geometry_ifc_path: Path,
    tmp_path: Path,
) -> None:
    """Every exported IFC product is addressable by exactly one GlobalId node."""
    geometry = GeometryEngine().extract(geometry_ifc_path)
    output = tmp_path / "mapping.glb"

    report = GLBExportEngine().export(geometry_ifc_path, output)
    document = _load_glb(output)
    nodes_by_global_id = _element_nodes(document)
    expected_global_ids = {mesh.global_id for mesh in geometry.meshes}

    assert set(nodes_by_global_id) == expected_global_ids
    assert set(report.node_by_global_id) == expected_global_ids
    for mesh in geometry.meshes:
        node_index, node = nodes_by_global_id[mesh.global_id]
        metadata = _structura_metadata(node)
        assert report.node_by_global_id[mesh.global_id] == node_index
        assert node.name == mesh.global_id
        assert node.mesh is not None
        assert metadata["ifcGlobalId"] == mesh.global_id
        assert metadata["ifcClass"] == mesh.ifc_class
        assert metadata["name"] == mesh.name
        assert metadata["predefinedType"] == mesh.predefined_type


def test_coordinates_are_recentered_and_rotated_from_z_up_to_y_up(
    geometry_ifc_path: Path,
    tmp_path: Path,
) -> None:
    """GLB positions reconstruct IFC world positions through recorded export metadata."""
    geometry = GeometryEngine().extract(geometry_ifc_path)
    output = tmp_path / "coordinates.glb"
    GLBExportEngine().export(geometry_ifc_path, output)
    document = _load_glb(output)
    nodes_by_global_id = _element_nodes(document)

    scene_index = document.scene if document.scene is not None else 0
    root_index = document.scenes[scene_index].nodes[0]
    root_metadata = _structura_metadata(document.nodes[root_index])
    origin = np.asarray(root_metadata["ifcOriginMetres"], dtype=np.float64)
    ifc_to_gltf = np.asarray(root_metadata["ifcToGltfMatrix"], dtype=np.float64)
    np.testing.assert_allclose(
        ifc_to_gltf,
        ((1.0, 0.0, 0.0), (0.0, 0.0, 1.0), (0.0, -1.0, 0.0)),
    )
    assert np.linalg.det(ifc_to_gltf) == pytest.approx(1.0)

    all_vertices = np.vstack([mesh.vertices for mesh in geometry.meshes])
    expected_origin = (all_vertices.min(axis=0) + all_vertices.max(axis=0)) / 2.0
    np.testing.assert_allclose(origin, expected_origin, atol=1.0e-12)

    for source_mesh in geometry.meshes:
        _, node = nodes_by_global_id[source_mesh.global_id]
        exported_mesh = document.meshes[node.mesh]
        exported_positions = np.vstack(
            [
                _accessor_array(document, primitive.attributes.POSITION)
                for primitive in exported_mesh.primitives
            ]
        ).astype(np.float64)
        reconstructed = exported_positions @ ifc_to_gltf + origin
        expected = np.unique(np.round(source_mesh.vertices, decimals=7), axis=0)
        actual = np.unique(np.round(reconstructed, decimals=7), axis=0)
        np.testing.assert_allclose(actual, expected, atol=2.0e-6)


def test_normals_pbr_materials_and_storey_metadata_are_preserved(
    geometry_ifc_path: Path,
    tmp_path: Path,
) -> None:
    """Renderable data remains joined to element and building-storey metadata."""
    geometry = GeometryEngine().extract(geometry_ifc_path)
    output = tmp_path / "renderable.glb"
    GLBExportEngine().export(geometry_ifc_path, output)
    document = _load_glb(output)

    _assert_normals_and_materials(document)
    window_material = next(
        material for material in document.materials if material.name == "IfcWindow"
    )
    assert window_material.pbrMetallicRoughness is not None
    assert window_material.pbrMetallicRoughness.baseColorFactor == pytest.approx(
        [0.75, 0.8, 0.75, 0.7]
    )
    assert window_material.alphaMode == "BLEND"
    element_nodes = _element_nodes(document)
    storey = next(mesh.storey for mesh in geometry.meshes if mesh.storey is not None)
    assert storey is not None
    storey_nodes = [
        node
        for node in document.nodes
        if isinstance(node.extras, dict)
        and isinstance(node.extras.get("structura"), dict)
        and node.extras["structura"].get("ifcClass") == "IfcBuildingStorey"
    ]
    assert len(storey_nodes) == 1
    storey_metadata = _structura_metadata(storey_nodes[0])
    assert storey_metadata["ifcGlobalId"] == storey.global_id
    assert storey_metadata["name"] == storey.name

    for source_mesh in geometry.meshes:
        element_metadata = _structura_metadata(element_nodes[source_mesh.global_id][1])
        assert element_metadata["storey"] == {
            "ifcGlobalId": storey.global_id,
            "name": storey.name,
        }


def test_export_rejects_non_glb_outputs_and_propagates_input_errors(
    geometry_ifc_path: Path,
    tmp_path: Path,
) -> None:
    """Expected path failures use stable domain exceptions and leave no output behind."""
    engine = GLBExportEngine()
    wrong_extension = tmp_path / "model.gltf"

    with pytest.raises(GLBExportError, match=r"\.glb"):
        engine.export(geometry_ifc_path, wrong_extension)
    assert not wrong_extension.exists()

    missing_input = tmp_path / "missing.ifc"
    output = tmp_path / "missing.glb"
    with pytest.raises(IFCFileNotFoundError):
        engine.export(missing_input, output)
    assert not output.exists()


def test_export_analysis_rejects_local_or_empty_geometry(
    geometry_ifc_path: Path,
    sample_ifc_path: Path,
    tmp_path: Path,
) -> None:
    """The builder rejects coordinate ambiguity and IFC files without renderable geometry."""
    engine = GLBExportEngine()
    local = GeometryEngine().extract(
        geometry_ifc_path,
        coordinate_space=CoordinateSpace.LOCAL,
    )

    with pytest.raises(GLBExportError, match="world-coordinate"):
        engine.export_analysis(local, tmp_path / "local.glb")
    with pytest.raises(GLBExportError, match="No supported IFC geometry"):
        engine.export(sample_ifc_path, tmp_path / "empty.glb")

    assert not (tmp_path / "local.glb").exists()
    assert not (tmp_path / "empty.glb").exists()


def test_export_report_is_json_serializable(
    geometry_ifc_path: Path,
    tmp_path: Path,
) -> None:
    """Artifact lineage and counts have a stable serialization contract."""
    report = GLBExportEngine().export(geometry_ifc_path, tmp_path / "report.glb")

    payload = report.to_dict()
    assert payload["source"] == "geometry-metres.ifc"
    assert payload["byte_size"] == report.output_path.stat().st_size
    assert payload["ifc_origin_metres"] == list(report.ifc_origin_metres)
    assert payload["node_by_global_id"] == report.node_by_global_id
    assert payload["statistics"] == report.statistics.to_dict()


def test_export_rejects_degenerate_or_float32_collapsed_triangles(
    geometry_ifc_path: Path,
    tmp_path: Path,
) -> None:
    """The exporter never emits zero NORMAL vectors forbidden by glTF 2.0."""
    analysis = GeometryEngine().extract(geometry_ifc_path)
    source_mesh = analysis.meshes[0]
    vertices = source_mesh.vertices.copy()
    first_face = source_mesh.faces[0]
    vertices[first_face[1]] = vertices[first_face[0]]
    degenerate = replace(source_mesh, vertices=vertices)
    degenerate_analysis = replace(analysis, meshes=(degenerate,))

    with pytest.raises(GLBExportError, match="zero-area GLB triangles"):
        GLBExportEngine().export_analysis(degenerate_analysis, tmp_path / "degenerate.glb")

    distant_mesh = analysis.meshes[1]
    distant_vertices = distant_mesh.vertices.copy() + 1.0e12
    distant = replace(distant_mesh, vertices=distant_vertices)
    distant_analysis = replace(analysis, meshes=(source_mesh, distant))
    with pytest.raises(GLBExportError, match="zero-area GLB triangles"):
        GLBExportEngine().export_analysis(distant_analysis, tmp_path / "distant.glb")

    assert not (tmp_path / "degenerate.glb").exists()
    assert not (tmp_path / "distant.glb").exists()


def test_export_rejects_duplicate_global_ids(
    geometry_ifc_path: Path,
    tmp_path: Path,
) -> None:
    """Ambiguous IFC identity cannot silently overwrite the stable node mapping."""
    analysis = GeometryEngine().extract(geometry_ifc_path)
    first, second = analysis.meshes[:2]
    duplicate = replace(second, global_id=first.global_id)

    with pytest.raises(GLBExportError, match="GlobalIds must be unique"):
        GLBExportEngine().export_analysis(
            replace(analysis, meshes=(first, duplicate)),
            tmp_path / "duplicate.glb",
        )


def test_external_buildingsmart_model_exports_with_complete_metadata(
    external_ifc_path: Path,
    tmp_path: Path,
) -> None:
    """The pinned buildingSMART model validates the exporter on reference IFC geometry."""
    geometry = GeometryEngine().extract(external_ifc_path)
    output = tmp_path / "Building-Architecture.glb"

    report = GLBExportEngine().export(external_ifc_path, output)
    document = _load_glb(output)
    nodes_by_global_id = _element_nodes(document)

    assert report.statistics.exported_elements == 7
    assert report.statistics.total_triangles == 185
    assert _triangle_count(document) == 185
    assert set(nodes_by_global_id) == {mesh.global_id for mesh in geometry.meshes}
    assert all(_structura_metadata(node)["storey"] for _, node in nodes_by_global_id.values())
    unassigned = [
        _structura_metadata(node)["storey"]
        for _, node in nodes_by_global_id.values()
        if _structura_metadata(node)["storey"].get("assigned") is False
    ]
    assert len(unassigned) == 2
    _assert_normals_and_materials(document)
