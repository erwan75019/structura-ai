"""Analytical tests for deterministic triangular mesh quality analysis."""

from math import sqrt

import numpy as np
import pytest
from numpy.typing import NDArray

from structura.geometry import MeshAnalyzer, MeshTolerance, VolumeReliabilityIssue
from structura.geometry.exceptions import MeshValidationError

FloatArray = NDArray[np.float64]
IntegerArray = NDArray[np.int64]


def _cuboid(
    dimensions: tuple[float, float, float] = (1.0, 1.0, 1.0),
    translation: tuple[float, float, float] = (0.0, 0.0, 0.0),
) -> tuple[FloatArray, IntegerArray]:
    """Return an outward-oriented triangulated cuboid."""
    vertices = np.asarray(
        [
            (0.0, 0.0, 0.0),
            (1.0, 0.0, 0.0),
            (1.0, 1.0, 0.0),
            (0.0, 1.0, 0.0),
            (0.0, 0.0, 1.0),
            (1.0, 0.0, 1.0),
            (1.0, 1.0, 1.0),
            (0.0, 1.0, 1.0),
        ],
        dtype=np.float64,
    )
    vertices *= np.asarray(dimensions, dtype=np.float64)
    vertices += np.asarray(translation, dtype=np.float64)
    faces = np.asarray(
        [
            (0, 2, 1),
            (0, 3, 2),
            (4, 5, 6),
            (4, 6, 7),
            (0, 1, 5),
            (0, 5, 4),
            (1, 2, 6),
            (1, 6, 5),
            (2, 3, 7),
            (2, 7, 6),
            (3, 0, 4),
            (3, 4, 7),
        ],
        dtype=np.int64,
    )
    return vertices, faces


def _tetrahedron() -> tuple[FloatArray, IntegerArray]:
    """Return a unit right tetrahedron with outward winding."""
    vertices = np.asarray(
        [(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)],
        dtype=np.float64,
    )
    faces = np.asarray(
        [(0, 2, 1), (0, 1, 3), (0, 3, 2), (1, 2, 3)],
        dtype=np.int64,
    )
    return vertices, faces


def test_unit_cube_metrics_match_analytical_solution() -> None:
    """A unit cube has known bounds, areas, normals, and volume."""
    vertices, faces = _cuboid()

    result = MeshAnalyzer().analyze(vertices, faces)

    np.testing.assert_allclose(result.bounding_box.minimum_m, (0.0, 0.0, 0.0))
    np.testing.assert_allclose(result.bounding_box.maximum_m, (1.0, 1.0, 1.0))
    np.testing.assert_allclose(result.dimensions_m, (1.0, 1.0, 1.0))
    np.testing.assert_allclose(result.vertex_centroid_m, (0.5, 0.5, 0.5))
    np.testing.assert_allclose(result.triangle_areas_m2, np.full(12, 0.5))
    np.testing.assert_allclose(np.linalg.norm(result.face_normals, axis=1), np.ones(12))
    assert result.surface_area_m2 == pytest.approx(6.0)
    assert result.signed_volume_m3 == pytest.approx(1.0)
    assert result.volume_m3 == pytest.approx(1.0)
    assert result.volume_reliable is True
    assert result.watertight is True
    assert result.winding_consistent is True
    assert result.connected_component_count == 1
    assert result.boundary_edges.shape == (0, 2)
    assert result.non_manifold_edges.shape == (0, 2)
    assert result.non_manifold_vertex_indices == ()


def test_rectangular_cuboid_matches_area_and_volume() -> None:
    """A 2 by 3 by 4 cuboid has area 52 and volume 24 in SI units."""
    vertices, faces = _cuboid((2.0, 3.0, 4.0))

    result = MeshAnalyzer().analyze(vertices, faces)

    np.testing.assert_allclose(result.dimensions_m, (2.0, 3.0, 4.0))
    assert result.surface_area_m2 == pytest.approx(52.0)
    assert result.volume_m3 == pytest.approx(24.0)


