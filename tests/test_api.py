"""Integration tests for validated IFC ingestion and analysis REST routes."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from structura.api import APISettings, create_app
from structura.api.services import APIService
from structura.api.storage import ArtifactStorage
from structura.bim.exceptions import IFCValidationError
from structura.geometry.exceptions import GeometryError, GLBExportError
from structura.persistence import PersistenceStore, ProjectInput

pytestmark = pytest.mark.integration


@pytest.fixture
def api_context(
    persistence_engine: Engine,
    tmp_path: Path,
) -> tuple[TestClient, ArtifactStorage]:
    """Run the API against migrated PostgreSQL and isolated artifact storage."""
    storage = ArtifactStorage(tmp_path / "artifacts")
    application = create_app(
        APISettings(
            storage_root=storage.root,
            max_upload_bytes=2 * 1024 * 1024,
            multipart_overhead_bytes=64 * 1024,
        ),
        store=PersistenceStore(engine=persistence_engine),
        storage=storage,
    )
    with TestClient(application) as client:
        yield client, storage


def _create_project(client: TestClient, name: str = "API project") -> str:
    response = client.post(
        "/api/v1/projects",
        json={"name": name, "description": "REST integration"},
    )
    assert response.status_code == 201
    return str(response.json()["id"])


def _upload(client: TestClient, project_id: str, path: Path) -> dict[str, object]:
    with path.open("rb") as source:
        response = client.post(
            f"/api/v1/projects/{project_id}/revisions",
            files={"file": (path.name, source, "application/ifc")},
        )
    assert response.status_code == 201
    return response.json()


def test_openapi_health_project_crud_and_structured_errors(
    api_context: tuple[TestClient, ArtifactStorage],
) -> None:
    client, _ = api_context
    health = client.get("/api/v1/health", headers={"X-Request-ID": "test-request"})
    assert health.json() == {"status": "ok", "version": "0.1.0"}
    assert health.headers["x-request-id"] == "test-request"

    openapi = client.get("/openapi.json").json()
    assert openapi["info"]["title"] == "STRUCTURA AI API"
    assert "/api/v1/projects/{project_id}/revisions" in openapi["paths"]
    assert "/api/v1/revisions/{revision_id}/glb" in openapi["paths"]
    assert "ErrorResponse" in openapi["components"]["schemas"]
    upload_responses = openapi["paths"]["/api/v1/projects/{project_id}/revisions"]["post"][
        "responses"
    ]
    assert {"200", "201"} <= set(upload_responses)
    assert "X-Request-ID" in upload_responses["201"]["headers"]
    glb_response = openapi["paths"]["/api/v1/revisions/{revision_id}/glb"]["post"]["responses"][
        "200"
    ]
    assert "X-Analysis-Run-ID" in glb_response["headers"]
    geometry_schema = openapi["components"]["schemas"]["GeometryMeshResponse"]
    mesh_schema = openapi["components"]["schemas"]["MeshMetricsResponse"]
    assert {"vertices", "faces", "local_to_world"} <= set(geometry_schema["properties"])
    assert {"surface_area_m2", "volume_reliable"} <= set(mesh_schema["properties"])

    project_ids = [_create_project(client, f"Project {index}") for index in range(2)]
    first_page = client.get("/api/v1/projects", params={"limit": 1}).json()
    second_page = client.get(
        "/api/v1/projects",
        params={"limit": 1, "after_id": first_page["next_cursor"]},
    ).json()
    assert {item["id"] for item in first_page["items"] + second_page["items"]} == set(project_ids)
    assert client.get(f"/api/v1/projects/{project_ids[0]}").status_code == 200

    invalid = client.post(
        "/api/v1/projects",
        json={"name": "   ", "undocumented": True},
        headers={"X-Request-ID": "validation-case"},
    )
    assert invalid.status_code == 422
    assert invalid.json()["error"]["code"] == "request_validation_failed"
    assert invalid.json()["error"]["request_id"] == "validation-case"

    missing = client.get(f"/api/v1/projects/{uuid4()}")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "resource_not_found"


def test_ifc_upload_round_trip_and_idempotency(
    api_context: tuple[TestClient, ArtifactStorage],
    sample_ifc_path: Path,
) -> None:
    client, storage = api_context
    project_id = _create_project(client)
    uploaded = _upload(client, project_id, sample_ifc_path)
    revision = uploaded["revision"]
    assert isinstance(revision, dict)
    revision_id = str(revision["id"])

    assert uploaded["created"] is True
    assert revision["source_filename"] == sample_ifc_path.name
    assert uploaded["analysis_run"]["status"] == "succeeded"
    detail = client.get(f"/api/v1/revisions/{revision_id}")
    assert detail.status_code == 200
    assert detail.json()["element_count"] == 7
    assert {item["ifc_class"] for item in detail.json()["elements"]} >= {
        "IfcWall",
        "IfcDoor",
        "IfcBuildingStorey",
    }

    with sample_ifc_path.open("rb") as source:
        repeated = client.post(
            f"/api/v1/projects/{project_id}/revisions",
            files={"file": (sample_ifc_path.name, source, "application/octet-stream")},
        )
    assert repeated.status_code == 200
    assert repeated.json()["created"] is False
    assert repeated.json()["revision"]["id"] == revision_id
    assert repeated.json()["analysis_run"]["id"] == uploaded["analysis_run"]["id"]

    revisions = client.get(f"/api/v1/projects/{project_id}/revisions").json()
    assert len(revisions["items"]) == 1
    history = client.get(f"/api/v1/revisions/{revision_id}/analysis-runs").json()
    assert len(history["items"]) == 1
    stored_path = storage.resolve(str(revision["storage_key"]), require_file=True)
    assert stored_path.read_bytes() == sample_ifc_path.read_bytes()
    assert list((storage.root / ".staging").iterdir()) == []


@pytest.mark.parametrize(
    ("filename", "media_type", "content", "expected_code"),
    [
        ("model.ifczip", "application/octet-stream", b"content", "unsupported_file_type"),
        ("model.ifc", "application/zip", b"content", "unsupported_media_type"),
        ("model.ifc", "application/ifc", b"", "empty_upload"),
        ("model.ifc", "application/ifc", b"not an IFC", "ifc_processing_failed"),
    ],
)
def test_ifc_upload_validation_and_cleanup(
    api_context: tuple[TestClient, ArtifactStorage],
    filename: str,
    media_type: str,
    content: bytes,
    expected_code: str,
) -> None:
    client, storage = api_context
    project_id = _create_project(client)
    response = client.post(
        f"/api/v1/projects/{project_id}/revisions",
        files={"file": (filename, content, media_type)},
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == expected_code
    staging = storage.root / ".staging"
    assert not staging.exists() or list(staging.iterdir()) == []


def test_upload_file_and_raw_request_size_limits(
    persistence_engine: Engine,
    tmp_path: Path,
) -> None:
    storage = ArtifactStorage(tmp_path / "limited")
    application = create_app(
        APISettings(
            storage_root=storage.root,
            max_upload_bytes=16,
            multipart_overhead_bytes=64 * 1024,
        ),
        store=PersistenceStore(engine=persistence_engine),
        storage=storage,
    )
    with TestClient(application) as client:
        project_id = _create_project(client)
        file_limited = client.post(
            f"/api/v1/projects/{project_id}/revisions",
            files={"file": ("large.ifc", b"x" * 32, "application/ifc")},
        )
        request_limited = client.post(
            f"/api/v1/projects/{project_id}/revisions",
            files={"file": ("huge.ifc", b"x" * (70 * 1024), "application/ifc")},
        )

    assert file_limited.status_code == 413
    assert file_limited.json()["error"]["code"] == "upload_too_large"
    assert request_limited.status_code == 413
    assert request_limited.json()["error"]["code"] == "request_too_large"


def test_geometry_mesh_glb_and_analysis_history_endpoints(
    api_context: tuple[TestClient, ArtifactStorage],
    geometry_ifc_path: Path,
) -> None:
    client, _ = api_context
    project_id = _create_project(client, "Geometry API")
    uploaded = _upload(client, project_id, geometry_ifc_path)
    revision_id = uploaded["revision"]["id"]

    geometry = client.post(
        f"/api/v1/revisions/{revision_id}/geometry",
        params={"coordinate_space": "world"},
    )
    assert geometry.status_code == 200
    assert geometry.json()["run"]["status"] == "succeeded"
    assert geometry.json()["result"]["source"] == geometry_ifc_path.name
    assert geometry.json()["result"]["statistics"]["extracted_elements"] == 6

    mesh = client.post(
        f"/api/v1/revisions/{revision_id}/mesh-quality",
        params={"absolute_tolerance_m": 1.0e-9, "relative_tolerance": 1.0e-9},
    )
    assert mesh.status_code == 200
    assert mesh.json()["result"]["source"] == geometry_ifc_path.name
    assert mesh.json()["result"]["statistics"]["analyzed_elements"] == 6
    invalid_tolerance = client.post(
        f"/api/v1/revisions/{revision_id}/mesh-quality",
        params={"absolute_tolerance_m": "inf"},
    )
    assert invalid_tolerance.status_code == 422
    assert invalid_tolerance.json()["error"]["code"] == "invalid_tolerance"

    glb = client.post(f"/api/v1/revisions/{revision_id}/glb")
    assert glb.status_code == 200
    assert glb.headers["content-type"] == "model/gltf-binary"
    assert glb.content[:4] == b"glTF"
    glb_run = client.get(f"/api/v1/analysis-runs/{glb.headers['x-analysis-run-id']}")
    assert glb_run.json()["artifacts"][0]["sha256"]

    history = client.get(f"/api/v1/revisions/{revision_id}/analysis-runs")
    assert history.status_code == 200
    assert {item["analysis_type"] for item in history.json()["items"]} == {
        "bim",
        "geometry",
        "mesh",
        "glb",
    }


def test_missing_artifact_and_engine_failure_are_recorded(
    api_context: tuple[TestClient, ArtifactStorage],
    geometry_ifc_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, storage = api_context
    project_id = _create_project(client, "Failure API")
    uploaded = _upload(client, project_id, geometry_ifc_path)
    revision = uploaded["revision"]
    revision_id = revision["id"]

    source = storage.resolve(str(revision["storage_key"]), require_file=True)
    source.unlink()
    missing = client.post(f"/api/v1/revisions/{revision_id}/geometry")
    assert missing.status_code == 409
    assert missing.json()["error"]["code"] == "artifact_not_found"

    source.parent.mkdir(parents=True, exist_ok=True)
    source.write_bytes(geometry_ifc_path.read_bytes())

    def fail_geometry(*_: object, **__: object) -> None:
        raise GeometryError("controlled geometry failure")

    monkeypatch.setattr("structura.api.services.GeometryEngine.extract", fail_geometry)
    failed = client.post(f"/api/v1/revisions/{revision_id}/geometry")
    assert failed.status_code == 422
    history = client.get(f"/api/v1/revisions/{revision_id}/analysis-runs").json()["items"]
    assert history[-1]["status"] == "failed"
    assert history[-1]["error_code"] == "GEOMETRYERROR"
    assert history[-1]["error_message"] == "Analysis engine execution failed"


def test_concurrent_identical_ingestion_is_atomic(
    persistence_engine: Engine,
    tmp_path: Path,
    sample_ifc_path: Path,
) -> None:
    store = PersistenceStore(engine=persistence_engine)
    storage = ArtifactStorage(tmp_path / "concurrent-artifacts")
    service = APIService(store, storage, maximum_upload_bytes=2 * 1024 * 1024)
    project = store.create_project(ProjectInput("Concurrent ingestion"))
    content = sample_ifc_path.read_bytes()

    def ingest() -> object:
        return service.ingest_ifc(
            project.id,
            BytesIO(content),
            filename=sample_ifc_path.name,
            content_type="application/ifc",
        )

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(lambda _: ingest(), range(2)))

    assert sorted(result.created for result in results) == [False, True]
    assert len({result.revision.id for result in results}) == 1
    assert len({result.analysis_run.id for result in results}) == 1
    history = store.list_analysis_runs(results[0].revision.id)
    assert len(history.items) == 1


def test_glb_write_failure_is_safe_and_terminal(
    api_context: tuple[TestClient, ArtifactStorage],
    geometry_ifc_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, _ = api_context
    project_id = _create_project(client, "GLB failure")
    uploaded = _upload(client, project_id, geometry_ifc_path)
    revision_id = uploaded["revision"]["id"]

    def fail_export(*_: object, **__: object) -> None:
        error = OSError("controlled disk failure")
        raise GLBExportError(Path("hidden-output.glb"), "write failed") from error

    monkeypatch.setattr("structura.api.services.GLBExportEngine.export", fail_export)
    response = client.post(f"/api/v1/revisions/{revision_id}/glb")

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "artifact_write_failed"
    assert "hidden-output" not in response.text
    history = client.get(f"/api/v1/revisions/{revision_id}/analysis-runs").json()["items"]
    assert history[-1]["status"] == "failed"
    assert history[-1]["error_code"] == "GLBEXPORTERROR"


def test_ifc_validation_diagnostics_are_bounded_and_redacted(
    api_context: tuple[TestClient, ArtifactStorage],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, _ = api_context
    project_id = _create_project(client, "Validation diagnostics")
    issues = tuple(f"Issue {index} at /secret/path/element: {'x' * 400}" for index in range(25))

    def fail_validation(*_: object, **__: object) -> None:
        raise IFCValidationError(Path("/secret/source.ifc"), issues)

    monkeypatch.setattr("structura.api.services.BIMEngine.analyze", fail_validation)
    response = client.post(
        f"/api/v1/projects/{project_id}/revisions",
        files={"file": ("invalid.ifc", b"ISO-10303-21;", "application/ifc")},
    )

    assert response.status_code == 422
    details = response.json()["error"]["details"]
    assert len(details["issues"]) == 20
    assert details["truncated"] is True
    assert all(len(issue) <= 300 for issue in details["issues"])
    assert "/secret/" not in response.text
