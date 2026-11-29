"""Immutable data models returned by the BIM engine."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class StoreyReference:
    """Minimal identity of an IFC building storey."""

    global_id: str
    name: str | None

    def to_dict(self) -> dict[str, object]:
        """Return a JSON-serializable representation."""
        return {"global_id": self.global_id, "name": self.name}


@dataclass(frozen=True, slots=True)
class BIMElement:
    """Normalized attributes for a supported IFC entity."""

    entity_id: int
    global_id: str
    name: str | None
    ifc_class: str
    predefined_type: str | None
    storey: StoreyReference | None

    def to_dict(self) -> dict[str, object]:
        """Return a JSON-serializable representation."""
        return {
            "entity_id": self.entity_id,
            "global_id": self.global_id,
            "name": self.name,
            "ifc_class": self.ifc_class,
            "predefined_type": self.predefined_type,
            "storey": self.storey.to_dict() if self.storey is not None else None,
        }


@dataclass(frozen=True, slots=True)
class StoreyComponentStatistics:
    """Component count for one unambiguously identified building storey."""

    global_id: str
    name: str | None
    count: int

    def to_dict(self) -> dict[str, object]:
        """Return a JSON-serializable representation."""
        return {"global_id": self.global_id, "name": self.name, "count": self.count}


@dataclass(frozen=True, slots=True)
class BIMStatistics:
    """Aggregate counts for the extracted IFC entities."""

    total_elements: int
    building_components: int
    building_storeys: int
    by_ifc_class: dict[str, int]
    components_by_storey: tuple[StoreyComponentStatistics, ...]
    unassigned_components: int

    def to_dict(self) -> dict[str, object]:
        """Return a JSON-serializable representation."""
        return {
            "total_elements": self.total_elements,
            "building_components": self.building_components,
            "building_storeys": self.building_storeys,
            "by_ifc_class": self.by_ifc_class,
            "components_by_storey": [item.to_dict() for item in self.components_by_storey],
            "unassigned_components": self.unassigned_components,
        }


@dataclass(frozen=True, slots=True)
class BIMAnalysis:
    """Complete result of one IFC analysis."""

    source: str
    schema: str
    elements: tuple[BIMElement, ...]
    statistics: BIMStatistics

    def to_dict(self) -> dict[str, object]:
        """Return a JSON-serializable representation."""
        return {
            "source": self.source,
            "schema": self.schema,
            "statistics": self.statistics.to_dict(),
            "elements": [element.to_dict() for element in self.elements],
        }
