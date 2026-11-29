"""Deterministic glTF 2.0 binary document construction."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Final

import numpy as np
from pygltflib import (
    ARRAY_BUFFER,
    ELEMENT_ARRAY_BUFFER,
    FLOAT,
    GLTF2,
    SCALAR,
    UNSIGNED_INT,
    VEC3,
    Accessor,
    Asset,
    Attributes,
    Buffer,
    BufferView,
    Material,
    Mesh,
    Node,
    PbrMetallicRoughness,
    Primitive,
    Scene,
)

from structura.geometry.glb_models import GLBExportStatistics
from structura.geometry.models import GeometryAnalysis, GeometryMaterial, GeometryMesh

IFC_TO_GLTF: Final[np.ndarray] = np.asarray(
    ((1.0, 0.0, 0.0), (0.0, 0.0, 1.0), (0.0, -1.0, 0.0)),
    dtype=np.float64,
)
_FALLBACK_MATERIAL_KEY: Final[tuple[object, ...]] = ("fallback_unstyled",)


@dataclass(frozen=True, slots=True)
class GLBBuildResult:
    """In-memory GLB document plus its stable artifact metadata."""

    document: GLTF2
    binary_blob: bytes
    ifc_origin_metres: tuple[float, float, float]
    node_by_global_id: dict[str, int]
    statistics: GLBExportStatistics


@dataclass(slots=True)
class _BinaryStore:
    """Append aligned typed arrays and their glTF accessors to one buffer."""

    data: bytearray = field(default_factory=bytearray)
    views: list[BufferView] = field(default_factory=list)
    accessors: list[Accessor] = field(default_factory=list)

    def append(
        self,
        values: np.ndarray,
        *,
        component_type: int,
        accessor_type: str,
        target: int,
        minimum: list[float] | None = None,
        maximum: list[float] | None = None,
    ) -> int:
        """Append a dense array and return its accessor index."""
        while len(self.data) % 4:
            self.data.append(0)
        contiguous = np.ascontiguousarray(values)
        offset = len(self.data)
        payload = contiguous.tobytes(order="C")
        self.data.extend(payload)
        view_index = len(self.views)
        self.views.append(
            BufferView(
                buffer=0,
                byteOffset=offset,
                byteLength=len(payload),
                target=target,
            )
        )
        count = len(contiguous) if contiguous.ndim > 0 else 1
        accessor_index = len(self.accessors)
        self.accessors.append(
            Accessor(
                bufferView=view_index,
                byteOffset=0,
                componentType=component_type,
                count=count,
                type=accessor_type,
                min=minimum or [],
                max=maximum or [],
            )
        )
        return accessor_index

    def finish(self) -> bytes:
        """Pad the binary payload to the four-byte GLB alignment boundary."""
        while len(self.data) % 4:
            self.data.append(0)
        return bytes(self.data)


class GLBBuilder:
    """Build a deterministic, metadata-rich GLB from normalized world geometry."""

    def build(self, analysis: GeometryAnalysis) -> GLBBuildResult:
        """Construct a glTF document without writing to the filesystem."""
        ordered_meshes = tuple(
            sorted(analysis.meshes, key=lambda mesh: (mesh.global_id, mesh.entity_id))
        )
        if not ordered_meshes:
            raise ValueError("No supported IFC geometry was extracted")
        global_ids = [mesh.global_id for mesh in ordered_meshes]
        if len(set(global_ids)) != len(global_ids):
            raise ValueError("IFC GlobalIds must be unique for stable GLB node mapping")
        origin = self._origin(ordered_meshes)
        binary_store = _BinaryStore()
        materials, material_indices = self._materials(ordered_meshes)
        gltf_meshes: list[Mesh] = []
        for mesh in ordered_meshes:
            gltf_meshes.append(
                self._mesh(
                    mesh,
                    origin=origin,
                    material_indices=material_indices,
                    binary_store=binary_store,
                )
            )

        nodes, node_mapping = self._nodes(ordered_meshes)
        binary_blob = binary_store.finish()
        root_metadata = {
            "schemaVersion": "1.0",
            "source": analysis.source,
            "sourceSchema": analysis.schema,
            "sourceCoordinateSpace": "IFC world, right-handed, Z-up",
            "targetCoordinateSpace": "glTF, right-handed, Y-up",
            "lengthUnit": "metre",
            "ifcOriginMetres": origin.tolist(),
            "ifcToGltfMatrix": IFC_TO_GLTF.tolist(),
        }
        nodes[0].extras = {"structura": root_metadata}
        document = GLTF2(
            asset=Asset(version="2.0", generator="STRUCTURA AI"),
            scene=0,
            scenes=[Scene(name="STRUCTURA AI", nodes=[0])],
            nodes=nodes,
            meshes=gltf_meshes,
            materials=materials,
            accessors=binary_store.accessors,
            bufferViews=binary_store.views,
            buffers=[Buffer(byteLength=len(binary_blob))],
            extras={
                "structura": {
                    "schemaVersion": "1.0",
                    "ifcGuidToNode": dict(node_mapping),
                }
            },
        )
        document.set_binary_blob(binary_blob)
        storeys = {mesh.storey.global_id for mesh in ordered_meshes if mesh.storey is not None}
        statistics = GLBExportStatistics(
            exported_elements=len(ordered_meshes),
            skipped_elements=len(analysis.issues),
            total_triangles=sum(len(mesh.faces) for mesh in ordered_meshes),
            encoded_vertices=sum(len(mesh.faces) * 3 for mesh in ordered_meshes),
            materials=len(materials),
            storeys=len(storeys),
        )
        return GLBBuildResult(
            document=document,
            binary_blob=binary_blob,
            ifc_origin_metres=tuple(float(value) for value in origin),
            node_by_global_id=node_mapping,
            statistics=statistics,
        )

    @staticmethod
    def _origin(meshes: tuple[GeometryMesh, ...]) -> np.ndarray:
        """Return the world AABB centre used to protect float32 precision."""
        if not meshes:
            return np.zeros(3, dtype=np.float64)
        minimum = np.minimum.reduce([mesh.vertices.min(axis=0) for mesh in meshes])
        maximum = np.maximum.reduce([mesh.vertices.max(axis=0) for mesh in meshes])
        return (minimum + maximum) * 0.5

    def _materials(
        self,
        meshes: tuple[GeometryMesh, ...],
    ) -> tuple[list[Material], dict[tuple[object, ...], int]]:
        """Create deterministic glTF PBR materials and a source-style lookup."""
        source_materials: dict[tuple[object, ...], GeometryMaterial] = {}
        needs_fallback = False
        for mesh in meshes:
            for material in mesh.materials:
                source_materials.setdefault(self._material_key(material), material)
            needs_fallback = (
                needs_fallback
                or not mesh.face_material_indices
                or any(index == -1 for index in mesh.face_material_indices)
            )

        result: list[Material] = []
        indices: dict[tuple[object, ...], int] = {}
        for key in sorted(source_materials, key=repr):
            source = source_materials[key]
            indices[key] = len(result)
            result.append(self._gltf_material(source))
        if needs_fallback:
            indices[_FALLBACK_MATERIAL_KEY] = len(result)
            result.append(
                Material(
                    name="STRUCTURA Unstyled",
                    pbrMetallicRoughness=PbrMetallicRoughness(
                        baseColorFactor=[0.8, 0.8, 0.8, 1.0],
                        metallicFactor=0.0,
                        roughnessFactor=1.0,
                    ),
                    extras={"structura": {"source": "fallback_unstyled"}},
                )
            )
        return result, indices

    @staticmethod
    def _material_key(material: GeometryMaterial) -> tuple[object, ...]:
        """Return a stable key for equivalent surface styles."""
        return (
            "ifc_surface_style",
            material.source_style_id,
            material.name,
            *material.base_color_rgba,
        )

    @staticmethod
    def _gltf_material(material: GeometryMaterial) -> Material:
        """Map an IFC surface style to metallic-roughness PBR defaults."""
        alpha = material.base_color_rgba[3]
        style_label = material.name or (
            f"IFC surface style {material.source_style_id}"
            if material.source_style_id is not None
            else "IFC surface style"
        )
        return Material(
            name=style_label,
            pbrMetallicRoughness=PbrMetallicRoughness(
                baseColorFactor=list(material.base_color_rgba),
                metallicFactor=0.0,
                roughnessFactor=1.0,
            ),
            alphaMode="BLEND" if alpha < 1.0 else "OPAQUE",
            doubleSided=False,
            extras={
                "structura": {
                    "source": "ifcopenshell_surface_style",
                    "sourceStyleId": material.source_style_id,
                    "sourceName": material.name,
                }
            },
        )

    def _mesh(
        self,
        mesh: GeometryMesh,
        *,
        origin: np.ndarray,
        material_indices: dict[tuple[object, ...], int],
        binary_store: _BinaryStore,
    ) -> Mesh:
        """Encode one IFC element as material-partitioned triangle primitives."""
        converted_vertices = ((mesh.vertices - origin) @ IFC_TO_GLTF.T).astype(np.float32)
        if not np.isfinite(converted_vertices).all():
            raise ValueError(f"{mesh.global_id} exceeds finite float32 GLB coordinates")
        face_materials = mesh.face_material_indices or (-1,) * len(mesh.faces)
        if len(face_materials) != len(mesh.faces):
            raise ValueError(f"{mesh.global_id} has an invalid face material index count")
        if any(index < -1 or index >= len(mesh.materials) for index in face_materials):
            raise ValueError(f"{mesh.global_id} has an out-of-range face material index")
        primitives: list[Primitive] = []
        for local_material_index in sorted(set(face_materials)):
            face_indices = np.asarray(
                [
                    index
                    for index, value in enumerate(face_materials)
                    if value == local_material_index
                ],
                dtype=np.int64,
            )
            triangles = converted_vertices[mesh.faces[face_indices]]
            positions = triangles.reshape((-1, 3)).astype(np.float32, copy=False)
            normals = self._flat_normals(triangles, global_id=mesh.global_id)
            indices = np.arange(len(positions), dtype=np.uint32)
            position_accessor = binary_store.append(
                positions,
                component_type=FLOAT,
                accessor_type=VEC3,
                target=ARRAY_BUFFER,
                minimum=[float(value) for value in positions.min(axis=0)],
                maximum=[float(value) for value in positions.max(axis=0)],
            )
            normal_accessor = binary_store.append(
                normals,
                component_type=FLOAT,
                accessor_type=VEC3,
                target=ARRAY_BUFFER,
            )
            index_accessor = binary_store.append(
                indices,
                component_type=UNSIGNED_INT,
                accessor_type=SCALAR,
                target=ELEMENT_ARRAY_BUFFER,
                minimum=[0.0],
                maximum=[float(indices[-1])],
            )
            material_index = (
                material_indices[_FALLBACK_MATERIAL_KEY]
                if local_material_index == -1
                else material_indices[self._material_key(mesh.materials[local_material_index])]
            )
            primitives.append(
                Primitive(
                    attributes=Attributes(POSITION=position_accessor, NORMAL=normal_accessor),
                    indices=index_accessor,
                    material=material_index,
                )
            )
        return Mesh(
            name=mesh.global_id,
            primitives=primitives,
            extras={"structura": {"ifcGlobalId": mesh.global_id}},
        )

    @staticmethod
    def _flat_normals(triangles: np.ndarray, *, global_id: str) -> np.ndarray:
        """Return one face-aligned unit normal for each encoded triangle corner."""
        cross_products = np.cross(
            triangles[:, 1] - triangles[:, 0],
            triangles[:, 2] - triangles[:, 0],
        ).astype(np.float64)
        lengths = np.linalg.norm(cross_products, axis=1)
        invalid_faces = np.flatnonzero(~np.isfinite(lengths) | (lengths <= 0.0))
        if invalid_faces.size:
            face_list = ", ".join(str(int(index)) for index in invalid_faces[:10])
            suffix = "..." if invalid_faces.size > 10 else ""
            raise ValueError(
                f"{global_id} has zero-area GLB triangles after float32 conversion "
                f"at local primitive faces {face_list}{suffix}"
            )
        normals = cross_products / lengths[:, np.newaxis]
        return np.repeat(normals.astype(np.float32), 3, axis=0)

    @staticmethod
    def _nodes(
        meshes: tuple[GeometryMesh, ...],
    ) -> tuple[list[Node], dict[str, int]]:
        """Create root, storey, and element nodes in deterministic order."""
        nodes = [Node(name="STRUCTURA AI")]
        node_mapping: dict[str, int] = {}
        grouped: dict[str | None, list[tuple[int, GeometryMesh]]] = {}
        for mesh_index, mesh in enumerate(meshes):
            storey_id = mesh.storey.global_id if mesh.storey is not None else None
            grouped.setdefault(storey_id, []).append((mesh_index, mesh))

        storey_order = sorted(key for key in grouped if key is not None)
        if None in grouped:
            storey_order.append(None)
        root_children: list[int] = []
        for storey_id in storey_order:
            members = grouped[storey_id]
            storey = members[0][1].storey
            group_index = len(nodes)
            root_children.append(group_index)
            if storey is None:
                group_name = "Unassigned storey"
                group_metadata: dict[str, object] = {"ifcClass": "UnassignedStorey"}
            else:
                group_name = storey.name or storey.global_id
                group_metadata = {
                    "ifcClass": "IfcBuildingStorey",
                    "ifcGlobalId": storey.global_id,
                    "name": storey.name,
                }
            nodes.append(
                Node(
                    name=group_name,
                    children=[],
                    extras={"structura": group_metadata},
                )
            )
            for mesh_index, mesh in members:
                node_index = len(nodes)
                node_mapping[mesh.global_id] = node_index
                storey_metadata = (
                    {
                        "ifcGlobalId": mesh.storey.global_id,
                        "name": mesh.storey.name,
                    }
                    if mesh.storey is not None
                    else {"assigned": False}
                )
                nodes.append(
                    Node(
                        name=mesh.global_id,
                        mesh=mesh_index,
                        extras={
                            "structura": {
                                "entityId": mesh.entity_id,
                                "ifcGlobalId": mesh.global_id,
                                "ifcClass": mesh.ifc_class,
                                "name": mesh.name,
                                "predefinedType": mesh.predefined_type,
                                "storey": storey_metadata,
                                "materialIssue": mesh.material_issue,
                            }
                        },
                    )
                )
                nodes[group_index].children.append(node_index)
        nodes[0].children = root_children
        return nodes, node_mapping
