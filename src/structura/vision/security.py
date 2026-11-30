"""Bounded acquisition, hashing, and archive-extraction security controls."""

import hashlib
import json
import os
import shutil
import stat
import subprocess
import tempfile
import zipfile
from collections.abc import Iterable
from pathlib import Path, PurePosixPath
from urllib.error import URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from structura.vision.exceptions import (
    DatasetExtractionError,
    DatasetIntegrityError,
    DatasetSecurityError,
)
from structura.vision.models import ArchiveSpec, VerifiedArchive

_CHUNK_SIZE = 1024 * 1024
_MAX_ARCHIVE_MEMBERS = 100_000
_MAX_EXPANDED_BYTES = 25 * 1024 * 1024 * 1024
_MARKER_NAME = ".structura-source.json"


def sha256_file(path: Path) -> str:
    """Stream a file into a lowercase SHA-256 digest."""
    digest = hashlib.sha256()
    try:
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(_CHUNK_SIZE), b""):
                digest.update(chunk)
    except OSError as error:
        raise DatasetIntegrityError(f"Cannot hash {path}: {error}") from error
    return digest.hexdigest()


def verify_archive(path: Path, spec: ArchiveSpec) -> VerifiedArchive:
    """Verify that an archive exactly matches the catalog size and digest."""
    try:
        if path.is_symlink() or not path.is_file():
            raise DatasetIntegrityError(f"Archive is not a regular file: {path}")
        size_bytes = path.stat().st_size
    except OSError as error:
        raise DatasetIntegrityError(f"Cannot inspect archive {path}: {error}") from error
    if size_bytes != spec.size_bytes:
        raise DatasetIntegrityError(
            f"Archive size mismatch: expected {spec.size_bytes}, found {size_bytes}"
        )
    digest = sha256_file(path)
    if digest != spec.sha256:
        raise DatasetIntegrityError(
            f"Archive SHA-256 mismatch: expected {spec.sha256}, found {digest}"
        )
    return VerifiedArchive(
        filename=spec.filename,
        expected_sha256=spec.sha256,
        actual_sha256=digest,
        size_bytes=size_bytes,
        media_type=spec.media_type,
        format=spec.format,
        source_url=spec.url,
    )


def download_archive(
    spec: ArchiveSpec,
    destination: Path,
    *,
    timeout_seconds: float = 60.0,
) -> Path:
    """Download catalog-pinned bytes atomically over HTTPS and verify them."""
    if destination.exists():
        verify_archive(destination, spec)
        return destination
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary_path: Path | None = None
    try:
        request = Request(spec.url, headers={"User-Agent": "STRUCTURA-AI/0.1 dataset-ingestion"})
        with urlopen(request, timeout=timeout_seconds) as response:
            final_url = response.geturl()
            parsed_url = urlsplit(final_url) if isinstance(final_url, str) else None
            if (
                parsed_url is None
                or parsed_url.scheme != "https"
                or not parsed_url.netloc
                or parsed_url.username
                or parsed_url.password
            ):
                raise DatasetSecurityError("Dataset download redirected away from HTTPS")
            with tempfile.NamedTemporaryFile(
                mode="wb",
                dir=destination.parent,
                prefix=f".{destination.name}.",
                suffix=".part",
                delete=False,
            ) as temporary:
                temporary_path = Path(temporary.name)
                downloaded = 0
                while chunk := response.read(_CHUNK_SIZE):
                    downloaded += len(chunk)
                    if downloaded > spec.size_bytes:
                        raise DatasetIntegrityError("Download exceeded the catalog byte size")
                    temporary.write(chunk)
                temporary.flush()
                os.fsync(temporary.fileno())
        verify_archive(temporary_path, spec)
        temporary_path.replace(destination)
        return destination
    except (OSError, URLError) as error:
        raise DatasetIntegrityError(f"Cannot download {spec.url}: {error}") from error
    finally:
        if temporary_path is not None and temporary_path.exists():
            temporary_path.unlink()


def _validated_member_path(name: str) -> PurePosixPath:
    normalized = name.replace("\\", "/")
    path = PurePosixPath(normalized)
    if not normalized or normalized.startswith("/") or ".." in path.parts:
        raise DatasetSecurityError(f"unsafe archive member path: {name!r}")
    if path.parts and ":" in path.parts[0]:
        raise DatasetSecurityError(f"unsafe archive member path: {name!r}")
    if path.as_posix() == _MARKER_NAME:
        raise DatasetSecurityError(f"archive member uses a reserved path: {name!r}")
    return path


def _validate_member_names(names: Iterable[str]) -> None:
    seen: set[str] = set()
    for count, name in enumerate(names, start=1):
        if count > _MAX_ARCHIVE_MEMBERS:
            raise DatasetSecurityError("archive contains too many members")
        normalized = _validated_member_path(name).as_posix().casefold()
        if normalized in seen:
            raise DatasetSecurityError(f"archive contains a duplicate member path: {name!r}")
        seen.add(normalized)


