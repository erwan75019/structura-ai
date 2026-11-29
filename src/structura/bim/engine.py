"""High-level orchestration for IFC analysis."""

from collections import Counter
from pathlib import Path

from structura.bim.exporter import JSONExporter
from structura.bim.extractor import BIMExtractor
from structura.bim.loader import IFCLoader
from structura.bim.models import (
    BIMAnalysis,
    BIMElement,
    BIMStatistics,
    StoreyComponentStatistics,
)


class BIMEngine:
    """Coordinate validated IFC loading, extraction, statistics, and export."""

    def __init__(
        self,
        loader: IFCLoader | None = None,
        extractor: BIMExtractor | None = None,
        exporter: JSONExporter | None = None,
    ) -> None:
        self._loader = loader or IFCLoader()
        self._extractor = extractor or BIMExtractor()
        self._exporter = exporter or JSONExporter()

    def analyze(self, input_path: str | Path) -> BIMAnalysis:
        """Validate and analyze one IFC file."""
        path, model = self._loader.load(input_path)
        elements = self._extractor.extract(model)
        return BIMAnalysis(
            source=path.name,
            schema=str(model.schema_identifier),
            elements=elements,
            statistics=self._build_statistics(elements),
        )

    def to_json(self, analysis: BIMAnalysis, *, indent: int = 2) -> str:
        """Serialize an analysis as JSON text."""
        return self._exporter.dumps(analysis, indent=indent)

    def export_json(
        self,
        analysis: BIMAnalysis,
        output_path: str | Path,
        *,
        indent: int = 2,
    ) -> Path:
        """Export an analysis to a JSON file."""
        return self._exporter.export(analysis, output_path, indent=indent)

    @staticmethod
    def _build_statistics(elements: tuple[BIMElement, ...]) -> BIMStatistics:
        """Compute aggregate class and spatial-containment counts."""
        by_ifc_class = dict(sorted(Counter(item.ifc_class for item in elements).items()))
        components = tuple(item for item in elements if item.ifc_class != "IfcBuildingStorey")
        storey_counts = Counter(
            item.storey.global_id for item in components if item.storey is not None
        )
        storey_references = {
            item.storey.global_id: item.storey for item in components if item.storey is not None
        }
        components_by_storey = tuple(
            StoreyComponentStatistics(
                global_id=global_id,
                name=storey_references[global_id].name,
                count=count,
            )
            for global_id, count in sorted(
                storey_counts.items(),
                key=lambda item: (storey_references[item[0]].name or "", item[0]),
            )
        )
        return BIMStatistics(
            total_elements=len(elements),
            building_components=len(components),
            building_storeys=len(elements) - len(components),
            by_ifc_class=by_ifc_class,
            components_by_storey=components_by_storey,
            unassigned_components=sum(item.storey is None for item in components),
        )