def test_tetrahedron_matches_analytical_area_and_volume() -> None:
    """The unit right tetrahedron validates non-axis-aligned face calculations."""
    vertices, faces = _tetrahedron()

    result = MeshAnalyzer().analyze(vertices, faces)

    assert result.surface_area_m2 == pytest.approx(1.5 + sqrt(3.0) / 2.0)
    assert result.signed_volume_m3 == pytest.approx(1.0 / 6.0)
    assert result.volume_m3 == pytest.approx(1.0 / 6.0)
    assert result.connected_components[0].volume_m3 == pytest.approx(1.0 / 6.0)


def test_open_mesh_has_boundary_and_no_reliable_volume() -> None:
    """Removing one cube side yields four boundary edges and an unreliable volume."""
    vertices, faces = _cuboid()

    result = MeshAnalyzer().analyze(vertices, faces[2:])

    assert result.boundary_edges.shape == (4, 2)
    assert result.watertight is False
    assert result.winding_consistent is True
    assert result.volume_reliable is False
    assert result.volume_m3 is None
    assert np.isfinite(result.signed_volume_m3)


def test_degenerate_and_duplicate_faces_are_reported_without_repair() -> None:
    """Invalid faces remain indexed and prevent a reliable physical volume."""
    vertices, faces = _cuboid()
    invalid_faces = np.vstack((faces, (0, 0, 1), faces[0]))

    result = MeshAnalyzer().analyze(vertices, invalid_faces)

    assert result.degenerate_face_indices == (12,)
    assert result.duplicate_face_groups == ((0, 13),)
    assert result.triangle_areas_m2[12] == 0.0
    np.testing.assert_allclose(result.face_normals[12], (0.0, 0.0, 0.0))
    assert result.volume_reliable is False


@pytest.mark.parametrize("height", [0.0, 1.0e-12], ids=["zero", "negligible"])
def test_closed_negligible_volume_shell_is_not_physically_reliable(height: float) -> None:
    """Closed shells at or below volumetric tolerance are diagnostic only."""
    vertices, faces = _tetrahedron()
    vertices[3] = (0.25, 0.25, height)

    result = MeshAnalyzer().analyze(vertices, faces)

    component = result.connected_components[0]
    assert component.watertight is True
    assert component.winding_consistent is True
    assert component.volume_epsilon_m3 == pytest.approx(1.0e-9)
    assert component.volume_reliable is False
    assert component.volume_m3 is None
    assert component.volume_reliability_issues == (VolumeReliabilityIssue.NEGLIGIBLE_VOLUME,)
    assert result.volume_reliable is False
    assert result.volume_m3 is None
    assert VolumeReliabilityIssue.NEGLIGIBLE_VOLUME in result.volume_reliability_issues


def test_mesh_with_only_degenerate_faces_has_no_surface_component() -> None:
    """An all-degenerate mesh remains invalid rather than becoming a closed shell."""
    vertices, _ = _tetrahedron()
    faces = np.asarray([(0, 0, 1)], dtype=np.int64)

    result = MeshAnalyzer().analyze(vertices, faces)

    assert result.degenerate_face_indices == (0,)
    assert result.connected_component_count == 0
    assert result.watertight is False
    assert result.winding_consistent is False
    assert result.signed_volume_m3 == 0.0
    assert result.volume_m3 is None
    assert result.volume_m3 is None


