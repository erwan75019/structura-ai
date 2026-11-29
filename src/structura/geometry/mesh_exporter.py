"""JSON serialization for IFC mesh quality reports."""

import json
from pathlib import Path

from structura.geometry.exceptions import MeshExportError
from structura.geometry.mesh_models import MeshAnalysisReport


class MeshJSONExporter:
    """Serialize and persist mesh quality analyses."""

    @staticmethod
    def dumps(report: MeshAnalysisReport, *, indent: int = 2) -> str:
        """Serialize a report into UTF-8-compatible JSON text."""
        try:
            return json.dumps(report.to_dict(), ensure_ascii=False, indent=indent)
        except (TypeError, ValueError) as error:
            raise MeshExportError(Path("<memory>"), str(error)) from error

    def export(
        self,
        report: MeshAnalysisReport,
        output_path: str | Path,
        *,
        indent: int = 2,
    ) -> Path:
        """Write a mesh quality report to a `.json` file."""
        path = Path(output_path).expanduser()
        if path.suffix.lower() != ".json":
            raise MeshExportError(path, "Expected a .json output path")
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(f"{self.dumps(report, indent=indent)}\n", encoding="utf-8")
        except OSError as error:
            raise MeshExportError(path, str(error)) from error
        return path
