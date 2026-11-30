"""Security and failure-boundary tests for dataset acquisition and extraction."""

import io
import json
import stat
import subprocess
import zipfile
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from urllib.error import URLError

import pytest
from pytest import MonkeyPatch

from structura.vision import DatasetExtractionError, DatasetIntegrityError, DatasetSecurityError
from structura.vision.models import ArchiveSpec
from structura.vision.security import download_archive, extract_archive, sha256_file, verify_archive


def _archive_spec(path: Path, *, archive_format: str = "zip") -> ArchiveSpec:
    """Describe local bytes using an otherwise production-valid HTTPS source."""
    import hashlib

    payload = path.read_bytes()
    return ArchiveSpec(
        filename=path.name,
        url="https://example.test/source",
        sha256=hashlib.sha256(payload).hexdigest(),
        size_bytes=len(payload),
        media_type="application/zip",
        format=archive_format,
    )


class _Response(io.BytesIO):
    """Minimal urllib response used to test bounded streaming."""

    def __init__(self, payload: bytes, url: str = "https://cdn.example.test/source") -> None:
        super().__init__(payload)
        self._url = url

    def geturl(self) -> str:
        """Return the final redirect target."""
        return self._url

    def __enter__(self) -> "_Response":
        return self

    def __exit__(self, *_args: object) -> None:
        self.close()


def test_download_archive_streams_atomically_and_reuses_verified_file(
    tmp_path: Path,
    monkeypatch: MonkeyPatch,
) -> None:
    """A catalog-sized HTTPS response is verified before becoming visible."""
    payload = b"verified dataset bytes"
    source = tmp_path / "source.zip"
    source.write_bytes(payload)
    spec = _archive_spec(source)
    calls = 0

    def fake_urlopen(_request: object, *, timeout: float) -> _Response:
        nonlocal calls
        calls += 1
        assert timeout == 5.0
        return _Response(payload)

    monkeypatch.setattr("structura.vision.security.urlopen", fake_urlopen)
    destination = tmp_path / "raw" / "source.zip"

    assert download_archive(spec, destination, timeout_seconds=5.0) == destination
    assert destination.read_bytes() == payload
    assert download_archive(spec, destination, timeout_seconds=5.0) == destination
    assert calls == 1


@pytest.mark.parametrize(
    ("response_factory", "expected_exception", "message"),
    [
        (
            lambda payload: _Response(payload, "http://unsafe.example.test/source"),
            DatasetSecurityError,
            "HTTPS",
        ),
        (
            lambda payload: _Response(payload + b"too large"),
            DatasetIntegrityError,
            "exceeded",
        ),
    ],
)
def test_download_archive_rejects_redirect_downgrade_and_excess_bytes(
    tmp_path: Path,
    monkeypatch: MonkeyPatch,
    response_factory: Callable[[bytes], _Response],
    expected_exception: type[Exception],
    message: str,
) -> None:
    """HTTPS and byte limits remain enforced while following a response."""
    payload = b"expected"
    source = tmp_path / "source.zip"
    source.write_bytes(payload)
    spec = _archive_spec(source)
    monkeypatch.setattr(
        "structura.vision.security.urlopen",
        lambda *_args, **_kwargs: response_factory(payload),
    )
    destination = tmp_path / "raw" / "source.zip"

    with pytest.raises(expected_exception, match=message):
        download_archive(spec, destination)
    assert not destination.exists()
    assert not list(destination.parent.glob("*.part"))


def test_download_archive_wraps_transport_error(tmp_path: Path, monkeypatch: MonkeyPatch) -> None:
    """Transport failures become stable dataset-domain errors."""
    source = tmp_path / "source.zip"
    source.write_bytes(b"expected")
    spec = _archive_spec(source)

    def fail(*_args: object, **_kwargs: object) -> object:
        raise URLError("offline")

    monkeypatch.setattr("structura.vision.security.urlopen", fail)
    with pytest.raises(DatasetIntegrityError, match="Cannot download"):
        download_archive(spec, tmp_path / "raw" / "source.zip")


def test_verify_archive_rejects_non_file_and_same_size_hash_mismatch(tmp_path: Path) -> None:
    """Neither directories nor substituted same-size payloads pass verification."""
    source = tmp_path / "source.zip"
    source.write_bytes(b"abcd")
    spec = _archive_spec(source)

    with pytest.raises(DatasetIntegrityError, match="regular file"):
        verify_archive(tmp_path, spec)

    source.write_bytes(b"dcba")
    with pytest.raises(DatasetIntegrityError, match="SHA-256"):
        verify_archive(source, spec)


def test_sha256_file_wraps_read_failure(tmp_path: Path) -> None:
    """Hashing failures do not leak an untyped filesystem exception."""
    with pytest.raises(DatasetIntegrityError, match="Cannot hash"):
        sha256_file(tmp_path / "missing.bin")


def test_zip_extraction_rejects_case_collisions_and_symlinks(tmp_path: Path) -> None:
    """Portable path collisions and symbolic links are rejected before extraction."""
    collision = tmp_path / "collision.zip"
    with zipfile.ZipFile(collision, "w") as archive:
        archive.writestr("images/A.png", b"a")
        archive.writestr("images/a.png", b"b")
    with pytest.raises(DatasetSecurityError, match="duplicate member"):
        extract_archive(collision, tmp_path / "collision-output", _archive_spec(collision))

    symlink = tmp_path / "symlink.zip"
    link = zipfile.ZipInfo("images/link.png")
    link.create_system = 3
    link.external_attr = (stat.S_IFLNK | 0o777) << 16
    with zipfile.ZipFile(symlink, "w") as archive:
        archive.writestr(link, "../../outside")
    with pytest.raises(DatasetSecurityError, match="symlink"):
        extract_archive(symlink, tmp_path / "symlink-output", _archive_spec(symlink))


