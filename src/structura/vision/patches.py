"""Leakage-safe patch derivation for crack image classification."""

import hashlib
import json
import os
import tempfile
from collections import Counter, defaultdict
from dataclasses import dataclass, replace
from pathlib import Path, PurePosixPath
from typing import Self

import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError

from structura.vision.exceptions import DatasetIntegrityError
from structura.vision.security import sha256_file

_SPLITS = ("train", "validation", "test")


def _canonical_json(value: object) -> bytes:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode()


def _atomic_write(path: Path, payload: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb", dir=path.parent, prefix=f".{path.name}.", suffix=".tmp", delete=False
        ) as temporary:
            temporary_path = Path(temporary.name)
            temporary.write(payload)
            temporary.flush()
            os.fsync(temporary.fileno())
        temporary_path.replace(path)
    finally:
        if temporary_path is not None and temporary_path.exists():
            temporary_path.unlink()


def _safe_source_path(source_root: Path, relative: object, field: str) -> Path:
    if not isinstance(relative, str) or not relative:
        raise DatasetIntegrityError(f"{field} must be a non-empty relative path")
    posix = PurePosixPath(relative)
    if posix.is_absolute() or ".." in posix.parts or "\\" in relative:
        raise DatasetIntegrityError(f"{field} is unsafe: {relative!r}")
    candidate = source_root.joinpath(*posix.parts)
    try:
        resolved = candidate.resolve(strict=True)
    except OSError as error:
        raise DatasetIntegrityError(f"Cannot resolve {field} {relative!r}: {error}") from error
    if candidate.is_symlink() or not resolved.is_relative_to(source_root.resolve()):
        raise DatasetIntegrityError(f"{field} escapes the dataset source: {relative!r}")
    if not resolved.is_file():
        raise DatasetIntegrityError(f"{field} is not a regular file: {relative!r}")
    return resolved


@dataclass(frozen=True, slots=True)
class PatchConfig:
    """Versioned rules for deriving one classification patch population."""

    patch_size: int = 256
    output_size: int = 96
    mask_threshold: int = 128
    min_foreground_pixels: int = 64
    training_samples_per_class: int = 4
    seed: int = 20261130

    def __post_init__(self) -> None:
        if self.patch_size <= 0 or self.output_size <= 0:
            raise ValueError("patch_size and output_size must be positive")
        if not 0 <= self.mask_threshold <= 255:
            raise ValueError("mask_threshold must be between 0 and 255")
        if not 1 <= self.min_foreground_pixels <= self.patch_size**2:
            raise ValueError("min_foreground_pixels must fit inside one patch")
        if self.training_samples_per_class <= 0:
            raise ValueError("training_samples_per_class must be positive")

    def to_dict(self) -> dict[str, int | str]:
        """Return the complete, hashable patch derivation contract."""
        return {
            "schema_version": 1,
            "patch_size": self.patch_size,
            "output_size": self.output_size,
            "mask_threshold": self.mask_threshold,
            "min_foreground_pixels": self.min_foreground_pixels,
            "ambiguous_policy": "exclude_1_to_minimum_minus_1",
            "border_policy": "centered_non_overlapping_exclude_remainder",
            "training_samples_per_class_per_parent": self.training_samples_per_class,
            "seed": self.seed,
        }

    @property
    def sha256(self) -> str:
        """Return the content hash of the patch policy."""
        return hashlib.sha256(_canonical_json(self.to_dict())).hexdigest()


@dataclass(frozen=True, slots=True)
class PatchRecord:
    """One labeled patch linked to its immutable parent image group."""

    patch_id: str
    parent_sample_id: str
    group_id: str
    split: str
    image_path: str
    mask_path: str
    image_sha256: str
    mask_sha256: str
    x: int
    y: int
    width: int
    height: int
    foreground_pixels: int
    foreground_fraction: float
    label: int
    selected_for_training: bool = False

    def to_dict(self) -> dict[str, object]:
        """Return one deterministic JSONL record."""
        return {
            "patch_id": self.patch_id,
            "parent_sample_id": self.parent_sample_id,
            "group_id": self.group_id,
            "split": self.split,
            "image_path": self.image_path,
            "mask_path": self.mask_path,
            "image_sha256": self.image_sha256,
            "mask_sha256": self.mask_sha256,
            "x": self.x,
            "y": self.y,
            "width": self.width,
            "height": self.height,
            "foreground_pixels": self.foreground_pixels,
            "foreground_fraction": self.foreground_fraction,
            "label": self.label,
            "selected_for_training": self.selected_for_training,
        }

    @classmethod
    def from_dict(cls, raw: dict[str, object]) -> Self:
        """Decode a record previously emitted by this module."""
        try:
            return cls(
                patch_id=str(raw["patch_id"]),
                parent_sample_id=str(raw["parent_sample_id"]),
                group_id=str(raw["group_id"]),
                split=str(raw["split"]),
                image_path=str(raw["image_path"]),
                mask_path=str(raw["mask_path"]),
                image_sha256=str(raw["image_sha256"]),
                mask_sha256=str(raw["mask_sha256"]),
                x=int(raw["x"]),
                y=int(raw["y"]),
                width=int(raw["width"]),
                height=int(raw["height"]),
                foreground_pixels=int(raw["foreground_pixels"]),
                foreground_fraction=float(raw["foreground_fraction"]),
                label=int(raw["label"]),
                selected_for_training=bool(raw["selected_for_training"]),
            )
        except (KeyError, TypeError, ValueError) as error:
            raise DatasetIntegrityError(f"Invalid patch manifest record: {error}") from error


