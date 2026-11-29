"""Shared pytest fixtures for BIM engine tests."""

from pathlib import Path

import ifcopenshell
import ifcopenshell.api
import pytest


@pytest.fixture
def sample_ifc_path(tmp_path: Path) -> Path:
    """Create a schema-valid IFC4 model containing every supported element type."""
    model = ifcopenshell.api.run("project.create_file", version="IFC4")
    project = ifcopenshell.api.run(
        "root.create_entity",
        model,
        ifc_class="IfcProject",
        name="Test Project",
    )
    site = ifcopenshell.api.run(
        "root.create_entity",
        model,
        ifc_class="IfcSite",
        name="Test Site",
    )
    building = ifcopenshell.api.run(
        "root.create_entity",
        model,
        ifc_class="IfcBuilding",
        name="Test Building",
    )
    storey = ifcopenshell.api.run(
        "root.create_entity",
        model,
        ifc_class="IfcBuildingStorey",
        name="Ground Floor",
    )

    ifcopenshell.api.run("aggregate.assign_object", model, products=[site], relating_object=project)
    ifcopenshell.api.run(
        "aggregate.assign_object",
        model,
        products=[building],
        relating_object=site,
    )
    ifcopenshell.api.run(
        "aggregate.assign_object",
        model,
        products=[storey],
        relating_object=building,
    )
    ifcopenshell.api.run("unit.assign_unit", model)
    ifcopenshell.api.run("context.add_context", model, context_type="Model")

    element_specs = (
        ("IfcWall", "Wall A", "SOLIDWALL"),
        ("IfcDoor", "Door A", "DOOR"),
        ("IfcWindow", "Window A", "WINDOW"),
        ("IfcBeam", "Beam A", "BEAM"),
        ("IfcColumn", "Column A", "COLUMN"),
        ("IfcSlab", "Slab A", "FLOOR"),
    )
    products = [
        ifcopenshell.api.run(
            "root.create_entity",
            model,
            ifc_class=ifc_class,
            predefined_type=predefined_type,
            name=name,
        )
        for ifc_class, name, predefined_type in element_specs
    ]
    ifcopenshell.api.run(
        "spatial.assign_container",
        model,
        products=products,
        relating_structure=storey,
    )

    path = tmp_path / "sample.ifc"
    model.write(path)
    return path
