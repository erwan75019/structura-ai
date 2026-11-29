"""JSON serialization for BIM analysis results."""

import json
from pathlib import Path

from structura.bim.exceptions import IFCExportError
from structura.bim.models import BIMAnalysis


class JSONExporter:
    """Serialize and persist BIM analysis reports as JSON."""

    @staticmethod
    def dumps(analysis: BIMAnalysis, *, indent: int = 2) -> str:
        """Serialize an analysis into deterministic JSON text."""
        try:
            return json.dumps(
                analysis.to_dict(),
                ensure_ascii=False,
                indent=indent,
                sort_keys=False,
            )
        except (TypeError, ValueError) as error:
            raise IFCExportError(Path("<memory>"), str(error)) from error

    def export(self, analysis: BIMAnalysis, output_path: str | Path, *, indent: int = 2) -> Path:
        """Write an analysis to a JSON file and return the destination path."""
        path = Path(output_path).expanduser()
        if path.suffix.lower() != ".json":
            raise IFCExportError(path, "Expected a destination with a .json extension")

        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(f"{self.dumps(analysis, indent=indent)}\n", encoding="utf-8")
        except OSError as error:
            raise IFCExportError(path, str(error)) from error
        return path