@dataclass(frozen=True, slots=True)
class PatchReport:
    """Provenance and aggregate counts for a generated patch manifest."""

    manifest_path: Path
    source_manifest_sha256: str
    manifest_sha256: str
    config_sha256: str
    config: PatchConfig
    statistics: dict[str, object]
    sensitivity_positive_counts: dict[str, int]

    def read_records(self) -> tuple[PatchRecord, ...]:
        """Read and validate the generated manifest records."""
        if hashlib.sha256(self.manifest_path.read_bytes()).hexdigest() != self.manifest_sha256:
            raise DatasetIntegrityError("Patch manifest SHA-256 no longer matches its report")
        try:
            return tuple(
                PatchRecord.from_dict(json.loads(line))
                for line in self.manifest_path.read_text(encoding="utf-8").splitlines()
                if line
            )
        except json.JSONDecodeError as error:
            raise DatasetIntegrityError(f"Invalid patch manifest JSON: {error.msg}") from error

    def to_dict(self) -> dict[str, object]:
        """Return portable report data without absolute local paths."""
        return {
            "schema_version": 1,
            "task": "patch_level_crack_presence_classification",
            "source_manifest_sha256": self.source_manifest_sha256,
            "patch_manifest": "patches.jsonl",
            "patch_manifest_sha256": self.manifest_sha256,
            "config_sha256": self.config_sha256,
            "config": self.config.to_dict(),
            "statistics": self.statistics,
            "sensitivity_positive_counts": self.sensitivity_positive_counts,
        }


def _positions(length: int, patch_size: int) -> tuple[int, ...]:
    if length < patch_size:
        raise DatasetIntegrityError(
            f"Source dimension {length} is smaller than patch size {patch_size}"
        )
    count = length // patch_size
    offset = (length - count * patch_size) // 2
    return tuple(offset + index * patch_size for index in range(count))


def _load_parent_manifest(workspace: Path) -> tuple[str, tuple[dict[str, object], ...]]:
    manifest_path = workspace / "manifests" / "samples.jsonl"
    report_path = workspace / "dataset-report.json"
    try:
        manifest_payload = manifest_path.read_bytes()
        report = json.loads(report_path.read_text(encoding="utf-8"))
        records = tuple(json.loads(line) for line in manifest_payload.splitlines() if line)
    except (OSError, json.JSONDecodeError) as error:
        raise DatasetIntegrityError(f"Cannot read prepared dataset contract: {error}") from error
    observed = hashlib.sha256(manifest_payload).hexdigest()
    if not isinstance(report, dict) or report.get("manifest_sha256") != observed:
        raise DatasetIntegrityError("Parent manifest SHA-256 does not match dataset-report.json")
    if not records or any(not isinstance(record, dict) for record in records):
        raise DatasetIntegrityError("Parent manifest must contain JSON objects")
    return observed, records


def _validate_parent_record(parent: dict[str, object]) -> None:
    string_fields = (
        "sample_id",
        "group_id",
        "image_path",
        "mask_path",
        "image_sha256",
        "mask_sha256",
    )
    if any(not isinstance(parent.get(field), str) or not parent[field] for field in string_fields):
        raise DatasetIntegrityError("Every parent requires complete string identifiers and paths")
    if any(
        isinstance(parent.get(field), bool)
        or not isinstance(parent.get(field), int)
        or int(parent[field]) <= 0
        for field in ("width", "height")
    ):
        raise DatasetIntegrityError("Every parent requires positive integer dimensions")
    if parent["group_id"] != parent["image_sha256"]:
        raise DatasetIntegrityError("Parent group_id must equal image_sha256")


