"""Content-addressed local artifact storage with bounded staging."""

from __future__ import annotations

import hashlib
import os
import stat
import tempfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import BinaryIO
from uuid import UUID

from structura.api.errors import (
    APIConfigurationError,
    ArtifactNotFoundError,
    UploadTooLargeError,
    UploadValidationError,
)

_ALLOWED_IFC_MEDIA_TYPES = frozenset(
    {
        "application/ifc",
        "application/octet-stream",
        "application/x-step",
        "text/plain",
    }
)
_CHUNK_BYTES = 1024 * 1024


@dataclass(frozen=True, slots=True)
class StagedUpload:
    """A validated temporary IFC upload and its computed content identity."""

    path: Path
    source_filename: str
    sha256: str
    size_bytes: int


class ArtifactStorage:
    """Store source and generated artifacts below one configured root."""

    def __init__(self, root: Path) -> None:
        self._root = root.expanduser().resolve()
        self._staging_root = self._root / ".staging"

    @property
    def root(self) -> Path:
        """Return the resolved storage root for diagnostics and tests."""
        return self._root

    def ensure_ready(self) -> None:
        """Create private artifact and staging directories when needed."""
        self._root.mkdir(parents=True, exist_ok=True, mode=0o700)
        if not self._root.is_dir():
            raise APIConfigurationError("Artifact storage root is not a directory")
        self._root.chmod(0o700)

        try:
            staging_status = os.lstat(self._staging_root)
        except FileNotFoundError:
            # Another request may create the directory after lstat(). `exist_ok`
            # closes that benign race; the lstat checks below still reject a file
            # or symbolic link installed at the path.
            self._staging_root.mkdir(mode=0o700, exist_ok=True)
            staging_status = os.lstat(self._staging_root)
        if stat.S_ISLNK(staging_status.st_mode) or not stat.S_ISDIR(staging_status.st_mode):
            raise APIConfigurationError("Artifact staging path must be a real directory")
        if self._staging_root.resolve() != self._staging_root:
            raise APIConfigurationError("Artifact staging path escapes the storage root")
        self._staging_root.chmod(0o700)

    def stage_ifc(
        self,
        stream: BinaryIO,
        *,
        filename: str | None,
        content_type: str | None,
        maximum_bytes: int,
    ) -> StagedUpload:
        """Validate and stream one IFC upload to a bounded temporary file."""
        source_filename = _validate_filename(filename)
        _validate_content_type(content_type)
        self.ensure_ready()
        digest = hashlib.sha256()
        size_bytes = 0
        path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="wb",
                prefix="upload-",
                suffix=".ifc",
                dir=self._staging_root,
                delete=False,
            ) as temporary:
                path = Path(temporary.name)
                if not path.resolve().is_relative_to(self._staging_root.resolve()):
                    raise APIConfigurationError("Temporary upload escaped the staging directory")
                while chunk := stream.read(_CHUNK_BYTES):
                    size_bytes += len(chunk)
                    if size_bytes > maximum_bytes:
                        raise UploadTooLargeError(maximum_bytes)
                    digest.update(chunk)
                    temporary.write(chunk)
                temporary.flush()
                os.fsync(temporary.fileno())
            if size_bytes == 0:
                raise UploadValidationError("empty_upload", "IFC upload cannot be empty")
            return StagedUpload(path, source_filename, digest.hexdigest(), size_bytes)
        except Exception:
            if path is not None:
                path.unlink(missing_ok=True)
            raise

    def revision_key(self, project_id: UUID, source_sha256: str) -> str:
        """Build the canonical content-addressed key for a source IFC."""
        return f"projects/{project_id}/revisions/{source_sha256}.ifc"

    def analysis_key(self, revision_id: UUID, run_id: UUID, filename: str) -> str:
        """Build a revision-scoped key for a generated analysis artifact."""
        safe_name = _validate_artifact_filename(filename)
        return f"revisions/{revision_id}/analyses/{run_id}/{safe_name}"

    def promote(self, staged: StagedUpload, storage_key: str) -> Path:
        """Atomically link staged content into its final key without overwriting."""
        destination = self.resolve(storage_key)
        destination.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        try:
            os.link(staged.path, destination)
        except FileExistsError:
            if _sha256_file(destination) != staged.sha256:
                raise UploadValidationError(
                    "artifact_conflict",
                    "The artifact key already contains different content",
                ) from None
        return destination

    def resolve(self, storage_key: str, *, require_file: bool = False) -> Path:
        """Resolve a portable key and prevent absolute or parent traversal."""
        relative = PurePosixPath(storage_key)
        if relative.is_absolute() or not relative.parts or ".." in relative.parts:
            raise UploadValidationError("invalid_storage_key", "Artifact storage key is invalid")
        path = (self._root / Path(*relative.parts)).resolve()
        if not path.is_relative_to(self._root):
            raise UploadValidationError("invalid_storage_key", "Artifact storage key is invalid")
        if require_file and not path.is_file():
            raise ArtifactNotFoundError(storage_key)
        return path

    def cleanup_stage(self, staged: StagedUpload) -> None:
        """Remove a request-scoped staged upload if it still exists."""
        staged.path.unlink(missing_ok=True)


def _validate_filename(filename: str | None) -> str:
    """Accept a plain IFC-SPF basename and reject path-like input."""
    if filename is None or not filename.strip():
        raise UploadValidationError("missing_filename", "IFC upload requires a filename")
    normalized = filename.strip()
    if (
        len(normalized) > 255
        or "\x00" in normalized
        or "/" in normalized
        or "\\" in normalized
        or normalized in {".", ".."}
    ):
        raise UploadValidationError("invalid_filename", "IFC filename must be a plain basename")
    if Path(normalized).suffix.lower() != ".ifc":
        raise UploadValidationError("unsupported_file_type", "Only .ifc STEP files are supported")
    return normalized


def _validate_content_type(content_type: str | None) -> None:
    """Reject clearly unsupported upload media types before IFC parsing."""
    normalized = (content_type or "application/octet-stream").split(";", maxsplit=1)[0].lower()
    if normalized not in _ALLOWED_IFC_MEDIA_TYPES:
        raise UploadValidationError(
            "unsupported_media_type",
            f"Unsupported IFC upload media type: {normalized}",
        )


def _validate_artifact_filename(filename: str) -> str:
    """Keep generated artifact names within their analysis directory."""
    if not filename or filename != Path(filename).name or "\x00" in filename:
        raise UploadValidationError("invalid_artifact_name", "Artifact filename is invalid")
    return filename


def _sha256_file(path: Path) -> str:
    """Hash one artifact without loading it fully into memory."""
    digest = hashlib.sha256()
    with path.open("rb") as source:
        while chunk := source.read(_CHUNK_BYTES):
            digest.update(chunk)
    return digest.hexdigest()
