"""High-level IFC-to-GLB export orchestration."""

from pathlib import Path

from structura.geometry.engine import GeometryEngine
from structura.geometry.exceptions import GLBExportError
from structura.geometry.glb_builder import GLBBuilder
from structura.geometry.glb_exporter import GLBExporter
from structura.geometry.glb_models import GLBExportReport
from structura.geometry.models import CoordinateSpace, GeometryAnalysis


class GLBExportEngine:
    """Extract IFC world geometry and export a deterministic GLB artifact."""

    def __init__(
        self,
        geometry_engine: GeometryEngine | None = None,
        builder: GLBBuilder | None = None,
        exporter: GLBExporter | None = None,
    ) -> None:
        self._geometry_engine = geometry_engine or GeometryEngine()
        self._builder = builder or GLBBuilder()
        self._exporter = exporter or GLBExporter()

    def export(self, input_path: str | Path, output_path: str | Path) -> GLBExportReport:
        """Extract an IFC file and write its supported elements to GLB."""
        path = self._exporter.validate_output_path(output_path)
        analysis = self._geometry_engine.extract(input_path, coordinate_space=CoordinateSpace.WORLD)
        return self.export_analysis(analysis, path)

    def export_analysis(
        self,
        analysis: GeometryAnalysis,
        output_path: str | Path,
    ) -> GLBExportReport:
        """Write an existing world-coordinate geometry analysis to GLB."""
        if analysis.coordinate_space is not CoordinateSpace.WORLD:
            path = self._exporter.validate_output_path(output_path)
            raise GLBExportError(path, "GLB export requires world-coordinate geometry")
        path = self._exporter.validate_output_path(output_path)
        try:
            build = self._builder.build(analysis)
        except (IndexError, KeyError, TypeError, ValueError) as error:
            raise GLBExportError(path, str(error)) from error
        path, byte_size = self._exporter.export(build, output_path)
        return GLBExportReport(
            source=analysis.source,
            output_path=path,
            byte_size=byte_size,
            ifc_origin_metres=build.ifc_origin_metres,
            node_by_global_id=dict(build.node_by_global_id),
            statistics=build.statistics,
        )
