"""Tests for deterministic crack-classification patch manifests."""

import hashlib
import json
from collections.abc import Callable
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from structura.vision import DatasetIntegrityError
from structura.vision.patches import PatchConfig, PatchManifestBuilder, load_patch_images


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _prepared_workspace(tmp_path: Path) -> Path:
    workspace = tmp_path / "dataset"
    source = workspace / "source"
    records: list[dict[str, object]] = []
    for index, split in enumerate(("train", "validation", "test")):
        image_path = source / "images" / f"sample-{index}.png"
        mask_path = source / "masks" / f"sample-{index}.png"
        image_path.parent.mkdir(parents=True, exist_ok=True)
        mask_path.parent.mkdir(parents=True, exist_ok=True)
        image = np.full((8, 8, 3), 180 + index, dtype=np.uint8)
        image[4:, :4] = 20
        mask = np.zeros((8, 8), dtype=np.uint8)
        mask[0, 4] = 128  # Ambiguous: one foreground pixel.
        mask[4:, :4] = 255  # Positive.
        Image.fromarray(image, mode="RGB").save(image_path)
        Image.fromarray(mask, mode="L").save(mask_path)
        image_sha = _sha256(image_path)
        records.append(
            {
                "sample_id": f"sample-{index}",
                "group_id": image_sha,
                "image_path": f"images/sample-{index}.png",
                "mask_path": f"masks/sample-{index}.png",
                "image_sha256": image_sha,
                "mask_sha256": _sha256(mask_path),
                "width": 8,
                "height": 8,
                "foreground_pixels": 17,
                "split": split,
            }
        )
    payload = "".join(
        f"{json.dumps(record, sort_keys=True, separators=(',', ':'))}\n" for record in records
    ).encode()
    manifest_path = workspace / "manifests" / "samples.jsonl"
    manifest_path.parent.mkdir(parents=True)
    manifest_path.write_bytes(payload)
    (workspace / "dataset-report.json").write_text(
        json.dumps({"manifest_sha256": hashlib.sha256(payload).hexdigest()}),
        encoding="utf-8",
    )
    return workspace


def test_patch_manifest_is_deterministic_grouped_and_tri_state(tmp_path: Path) -> None:
    """Derived patches inherit parent partitions and exclude ambiguous labels."""
    workspace = _prepared_workspace(tmp_path)
    config = PatchConfig(
        patch_size=4,
        output_size=2,
        min_foreground_pixels=2,
        training_samples_per_class=1,
        seed=7,
    )
    first = PatchManifestBuilder(config).build(workspace, tmp_path / "first")
    second = PatchManifestBuilder(config).build(workspace, tmp_path / "second")

    assert first.manifest_sha256 == second.manifest_sha256
    assert first.config_sha256 == second.config_sha256
    assert first.statistics["patches"] == 9
    assert first.statistics["ambiguous"] == 3
    assert first.statistics["by_split"] == {"train": 3, "validation": 3, "test": 3}
    assert first.sensitivity_positive_counts == {"1": 6, "2": 3, "8": 3}

    records = first.read_records()
    assert len({record.patch_id for record in records}) == 9
    assert all(record.group_id == record.image_sha256 for record in records)
    assert {(record.parent_sample_id, record.split) for record in records} == {
        ("sample-0", "train"),
        ("sample-1", "validation"),
        ("sample-2", "test"),
    }
    train_records = [record for record in records if record.split == "train"]
    assert sum(record.selected_for_training for record in train_records) == 2
    assert not any(record.selected_for_training for record in records if record.split != "train")
    assert {record.label for record in train_records if record.selected_for_training} == {0, 1}


def test_patch_grid_is_centered_non_overlapping_and_records_remainder(tmp_path: Path) -> None:
    """The grid is centered without overlap and reports unclassified edge pixels."""
    workspace = _prepared_workspace(tmp_path)
    report = PatchManifestBuilder(
        PatchConfig(
            patch_size=3,
            output_size=2,
            min_foreground_pixels=2,
            training_samples_per_class=1,
        )
    ).build(workspace, tmp_path / "patches")

    coordinates = {(record.x, record.y) for record in report.read_records()}
    assert coordinates <= {(1, 1), (4, 1), (1, 4), (4, 4)}
    assert report.statistics["excluded_border_pixels_per_parent"] == 28


