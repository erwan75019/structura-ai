"""Immutable dataset contracts and JSON representations."""

import json
import re
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Self
from urllib.parse import urlsplit

from structura.vision.exceptions import DatasetCatalogError

_IDENTIFIER_PATTERN = re.compile(r"^[a-z0-9][a-z0-9.-]*$")
_SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")


def _mapping(value: object, field: str) -> dict[str, object]:
    if not isinstance(value, dict):
        raise DatasetCatalogError(f"{field} must be a JSON object")
    return value


def _string(mapping: dict[str, object], field: str) -> str:
    value = mapping.get(field)
    if not isinstance(value, str) or not value.strip():
        raise DatasetCatalogError(f"{field} must be a non-empty string")
    return value.strip()


def _positive_integer(mapping: dict[str, object], field: str) -> int:
    value = mapping.get(field)
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise DatasetCatalogError(f"{field} must be a positive integer")
    return value


def _https_url(value: str, field: str) -> str:
    parsed = urlsplit(value)
    if parsed.scheme != "https" or not parsed.netloc or parsed.username or parsed.password:
        raise DatasetCatalogError(f"{field} must be an HTTPS URL without credentials")
    return value


def _safe_pattern(value: str, field: str) -> str:
    path = PurePosixPath(value)
    if value.startswith(("/", "\\")) or "\\" in value or ".." in path.parts:
        raise DatasetCatalogError(f"{field} contains an unsafe path pattern")
    return value


@dataclass(frozen=True, slots=True)
class DatasetLicense:
    """License metadata pinned by the source catalog."""

    name: str
    url: str

    def to_dict(self) -> dict[str, str]:
        """Return a JSON-serializable representation."""
        return {"name": self.name, "url": self.url}


@dataclass(frozen=True, slots=True)
class ArchiveSpec:
    """Expected immutable archive bytes and acquisition location."""

    filename: str
    url: str
    sha256: str
    size_bytes: int
    media_type: str
    format: str

    def to_dict(self) -> dict[str, object]:
        """Return public archive provenance without local paths."""
        return {
            "filename": self.filename,
            "url": self.url,
            "expected_sha256": self.sha256,
            "size_bytes": self.size_bytes,
            "media_type": self.media_type,
            "format": self.format,
        }


@dataclass(frozen=True, slots=True)
class DatasetLayout:
    """Catalog-declared rules for locating and pairing source annotations."""

    image_patterns: tuple[str, ...]
    mask_patterns: tuple[str, ...]
    pairing: str

    def to_dict(self) -> dict[str, object]:
        """Return a JSON-serializable representation."""
        return {
            "image_patterns": list(self.image_patterns),
            "mask_patterns": list(self.mask_patterns),
            "pairing": self.pairing,
        }


