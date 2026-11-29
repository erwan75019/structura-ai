"""Extraction of normalized BIM elements from an IFC model."""

import ifcopenshell
from ifcopenshell.util.element import get_container

from structura.bim.exceptions import IFCExtractionError
from structura.bim.models import BIMElement, StoreyReference

SUPPORTED_IFC_CLASSES: tuple[str, ...] = (
    "IfcWall",
    "IfcDoor",
    "IfcWindow",
    "IfcBeam",
    "IfcColumn",
    "IfcSlab",
    "IfcBuildingStorey",
)


class BIMExtractor:
    """Extract the supported entities and their containing storeys."""

    def extract(self, model: ifcopenshell.file) -> tuple[BIMElement, ...]:
        """Return normalized records for every supported entity in the model."""
        records: list[BIMElement] = []
        for ifc_class in SUPPORTED_IFC_CLASSES:
            entities = sorted(model.by_type(ifc_class), key=lambda entity: entity.id())
            records.extend(self._to_record(entity) for entity in entities)
        return tuple(records)

    def _to_record(self, entity: ifcopenshell.entity_instance) -> BIMElement:
        """Normalize one IFC entity."""
        global_id = self._required_global_id(entity)
        return BIMElement(
            entity_id=entity.id(),
            global_id=global_id,
            name=self._optional_string(getattr(entity, "Name", None)),
            ifc_class=entity.is_a(),
            predefined_type=self._optional_string(getattr(entity, "PredefinedType", None)),
            storey=self._storey_for(entity),
        )

    def _storey_for(
        self,
        entity: ifcopenshell.entity_instance,
    ) -> StoreyReference | None:
        """Resolve the nearest containing IfcBuildingStorey for an entity."""
        if entity.is_a("IfcBuildingStorey"):
            return None
        storey = get_container(entity, ifc_class="IfcBuildingStorey")
        if storey is None:
            return None
        return StoreyReference(
            global_id=self._required_global_id(storey),
            name=self._optional_string(getattr(storey, "Name", None)),
        )

    @staticmethod
    def _required_global_id(entity: ifcopenshell.entity_instance) -> str:
        """Return a non-empty IFC GlobalId or raise an extraction error."""
        value = getattr(entity, "GlobalId", None)
        if not isinstance(value, str) or not value:
            raise IFCExtractionError(
                f"{entity.is_a()} STEP entity #{entity.id()} has no valid GlobalId"
            )
        return value

    @staticmethod
    def _optional_string(value: object) -> str | None:
        """Normalize optional IFC string and enumeration values."""
        return str(value) if value is not None else None
