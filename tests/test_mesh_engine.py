"""Integration tests for IFC mesh quality reporting."""

import json
from pathlib import Path

import numpy as np
import pytest

from structura.geometry import (
    MeshAnalysisEngine,
    MeshAnalyzer,
    MeshQualityMetrics,
    MeshTolerance,
)
from structura.geometry.exceptions import MeshExportError, MeshValidationError


class _RejectFirstMeshAnalyzer(MeshAnalyzer):
    """Test double that rejects exactly one mesh before normal analysis."""

    def __init__(self) -> None:
        super().__init__()
        self._calls = 0

    def analyze(self, vertices: np.ndarray, faces: np.ndarray) -> MeshQualityMetrics:
        """Raise one expected domain error, then delegate subsequent calls."""
        self._calls += 1
        if self._calls == 1:
            raise MeshValidationError("simulated mesh validation failure")
        return super().analyze(vertices, faces)


def test_ifc_mesh_analysis_preserves_metadata_and_global_statistics(
    geometry_ifc_path: Path,
) -> None:
    """Per-element quality remains joined to IFC metadata and extraction issues."""
    report = MeshAnalysisEngine().analyze(geometry_ifc_path)

    assert report.source == "geometry-metres.ifc"
    assert report.schema == "IFC4"
    assert report.length_unit == "METRE"
    assert report.area_unit == "SQUARE_METRE"
    assert report.volume_unit == "CUBIC_METRE"
    assert len(report.elements) == 6
    assert len(report.geometry_issues) == 1
    assert report.mesh_issues == ()
    assert report.statistics.candidate_elements == 7
    assert report.statistics.analyzed_elements == 6
    assert report.statistics.total_vertices == 48
    assert report.statistics.total_triangles == 72
    assert report.statistics.watertight_elements == 6
    assert report.statistics.reliable_volume_elements == 6
    assert report.statistics.total_surface_area_m2 == pytest.approx(84.0)
    assert report.statistics.reliable_volume_sum_m3 == pytest.approx(7.2)

    wall = next(element for element in report.elements if element.ifc_class == "IfcWall")
    assert wall.global_id
    assert wall.name == "Geometry Wall"
    assert wall.storey is not None
    assert wall.storey.name == "Geometry Storey"
    assert wall.coordinate_space.value == "world"
    assert wall.metrics.volume_m3 == pytest.approx(1.2)


def test_mesh_report_json_export_and_suffix_validation(
    geometry_ifc_path: Path,
    tmp_path: Path,
) -> None:
    """Reports serialize arrays, metadata, units, and configured tolerances."""
    engine = MeshAnalysisEngine(tolerance=MeshTolerance(absolute_m=1.0e-8))
    report = engine.analyze(geometry_ifc_path)
    output = tmp_path / "reports" / "mesh.json"

    exported = engine.export_json(report, output, indent=0)
    payload = json.loads(exported.read_text(encoding="utf-8"))

    assert exported == output
    assert payload["tolerance"]["absolute_m"] == 1.0e-8
    assert payload["statistics"]["analyzed_elements"] == 6
    assert payload["elements"][0]["metrics"]["face_normals"]
    assert json.loads(engine.to_json(report))["source"] == report.source

    with pytest.raises(MeshExportError, match=r"\.json"):
        engine.export_json(report, tmp_path / "mesh.txt")


def test_external_buildingsmart_model_mesh_quality(external_ifc_path: Path) -> None:
    """The pinned official buildingSMART model exercises real IFC tessellations."""
    report = MeshAnalysisEngine().analyze(external_ifc_path)

    assert report.source == "Building-Architecture.ifc"
    assert report.schema == "IFC4"
    assert report.source_length_unit == "MILLIMETRE"
    assert report.statistics.analyzed_elements == 7
    assert report.statistics.total_vertices == 108
    assert report.statistics.total_triangles == 185
    assert report.statistics.total_surface_area_m2 > 0.0
    assert all(element.global_id for element in report.elements)
    assert all(element.metrics.triangle_areas_m2.size for element in report.elements)


def test_individual_mesh_validation_failure_is_isolated(geometry_ifc_path: Path) -> None:
    """One malformed element does not prevent quality reports for other meshes."""
    report = MeshAnalysisEngine(analyzer=_RejectFirstMeshAnalyzer()).analyze(geometry_ifc_path)

    assert report.statistics.analyzed_elements == 5
    assert report.statistics.mesh_failed_elements == 1
    assert len(report.mesh_issues) == 1
    assert report.mesh_issues[0].ifc_class == "IfcWall"
    assert "simulated mesh validation failure" in report.mesh_issues[0].message
    assert report.mesh_issues[0].to_dict()["global_id"]


def test_engine_rejects_ambiguous_analyzer_configuration() -> None:
    """An injected analyzer and a second tolerance cannot both define policy."""
    with pytest.raises(ValueError, match="either analyzer or tolerance"):
        MeshAnalysisEngine(analyzer=MeshAnalyzer(), tolerance=MeshTolerance())
