"""Reproducible image/mask indexing, split generation, and reporting."""

import hashlib
import json
import os
import tempfile
from collections import Counter
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError

from structura.vision.exceptions import DatasetIntegrityError
from structura.vision.models import (
    DatasetCatalog,
    DatasetReport,
    DatasetSample,
    DatasetStatistics,
    VerifiedArchive,
)
from structura.vision.security import (
    download_archive,
    extract_archive,
    sha256_file,
    verify_archive,
)
from structura.vision.split import SplitPolicy, assign_splits


def _atomic_write(path: Path, payload: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as temporary:
            temporary_path = Path(temporary.name)
            temporary.write(payload)
            temporary.flush()
            os.fsync(temporary.fileno())
        temporary_path.replace(path)
    finally:
        if temporary_path is not None and temporary_path.exists():
            temporary_path.unlink()


def _jsonl(samples: tuple[DatasetSample, ...]) -> bytes:
    if not samples:
        return b""
    lines = (
        json.dumps(sample.to_dict(), ensure_ascii=False, separators=(",", ":"), sort_keys=True)
        for sample in samples
    )
    return ("\n".join(lines) + "\n").encode()


def _matched_paths(root: Path, patterns: tuple[str, ...]) -> tuple[Path, ...]:
    paths = {path for pattern in patterns for path in root.glob(pattern) if path.is_file()}
    return tuple(sorted(paths, key=lambda path: path.relative_to(root).as_posix()))


def _index_by_stem(paths: tuple[Path, ...], *, kind: str) -> dict[str, Path]:
    indexed: dict[str, Path] = {}
    for path in paths:
        key = path.stem.casefold()
        if key in indexed:
            raise DatasetIntegrityError(
                f"Ambiguous {kind} pairing stem {path.stem!r}: {indexed[key]} and {path}"
            )
        indexed[key] = path
    return indexed


def _read_dimensions(path: Path) -> tuple[int, int]:
    try:
        with Image.open(path) as image:
            image.verify()
        with Image.open(path) as image:
            return ImageOps.exif_transpose(image).size
    except (OSError, UnidentifiedImageError) as error:
        raise DatasetIntegrityError(f"Cannot decode image {path}: {error}") from error


def _read_mask(path: Path) -> tuple[int, int, int]:
    try:
        with Image.open(path) as image:
            grayscale = np.asarray(image.convert("L"))
    except (OSError, UnidentifiedImageError) as error:
        raise DatasetIntegrityError(f"Cannot decode mask {path}: {error}") from error
    height, width = grayscale.shape
    return width, height, int(np.count_nonzero(grayscale >= 128))


class DatasetPipeline:
    """Prepare immutable, content-addressed construction-image manifests."""

    def __init__(self, *, split_policy: SplitPolicy | None = None) -> None:
        """Configure the deterministic group split policy."""
        self._split_policy = split_policy or SplitPolicy()

    def prepare(
        self,
        catalog_path: str | Path,
        workspace: str | Path,
        *,
        archive_path: str | Path | None = None,
    ) -> DatasetReport:
        """Acquire or reuse, verify, extract, index, split, and report one snapshot."""
        catalog = DatasetCatalog.load(catalog_path)
        workspace_path = Path(workspace).expanduser()
        if workspace_path.exists() and workspace_path.is_symlink():
            raise DatasetIntegrityError(f"Dataset workspace cannot be a symlink: {workspace_path}")
        workspace_path.mkdir(parents=True, exist_ok=True)

        if archive_path is None:
            archive = download_archive(
                catalog.archive,
                workspace_path / "raw" / catalog.archive.filename,
            )
        else:
            archive = Path(archive_path).expanduser()
        verified = verify_archive(archive, catalog.archive)
        source_root = extract_archive(archive, workspace_path / "source", catalog.archive)
        samples = self._index_samples(catalog, source_root)
        report = self._write_manifests(catalog, verified, samples, workspace_path)
        report_payload = (
            json.dumps(report.to_dict(), ensure_ascii=False, indent=2, sort_keys=False) + "\n"
        ).encode()
        _atomic_write(workspace_path / "dataset-report.json", report_payload)
        return report

    def _index_samples(
        self,
        catalog: DatasetCatalog,
        source_root: Path,
    ) -> tuple[DatasetSample, ...]:
        images = _index_by_stem(
            _matched_paths(source_root, catalog.layout.image_patterns), kind="image"
        )
        masks = _index_by_stem(
            _matched_paths(source_root, catalog.layout.mask_patterns), kind="mask"
        )
        missing_masks = sorted(images.keys() - masks.keys())
        orphan_masks = sorted(masks.keys() - images.keys())
        if missing_masks or orphan_masks:
            raise DatasetIntegrityError(
                "Every image must have exactly one mask pair; "
                f"missing={missing_masks[:5]}, orphan={orphan_masks[:5]}"
            )
        if len(images) != catalog.expected_sample_count:
            raise DatasetIntegrityError(
                f"Expected {catalog.expected_sample_count} paired samples, found {len(images)}"
            )

        indexed: list[tuple[str, str, str, str, str, int, int, int]] = []
        for key in sorted(images):
            image_path = images[key]
            mask_path = masks[key]
            width, height = _read_dimensions(image_path)
            mask_width, mask_height, foreground_pixels = _read_mask(mask_path)
            if (width, height) != (mask_width, mask_height):
                raise DatasetIntegrityError(
                    f"Image/mask dimensions differ for {key!r}: "
                    f"{width}x{height} versus {mask_width}x{mask_height}"
                )
            image_sha256 = sha256_file(image_path)
            mask_sha256 = sha256_file(mask_path)
            image_relative = image_path.relative_to(source_root).as_posix()
            mask_relative = mask_path.relative_to(source_root).as_posix()
            sample_id = hashlib.sha256(
                (
                    f"{catalog.qualified_id}\0{image_relative}\0{image_sha256}\0{mask_sha256}"
                ).encode()
            ).hexdigest()
            indexed.append(
                (
                    sample_id,
                    image_sha256,
                    image_relative,
                    mask_relative,
                    mask_sha256,
                    width,
                    height,
                    foreground_pixels,
                )
            )

        splits = assign_splits(tuple(row[1] for row in indexed), self._split_policy)
        return tuple(
            DatasetSample(
                sample_id=row[0],
                group_id=row[1],
                image_path=row[2],
                mask_path=row[3],
                image_sha256=row[1],
                mask_sha256=row[4],
                width=row[5],
                height=row[6],
                foreground_pixels=row[7],
                split=split,
            )
            for row, split in zip(indexed, splits, strict=True)
        )

    def _write_manifests(
        self,
        catalog: DatasetCatalog,
        verified: VerifiedArchive,
        samples: tuple[DatasetSample, ...],
        workspace: Path,
    ) -> DatasetReport:
        manifest_payload = _jsonl(samples)
        manifest_path = workspace / "manifests" / "samples.jsonl"
        _atomic_write(manifest_path, manifest_payload)
        split_digests: dict[str, str] = {}
        for split in ("train", "validation", "test"):
            payload = _jsonl(tuple(sample for sample in samples if sample.split == split))
            _atomic_write(workspace / "manifests" / f"{split}.jsonl", payload)
            split_digests[split] = hashlib.sha256(payload).hexdigest()

        split_counts = Counter(sample.split for sample in samples)
        group_splits = {(sample.group_id, sample.split) for sample in samples}
        group_counts = Counter(split for _, split in group_splits)
        statistics = DatasetStatistics(
            sample_count=len(samples),
            paired_mask_count=len(samples),
            unique_group_count=len({sample.group_id for sample in samples}),
            duplicate_image_count=len(samples) - len({sample.group_id for sample in samples}),
            total_pixels=sum(sample.width * sample.height for sample in samples),
            foreground_pixels=sum(sample.foreground_pixels for sample in samples),
            by_split={name: split_counts[name] for name in ("train", "validation", "test")},
            groups_by_split={name: group_counts[name] for name in ("train", "validation", "test")},
        )
        return DatasetReport(
            dataset=catalog,
            archive=verified,
            split_policy=self._split_policy.to_dict(),
            statistics=statistics,
            manifest_sha256=hashlib.sha256(manifest_payload).hexdigest(),
            split_manifest_sha256=split_digests,
        )
