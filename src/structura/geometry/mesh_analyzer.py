"""Vectorized numerical and topological analysis for triangular meshes."""

from dataclasses import dataclass
from math import fsum

import numpy as np

from structura.geometry.exceptions import MeshValidationError
from structura.geometry.mesh_models import (
    AxisAlignedBoundingBox,
    ConnectedComponentReport,
    MeshQualityMetrics,
    MeshTolerance,
    VolumeReliabilityIssue,
)
from structura.geometry.models import FloatArray, IntegerArray


@dataclass(frozen=True, slots=True)
class _Topology:
    """Internal edge incidence data in deterministic lexicographic order."""

    active_face_indices: IntegerArray
    unique_edges: IntegerArray
    edge_faces: tuple[tuple[int, ...], ...]
    edge_counts: IntegerArray
    boundary_edges: IntegerArray
    non_manifold_edges: IntegerArray
    inconsistent_winding_edges: IntegerArray
    non_manifold_vertices: tuple[int, ...]
    face_components: tuple[tuple[int, ...], ...]
    component_edge_indices: tuple[tuple[int, ...], ...]


class _DisjointSet:
    """Small deterministic union-find implementation for face connectivity."""

    def __init__(self, size: int) -> None:
        self._parent = list(range(size))

    def find(self, item: int) -> int:
        """Return the canonical root while applying path compression."""
        parent = self._parent[item]
        while parent != self._parent[parent]:
            parent = self._parent[parent]
        while item != parent:
            next_item = self._parent[item]
            self._parent[item] = parent
            item = next_item
        return parent

    def union(self, first: int, second: int) -> None:
        """Join two sets, retaining the smaller root for determinism."""
        first_root = self.find(first)
        second_root = self.find(second)
        if first_root == second_root:
            return
        smaller, larger = sorted((first_root, second_root))
        self._parent[larger] = smaller