class PatchManifestBuilder:
    """Build deterministic patch labels after the parent group split is fixed."""

    def __init__(self, config: PatchConfig | None = None) -> None:
        self.config = config or PatchConfig()

    def build(self, dataset_workspace: str | Path, output_dir: str | Path) -> PatchReport:
        """Validate parents and write a content-addressed patch manifest and report."""
        workspace = Path(dataset_workspace).expanduser()
        output = Path(output_dir).expanduser()
        source_root = workspace / "source"
        source_hash, parents = _load_parent_manifest(workspace)
        group_splits: dict[str, str] = {}
        records: list[PatchRecord] = []
        ambiguous = 0
        sensitivity: Counter[int] = Counter()
        excluded_border_pixels = 0

        for parent in sorted(parents, key=lambda value: str(value.get("sample_id", ""))):
            _validate_parent_record(parent)
            split = parent.get("split")
            group_id = parent.get("group_id")
            if split not in _SPLITS or not isinstance(group_id, str):
                raise DatasetIntegrityError("Every parent requires a valid group_id and split")
            previous = group_splits.setdefault(group_id, split)
            if previous != split:
                raise DatasetIntegrityError(f"Group {group_id} appears in multiple splits")
            image_path = _safe_source_path(source_root, parent.get("image_path"), "image_path")
            mask_path = _safe_source_path(source_root, parent.get("mask_path"), "mask_path")
            if sha256_file(image_path) != parent.get("image_sha256"):
                raise DatasetIntegrityError(f"Image SHA-256 mismatch for {parent.get('sample_id')}")
            if sha256_file(mask_path) != parent.get("mask_sha256"):
                raise DatasetIntegrityError(f"Mask SHA-256 mismatch for {parent.get('sample_id')}")
            parent_records, parent_ambiguous, parent_sensitivity, excluded = self._derive_parent(
                parent, image_path, mask_path, source_hash
            )
            records.extend(parent_records)
            ambiguous += parent_ambiguous
            sensitivity.update(parent_sensitivity)
            excluded_border_pixels += excluded

        records = self._select_training(records)
        records.sort(key=lambda record: record.patch_id)
        payload = b"".join(_canonical_json(record.to_dict()) + b"\n" for record in records)
        manifest_path = output / "patches.jsonl"
        _atomic_write(manifest_path, payload)
        counts = Counter(record.split for record in records)
        labels = Counter((record.split, record.label) for record in records)
        training = Counter(record.label for record in records if record.selected_for_training)
        report = PatchReport(
            manifest_path=manifest_path,
            source_manifest_sha256=source_hash,
            manifest_sha256=hashlib.sha256(payload).hexdigest(),
            config_sha256=self.config.sha256,
            config=self.config,
            statistics={
                "parents": len(parents),
                "patches": len(records),
                "ambiguous": ambiguous,
                "by_split": {split: counts[split] for split in _SPLITS},
                "labels_by_split": {
                    split: {"negative": labels[(split, 0)], "positive": labels[(split, 1)]}
                    for split in _SPLITS
                },
                "selected_train": {"negative": training[0], "positive": training[1]},
                "excluded_border_pixels_per_parent": excluded_border_pixels // len(parents),
            },
            sensitivity_positive_counts={
                str(key): sensitivity[key] for key in self._sensitivity_thresholds()
            },
        )
        _atomic_write(
            output / "patch-report.json",
            json.dumps(report.to_dict(), ensure_ascii=False, indent=2).encode() + b"\n",
        )
        return report

    def _derive_parent(
        self,
        parent: dict[str, object],
        image_path: Path,
        mask_path: Path,
        source_manifest_sha256: str,
    ) -> tuple[list[PatchRecord], int, Counter[int], int]:
        try:
            with Image.open(image_path) as image:
                image_size = ImageOps.exif_transpose(image).size
            with Image.open(mask_path) as mask_image:
                mask = np.asarray(mask_image.convert("L"))
        except (OSError, UnidentifiedImageError) as error:
            raise DatasetIntegrityError(f"Cannot decode patch parent: {error}") from error
        height, width = mask.shape
        if image_size != (width, height) or (width, height) != (
            parent.get("width"),
            parent.get("height"),
        ):
            raise DatasetIntegrityError(f"Parent dimensions changed for {parent.get('sample_id')}")
        xs = _positions(width, self.config.patch_size)
        ys = _positions(height, self.config.patch_size)
        excluded = width * height - len(xs) * len(ys) * self.config.patch_size**2
        binary = mask >= self.config.mask_threshold
        records: list[PatchRecord] = []
        ambiguous = 0
        sensitivity: Counter[int] = Counter()
        for y in ys:
            for x in xs:
                foreground = int(
                    np.count_nonzero(
                        binary[y : y + self.config.patch_size, x : x + self.config.patch_size]
                    )
                )
                for threshold in self._sensitivity_thresholds():
                    sensitivity[threshold] += foreground >= threshold
                if foreground == 0:
                    label = 0
                elif foreground >= self.config.min_foreground_pixels:
                    label = 1
                else:
                    ambiguous += 1
                    continue
                identity = {
                    "source_manifest_sha256": source_manifest_sha256,
                    "config_sha256": self.config.sha256,
                    "parent_sample_id": parent["sample_id"],
                    "group_id": parent["group_id"],
                    "x": x,
                    "y": y,
                    "label": label,
                }
                records.append(
                    PatchRecord(
                        patch_id=hashlib.sha256(_canonical_json(identity)).hexdigest(),
                        parent_sample_id=str(parent["sample_id"]),
                        group_id=str(parent["group_id"]),
                        split=str(parent["split"]),
                        image_path=str(parent["image_path"]),
                        mask_path=str(parent["mask_path"]),
                        image_sha256=str(parent["image_sha256"]),
                        mask_sha256=str(parent["mask_sha256"]),
                        x=x,
                        y=y,
                        width=self.config.patch_size,
                        height=self.config.patch_size,
                        foreground_pixels=foreground,
                        foreground_fraction=foreground / self.config.patch_size**2,
                        label=label,
                    )
                )
        return records, ambiguous, sensitivity, excluded

    def _sensitivity_thresholds(self) -> tuple[int, ...]:
        return tuple(
            sorted(
                {
                    1,
                    self.config.min_foreground_pixels,
                    min(self.config.patch_size**2, self.config.min_foreground_pixels * 4),
                }
            )
        )

    def _select_training(self, records: list[PatchRecord]) -> list[PatchRecord]:
        by_parent_label: dict[tuple[str, int], list[PatchRecord]] = defaultdict(list)
        for record in records:
            if record.split == "train":
                by_parent_label[(record.parent_sample_id, record.label)].append(record)
        selected: set[str] = set()
        for (_, label), candidates in by_parent_label.items():
            if label == 1:
                candidates.sort(key=lambda item: (-item.foreground_pixels, item.patch_id))
            else:
                candidates.sort(
                    key=lambda item: hashlib.sha256(
                        f"{self.config.seed}\0{item.patch_id}".encode()
                    ).hexdigest()
                )
            selected.update(
                item.patch_id for item in candidates[: self.config.training_samples_per_class]
            )
        train_labels = Counter(
            record.label
            for record in records
            if record.split == "train" and record.patch_id in selected
        )
        if train_labels[0] == 0 or train_labels[1] == 0:
            raise DatasetIntegrityError("Selected training patches require both classes")
        return [
            replace(record, selected_for_training=record.patch_id in selected) for record in records
        ]


