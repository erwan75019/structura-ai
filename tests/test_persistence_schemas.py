"""Unit tests for persistence configuration and boundary schemas."""

from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest

from structura.bim.models import (
    BIMAnalysis,
    BIMElement,
    BIMStatistics,
    StoreyReference,
)
from structura.persistence import (
    AnalysisArtifactInput,
    AnalysisRunInput,
    AnalysisStatus,
    AnalysisType,
    DatabaseSettings,
    ElementMetadataInput,
    ElementMetadataSnapshot,
    PersistenceConfigurationError,
    ProjectInput,
    ProjectSnapshot,
    RevisionInput,
    RevisionSnapshot,
    RevisionSummarySnapshot,
)

VALID_URL = "postgresql+psycopg://structura:secret@localhost/structura_test"
STOREY_ID = "0" * 22
WALL_ID = "1" * 22


def _element(
    *,
    entity_id: int = 2,
    global_id: str = WALL_ID,
    ifc_class: str = "IfcWall",
    storey_global_id: str | None = STOREY_ID,
) -> ElementMetadataInput:
    return ElementMetadataInput(
        entity_id=entity_id,
        global_id=global_id,
        ifc_class=ifc_class,
        name="Wall",
        storey_global_id=storey_global_id,
        storey_name="Ground Floor" if storey_global_id else None,
        metadata={"load_bearing": True},
    )


def _revision(*elements: ElementMetadataInput) -> RevisionInput:
    return RevisionInput(
        source_filename="model.ifc",
        source_sha256="a" * 64,
        storage_key="projects/example/revisions/model.ifc",
        ifc_schema="IFC4",
        size_bytes=1024,
        elements=tuple(elements),
    )


def test_database_settings_load_and_redact_password() -> None:
    settings = DatabaseSettings.from_environment({"STRUCTURA_DATABASE_URL": VALID_URL})

    assert settings.url == VALID_URL
    assert "secret" not in settings.redacted_url()
    assert "***" in settings.redacted_url()


@pytest.mark.parametrize(
    ("environment", "message"),
    [
        ({}, "STRUCTURA_DATABASE_URL is required"),
        ({"STRUCTURA_DATABASE_URL": "://"}, "not valid"),
        ({"STRUCTURA_DATABASE_URL": "sqlite:///local.db"}, "requires PostgreSQL"),
        (
            {"STRUCTURA_DATABASE_URL": "postgresql://localhost/structura_test"},
            "psycopg driver",
        ),
        (
            {"STRUCTURA_DATABASE_URL": "postgresql+psycopg://localhost"},
            "database name",
        ),
    ],
)
def test_database_settings_reject_invalid_environment(
    environment: dict[str, str],
    message: str,
) -> None:
    with pytest.raises(PersistenceConfigurationError, match=message):
        DatabaseSettings.from_environment(environment)


@pytest.mark.parametrize(
    "overrides",
    [
        {"pool_size": 0},
        {"max_overflow": -1},
        {"pool_timeout_seconds": 0.0},
        {"statement_timeout_ms": 0},
        {"lock_timeout_ms": 0},
        {"idle_transaction_timeout_ms": 0},
    ],
)
def test_database_settings_reject_invalid_pool_values(overrides: dict[str, object]) -> None:
    with pytest.raises(PersistenceConfigurationError):
        DatabaseSettings(url=VALID_URL, **overrides)  # type: ignore[arg-type]


def test_project_input_normalizes_optional_description() -> None:
    assert ProjectInput("  Office  ", "   ") == ProjectInput("Office", None)

    with pytest.raises(ValueError, match="name cannot be empty"):
        ProjectInput("   ")
    with pytest.raises(ValueError, match="cannot exceed"):
        ProjectInput("x" * 201)