def _extract_zip(archive_path: Path, destination: Path) -> None:
    try:
        with zipfile.ZipFile(archive_path) as archive:
            members = archive.infolist()
            _validate_member_names(member.filename for member in members)
            expanded = sum(member.file_size for member in members)
            if expanded > _MAX_EXPANDED_BYTES:
                raise DatasetSecurityError("archive expanded size exceeds the safety limit")
            for member in members:
                mode = member.external_attr >> 16
                if stat.S_ISLNK(mode):
                    raise DatasetSecurityError(
                        f"archive symlink is not allowed: {member.filename!r}"
                    )
                relative = _validated_member_path(member.filename)
                target = destination.joinpath(*relative.parts)
                if member.is_dir():
                    target.mkdir(parents=True, exist_ok=True)
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                written = 0
                with archive.open(member) as source, target.open("xb") as output:
                    while chunk := source.read(_CHUNK_SIZE):
                        written += len(chunk)
                        if written > member.file_size:
                            raise DatasetSecurityError("archive member exceeded its declared size")
                        output.write(chunk)
                if written != member.file_size:
                    raise DatasetIntegrityError(
                        f"Archive member size mismatch for {member.filename!r}"
                    )
    except zipfile.BadZipFile as error:
        raise DatasetExtractionError(f"Invalid ZIP archive: {error}") from error


def _extract_rar(archive_path: Path, destination: Path) -> None:
    tool = shutil.which("bsdtar")
    if tool is None:
        raise DatasetExtractionError(
            "RAR extraction requires bsdtar (libarchive); install it and rerun the command"
        )
    try:
        listing = subprocess.run(
            [tool, "-tf", str(archive_path)],
            check=True,
            capture_output=True,
            text=True,
            timeout=180,
        )
        names = tuple(line for line in listing.stdout.splitlines() if line)
        _validate_member_names(names)
        subprocess.run(
            [
                tool,
                "-xf",
                str(archive_path),
                "-C",
                str(destination),
                "--no-same-owner",
                "--no-same-permissions",
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=3600,
        )
    except (OSError, subprocess.SubprocessError) as error:
        raise DatasetExtractionError(f"RAR extraction failed: {error}") from error


def _validate_extracted_tree(destination: Path) -> None:
    total_bytes = 0
    for count, path in enumerate(destination.rglob("*"), start=1):
        if count > _MAX_ARCHIVE_MEMBERS:
            raise DatasetSecurityError("extracted archive contains too many paths")
        if path.is_symlink():
            raise DatasetSecurityError(f"extracted symlink is not allowed: {path}")
        if path.is_file():
            total_bytes += path.stat().st_size
            if total_bytes > _MAX_EXPANDED_BYTES:
                raise DatasetSecurityError("extracted archive exceeds the safety limit")


def _source_tree_sha256(destination: Path, *, marker_name: str) -> str:
    """Hash relative file identities and bytes for extraction reuse validation."""
    digest = hashlib.sha256()
    files = sorted(
        (
            path
            for path in destination.rglob("*")
            if path.is_file() and path.relative_to(destination).as_posix() != marker_name
        ),
        key=lambda path: path.relative_to(destination).as_posix(),
    )
    for path in files:
        relative = path.relative_to(destination).as_posix().encode()
        file_digest = bytes.fromhex(sha256_file(path))
        digest.update(len(relative).to_bytes(4, "big"))
        digest.update(relative)
        digest.update(path.stat().st_size.to_bytes(8, "big"))
        digest.update(file_digest)
    return digest.hexdigest()


def extract_archive(archive_path: Path, destination: Path, spec: ArchiveSpec) -> Path:
    """Extract a verified ZIP or RAR into a content-pinned atomic directory."""
    marker_name = _MARKER_NAME
    marker_path = destination / marker_name
    if destination.exists():
        try:
            marker = json.loads(marker_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as error:
            raise DatasetIntegrityError(
                f"Existing source directory has no valid integrity marker: {destination}"
            ) from error
        if marker.get("archive_sha256") != spec.sha256 or marker.get("schema_version") != 1:
            raise DatasetIntegrityError("Existing source directory belongs to another archive")
        _validate_extracted_tree(destination)
        observed_tree_sha256 = _source_tree_sha256(destination, marker_name=marker_name)
        if marker.get("source_tree_sha256") != observed_tree_sha256:
            raise DatasetIntegrityError("Existing source directory content has changed")
        return destination

    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = Path(tempfile.mkdtemp(prefix=f".{destination.name}.", dir=destination.parent))
    try:
        if spec.format == "zip":
            _extract_zip(archive_path, temporary)
        elif spec.format == "rar":
            _extract_rar(archive_path, temporary)
        else:  # Defensive boundary for programmatically constructed specs.
            raise DatasetExtractionError(f"Unsupported archive format: {spec.format}")
        _validate_extracted_tree(temporary)
        source_tree_sha256 = _source_tree_sha256(temporary, marker_name=marker_name)
        (temporary / marker_name).write_text(
            json.dumps(
                {
                    "archive_sha256": spec.sha256,
                    "schema_version": 1,
                    "source_tree_sha256": source_tree_sha256,
                },
                separators=(",", ":"),
                sort_keys=True,
            )
            + "\n",
            encoding="utf-8",
        )
        temporary.replace(destination)
        return destination
    finally:
        if temporary.exists():
            shutil.rmtree(temporary)