class MeshAnalyzer:
    """Analyze mesh geometry and topology without modifying or repairing it."""

    def __init__(self, tolerance: MeshTolerance | None = None) -> None:
        self.tolerance = tolerance or MeshTolerance()

    def analyze(self, vertices: np.ndarray, faces: np.ndarray) -> MeshQualityMetrics:
        """Calculate deterministic SI metrics for indexed triangular arrays.

        Triangle areas use ``0.5 * ||(b-a) x (c-a)||``. Signed volume uses
        ``sum(dot(a-r, (b-r) x (c-r))) / 6`` per connected component, where
        the component vertex centroid ``r`` improves translation stability.
        """
        mesh_vertices, mesh_faces = self._validated_arrays(vertices, faces)
        minimum = mesh_vertices.min(axis=0)
        maximum = mesh_vertices.max(axis=0)
        dimensions = maximum - minimum
        vertex_centroid = mesh_vertices.mean(axis=0)
        triangles = mesh_vertices[mesh_faces]
        first_edges = triangles[:, 1] - triangles[:, 0]
        second_edges = triangles[:, 2] - triangles[:, 0]
        third_edges = triangles[:, 2] - triangles[:, 1]
        cross_products = np.cross(first_edges, second_edges)
        double_areas = np.linalg.norm(cross_products, axis=1)
        triangle_areas = double_areas * 0.5
        maximum_edge_lengths = np.maximum.reduce(
            (
                np.linalg.norm(first_edges, axis=1),
                np.linalg.norm(second_edges, axis=1),
                np.linalg.norm(third_edges, axis=1),
            )
        )
        area_epsilons = self.tolerance.area_epsilon(maximum_edge_lengths)
        degenerate_mask = triangle_areas <= area_epsilons
        degenerate_indices = tuple(int(index) for index in np.flatnonzero(degenerate_mask).tolist())
        normals = np.zeros_like(cross_products)
        np.divide(
            cross_products,
            double_areas[:, np.newaxis],
            out=normals,
            where=~degenerate_mask[:, np.newaxis],
        )

        duplicate_groups = self._duplicate_face_groups(mesh_faces)
        topology = self._topology(mesh_faces, degenerate_mask)
        components = self._component_reports(
            mesh_vertices,
            mesh_faces,
            topology,
            duplicate_groups,
            degenerate_indices,
        )
        watertight = bool(
            topology.active_face_indices.size
            and topology.boundary_edges.size == 0
            and topology.non_manifold_edges.size == 0
        )
        winding_consistent = bool(
            topology.active_face_indices.size
            and topology.inconsistent_winding_edges.size == 0
            and topology.non_manifold_edges.size == 0
        )
        signed_volume = float(fsum(component.signed_volume_m3 for component in components))
        component_volumes = [
            component.volume_m3 for component in components if component.volume_m3 is not None
        ]
        component_volume_sum = (
            float(sum(component_volumes))
            if (components and len(component_volumes) == len(components) and not degenerate_indices)
            else None
        )
        volume_issue_set = {
            issue for component in components for issue in component.volume_reliability_issues
        }
        if degenerate_indices:
            volume_issue_set.add(VolumeReliabilityIssue.DEGENERATE_FACES)
        if duplicate_groups:
            volume_issue_set.add(VolumeReliabilityIssue.DUPLICATE_FACES)
        if topology.boundary_edges.size:
            volume_issue_set.add(VolumeReliabilityIssue.OPEN_SHELL)
        if topology.non_manifold_edges.size:
            volume_issue_set.add(VolumeReliabilityIssue.NON_MANIFOLD_EDGES)
        if topology.non_manifold_vertices:
            volume_issue_set.add(VolumeReliabilityIssue.NON_MANIFOLD_VERTICES)
        if topology.inconsistent_winding_edges.size:
            volume_issue_set.add(VolumeReliabilityIssue.INCONSISTENT_WINDING)
        if len(components) > 1:
            volume_issue_set.add(VolumeReliabilityIssue.MULTIPLE_COMPONENTS)
        volume_issues = tuple(
            issue for issue in VolumeReliabilityIssue if issue in volume_issue_set
        )
        volume_reliable = len(components) == 1 and not volume_issues

        for array in (
            minimum,
            maximum,
            dimensions,
            vertex_centroid,
            triangle_areas,
            normals,
            topology.boundary_edges,
            topology.non_manifold_edges,
            topology.inconsistent_winding_edges,
        ):
            array.setflags(write=False)

        return MeshQualityMetrics(
            tolerance=self.tolerance,
            vertex_count=len(mesh_vertices),
            face_count=len(mesh_faces),
            bounding_box=AxisAlignedBoundingBox(
                minimum_m=minimum,
                maximum_m=maximum,
                dimensions_m=dimensions,
            ),
            dimensions_m=dimensions,
            vertex_centroid_m=vertex_centroid,
            triangle_areas_m2=triangle_areas,
            surface_area_m2=float(np.sum(triangle_areas, dtype=np.float64)),
            face_normals=normals,
            degenerate_face_indices=degenerate_indices,
            duplicate_face_groups=duplicate_groups,
            boundary_edges=topology.boundary_edges,
            non_manifold_edges=topology.non_manifold_edges,
            non_manifold_vertex_indices=topology.non_manifold_vertices,
            inconsistent_winding_edges=topology.inconsistent_winding_edges,
            watertight=watertight,
            winding_consistent=winding_consistent,
            connected_components=components,
            signed_volume_m3=signed_volume,
            component_volume_sum_m3=component_volume_sum,
            volume_m3=abs(signed_volume) if volume_reliable else None,
            volume_reliable=volume_reliable,
            volume_reliability_issues=volume_issues,
        )

    @staticmethod
    def _validated_arrays(
        vertices: np.ndarray,
        faces: np.ndarray,
    ) -> tuple[FloatArray, IntegerArray]:
        """Copy and validate array shape, dtype, finiteness, and face indices."""
        vertex_array = np.asarray(vertices)
        face_array = np.asarray(faces)
        if vertex_array.ndim != 2 or vertex_array.shape[1:] != (3,) or len(vertex_array) == 0:
            raise MeshValidationError("Vertices must have non-empty shape (vertex_count, 3)")
        if face_array.ndim != 2 or face_array.shape[1:] != (3,) or len(face_array) == 0:
            raise MeshValidationError("Faces must have non-empty shape (face_count, 3)")
        if not np.issubdtype(face_array.dtype, np.integer):
            raise MeshValidationError("Face indices must use an integer dtype")
        mesh_vertices = np.asarray(vertex_array, dtype=np.float64).copy()
        mesh_faces = np.asarray(face_array, dtype=np.int64).copy()
        if not np.isfinite(mesh_vertices).all():
            raise MeshValidationError("Vertex coordinates must be finite")
        if mesh_faces.min() < 0 or mesh_faces.max() >= len(mesh_vertices):
            raise MeshValidationError("Face contains an out-of-range vertex index")
        return mesh_vertices, mesh_faces

    @staticmethod
    def _duplicate_face_groups(faces: IntegerArray) -> tuple[tuple[int, ...], ...]:
        """Find orientation-independent duplicate index triples."""
        canonical_faces = np.sort(faces, axis=1)
        _, inverse, counts = np.unique(
            canonical_faces,
            axis=0,
            return_inverse=True,
            return_counts=True,
        )
        return tuple(
            tuple(int(index) for index in np.flatnonzero(inverse == group_index).tolist())
            for group_index in np.flatnonzero(counts > 1).tolist()
        )

    def _topology(self, faces: IntegerArray, degenerate_mask: np.ndarray) -> _Topology:
        """Build edge incidence, winding, components, and vertex fan diagnostics."""
        active_face_indices = np.flatnonzero(~degenerate_mask).astype(np.int64, copy=False)
        if active_face_indices.size == 0:
            empty_edges = np.empty((0, 2), dtype=np.int64)
            empty_counts = np.empty(0, dtype=np.int64)
            return _Topology(
                active_face_indices=active_face_indices,
                unique_edges=empty_edges,
                edge_faces=(),
                edge_counts=empty_counts,
                boundary_edges=empty_edges.copy(),
                non_manifold_edges=empty_edges.copy(),
                inconsistent_winding_edges=empty_edges.copy(),
                non_manifold_vertices=(),
                face_components=(),
                component_edge_indices=(),
            )

        active_faces = faces[active_face_indices]
        directed_edges = np.concatenate(
            (
                active_faces[:, (0, 1)],
                active_faces[:, (1, 2)],
                active_faces[:, (2, 0)],
            ),
            axis=0,
        )
        edge_face_indices = np.tile(active_face_indices, 3)
        canonical_edges = np.sort(directed_edges, axis=1)
        unique_edges, inverse, counts = np.unique(
            canonical_edges,
            axis=0,
            return_inverse=True,
            return_counts=True,
        )
        edge_face_lists: list[list[int]] = [[] for _ in range(len(unique_edges))]
        for edge_index, face_index in zip(
            inverse.tolist(), edge_face_indices.tolist(), strict=True
        ):
            edge_face_lists[edge_index].append(face_index)
        edge_faces = tuple(tuple(indices) for indices in edge_face_lists)
        directions = np.where(directed_edges[:, 0] < directed_edges[:, 1], 1, -1)
        direction_sums = np.bincount(inverse, weights=directions, minlength=len(unique_edges))
        inconsistent_mask = (counts == 2) & (direction_sums != 0)
        boundary_edges = unique_edges[counts == 1].copy()
        non_manifold_edges = unique_edges[counts > 2].copy()
        inconsistent_edges = unique_edges[inconsistent_mask].copy()
        face_components = self._face_components(active_face_indices, edge_faces)
        component_edge_indices = self._component_edge_indices(face_components, edge_faces)
        non_manifold_vertices = self._non_manifold_vertices(
            active_faces,
            active_face_indices,
            unique_edges,
            edge_faces,
            counts,
        )
        return _Topology(
            active_face_indices=active_face_indices,
            unique_edges=unique_edges,
            edge_faces=edge_faces,
            edge_counts=counts,
            boundary_edges=boundary_edges,
            non_manifold_edges=non_manifold_edges,
            inconsistent_winding_edges=inconsistent_edges,
            non_manifold_vertices=non_manifold_vertices,
            face_components=face_components,
            component_edge_indices=component_edge_indices,
        )

    @staticmethod
    def _face_components(
        active_face_indices: IntegerArray,
        edge_faces: tuple[tuple[int, ...], ...],
    ) -> tuple[tuple[int, ...], ...]:
        """Return edge-connected face components sorted by first face index."""
        local_index = {
            int(face_index): position
            for position, face_index in enumerate(active_face_indices.tolist())
        }
        disjoint_set = _DisjointSet(len(active_face_indices))
        for incident_faces in edge_faces:
            if len(incident_faces) < 2:
                continue
            first = local_index[incident_faces[0]]
            for face_index in incident_faces[1:]:
                disjoint_set.union(first, local_index[face_index])
        groups: dict[int, list[int]] = {}
        for position, face_index in enumerate(active_face_indices.tolist()):
            root = disjoint_set.find(position)
            groups.setdefault(root, []).append(face_index)
        return tuple(
            tuple(group) for group in sorted(groups.values(), key=lambda indices: indices[0])
        )

    @staticmethod
    def _non_manifold_vertices(
        active_faces: IntegerArray,
        active_face_indices: IntegerArray,
        unique_edges: IntegerArray,
        edge_faces: tuple[tuple[int, ...], ...],
        edge_counts: IntegerArray,
    ) -> tuple[int, ...]:
        """Detect vertices whose incident triangles do not form one disk or half-disk fan."""
        vertex_faces: dict[int, set[int]] = {}
        for face, face_index in zip(
            active_faces.tolist(), active_face_indices.tolist(), strict=True
        ):
            for vertex in face:
                vertex_faces.setdefault(vertex, set()).add(face_index)
        vertex_edges: dict[int, list[int]] = {}
        for edge_index, edge in enumerate(unique_edges.tolist()):
            vertex_edges.setdefault(edge[0], []).append(edge_index)
            vertex_edges.setdefault(edge[1], []).append(edge_index)

        non_manifold: list[int] = []
        for vertex in sorted(vertex_faces):
            incident_faces = sorted(vertex_faces[vertex])
            positions = {face_index: index for index, face_index in enumerate(incident_faces)}
            fan_set = _DisjointSet(len(incident_faces))
            boundary_edge_count = 0
            has_non_manifold_edge = False
            for edge_index in vertex_edges.get(vertex, []):
                if edge_counts[edge_index] == 1:
                    boundary_edge_count += 1
                if edge_counts[edge_index] > 2:
                    has_non_manifold_edge = True
                edge_incident_faces = sorted(set(edge_faces[edge_index]))
                if len(edge_incident_faces) >= 2:
                    first = positions[edge_incident_faces[0]]
                    for face_index in edge_incident_faces[1:]:
                        fan_set.union(first, positions[face_index])
            fan_count = len({fan_set.find(position) for position in range(len(incident_faces))})
            if has_non_manifold_edge or fan_count != 1 or boundary_edge_count not in (0, 2):
                non_manifold.append(vertex)
        return tuple(non_manifold)

    @staticmethod
    def _component_edge_indices(
        face_components: tuple[tuple[int, ...], ...],
        edge_faces: tuple[tuple[int, ...], ...],
    ) -> tuple[tuple[int, ...], ...]:
        """Associate every edge once with its edge-connected face component."""
        face_component = {
            face_index: component_index
            for component_index, face_indices in enumerate(face_components)
            for face_index in face_indices
        }
        component_edges: list[list[int]] = [[] for _ in face_components]
        for edge_index, incident_faces in enumerate(edge_faces):
            component_index = face_component[incident_faces[0]]
            component_edges[component_index].append(edge_index)
        return tuple(tuple(edge_indices) for edge_indices in component_edges)

    def _component_reports(
        self,
        vertices: FloatArray,
        faces: IntegerArray,
        topology: _Topology,
        duplicate_groups: tuple[tuple[int, ...], ...],
        degenerate_face_indices: tuple[int, ...],
    ) -> tuple[ConnectedComponentReport, ...]:
        """Calculate topology and stable signed volume per connected component."""
        reports: list[ConnectedComponentReport] = []
        inconsistent_edges = {tuple(edge) for edge in topology.inconsistent_winding_edges.tolist()}
        duplicate_faces = {face for group in duplicate_groups for face in group}
        non_manifold_vertices = set(topology.non_manifold_vertices)
        for component_index, (face_indices, component_edge_indices) in enumerate(
            zip(topology.face_components, topology.component_edge_indices, strict=True)
        ):
            face_set = set(face_indices)
            vertex_indices = tuple(
                int(index) for index in np.unique(faces[list(face_indices)]).tolist()
            )
            vertex_set = set(vertex_indices)
            boundary_count = sum(
                topology.edge_counts[edge_index] == 1 for edge_index in component_edge_indices
            )
            non_manifold_count = sum(
                topology.edge_counts[edge_index] > 2 for edge_index in component_edge_indices
            )
            component_inconsistent = any(
                tuple(topology.unique_edges[edge_index]) in inconsistent_edges
                for edge_index in component_edge_indices
            )
            watertight = bool(boundary_count == 0 and non_manifold_count == 0)
            winding_consistent = bool(not component_inconsistent and non_manifold_count == 0)

            component_vertices = vertices[list(vertex_indices)]
            anchor = component_vertices[0]
            reference_offset = (component_vertices - anchor).mean(axis=0)
            triangles = vertices[faces[list(face_indices)]] - anchor - reference_offset
            signed_terms = np.einsum(
                "ij,ij->i",
                triangles[:, 0],
                np.cross(triangles[:, 1], triangles[:, 2]),
            )
            signed_volume = float(fsum(float(term) for term in signed_terms) / 6.0)
            duplicate_count = len(duplicate_faces & face_set)
            degenerate_count = sum(
                bool(set(faces[face_index].tolist()) & vertex_set)
                for face_index in degenerate_face_indices
            )
            non_manifold_vertex_count = len(non_manifold_vertices & vertex_set)
            component_dimensions = np.ptp(vertices[list(vertex_indices)], axis=0)
            volume_epsilon = self.tolerance.volume_epsilon(component_dimensions)
            reliability_issues: list[VolumeReliabilityIssue] = []
            if boundary_count:
                reliability_issues.append(VolumeReliabilityIssue.OPEN_SHELL)
            if non_manifold_count:
                reliability_issues.append(VolumeReliabilityIssue.NON_MANIFOLD_EDGES)
            if non_manifold_vertex_count:
                reliability_issues.append(VolumeReliabilityIssue.NON_MANIFOLD_VERTICES)
            if component_inconsistent:
                reliability_issues.append(VolumeReliabilityIssue.INCONSISTENT_WINDING)
            if degenerate_count:
                reliability_issues.append(VolumeReliabilityIssue.DEGENERATE_FACES)
            if duplicate_count:
                reliability_issues.append(VolumeReliabilityIssue.DUPLICATE_FACES)
            if abs(signed_volume) <= volume_epsilon:
                reliability_issues.append(VolumeReliabilityIssue.NEGLIGIBLE_VOLUME)
            volume_reliability_issues = tuple(reliability_issues)
            component_reliable = not volume_reliability_issues
            reports.append(
                ConnectedComponentReport(
                    index=component_index,
                    face_indices=face_indices,
                    vertex_indices=vertex_indices,
                    boundary_edge_count=int(boundary_count),
                    non_manifold_edge_count=int(non_manifold_count),
                    watertight=watertight,
                    winding_consistent=winding_consistent,
                    signed_volume_m3=signed_volume,
                    volume_m3=abs(signed_volume) if component_reliable else None,
                    volume_epsilon_m3=volume_epsilon,
                    volume_reliable=component_reliable,
                    volume_reliability_issues=volume_reliability_issues,
                    degenerate_face_count=degenerate_count,
                    duplicate_face_count=duplicate_count,
                    non_manifold_vertex_count=non_manifold_vertex_count,
                )
            )
        return tuple(reports)
