"""Behavioral tests for the BIM analysis engine."""

import json
from pathlib import Path

import ifcopenshell.api
import pytest

from structura.bim import BIMEngine
from structura.bim.exceptions import (
    IFCExportError,
    IFCFileNotFoundError,
    IFCFileTypeError,
    IFCLoadError,
    IFCValidationError,
)


def test_analyze_extracts_supported_elements_and_statistics(sample_ifc_path: Path) -> None:
    """The engine extracts all requested classes and their storey relationships."""
    analysis = BIMEngine().analyze(sample_ifc_path)

    assert analysis.schema == "IFC4"
    assert analysis.source == sample_ifc_path.name
    assert len(analysis.elements) == 7
    assert analysis.statistics.total_elements == 7
    assert analysis.statistics.building_components == 6
    assert analysis.statistics.building_storeys == 1
    assert analysis.statistics.unassigned_components == 0
    assert analysis.statistics.by_ifc_class == {
        "IfcBeam": 1,
        "IfcBuildingStorey": 1,
        "IfcColumn": 1,
        "IfcDoor": 1,
        "IfcSlab": 1,
        "IfcWall": 1,
        "IfcWindow": 1,
    }

    wall = next(element for element in analysis.elements if element.ifc_class == "IfcWall")
    assert wall.entity_id > 0
    assert len(wall.global_id) == 22
    assert wall.name == "Wall A"
    assert wall.predefined_type == "SOLIDWALL"
    assert wall.storey is not None
    assert wall.storey.name == "Ground Floor"

    storey = next(
        element for element in analysis.elements if element.ifc_class == "IfcBuildingStorey"
    )
    assert storey.storey is None
    assert analysis.statistics.components_by_storey[0].name == "Ground Floor"
    assert analysis.statistics.components_by_storey[0].count == 6


def test_export_analysis_writes_structured_json(
    sample_ifc_path: Path,
    tmp_path: Path,
) -> None:
    """An analysis can be exported as UTF-8 JSON."""
    engine = BIMEngine()
    analysis = engine.analyze(sample_ifc_path)
    output_path = tmp_path / "reports" / "analysis.json"

    exported_path = engine.export_json(analysis, output_path)
    payload = json.loads(exported_path.read_text(encoding="utf-8"))

    assert exported_path == output_path
    assert payload["source"] == "sample.ifc"
    assert payload["schema"] == "IFC4"
    assert payload["statistics"]["building_components"] == 6
    assert len(payload["elements"]) == 7
    assert payload["elements"][0]["global_id"]


def test_analyze_rejects_missing_file(tmp_path: Path) -> None:
    """A missing input produces a domain-specific error."""
    with pytest.raises(IFCFileNotFoundError, match="does not exist"):
        BIMEngine().analyze(tmp_path / "missing.ifc")


def test_analyze_rejects_non_ifc_extension(tmp_path: Path) -> None:
    """Only IFC-SPF files are accepted in phase one."""
    path = tmp_path / "model.txt"
    path.write_text("not an IFC file", encoding="utf-8")

    with pytest.raises(IFCFileTypeError, match=r"\.ifc"):
        BIMEngine().analyze(path)


def test_analyze_rejects_malformed_ifc(tmp_path: Path) -> None:
    """Parser errors are translated into a stable public exception."""
    path = tmp_path / "malformed.ifc"
    path.write_text("not an IFC file", encoding="utf-8")

    with pytest.raises(IFCLoadError, match="Could not load"):
        BIMEngine().analyze(path)


def test_analyze_rejects_model_without_project(tmp_path: Path) -> None:
    """Semantic validation requires an IfcProject root."""
    model = ifcopenshell.api.run("project.create_file", version="IFC4")
    ifcopenshell.api.run(
        "root.create_entity",
        model,
        ifc_class="IfcWall",
        name="Orphan Wall",
    )
    path = tmp_path / "no-project.ifc"
    model.write(path)

    with pytest.raises(IFCValidationError, match="exactly one IfcProject"):
        BIMEngine().analyze(path)


def test_export_rejects_non_json_destination(sample_ifc_path: Path, tmp_path: Path) -> None:
    """The exporter prevents accidental writes to a non-JSON destination."""
    engine = BIMEngine()
    analysis = engine.analyze(sample_ifc_path)

    with pytest.raises(IFCExportError, match=r"\.json"):
        engine.export_json(analysis, tmp_path / "analysis.txt")