@pytest.mark.parametrize(
    "element",
    [
        {"entity_id": 0, "global_id": WALL_ID, "ifc_class": "IfcWall"},
        {"entity_id": 1, "global_id": "short", "ifc_class": "IfcWall"},
        {"entity_id": 1, "global_id": WALL_ID, "ifc_class": "Wall"},
        {
            "entity_id": 1,
            "global_id": WALL_ID,
            "ifc_class": "IfcWall",
            "storey_global_id": "invalid",
        },
        {
            "entity_id": 1,
            "global_id": WALL_ID,
            "ifc_class": "IfcWall",
            "metadata": {"invalid": float("nan")},
        },
        {
            "entity_id": 1,
            "global_id": WALL_ID,
            "ifc_class": "IfcWall",
            "metadata": [],
        },
    ],
)
def test_element_metadata_rejects_invalid_values(element: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        ElementMetadataInput(**element)  # type: ignore[arg-type]


def test_revision_validates_lineage_and_storey_references() -> None:
    storey = _element(
        entity_id=1,
        global_id=STOREY_ID,
        ifc_class="IfcBuildingStorey",
        storey_global_id=None,
    )
    revision = _revision(storey, _element())

    assert revision.elements[1].storey_global_id == STOREY_ID

    with pytest.raises(ValueError, match="reference an element"):
        _revision(_element())
    with pytest.raises(ValueError, match="IfcBuildingStorey"):
        _revision(_element(entity_id=1, global_id=STOREY_ID, storey_global_id=None), _element())


@pytest.mark.parametrize(
    "changes",
    [
        {"source_filename": ""},
        {"source_sha256": "A" * 64},
        {"storage_key": ""},
        {"ifc_schema": ""},
        {"size_bytes": 0},
    ],
)
def test_revision_rejects_invalid_lineage(changes: dict[str, object]) -> None:
    values: dict[str, object] = {
        "source_filename": "model.ifc",
        "source_sha256": "a" * 64,
        "storage_key": "models/model.ifc",
        "ifc_schema": "IFC4",
        "size_bytes": 1,
        "elements": (),
    }
    values.update(changes)

    with pytest.raises(ValueError):
        RevisionInput(**values)  # type: ignore[arg-type]


def test_revision_rejects_duplicate_ifc_identities() -> None:
    first = _element(storey_global_id=None)

    with pytest.raises(ValueError, match="duplicate IFC GlobalIds"):
        _revision(first, _element(entity_id=3, storey_global_id=None))
    with pytest.raises(ValueError, match="duplicate IFC entity IDs"):
        _revision(first, _element(global_id="2" * 22, storey_global_id=None))


def test_revision_maps_existing_bim_analysis() -> None:
    analysis = BIMAnalysis(
        source="models/office.ifc",
        schema="IFC4",
        elements=(
            BIMElement(1, STOREY_ID, "Ground", "IfcBuildingStorey", None, None),
            BIMElement(
                2,
                WALL_ID,
                "Wall",
                "IfcWall",
                "SOLIDWALL",
                StoreyReference(STOREY_ID, "Ground"),
            ),
        ),
        statistics=BIMStatistics(2, 1, 1, {}, (), 0),
    )

    revision = RevisionInput.from_analysis(
        analysis,
        source_sha256="b" * 64,
        storage_key="projects/office/model.ifc",
        size_bytes=2048,
    )

    assert revision.source_filename == "office.ifc"
    assert revision.elements[1].predefined_type == "SOLIDWALL"
    assert revision.elements[1].storey_global_id == STOREY_ID


def test_snapshot_serialization_is_json_compatible() -> None:
    now = datetime(2026, 11, 29, tzinfo=UTC)
    project_id = uuid4()
    element = ElementMetadataSnapshot(
        entity_id=2,
        global_id=WALL_ID,
        ifc_class="IfcWall",
        name="Wall",
        predefined_type="SOLIDWALL",
        storey_global_id=STOREY_ID,
        storey_name="Ground",
        metadata={"phase": "existing"},
    )
    project = ProjectSnapshot(project_id, "Office", None, now, now)
    revision = RevisionSnapshot(
        id=UUID("00000000-0000-0000-0000-000000000001"),
        project_id=project_id,
        revision_number=1,
        source_filename="office.ifc",
        source_sha256="c" * 64,
        storage_key="projects/office/model.ifc",
        ifc_schema="IFC4",
        size_bytes=42,
        created_at=now,
        elements=(element,),
    )

    assert project.to_dict()["id"] == str(project_id)
    assert revision.to_dict()["element_count"] == 1
    assert revision.to_dict()["elements"] == [element.to_dict()]

    summary = RevisionSummarySnapshot(
        id=revision.id,
        project_id=project_id,
        revision_number=1,
        source_filename="office.ifc",
        source_sha256="c" * 64,
        storage_key="projects/office/model.ifc",
        ifc_schema="IFC4",
        size_bytes=42,
        element_count=1,
        created_at=now,
    )
    assert summary.to_dict()["element_count"] == 1


def test_analysis_inputs_validate_provenance_and_json() -> None:
    run = AnalysisRunInput(
        AnalysisType.MESH,
        " 0.1.0 ",
        " 1 ",
        {"tolerance": 1.0e-9},
    )
    artifact = AnalysisArtifactInput(
        " report ",
        "analyses/report.json",
        "application/json",
        "a" * 64,
        42,
    )

    assert run.engine_version == "0.1.0"
    assert run.analysis_type is AnalysisType.MESH
    assert artifact.kind == "report"
    assert AnalysisStatus.SUCCEEDED.value == "succeeded"

    with pytest.raises(ValueError):
        AnalysisRunInput(AnalysisType.BIM, "", "1")
    with pytest.raises(ValueError):
        AnalysisRunInput("unsupported", "1", "1")  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        AnalysisRunInput(AnalysisType.BIM, "1", "1", [])  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        AnalysisArtifactInput("report", "key", "application/json", "bad", 1)
    with pytest.raises(ValueError):
        AnalysisArtifactInput("report", "key", "application/json", "a" * 64, 0)