def test_zip_extraction_rejects_invalid_archive_and_windows_escape(tmp_path: Path) -> None:
    """Invalid containers and Windows-style traversal receive explicit failures."""
    invalid = tmp_path / "invalid.zip"
    invalid.write_bytes(b"not a zip")
    with pytest.raises(DatasetExtractionError, match="Invalid ZIP"):
        extract_archive(invalid, tmp_path / "invalid-output", _archive_spec(invalid))

    windows_escape = tmp_path / "windows.zip"
    with zipfile.ZipFile(windows_escape, "w") as archive:
        archive.writestr("C:/outside.png", b"outside")
    with pytest.raises(DatasetSecurityError, match="unsafe archive member"):
        extract_archive(
            windows_escape,
            tmp_path / "windows-output",
            _archive_spec(windows_escape),
        )

    reserved = tmp_path / "reserved.zip"
    with zipfile.ZipFile(reserved, "w") as archive:
        archive.writestr(".structura-source.json", b"forged marker")
    with pytest.raises(DatasetSecurityError, match="reserved path"):
        extract_archive(reserved, tmp_path / "reserved-output", _archive_spec(reserved))


def test_existing_extraction_requires_matching_integrity_marker(tmp_path: Path) -> None:
    """An existing source directory cannot be silently reused across snapshots."""
    archive_path = tmp_path / "source.zip"
    with zipfile.ZipFile(archive_path, "w") as archive:
        archive.writestr("image.png", b"image")
    spec = _archive_spec(archive_path)
    destination = tmp_path / "source"
    destination.mkdir()

    with pytest.raises(DatasetIntegrityError, match="integrity marker"):
        extract_archive(archive_path, destination, spec)

    marker = destination / ".structura-source.json"
    marker.write_text(
        json.dumps(
            {
                "archive_sha256": "0" * 64,
                "schema_version": 1,
                "source_tree_sha256": "0" * 64,
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(DatasetIntegrityError, match="another archive"):
        extract_archive(archive_path, destination, spec)


def test_rar_extraction_reports_missing_tool(tmp_path: Path, monkeypatch: MonkeyPatch) -> None:
    """RAR support fails with an actionable dependency error when libarchive is absent."""
    archive_path = tmp_path / "source.rar"
    archive_path.write_bytes(b"pinned rar")
    spec = _archive_spec(archive_path, archive_format="rar")
    monkeypatch.setattr("structura.vision.security.shutil.which", lambda _name: None)

    with pytest.raises(DatasetExtractionError, match="requires bsdtar"):
        extract_archive(archive_path, tmp_path / "source", spec)


def test_rar_extraction_uses_validated_bsdtar_members(
    tmp_path: Path,
    monkeypatch: MonkeyPatch,
) -> None:
    """The external RAR extractor receives fixed arguments after member validation."""
    archive_path = tmp_path / "source.rar"
    archive_path.write_bytes(b"pinned rar")
    spec = _archive_spec(archive_path, archive_format="rar")
    calls: list[list[str]] = []

    def fake_run(arguments: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        calls.append(arguments)
        if "-tf" in arguments:
            return subprocess.CompletedProcess(
                arguments,
                0,
                stdout="images/sample.png\n",
                stderr="",
            )
        destination = Path(arguments[arguments.index("-C") + 1])
        (destination / "images").mkdir()
        (destination / "images" / "sample.png").write_bytes(b"image")
        return subprocess.CompletedProcess(arguments, 0, stdout="", stderr="")

    monkeypatch.setattr("structura.vision.security.shutil.which", lambda _name: "/bin/bsdtar")
    monkeypatch.setattr("structura.vision.security.subprocess.run", fake_run)

    destination = extract_archive(archive_path, tmp_path / "source", spec)

    assert (destination / "images" / "sample.png").read_bytes() == b"image"
    assert len(calls) == 2
    assert calls[0][1] == "-tf"
    assert calls[1][1] == "-xf"


def test_rar_extraction_wraps_subprocess_failure(tmp_path: Path, monkeypatch: MonkeyPatch) -> None:
    """External extraction failures preserve the dataset-domain boundary."""
    archive_path = tmp_path / "source.rar"
    archive_path.write_bytes(b"pinned rar")
    spec = _archive_spec(archive_path, archive_format="rar")
    monkeypatch.setattr("structura.vision.security.shutil.which", lambda _name: "/bin/bsdtar")

    def fail(*_args: object, **_kwargs: object) -> object:
        raise subprocess.TimeoutExpired("bsdtar", 1)

    monkeypatch.setattr("structura.vision.security.subprocess.run", fail)
    with pytest.raises(DatasetExtractionError, match="RAR extraction failed"):
        extract_archive(archive_path, tmp_path / "source", spec)


def test_extract_archive_rejects_programmatic_unknown_format(tmp_path: Path) -> None:
    """The extraction boundary remains defensive if callers bypass catalog parsing."""
    archive_path = tmp_path / "source.bin"
    archive_path.write_bytes(b"payload")
    spec = replace(_archive_spec(archive_path), format="tar")
    with pytest.raises(DatasetExtractionError, match="Unsupported archive format"):
        extract_archive(archive_path, tmp_path / "source", spec)