def test_patch_builder_rejects_tampering_and_group_leakage(tmp_path: Path) -> None:
    """Parent hashes and group-to-split assignments are fail-closed."""
    workspace = _prepared_workspace(tmp_path)
    manifest = workspace / "manifests" / "samples.jsonl"
    records = [json.loads(line) for line in manifest.read_text(encoding="utf-8").splitlines()]
    records[1]["group_id"] = records[0]["group_id"]
    records[1]["image_sha256"] = records[0]["group_id"]
    payload = "".join(
        f"{json.dumps(record, sort_keys=True, separators=(',', ':'))}\n" for record in records
    ).encode()
    manifest.write_bytes(payload)
    (workspace / "dataset-report.json").write_text(
        json.dumps({"manifest_sha256": hashlib.sha256(payload).hexdigest()}),
        encoding="utf-8",
    )

    with pytest.raises(DatasetIntegrityError, match="multiple splits"):
        PatchManifestBuilder(
            PatchConfig(patch_size=4, output_size=2, min_foreground_pixels=2)
        ).build(workspace, tmp_path / "patches")

    workspace = _prepared_workspace(tmp_path / "tamper")
    (workspace / "source" / "images" / "sample-0.png").write_bytes(b"tampered")
    with pytest.raises(DatasetIntegrityError, match="SHA-256"):
        PatchManifestBuilder(
            PatchConfig(patch_size=4, output_size=2, min_foreground_pixels=2)
        ).build(workspace, tmp_path / "tampered-patches")


def test_load_patch_images_preserves_order_and_normalizes_rgb(tmp_path: Path) -> None:
    """Patch loading returns deterministic resized RGB tensors without absolute paths."""
    workspace = _prepared_workspace(tmp_path)
    report = PatchManifestBuilder(
        PatchConfig(
            patch_size=4,
            output_size=2,
            min_foreground_pixels=2,
            training_samples_per_class=1,
        )
    ).build(workspace, tmp_path / "patches")
    records = tuple(record for record in report.read_records() if record.selected_for_training)

    images, labels = load_patch_images(workspace, records, output_size=2)

    assert images.shape == (2, 2, 2, 3)
    assert images.dtype == np.uint8
    assert labels.tolist() == [record.label for record in records]
    assert labels.dtype == np.int64

    empty_images, empty_labels = load_patch_images(workspace, (), output_size=2)
    assert empty_images.shape == (0, 2, 2, 3)
    assert empty_labels.shape == (0,)
    with pytest.raises(ValueError, match="positive"):
        load_patch_images(workspace, records, output_size=0)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"patch_size": 0},
        {"mask_threshold": 256},
        {"patch_size": 4, "min_foreground_pixels": 17},
        {"training_samples_per_class": 0},
    ],
)
def test_patch_config_rejects_invalid_policies(kwargs: dict[str, int]) -> None:
    """Impossible patch and label policies fail during immutable configuration."""
    with pytest.raises(ValueError):
        PatchConfig(**kwargs)


def test_patch_report_detects_manifest_corruption_and_bad_records(tmp_path: Path) -> None:
    """Generated record hashes and required JSON fields remain integrity checked."""
    workspace = _prepared_workspace(tmp_path)
    report = PatchManifestBuilder(
        PatchConfig(patch_size=4, output_size=2, min_foreground_pixels=2)
    ).build(workspace, tmp_path / "patches")
    report.manifest_path.write_text("{}\n", encoding="utf-8")
    with pytest.raises(DatasetIntegrityError, match="SHA-256"):
        report.read_records()

    from structura.vision.patches import PatchRecord

    with pytest.raises(DatasetIntegrityError, match="Invalid patch"):
        PatchRecord.from_dict({})


def test_patch_builder_rejects_incomplete_and_unsafe_parent_contracts(tmp_path: Path) -> None:
    """Malformed parent records and traversal paths remain domain-specific failures."""

    def rewrite(workspace: Path, mutate: Callable[[dict[str, object]], object]) -> None:
        manifest = workspace / "manifests" / "samples.jsonl"
        records = [json.loads(line) for line in manifest.read_text().splitlines()]
        mutate(records[0])
        payload = "".join(
            f"{json.dumps(record, sort_keys=True, separators=(',', ':'))}\n" for record in records
        ).encode()
        manifest.write_bytes(payload)
        (workspace / "dataset-report.json").write_text(
            json.dumps({"manifest_sha256": hashlib.sha256(payload).hexdigest()}),
            encoding="utf-8",
        )

    workspace = _prepared_workspace(tmp_path / "missing")
    rewrite(workspace, lambda record: record.pop("sample_id"))
    with pytest.raises(DatasetIntegrityError, match="complete string"):
        PatchManifestBuilder(PatchConfig(patch_size=4, min_foreground_pixels=2)).build(
            workspace, tmp_path / "missing-output"
        )

    workspace = _prepared_workspace(tmp_path / "unsafe")
    rewrite(workspace, lambda record: record.__setitem__("image_path", "../escape.png"))
    with pytest.raises(DatasetIntegrityError, match="unsafe"):
        PatchManifestBuilder(PatchConfig(patch_size=4, min_foreground_pixels=2)).build(
            workspace, tmp_path / "unsafe-output"
        )
