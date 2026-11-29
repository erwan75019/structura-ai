"""Typed reports produced by the IFC-to-GLB export engine."""

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True, slots=True)
class GLBExportStatistics:
    """Aggregate counts for one GLB artifact."""

    exported_elements: int
    skipped_elements: int
    total_triangles: int
    encoded_vertices: int
    materials: int
    storeys: int

    def to_dict(self) -> dict[str, int]:
        """Return a JSON-serializable representation."""
        return {
            "exported_elements": self.exported_elements,
            "skipped_elements": self.skipped_elements,
            "total_triangles": self.total_triangles,
            "encoded_vertices": self.encoded_vertices,
            "materials": self.materials,
            "storeys": self.storeys,
        }


@dataclass(frozen=True, slots=True)
class GLBExportReport:
    """Metadata and stable IFC node mapping for one written GLB artifact."""

    source: str
    output_path: Path
    byte_size: int
    ifc_origin_metres: tuple[float, float, float]
    node_by_global_id: dict[str, int]
    statistics: GLBExportStatistics

    def to_dict(self) -> dict[str, object]:
        """Return a JSON-serializable representation."""
        return {
            "source": self.source,
            "output_path": str(self.output_path),
            "byte_size": self.byte_size,
            "ifc_origin_metres": list(self.ifc_origin_metres),
            "node_by_global_id": dict(self.node_by_global_id),
            "statistics": self.statistics.to_dict(),
        }
