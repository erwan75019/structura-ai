"""Unit tests for API configuration and safe artifact storage."""

from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path
from uuid import uuid4

import pytest

from structura.api.config import APISettings
from structura.api.errors import (
    APIConfigurationError,
    ArtifactNotFoundError,
    UploadTooLargeError,
    UploadValidationError,
)
from structura.api.storage import ArtifactStorage


def test_api_settings_load_environment_and_limits(tmp_path: Path) -> None:
    settings = APISettings.from_environment(
        {
            "STRUCTURA_STORAGE_ROOT": str(tmp_path / "objects"),
            "STRUCTURA_MAX_UPLOAD_BYTES": "2048",
            "STRUCTURA_MULTIPART_OVERHEAD_BYTES": "65536",
        }
    )

    assert settings.storage_root == tmp_path / "objects"
    assert settings.max_upload_bytes == 2048
    assert settings.max_request_bytes == 67584


@pytest.mark.parametrize(
    "settings",
    [
        {"max_upload_bytes": 0},
        {"multipart_overhead_bytes": 1},
        {"api_prefix": "api/v1"},
        {"api_prefix": "/api/v1/"},
        {"title": ""},
    ],
)
def test_api_settings_reject_invalid_values(settings: dict[str, object]) -> None:
    with pytest.raises(APIConfigurationError):
        APISettings(**settings)  # type: ignore[arg-type]


def test_api_settings_reject_non_integer_environment() -> None:
    with pytest.raises(APIConfigurationError, match="must be an integer"):
        APISettings.from_environment({"STRUCTURA_MAX_UPLOAD_BYTES": "large"})


def test_storage_stages_promotes_and_resolves_content(tmp_path: Path) -> None:
    storage = ArtifactStorage(tmp_path / "artifacts")
    staged = storage.stage_ifc(
        BytesIO(b"ISO-10303-21;"),
        filename="model.ifc",
        content_type="application/ifc; charset=binary",
        maximum_bytes=1024,
    )
    key = storage.revision_key(uuid4(), staged.sha256)

    promoted = storage.promote(staged, key)
    storage.promote(staged, key)

    assert promoted.read_bytes() == b"ISO-10303-21;"
    assert storage.resolve(key, require_file=True) == promoted
    storage.cleanup_stage(staged)
    assert not staged.path.exists()


@pytest.mark.parametrize(
    ("filename", "content_type"),
    [
        (None, "application/ifc"),
        ("../model.ifc", "application/ifc"),
        ("folder\\model.ifc", "application/ifc"),
        ("model.ifczip", "application/octet-stream"),
        ("model.ifc", "application/zip"),
    ],
)
def test_storage_rejects_unsafe_upload_metadata(
    tmp_path: Path,
    filename: str | None,
    content_type: str,
) -> None:
    storage = ArtifactStorage(tmp_path / "artifacts")

    with pytest.raises(UploadValidationError):
        storage.stage_ifc(
            BytesIO(b"ifc"),
            filename=filename,
            content_type=content_type,
            maximum_bytes=1024,
        )


def test_storage_removes_empty_and_oversized_staging_files(tmp_path: Path) -> None:
    storage = ArtifactStorage(tmp_path / "artifacts")

    with pytest.raises(UploadValidationError, match="empty"):
        storage.stage_ifc(
            BytesIO(),
            filename="empty.ifc",
            content_type=None,
            maximum_bytes=10,
        )
    with pytest.raises(UploadTooLargeError):
        storage.stage_ifc(
            BytesIO(b"too large"),
            filename="large.ifc",
            content_type="text/plain",
            maximum_bytes=3,
        )

    assert list((storage.root / ".staging").iterdir()) == []


def test_storage_rejects_traversal_conflicts_and_missing_files(tmp_path: Path) -> None:
    storage = ArtifactStorage(tmp_path / "artifacts")
    staged = storage.stage_ifc(
        BytesIO(b"first"),
        filename="model.ifc",
        content_type=None,
        maximum_bytes=100,
    )
    key = "projects/example/model.ifc"
    destination = storage.promote(staged, key)
    destination.write_bytes(b"different")

    with pytest.raises(UploadValidationError, match="different content"):
        storage.promote(staged, key)
    with pytest.raises(UploadValidationError, match="key is invalid"):
        storage.resolve("../escape.ifc")
    with pytest.raises(UploadValidationError, match="filename is invalid"):
        storage.analysis_key(uuid4(), uuid4(), "../model.glb")
    with pytest.raises(ArtifactNotFoundError):
        storage.resolve("missing/model.ifc", require_file=True)

    storage.cleanup_stage(staged)


def test_storage_rejects_symbolic_link_staging_directory(tmp_path: Path) -> None:
    storage_root = tmp_path / "artifacts"
    outside = tmp_path / "outside"
    storage_root.mkdir()
    outside.mkdir()
    (storage_root / ".staging").symlink_to(outside, target_is_directory=True)
    storage = ArtifactStorage(storage_root)

    with pytest.raises(APIConfigurationError, match="real directory"):
        storage.stage_ifc(
            BytesIO(b"ISO-10303-21;"),
            filename="model.ifc",
            content_type="application/ifc",
            maximum_bytes=1024,
        )

    assert list(outside.iterdir()) == []


def test_storage_initialization_is_concurrency_safe(tmp_path: Path) -> None:
    """Concurrent first use cannot fail while creating the shared staging directory."""
    storage = ArtifactStorage(tmp_path / "artifacts")

    with ThreadPoolExecutor(max_workers=4) as executor:
        list(executor.map(lambda _index: storage.ensure_ready(), range(16)))

    assert (storage.root / ".staging").is_dir()
