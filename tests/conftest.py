"""Shared pytest fixtures for BIM engine tests."""

import os
from collections.abc import Iterator
from pathlib import Path

import ifcopenshell
import ifcopenshell.api
import numpy as np
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine, make_url

from structura.persistence import DatabaseSettings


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


def _create_geometry_model(path: Path, *, length_prefix: str | None) -> Path:
    """Create a valid IFC4 model with placed geometry for all supported classes."""
    model = ifcopenshell.api.run("project.create_file", version="IFC4")
    project = ifcopenshell.api.run(
        "root.create_entity", model, ifc_class="IfcProject", name="Geometry Project"
    )
    site = ifcopenshell.api.run(
        "root.create_entity", model, ifc_class="IfcSite", name="Geometry Site"
    )
    building = ifcopenshell.api.run(
        "root.create_entity", model, ifc_class="IfcBuilding", name="Geometry Building"
    )
    storey = ifcopenshell.api.run(
        "root.create_entity", model, ifc_class="IfcBuildingStorey", name="Geometry Storey"
    )
    ifcopenshell.api.run("aggregate.assign_object", model, products=[site], relating_object=project)
    ifcopenshell.api.run(
        "aggregate.assign_object", model, products=[building], relating_object=site
    )
    ifcopenshell.api.run(
        "aggregate.assign_object", model, products=[storey], relating_object=building
    )

    length_options = {"prefix": length_prefix} if length_prefix is not None else {}
    units = [
        ifcopenshell.api.run(
            "unit.add_si_unit",
            model,
            unit_type="LENGTHUNIT",
            **length_options,
        ),
        ifcopenshell.api.run("unit.add_si_unit", model, unit_type="AREAUNIT"),
        ifcopenshell.api.run("unit.add_si_unit", model, unit_type="VOLUMEUNIT"),
    ]
    ifcopenshell.api.run("unit.assign_unit", model, units=units)
    model_context = ifcopenshell.api.run("context.add_context", model, context_type="Model")
    body_context = ifcopenshell.api.run(
        "context.add_context",
        model,
        context_type="Model",
        context_identifier="Body",
        target_view="MODEL_VIEW",
        parent=model_context,
    )

    element_specs = (
        ("IfcWall", "Geometry Wall", "SOLIDWALL"),
        ("IfcDoor", "Geometry Door", "DOOR"),
        ("IfcWindow", "Geometry Window", "WINDOW"),
        ("IfcBeam", "Geometry Beam", "BEAM"),
        ("IfcColumn", "Geometry Column", "COLUMN"),
        ("IfcSlab", "Geometry Slab", "FLOOR"),
    )
    products: list[ifcopenshell.entity_instance] = []
    for index, (ifc_class, name, predefined_type) in enumerate(element_specs):
        product = ifcopenshell.api.run(
            "root.create_entity",
            model,
            ifc_class=ifc_class,
            predefined_type=predefined_type,
            name=name,
        )
        representation = ifcopenshell.api.run(
            "geometry.add_wall_representation",
            model,
            context=body_context,
            length=2.0,
            height=3.0,
            thickness=0.2,
        )
        ifcopenshell.api.run(
            "geometry.assign_representation",
            model,
            product=product,
            representation=representation,
        )
        placement = np.eye(4, dtype=np.float64)
        placement[:3, 3] = (10.0 + index * 3.0, 20.0, 30.0)
        if ifc_class == "IfcWall":
            placement[:2, :2] = ((0.0, -1.0), (1.0, 0.0))
        ifcopenshell.api.run(
            "geometry.edit_object_placement",
            model,
            product=product,
            matrix=placement,
            is_si=True,
        )
        products.append(product)

    products.append(
        ifcopenshell.api.run(
            "root.create_entity",
            model,
            ifc_class="IfcWall",
            predefined_type="SOLIDWALL",
            name="Wall Without Geometry",
        )
    )
    ifcopenshell.api.run(
        "spatial.assign_container",
        model,
        products=products,
        relating_structure=storey,
    )
    model.write(path)
    return path


@pytest.fixture
def geometry_ifc_path(tmp_path: Path) -> Path:
    """Create a metre-based IFC geometry fixture."""
    return _create_geometry_model(tmp_path / "geometry-metres.ifc", length_prefix=None)


@pytest.fixture
def millimetre_geometry_ifc_path(tmp_path: Path) -> Path:
    """Create an equivalent millimetre-based IFC geometry fixture."""
    return _create_geometry_model(tmp_path / "geometry-millimetres.ifc", length_prefix="MILLI")


@pytest.fixture(scope="session")
def external_ifc_path() -> Path:
    """Return the vendored buildingSMART reference model."""
    path = Path(__file__).parent / "fixtures" / "external" / "Building-Architecture.ifc"
    if not path.is_file():
        raise FileNotFoundError(f"External IFC fixture is missing: {path}")
    return path


@pytest.fixture(scope="session")
def postgres_test_url() -> Iterator[str]:
    """Migrate and expose an explicitly dedicated PostgreSQL test database."""
    url = os.environ.get("STRUCTURA_TEST_DATABASE_URL", "").strip()
    if not url:
        pytest.skip("STRUCTURA_TEST_DATABASE_URL is not configured")

    settings = DatabaseSettings(url=url)
    database_name = make_url(settings.url).database or ""
    if not database_name.endswith("_test"):
        pytest.fail("PostgreSQL integration tests require a database ending in '_test'")

    previous_url = os.environ.get("STRUCTURA_DATABASE_URL")
    os.environ["STRUCTURA_DATABASE_URL"] = url
    alembic_config = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    command.downgrade(alembic_config, "base")
    command.upgrade(alembic_config, "head")
    try:
        yield url
    finally:
        command.downgrade(alembic_config, "base")
        if previous_url is None:
            os.environ.pop("STRUCTURA_DATABASE_URL", None)
        else:
            os.environ["STRUCTURA_DATABASE_URL"] = previous_url


@pytest.fixture
def persistence_engine(postgres_test_url: str) -> Iterator[Engine]:
    """Return a clean engine backed by the migrated PostgreSQL test database."""
    engine = create_engine(postgres_test_url, pool_pre_ping=True)
    with engine.begin() as connection:
        connection.execute(
            text(
                "TRUNCATE TABLE analysis_artifacts, analysis_runs, element_metadata, "
                "model_revisions, projects CASCADE"
            )
        )
    try:
        yield engine
    finally:
        engine.dispose()
