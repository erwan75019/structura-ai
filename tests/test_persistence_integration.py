"""PostgreSQL integration tests for migrations and transactional persistence."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import Engine, create_engine, inspect, text
from sqlalchemy.exc import IntegrityError

from structura.bim import BIMEngine
from structura.persistence import (
    AnalysisArtifactInput,
    AnalysisRunInput,
    AnalysisRunNotFoundError,
    AnalysisStatus,
    AnalysisType,
    DatabaseSettings,
    ElementMetadataInput,
    ElementNotFoundError,
    InvalidAnalysisStateError,
    PersistenceConflictError,
    PersistenceStore,
    ProjectInput,
    ProjectNotFoundError,
    RevisionInput,
    RevisionNotFoundError,
)
from structura.persistence.models import (
    AnalysisArtifactRecord,
    AnalysisRunRecord,
    ElementMetadataRecord,
    ModelRevisionRecord,
    ProjectRecord,
)

pytestmark = pytest.mark.integration


@pytest.fixture
def persistence_engine(postgres_test_url: str) -> Engine:
    """Return a clean engine backed by the migrated test database."""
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


def _revision(
    *,
    digest_character: str = "a",
    storage_suffix: str = "one",
) -> RevisionInput:
    return RevisionInput(
        source_filename=f"{storage_suffix}.ifc",
        source_sha256=digest_character * 64,
        storage_key=f"projects/example/{storage_suffix}.ifc",
        ifc_schema="IFC4",
        size_bytes=128,
        elements=(),
    )


def test_migration_defines_required_tables_constraints_and_indexes(
    persistence_engine: Engine,
) -> None:
    inspector = inspect(persistence_engine)

    assert set(inspector.get_table_names()) >= {
        "alembic_version",
        "projects",
        "model_revisions",
        "element_metadata",
        "analysis_runs",
        "analysis_artifacts",
    }
    revision_constraints = {
        item["name"] for item in inspector.get_unique_constraints("model_revisions")
    }
    element_constraints = {
        item["name"] for item in inspector.get_unique_constraints("element_metadata")
    }
    foreign_keys = {item["name"] for item in inspector.get_foreign_keys("element_metadata")}
    indexes = {item["name"] for item in inspector.get_indexes("element_metadata")}
    check_constraints = {
        item["name"]
        for table_name in ("projects", "model_revisions", "element_metadata", "analysis_runs")
        for item in inspector.get_check_constraints(table_name)
    }

    assert revision_constraints >= {
        "project_revision_number",
        "project_source_sha256",
        "storage_key",
    }
    assert element_constraints >= {"revision_global_id", "revision_entity_id"}
    assert foreign_keys >= {
        "fk_element_metadata_revision_id_model_revisions",
        "same_revision_storey",
    }
    assert indexes >= {
        "ix_element_metadata_revision_class",
        "ix_element_metadata_revision_storey",
    }
    assert check_constraints >= {
        "ck_projects_name_length",
        "ck_model_revisions_source_sha256_format",
        "ck_element_metadata_metadata_object",
        "ck_analysis_runs_status_fields_consistent",
    }


def test_project_and_revision_round_trip_preserves_bim_metadata(
    persistence_engine: Engine,
    sample_ifc_path: Path,
) -> None:
    analysis = BIMEngine().analyze(sample_ifc_path)
    source_bytes = sample_ifc_path.read_bytes()
    store = PersistenceStore(engine=persistence_engine)
    project = store.create_project(ProjectInput("Office", "Reference project"))
    revision_input = RevisionInput.from_analysis(
        analysis,
        source_sha256=sha256(source_bytes).hexdigest(),
        storage_key=f"projects/{project.id}/revisions/1/source.ifc",
        size_bytes=len(source_bytes),
    )

    created = store.add_revision(project.id, revision_input)
    loaded = store.get_revision(created.id)

    assert store.get_project(project.id) == project
    assert store.list_projects().items == (project,)
    assert store.list_revisions(project.id).items[0].id == loaded.id
    assert loaded.revision_number == 1
    assert loaded.element_count == analysis.statistics.total_elements
    persisted_elements = {element.global_id: element for element in loaded.elements}
    assert set(persisted_elements) == {element.global_id for element in analysis.elements}
    assert [element.entity_id for element in loaded.elements] == sorted(
        element.entity_id for element in loaded.elements
    )
    wall = next(element for element in loaded.elements if element.ifc_class == "IfcWall")
    assert wall.storey_global_id is not None
    assert loaded.to_dict()["element_count"] == analysis.statistics.total_elements


def test_sequential_revisions_and_integrity_conflicts(persistence_engine: Engine) -> None:
    store = PersistenceStore(engine=persistence_engine)
    project = store.create_project(ProjectInput("Station"))

    first = store.add_revision(project.id, _revision())
    second = store.add_revision(
        project.id,
        _revision(digest_character="b", storage_suffix="two"),
    )

    assert (first.revision_number, second.revision_number) == (1, 2)
    duplicate = store.add_revision(
        project.id,
        _revision(digest_character="a", storage_suffix="duplicate-hash"),
    )
    assert duplicate.id == first.id
    assert store.get_revision_by_sha256(project.id, "a" * 64).id == first.id
    with pytest.raises(PersistenceConflictError, match="already exist"):
        store.add_revision(
            project.id,
            RevisionInput(
                source_filename="duplicate-key.ifc",
                source_sha256="c" * 64,
                storage_key="projects/example/two.ifc",
                ifc_schema="IFC4",
                size_bytes=128,
                elements=(),
            ),
        )
    assert [item.revision_number for item in store.list_revisions(project.id).items] == [1, 2]

    with pytest.raises(PersistenceConflictError, match="different revision metadata"):
        store.add_revision(
            project.id,
            RevisionInput(
                source_filename="mismatch.ifc",
                source_sha256="a" * 64,
                storage_key="projects/example/mismatch.ifc",
                ifc_schema="IFC4",
                size_bytes=999,
                elements=(),
            ),
        )


def test_missing_records_raise_domain_errors(persistence_engine: Engine) -> None:
    store = PersistenceStore(engine=persistence_engine)
    missing_id = uuid4()

    with pytest.raises(ProjectNotFoundError):
        store.get_project(missing_id)
    with pytest.raises(ProjectNotFoundError):
        store.list_revisions(missing_id)
    with pytest.raises(ProjectNotFoundError):
        store.add_revision(missing_id, _revision())
    with pytest.raises(RevisionNotFoundError):
        store.get_revision(missing_id)
    with pytest.raises(RevisionNotFoundError):
        store.get_revision_by_sha256(missing_id, "a" * 64)
    with pytest.raises(ElementNotFoundError):
        store.get_element(missing_id, "0" * 22)


def test_concurrent_revision_allocation_is_serialized(persistence_engine: Engine) -> None:
    store = PersistenceStore(engine=persistence_engine)
    project = store.create_project(ProjectInput("Concurrent project"))

    def append_revision(arguments: tuple[str, str]) -> int:
        digest_character, suffix = arguments
        return store.add_revision(
            project.id,
            _revision(digest_character=digest_character, storage_suffix=suffix),
        ).revision_number

    with ThreadPoolExecutor(max_workers=2) as executor:
        numbers = list(executor.map(append_revision, (("d", "first"), ("e", "second"))))

    assert sorted(numbers) == [1, 2]


def test_bounded_project_revision_and_element_queries(persistence_engine: Engine) -> None:
    store = PersistenceStore(engine=persistence_engine)
    projects = [store.create_project(ProjectInput(f"Project {index}")) for index in range(3)]

    first_page = store.list_projects(limit=2)
    second_page = store.list_projects(limit=2, after_id=first_page.next_cursor)
    assert first_page.next_cursor is not None
    assert {item.id for item in (*first_page.items, *second_page.items)} == {
        item.id for item in projects
    }

    project = projects[0]
    first_revision = store.add_revision(project.id, _revision())
    store.add_revision(project.id, _revision(digest_character="b", storage_suffix="two"))
    revision_page = store.list_revisions(project.id, limit=1)
    assert revision_page.items[0].id == first_revision.id
    assert revision_page.next_cursor == 1
    assert (
        store.list_revisions(
            project.id,
            limit=1,
            after_revision_number=revision_page.next_cursor,
        )
        .items[0]
        .revision_number
        == 2
    )

    storey_id = "0" * 22
    metadata_revision = store.add_revision(
        project.id,
        RevisionInput(
            source_filename="elements.ifc",
            source_sha256="c" * 64,
            storage_key="projects/elements.ifc",
            ifc_schema="IFC4",
            size_bytes=128,
            elements=(
                ElementMetadataInput(1, storey_id, "IfcBuildingStorey"),
                ElementMetadataInput(2, "1" * 22, "IfcWall", storey_global_id=storey_id),
                ElementMetadataInput(3, "2" * 22, "IfcDoor", storey_global_id=storey_id),
            ),
        ),
    )
    element_page = store.list_elements(metadata_revision.id, limit=2)
    assert [element.entity_id for element in element_page.items] == [1, 2]
    assert element_page.next_cursor == 2
    assert (
        store.list_elements(
            metadata_revision.id,
            ifc_class="IfcDoor",
        )
        .items[0]
        .global_id
        == "2" * 22
    )
    assert (
        store.list_elements(
            metadata_revision.id,
            storey_global_id=storey_id,
        )
        .items[0]
        .ifc_class
        == "IfcWall"
    )
    assert store.get_element(metadata_revision.id, "1" * 22).entity_id == 2


def test_analysis_history_lifecycle_and_artifact_lineage(persistence_engine: Engine) -> None:
    store = PersistenceStore(engine=persistence_engine)
    project = store.create_project(ProjectInput("Analysis project"))
    revision = store.add_revision(project.id, _revision())
    pending = store.create_analysis_run(
        revision.id,
        AnalysisRunInput(
            analysis_type=AnalysisType.MESH,
            engine_version="0.1.0",
            output_schema_version="1",
            parameters={"absolute_tolerance_m": 1.0e-9},
        ),
    )
    assert pending.status is AnalysisStatus.PENDING

    running = store.start_analysis_run(pending.id)
    assert running.status is AnalysisStatus.RUNNING
    assert running.started_at is not None

    completed = store.complete_analysis_run(
        running.id,
        summary={"elements": 7, "invalid_meshes": 0},
        artifacts=(
            AnalysisArtifactInput(
                kind="mesh-report",
                storage_key=f"analyses/{running.id}/mesh.json",
                media_type="application/json",
                sha256="9" * 64,
                size_bytes=4096,
            ),
        ),
    )
    assert completed.status is AnalysisStatus.SUCCEEDED
    assert completed.artifacts[0].sha256 == "9" * 64
    assert store.get_analysis_run(completed.id).to_dict() == completed.to_dict()
    assert store.list_analysis_runs(revision.id, limit=1).items == (completed,)
    with pytest.raises(InvalidAnalysisStateError):
        store.start_analysis_run(completed.id)

    failed_run = store.create_analysis_run(
        revision.id,
        AnalysisRunInput(AnalysisType.GLB, "0.1.0", "1"),
    )
    store.start_analysis_run(failed_run.id)
    failed = store.fail_analysis_run(
        failed_run.id,
        error_code="GEOMETRY_INVALID",
        error_message="Degenerate triangle",
    )
    assert failed.status is AnalysisStatus.FAILED
    assert failed.error_code == "GEOMETRY_INVALID"

    pending_cancel = store.create_analysis_run(
        revision.id,
        AnalysisRunInput(AnalysisType.GEOMETRY, "0.1.0", "1"),
    )
    cancelled_pending = store.cancel_analysis_run(pending_cancel.id)
    assert cancelled_pending.status is AnalysisStatus.CANCELLED
    assert cancelled_pending.started_at == cancelled_pending.finished_at

    running_cancel = store.create_analysis_run(
        revision.id,
        AnalysisRunInput(AnalysisType.BIM, "0.1.0", "1"),
    )
    started_cancel = store.start_analysis_run(running_cancel.id)
    cancelled_running = store.cancel_analysis_run(started_cancel.id)
    assert cancelled_running.status is AnalysisStatus.CANCELLED
    assert cancelled_running.started_at == started_cancel.started_at
    with pytest.raises(InvalidAnalysisStateError):
        store.cancel_analysis_run(cancelled_running.id)

    first_page = store.list_analysis_runs(revision.id, limit=2)
    assert first_page.next_cursor is not None
    second_page = store.list_analysis_runs(
        revision.id,
        limit=2,
        after_id=first_page.next_cursor,
    )
    assert {run.id for run in (*first_page.items, *second_page.items)} == {
        completed.id,
        failed.id,
        cancelled_pending.id,
        cancelled_running.id,
    }
    with pytest.raises(AnalysisRunNotFoundError):
        store.list_analysis_runs(revision.id, after_id=uuid4())


def test_analysis_history_reports_missing_records(persistence_engine: Engine) -> None:
    store = PersistenceStore(engine=persistence_engine)

    with pytest.raises(AnalysisRunNotFoundError):
        store.get_analysis_run(uuid4())
    with pytest.raises(AnalysisRunNotFoundError):
        store.start_analysis_run(uuid4())


def test_database_rejects_cross_revision_storey_reference(persistence_engine: Engine) -> None:
    store = PersistenceStore(engine=persistence_engine)
    project = store.create_project(ProjectInput("Integrity project"))
    first = store.add_revision(project.id, _revision())
    second = store.add_revision(
        project.id,
        _revision(digest_character="f", storage_suffix="second"),
    )
    storey_global_id = "0" * 22

    with pytest.raises(IntegrityError), persistence_engine.begin() as connection:
        connection.execute(
            ElementMetadataRecord.__table__.insert(),
            {
                "revision_id": first.id,
                "entity_id": 1,
                "global_id": storey_global_id,
                "ifc_class": "IfcBuildingStorey",
                "metadata": {},
            },
        )
        connection.execute(
            ElementMetadataRecord.__table__.insert(),
            {
                "revision_id": second.id,
                "entity_id": 2,
                "global_id": "1" * 22,
                "ifc_class": "IfcWall",
                "storey_global_id": storey_global_id,
                "metadata": {},
            },
        )


@pytest.mark.parametrize(
    ("table_name", "invalid_values"),
    [
        ("project", {"name": " "}),
        ("revision", {"revision_number": 0}),
        ("revision", {"source_filename": " "}),
        ("revision", {"source_sha256": "INVALID"}),
        ("revision", {"storage_key": " "}),
        ("revision", {"ifc_schema": " "}),
        ("revision", {"size_bytes": 0}),
        ("revision", {"element_count": -1}),
        ("element", {"entity_id": 0}),
        ("element", {"global_id": "INVALID"}),
        ("element", {"ifc_class": "Wall"}),
        ("element", {"storey_global_id": "INVALID"}),
        ("element", {"metadata": []}),
        ("analysis", {"analysis_type": "invalid"}),
        ("analysis", {"status": "invalid"}),
        ("analysis", {"status": "running"}),
        ("analysis", {"engine_version": " "}),
        ("analysis", {"output_schema_version": " "}),
        ("analysis", {"parameters": []}),
        ("analysis", {"summary": []}),
        ("artifact", {"kind": " "}),
        ("artifact", {"storage_key": " "}),
        ("artifact", {"media_type": " "}),
        ("artifact", {"sha256": "INVALID"}),
        ("artifact", {"size_bytes": 0}),
    ],
)
def test_postgresql_check_constraints_reject_invalid_rows(
    persistence_engine: Engine,
    table_name: str,
    invalid_values: dict[str, object],
) -> None:
    store = PersistenceStore(engine=persistence_engine)
    project = store.create_project(ProjectInput("Constraint project"))
    revision = store.add_revision(project.id, _revision())
    analysis = store.create_analysis_run(
        revision.id,
        AnalysisRunInput(AnalysisType.BIM, "0.1.0", "1"),
    )
    rows: dict[str, tuple[object, dict[str, object]]] = {
        "project": (
            ProjectRecord.__table__,
            {"id": uuid4(), "name": "Valid"},
        ),
        "revision": (
            ModelRevisionRecord.__table__,
            {
                "id": uuid4(),
                "project_id": project.id,
                "revision_number": 2,
                "source_filename": "valid.ifc",
                "source_sha256": "8" * 64,
                "storage_key": f"constraints/{uuid4()}.ifc",
                "ifc_schema": "IFC4",
                "size_bytes": 1,
                "element_count": 0,
            },
        ),
        "element": (
            ElementMetadataRecord.__table__,
            {
                "revision_id": revision.id,
                "entity_id": 1,
                "global_id": "7" * 22,
                "ifc_class": "IfcWall",
                "metadata": {},
            },
        ),
        "analysis": (
            AnalysisRunRecord.__table__,
            {
                "id": uuid4(),
                "revision_id": revision.id,
                "analysis_type": "bim",
                "status": "pending",
                "engine_version": "0.1.0",
                "output_schema_version": "1",
                "parameters": {},
            },
        ),
        "artifact": (
            AnalysisArtifactRecord.__table__,
            {
                "id": uuid4(),
                "analysis_run_id": analysis.id,
                "kind": "report",
                "storage_key": f"constraints/{uuid4()}.json",
                "media_type": "application/json",
                "sha256": "6" * 64,
                "size_bytes": 1,
            },
        ),
    }
    table, values = rows[table_name]
    values.update(invalid_values)

    with pytest.raises(IntegrityError), persistence_engine.begin() as connection:
        connection.execute(table.insert(), values)  # type: ignore[union-attr]


def test_project_delete_is_restricted_to_preserve_history(persistence_engine: Engine) -> None:
    store = PersistenceStore(engine=persistence_engine)
    project = store.create_project(ProjectInput("Disposable project"))
    storey_id = "0" * 22
    revision_data = RevisionInput(
        source_filename="cascade.ifc",
        source_sha256="a" * 64,
        storage_key="projects/cascade/source.ifc",
        ifc_schema="IFC4",
        size_bytes=128,
        elements=(
            ElementMetadataInput(1, storey_id, "IfcBuildingStorey"),
            ElementMetadataInput(
                2,
                "1" * 22,
                "IfcWall",
                storey_global_id=storey_id,
            ),
        ),
    )
    revision = store.add_revision(project.id, revision_data)

    with pytest.raises(IntegrityError), persistence_engine.begin() as connection:
        connection.execute(text("DELETE FROM projects WHERE id = :id"), {"id": project.id})

    assert store.get_revision(revision.id).element_count == 2


def test_owned_store_context_disposes_without_losing_data(postgres_test_url: str) -> None:
    settings = DatabaseSettings(url=postgres_test_url, pool_size=1, max_overflow=0)
    with PersistenceStore(settings) as store:
        project = store.create_project(ProjectInput("Context-managed"))

    verification_engine = create_engine(postgres_test_url)
    try:
        with verification_engine.connect() as connection:
            persisted_id = connection.scalar(
                text("SELECT id FROM projects WHERE id = :id"),
                {"id": project.id},
            )
        assert persisted_id == project.id
    finally:
        verification_engine.dispose()