def test_non_manifold_edges_and_bow_tie_vertex_are_detected() -> None:
    """Edge branching and disconnected incident face fans are both non-manifold."""
    edge_vertices = np.asarray(
        [(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.5, 1.0, 0.0), (0.5, -1.0, 0.0), (0.5, 0.0, 1.0)],
        dtype=np.float64,
    )
    edge_faces = np.asarray([(0, 1, 2), (1, 0, 3), (0, 1, 4)], dtype=np.int64)

    edge_result = MeshAnalyzer().analyze(edge_vertices, edge_faces)

    np.testing.assert_array_equal(edge_result.non_manifold_edges, ((0, 1),))
    assert {0, 1}.issubset(edge_result.non_manifold_vertex_indices)
    assert edge_result.watertight is False
    assert edge_result.winding_consistent is False

    bow_tie_vertices = np.asarray(
        [(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (-1.0, 0.0, 0.0), (0.0, -1.0, 0.0)],
        dtype=np.float64,
    )
    bow_tie_faces = np.asarray([(0, 1, 2), (0, 3, 4)], dtype=np.int64)

    bow_tie_result = MeshAnalyzer().analyze(bow_tie_vertices, bow_tie_faces)

    assert bow_tie_result.non_manifold_vertex_indices == (0,)
    assert bow_tie_result.connected_component_count == 2


def test_reversed_triangle_preserves_closure_but_breaks_winding() -> None:
    """Topological closure and orientation consistency are separate properties."""
    vertices, faces = _cuboid()
    reversed_faces = faces.copy()
    reversed_faces[0] = reversed_faces[0, ::-1]

    result = MeshAnalyzer().analyze(vertices, reversed_faces)

    assert result.watertight is True
    assert result.winding_consistent is False
    assert len(result.inconsistent_winding_edges) == 3
    assert result.volume_reliable is False
    assert result.volume_m3 is None


def test_disconnected_closed_components_are_reported_individually() -> None:
    """Two disjoint cubes keep stable component volumes without a physical aggregate."""
    first_vertices, first_faces = _cuboid()
    second_vertices, second_faces = _cuboid(translation=(3.0, 0.0, 0.0))
    vertices = np.vstack((first_vertices, second_vertices))
    faces = np.vstack((first_faces, second_faces + len(first_vertices)))

    result = MeshAnalyzer().analyze(vertices, faces)

    assert result.connected_component_count == 2
    assert [component.volume_m3 for component in result.connected_components] == pytest.approx(
        [1.0, 1.0]
    )
    assert result.signed_volume_m3 == pytest.approx(2.0)
    assert result.component_volume_sum_m3 == pytest.approx(2.0)
    assert result.volume_reliable is False
    assert result.volume_m3 is None
    assert result.volume_reliability_issues == (VolumeReliabilityIssue.MULTIPLE_COMPONENTS,)


def test_far_separated_fragments_use_local_degeneracy_scales() -> None:
    """Distance between fragments must not alter their intrinsic triangle quality."""
    first_vertices, first_faces = _cuboid()
    second_vertices, second_faces = _cuboid(translation=(2.0e9, 0.0, 0.0))
    vertices = np.vstack((first_vertices, second_vertices))
    faces = np.vstack((first_faces, second_faces + len(first_vertices)))

    result = MeshAnalyzer().analyze(vertices, faces)

    assert result.degenerate_face_indices == ()
    assert result.connected_component_count == 2
    assert [component.volume_m3 for component in result.connected_components] == pytest.approx(
        [1.0, 1.0]
    )


def test_isolated_degenerate_fragment_does_not_invalidate_valid_component() -> None:
    """A valid shell keeps local reliability while mesh aggregation exposes debris."""
    cube_vertices, cube_faces = _cuboid()
    debris = np.asarray([(4.0, 0.0, 0.0), (4.0, 0.0, 0.0)], dtype=np.float64)
    vertices = np.vstack((cube_vertices, debris))
    faces = np.vstack((cube_faces, (8, 8, 9)))

    result = MeshAnalyzer().analyze(vertices, faces)

    assert result.connected_component_count == 1
    assert result.connected_components[0].volume_reliable is True
    assert result.connected_components[0].volume_m3 == pytest.approx(1.0)
    assert result.component_volume_sum_m3 is None
    assert result.volume_reliable is False
    assert result.volume_reliability_issues == (VolumeReliabilityIssue.DEGENERATE_FACES,)


def test_fragmented_mesh_preserves_component_level_reliability() -> None:
    """Valid, open, and zero-volume fragments retain independent diagnostics."""
    cube_vertices, cube_faces = _cuboid()
    open_vertices, open_faces = _cuboid(translation=(3.0, 0.0, 0.0))
    flat_vertices, flat_faces = _tetrahedron()
    flat_vertices[:, 0] += 6.0
    flat_vertices[3] = (6.25, 0.25, 0.0)

    vertices = np.vstack((cube_vertices, open_vertices, flat_vertices))
    open_offset = len(cube_vertices)
    flat_offset = open_offset + len(open_vertices)
    faces = np.vstack(
        (
            cube_faces,
            open_faces[2:] + open_offset,
            flat_faces + flat_offset,
        )
    )

    result = MeshAnalyzer().analyze(vertices, faces)

    assert result.connected_component_count == 3
    valid, open_fragment, flat_fragment = result.connected_components
    assert valid.volume_reliable is True
    assert valid.volume_m3 == pytest.approx(1.0)
    assert open_fragment.volume_reliability_issues == (VolumeReliabilityIssue.OPEN_SHELL,)
    assert flat_fragment.volume_reliability_issues == (VolumeReliabilityIssue.NEGLIGIBLE_VOLUME,)
    assert result.component_volume_sum_m3 is None
    assert result.volume_reliable is False
    assert set(result.volume_reliability_issues) == {
        VolumeReliabilityIssue.OPEN_SHELL,
        VolumeReliabilityIssue.MULTIPLE_COMPONENTS,
        VolumeReliabilityIssue.NEGLIGIBLE_VOLUME,
    }


def test_translated_mesh_volume_is_numerically_stable() -> None:
    """Reference-point tetrahedra avoid catastrophic cancellation far from the origin."""
    vertices, faces = _cuboid(translation=(1.0e12, -2.0e12, 3.0e12))

    result = MeshAnalyzer().analyze(vertices, faces)

    np.testing.assert_allclose(result.dimensions_m, (1.0, 1.0, 1.0))
    assert result.surface_area_m2 == pytest.approx(6.0)
    assert result.signed_volume_m3 == pytest.approx(1.0)
    assert result.volume_m3 == pytest.approx(1.0)


def test_tolerance_configuration_and_input_validation() -> None:
    """Tolerance is explicit and malformed arrays fail rather than being repaired."""
    tolerance = MeshTolerance(absolute_m=1.0e-6, relative=1.0e-5)
    payload = tolerance.to_dict()
    assert payload == {"absolute_m": 1.0e-6, "relative": 1.0e-5}

    vertices, faces = _tetrahedron()
    analyzer = MeshAnalyzer(tolerance)
    assert analyzer.analyze(vertices, faces).tolerance == tolerance

    with pytest.raises(ValueError, match="absolute_m"):
        MeshTolerance(absolute_m=0.0)
    with pytest.raises(ValueError, match="relative"):
        MeshTolerance(relative=-1.0)
    with pytest.raises(MeshValidationError, match="shape"):
        analyzer.analyze(vertices[:, :2], faces)
    with pytest.raises(MeshValidationError, match="shape"):
        analyzer.analyze(vertices, np.empty((0, 3), dtype=np.int64))
    with pytest.raises(MeshValidationError, match="integer"):
        analyzer.analyze(vertices, faces.astype(np.float64))
    with pytest.raises(MeshValidationError, match="out-of-range"):
        analyzer.analyze(vertices, np.asarray([(0, 1, 9)], dtype=np.int64))
    non_finite = vertices.copy()
    non_finite[0, 0] = np.nan
    with pytest.raises(MeshValidationError, match="finite"):
        analyzer.analyze(non_finite, faces)


def test_metrics_are_json_serializable_and_deterministic() -> None:
    """Repeated analyses preserve index ordering and JSON-safe values."""
    vertices, faces = _cuboid()
    analyzer = MeshAnalyzer()

    first = analyzer.analyze(vertices, faces)
    second = analyzer.analyze(vertices, faces)

    assert first.to_dict() == second.to_dict()
    assert first.to_dict()["units"] == {
        "length": "metre",
        "area": "square_metre",
        "volume": "cubic_metre",
    }
