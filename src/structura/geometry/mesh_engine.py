"""High-level orchestration for IFC mesh quality analysis."""

from pathlib import Path

from structura.geometry.engine import GeometryEngine
from structura.geometry.exceptions import MeshValidationError
from structura.geometry.mesh_analyzer import MeshAnalyzer
from structura.geometry.mesh_exporter import MeshJSONExporter
from structura.geometry.mesh_models import (
    ElementMeshQualityReport,
    MeshAnalysisReport,
    MeshIssue,
    MeshQualityStatistics,
    MeshTolerance,
)
from structura.geometry.models import CoordinateSpace, GeometryAnalysis, GeometryMesh


class MeshAnalysisEngine:
    """Extract IFC geometry, analyze each mesh, and aggregate quality statistics."""

    def __init__(
        self,
        geometry_engine: GeometryEngine | None = None,
        analyzer: MeshAnalyzer | None = None,
        exporter: MeshJSONExporter | None = None,
        tolerance: MeshTolerance | None = None,
    ) -> None:
        if analyzer is not None and tolerance is not None:
            raise ValueError("Provide either analyzer or tolerance, not both")
        self._geometry_engine = geometry_engine or GeometryEngine()
        self._analyzer = analyzer or MeshAnalyzer(tolerance)
        self._exporter = exporter or MeshJSONExporter()

    def analyze(
        self,
        input_path: str | Path,
        *,
        coordinate_space: CoordinateSpace = CoordinateSpace.WORLD,
    ) -> MeshAnalysisReport:
        """Extract and analyze all supported IFC product meshes in SI units."""
        geometry = self._geometry_engine.extract(
            input_path,
            coordinate_space=coordinate_space,
        )
        elements: list[ElementMeshQualityReport] = []
        mesh_issues: list[MeshIssue] = []
        for mesh in geometry.meshes:
            try:
                metrics = self._analyzer.analyze(mesh.vertices, mesh.faces)
            except MeshValidationError as error:
                mesh_issues.append(self._issue(mesh, str(error)))
                continue
            elements.append(
                ElementMeshQualityReport(
                    entity_id=mesh.entity_id,
                    global_id=mesh.global_id,
                    name=mesh.name,
                    ifc_class=mesh.ifc_class,
                    predefined_type=mesh.predefined_type,
                    storey=mesh.storey,
                    coordinate_space=mesh.coordinate_space,
                    metrics=metrics,
                )
            )
        element_reports = tuple(elements)
        issue_reports = tuple(mesh_issues)
        return MeshAnalysisReport(
            source=geometry.source,
            schema=geometry.schema,
            coordinate_space=geometry.coordinate_space,
            length_unit="METRE",
            area_unit="SQUARE_METRE",
            volume_unit="CUBIC_METRE",
            source_length_unit=geometry.source_length_unit,
            source_unit_scale_to_metre=geometry.source_unit_scale_to_metre,
            tolerance=self._analyzer.tolerance,
            elements=element_reports,
            geometry_issues=geometry.issues,
            mesh_issues=issue_reports,
            statistics=self._statistics(geometry, element_reports, issue_reports),
        )

    def to_json(self, report: MeshAnalysisReport, *, indent: int = 2) -> str:
        """Serialize a mesh analysis as JSON text."""
        return self._exporter.dumps(report, indent=indent)

    def export_json(
        self,
        report: MeshAnalysisReport,
        output_path: str | Path,
        *,
        indent: int = 2,
    ) -> Path:
        """Export a mesh quality report to a JSON file."""
        return self._exporter.export(report, output_path, indent=indent)

    @staticmethod
    def _issue(mesh: GeometryMesh, message: str) -> MeshIssue:
        """Preserve IFC metadata for an individual mesh validation failure."""
        return MeshIssue(
            entity_id=mesh.entity_id,
            global_id=mesh.global_id,
            name=mesh.name,
            ifc_class=mesh.ifc_class,
            message=message,
        )

    @staticmethod
    def _statistics(
        geometry: GeometryAnalysis,
        elements: tuple[ElementMeshQualityReport, ...],
        mesh_issues: tuple[MeshIssue, ...],
    ) -> MeshQualityStatistics:
        """Build deterministic global mesh quality statistics."""
        metrics = tuple(element.metrics for element in elements)
        reliable_volumes = tuple(item.volume_m3 for item in metrics if item.volume_m3 is not None)
        return MeshQualityStatistics(
            candidate_elements=geometry.statistics.candidate_elements,
            extracted_geometry_elements=geometry.statistics.extracted_elements,
            analyzed_elements=len(elements),
            geometry_elements_without_geometry=geometry.statistics.elements_without_geometry,
            geometry_failed_elements=geometry.statistics.failed_elements,
            mesh_failed_elements=len(mesh_issues),
            total_vertices=sum(item.vertex_count for item in metrics),
            total_triangles=sum(item.face_count for item in metrics),
            total_surface_area_m2=float(sum(item.surface_area_m2 for item in metrics)),
            watertight_elements=sum(item.watertight for item in metrics),
            winding_consistent_elements=sum(item.winding_consistent for item in metrics),
            elements_with_degenerate_faces=sum(
                bool(item.degenerate_face_indices) for item in metrics
            ),
            elements_with_duplicate_faces=sum(bool(item.duplicate_face_groups) for item in metrics),
            elements_with_non_manifold_edges=sum(
                bool(item.non_manifold_edges.size) for item in metrics
            ),
            elements_with_non_manifold_vertices=sum(
                bool(item.non_manifold_vertex_indices) for item in metrics
            ),
            total_connected_components=sum(item.connected_component_count for item in metrics),
            reliable_volume_elements=len(reliable_volumes),
            reliable_volume_sum_m3=float(sum(reliable_volumes)),
        )