@dataclass(frozen=True, slots=True)
class DatasetCatalog:
    """Versioned contract for one licensed dataset snapshot."""

    schema_version: int
    dataset_id: str
    snapshot: str
    title: str
    version: int
    doi: str
    landing_page: str
    license: DatasetLicense
    creators: tuple[str, ...]
    archive: ArchiveSpec
    layout: DatasetLayout
    expected_sample_count: int

    @property
    def qualified_id(self) -> str:
        """Return the stable catalog ID and snapshot pair."""
        return f"{self.dataset_id}@{self.snapshot}"

    @classmethod
    def load(cls, path: str | Path) -> Self:
        """Load and validate a catalog from a UTF-8 JSON file."""
        catalog_path = Path(path).expanduser()
        try:
            raw = json.loads(catalog_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as error:
            raise DatasetCatalogError(f"{catalog_path} is not valid JSON: {error.msg}") from error
        except OSError as error:
            raise DatasetCatalogError(f"Cannot read catalog {catalog_path}: {error}") from error
        return cls.from_dict(_mapping(raw, "catalog"))

    @classmethod
    def from_dict(cls, raw: dict[str, object]) -> Self:
        """Validate untrusted decoded catalog data."""
        schema_version = _positive_integer(raw, "schema_version")
        if schema_version != 1:
            raise DatasetCatalogError("schema_version must be 1")
        dataset_id = _string(raw, "dataset_id")
        snapshot = _string(raw, "snapshot")
        if not _IDENTIFIER_PATTERN.fullmatch(dataset_id):
            raise DatasetCatalogError(
                "dataset_id must use lowercase letters, digits, dots, or hyphens"
            )
        if not _IDENTIFIER_PATTERN.fullmatch(snapshot):
            raise DatasetCatalogError(
                "snapshot must use lowercase letters, digits, dots, or hyphens"
            )

        license_raw = _mapping(raw.get("license"), "license")
        archive_raw = _mapping(raw.get("archive"), "archive")
        layout_raw = _mapping(raw.get("layout"), "layout")
        filename = _string(archive_raw, "filename")
        if Path(filename).name != filename or filename in {".", ".."}:
            raise DatasetCatalogError("archive filename must be a basename")
        sha256 = _string(archive_raw, "sha256")
        if not _SHA256_PATTERN.fullmatch(sha256):
            raise DatasetCatalogError("archive sha256 must be a lowercase hexadecimal SHA-256")
        archive_format = _string(archive_raw, "format").lower()
        if archive_format not in {"rar", "zip"}:
            raise DatasetCatalogError("archive format must be 'rar' or 'zip'")

        creators_raw = raw.get("creators")
        if (
            not isinstance(creators_raw, list)
            or not creators_raw
            or any(not isinstance(item, str) or not item.strip() for item in creators_raw)
        ):
            raise DatasetCatalogError("creators must be a non-empty list of names")

        def patterns(field: str) -> tuple[str, ...]:
            values = layout_raw.get(field)
            if not isinstance(values, list) or not values:
                raise DatasetCatalogError(f"layout.{field} must be a non-empty list")
            if any(not isinstance(item, str) or not item for item in values):
                raise DatasetCatalogError(f"layout.{field} must contain strings")
            return tuple(_safe_pattern(item, f"layout.{field}") for item in values)

        pairing = _string(layout_raw, "pairing")
        if pairing != "stem":
            raise DatasetCatalogError("layout pairing must be 'stem'")

        return cls(
            schema_version=schema_version,
            dataset_id=dataset_id,
            snapshot=snapshot,
            title=_string(raw, "title"),
            version=_positive_integer(raw, "version"),
            doi=_string(raw, "doi"),
            landing_page=_https_url(_string(raw, "landing_page"), "landing_page"),
            license=DatasetLicense(
                name=_string(license_raw, "name"),
                url=_https_url(_string(license_raw, "url"), "license.url"),
            ),
            creators=tuple(item.strip() for item in creators_raw),
            archive=ArchiveSpec(
                filename=filename,
                url=_https_url(_string(archive_raw, "url"), "archive.url"),
                sha256=sha256,
                size_bytes=_positive_integer(archive_raw, "size_bytes"),
                media_type=_string(archive_raw, "media_type"),
                format=archive_format,
            ),
            layout=DatasetLayout(
                image_patterns=patterns("image_patterns"),
                mask_patterns=patterns("mask_patterns"),
                pairing=pairing,
            ),
            expected_sample_count=_positive_integer(raw, "expected_sample_count"),
        )

    def to_dict(self) -> dict[str, object]:
        """Return stable source provenance for a dataset report."""
        return {
            "schema_version": self.schema_version,
            "dataset_id": self.dataset_id,
            "snapshot": self.snapshot,
            "qualified_id": self.qualified_id,
            "title": self.title,
            "version": self.version,
            "doi": self.doi,
            "landing_page": self.landing_page,
            "license": self.license.to_dict(),
            "creators": list(self.creators),
            "expected_sample_count": self.expected_sample_count,
        }


@dataclass(frozen=True, slots=True)
class VerifiedArchive:
    """Observed archive properties after integrity verification."""

    filename: str
    expected_sha256: str
    actual_sha256: str
    size_bytes: int
    media_type: str
    format: str
    source_url: str

    def to_dict(self) -> dict[str, object]:
        """Return the verified archive evidence."""
        return {
            "filename": self.filename,
            "source_url": self.source_url,
            "expected_sha256": self.expected_sha256,
            "actual_sha256": self.actual_sha256,
            "size_bytes": self.size_bytes,
            "media_type": self.media_type,
            "format": self.format,
        }


@dataclass(frozen=True, slots=True)
class DatasetSample:
    """One content-addressed image/mask pair assigned as an indivisible group."""

    sample_id: str
    group_id: str
    image_path: str
    mask_path: str
    image_sha256: str
    mask_sha256: str
    width: int
    height: int
    foreground_pixels: int
    split: str

    def to_dict(self) -> dict[str, object]:
        """Return a deterministic manifest record."""
        return {
            "sample_id": self.sample_id,
            "group_id": self.group_id,
            "image_path": self.image_path,
            "mask_path": self.mask_path,
            "image_sha256": self.image_sha256,
            "mask_sha256": self.mask_sha256,
            "width": self.width,
            "height": self.height,
            "foreground_pixels": self.foreground_pixels,
            "split": self.split,
        }


@dataclass(frozen=True, slots=True)
class DatasetStatistics:
    """Aggregate source, annotation, duplicate, and split counts."""

    sample_count: int
    paired_mask_count: int
    unique_group_count: int
    duplicate_image_count: int
    total_pixels: int
    foreground_pixels: int
    by_split: dict[str, int]
    groups_by_split: dict[str, int]

    def to_dict(self) -> dict[str, object]:
        """Return a JSON-serializable representation."""
        return {
            "sample_count": self.sample_count,
            "paired_mask_count": self.paired_mask_count,
            "unique_group_count": self.unique_group_count,
            "duplicate_image_count": self.duplicate_image_count,
            "total_pixels": self.total_pixels,
            "foreground_pixels": self.foreground_pixels,
            "foreground_fraction": (
                self.foreground_pixels / self.total_pixels if self.total_pixels else 0.0
            ),
            "by_split": self.by_split,
            "groups_by_split": self.groups_by_split,
        }


@dataclass(frozen=True, slots=True)
class DatasetReport:
    """Complete deterministic evidence for one prepared dataset snapshot."""

    dataset: DatasetCatalog
    archive: VerifiedArchive
    split_policy: dict[str, object]
    statistics: DatasetStatistics
    manifest_sha256: str
    split_manifest_sha256: dict[str, str]

    def to_dict(self) -> dict[str, object]:
        """Return a JSON-serializable report without machine-specific paths."""
        return {
            "report_schema_version": 1,
            "dataset": self.dataset.to_dict(),
            "archive": self.archive.to_dict(),
            "layout": self.dataset.layout.to_dict(),
            "decoding_contract": {
                "image_orientation": "apply_exif_transpose",
                "mask_mode": "grayscale_l",
                "foreground_rule": "pixel_value_greater_than_or_equal_to_128",
            },
            "split_policy": self.split_policy,
            "statistics": self.statistics.to_dict(),
            "manifest_sha256": self.manifest_sha256,
            "split_manifest_sha256": self.split_manifest_sha256,
        }