def load_patch_images(
    dataset_workspace: str | Path,
    records: tuple[PatchRecord, ...],
    *,
    output_size: int,
) -> tuple[np.ndarray, np.ndarray]:
    """Load ordered patch records as resized RGB uint8 arrays and integer labels."""
    if output_size <= 0:
        raise ValueError("output_size must be positive")
    source_root = Path(dataset_workspace).expanduser() / "source"
    arrays: list[np.ndarray] = []
    by_path: dict[str, list[tuple[int, PatchRecord]]] = defaultdict(list)
    for index, record in enumerate(records):
        by_path[record.image_path].append((index, record))
    loaded: list[np.ndarray | None] = [None] * len(records)
    for relative, indexed_records in by_path.items():
        path = _safe_source_path(source_root, relative, "image_path")
        try:
            with Image.open(path) as raw:
                image = ImageOps.exif_transpose(raw).convert("RGB")
                for index, record in indexed_records:
                    crop = image.crop(
                        (record.x, record.y, record.x + record.width, record.y + record.height)
                    ).resize((output_size, output_size), Image.Resampling.BILINEAR)
                    loaded[index] = np.asarray(crop, dtype=np.uint8)
        except (OSError, UnidentifiedImageError) as error:
            raise DatasetIntegrityError(f"Cannot decode patch image {relative}: {error}") from error
    arrays = [array for array in loaded if array is not None]
    if len(arrays) != len(records):
        raise DatasetIntegrityError("Not every patch record could be loaded")
    if not arrays:
        return (
            np.empty((0, output_size, output_size, 3), dtype=np.uint8),
            np.empty((0,), dtype=np.int64),
        )
    return np.stack(arrays), np.asarray([record.label for record in records], dtype=np.int64)
