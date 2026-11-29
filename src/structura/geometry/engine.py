"""High-level orchestration for IFC geometry extraction."""

from collections import Counter
from pathlib import Path

from ifcopenshell.util.unit import calculate_unit_scale, get_full_unit_name, get_project_unit

from structura.bim.loader import IFCLoader
from structura.geometry.exporter import GeometryJSONExporter
from structura.geometry.extractor import GeometryExtractionBatch, GeometryExtractor
from structura.geometry.models import (
    ClassGeometryStatistics,
    CoordinateSpace,
    GeometryAnalysis,
    GeometryIssueKind,
    GeometryStatistics,
)


class GeometryEngine:
    """Coordinate IFC loading, tessellation, unit reporting, and export."""

    def __init__(
        self,
        loader: IFCLoader | None = None,
        extractor: GeometryExtractor | None = None,
        exporter: GeometryJSONExporter | None = None,
    ) -> None:
        self._loader = loader or IFCLoader()
        self._extractor = extractor or GeometryExtractor()
        self._exporter = exporter or GeometryJSONExporter()

    def extract(
        self,
        input_path: str | Path,
        *,
        coordinate_space: CoordinateSpace = CoordinateSpace.WORLD,
    ) -> GeometryAnalysis:
        """Load an IFC file and extract normalized triangular geometry."""
        path, model = self._loader.load(input_path)
        batch = self._extractor.extract(model, coordinate_space)
        source_unit = get_project_unit(model, "LENGTHUNIT")
        source_unit_name = get_full_unit_name(source_unit) if source_unit is not None else "UNKNOWN"
        return GeometryAnalysis(
            source=path.name,
            schema=str(model.schema_identifier),
            coordinate_space=coordinate_space,
            length_unit="METRE",
            source_length_unit=source_unit_name,
            source_unit_scale_to_metre=float(calculate_unit_scale(model)),
            meshes=batch.meshes,
            issues=batch.issues,
            statistics=self._build_statistics(batch),
        )

    def to_json(self, analysis: GeometryAnalysis, *, indent: int = 2) -> str:
        """Serialize a geometry analysis as JSON text."""
        return self._exporter.dumps(analysis, indent=indent)

    def export_json(
        self,
        analysis: GeometryAnalysis,
        output_path: str | Path,
        *,
        indent: int = 2,
    ) -> Path:
        """Export a geometry analysis to a JSON file."""
        return self._exporter.export(analysis, output_path, indent=indent)

    @staticmethod
    def _build_statistics(batch: GeometryExtractionBatch) -> GeometryStatistics:
        """Build global and per-class extraction statistics."""
        candidates = Counter(batch.candidate_ifc_classes)
        extracted = Counter(mesh.ifc_class for mesh in batch.meshes)
        no_geometry = Counter(
            issue.ifc_class for issue in batch.issues if issue.kind is GeometryIssueKind.NO_GEOMETRY
        )
        failed = Counter(
            issue.ifc_class
            for issue in batch.issues
            if issue.kind is GeometryIssueKind.EXTRACTION_FAILED
        )
        by_ifc_class = {
            ifc_class: ClassGeometryStatistics(
                candidates=count,
                extracted=extracted[ifc_class],
                without_geometry=no_geometry[ifc_class],
                failed=failed[ifc_class],
            )
            for ifc_class, count in sorted(candidates.items())
        }
        return GeometryStatistics(
            candidate_elements=len(batch.candidate_ifc_classes),
            extracted_elements=len(batch.meshes),
            elements_without_geometry=sum(no_geometry.values()),
            failed_elements=sum(failed.values()),
            total_vertices=sum(len(mesh.vertices) for mesh in batch.meshes),
            total_triangles=sum(len(mesh.faces) for mesh in batch.meshes),
            by_ifc_class=by_ifc_class,
        )
