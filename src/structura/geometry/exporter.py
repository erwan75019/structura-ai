"""JSON serialization for geometry extraction results."""

import json
from pathlib import Path

from structura.geometry.exceptions import GeometryExportError
from structura.geometry.models import GeometryAnalysis


class GeometryJSONExporter:
    """Serialize and persist geometry analyses as JSON."""

    @staticmethod
    def dumps(analysis: GeometryAnalysis, *, indent: int = 2) -> str:
        """Serialize an analysis into UTF-8-compatible JSON text."""
        try:
            return json.dumps(analysis.to_dict(), ensure_ascii=False, indent=indent)
        except (TypeError, ValueError) as error:
            raise GeometryExportError(Path("<memory>"), str(error)) from error

    def export(
        self,
        analysis: GeometryAnalysis,
        output_path: str | Path,
        *,
        indent: int = 2,
    ) -> Path:
        """Write a geometry analysis to a `.json` file."""
        path = Path(output_path).expanduser()
        if path.suffix.lower() != ".json":
            raise GeometryExportError(path, "Expected a .json output path")
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(f"{self.dumps(analysis, indent=indent)}\n", encoding="utf-8")
        except OSError as error:
            raise GeometryExportError(path, str(error)) from error
        return path
