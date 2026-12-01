"""Tests for the handcrafted and CNN crack-classification baselines."""

import hashlib
import json
from pathlib import Path

import numpy as np
import pytest
import torch
from PIL import Image

from structura.vision.classification import LogisticBaseline, extract_handcrafted_features
from structura.vision.classifier import CrackClassificationEngine
from structura.vision.cnn import (
    CrackCNN,
    TrainingConfig,
    load_checkpoint,
    resolve_device,
    save_checkpoint,
    seed_everything,
    train_cnn,
)
from structura.vision.patches import PatchConfig


def _tiny_images() -> tuple[np.ndarray, np.ndarray]:
    images = np.full((8, 16, 16, 3), 220, dtype=np.uint8)
    labels = np.array([0, 0, 0, 0, 1, 1, 1, 1], dtype=np.int64)
    for index in range(4, 8):
        images[index, :, 7:9] = 10
    return images, labels


def _classification_workspace(tmp_path: Path) -> Path:
    workspace = tmp_path / "dataset"
    source = workspace / "source"
    records: list[dict[str, object]] = []
    for index, split in enumerate(("train", "validation", "test")):
        image_path = source / "images" / f"sample-{index}.png"
        mask_path = source / "masks" / f"sample-{index}.png"
        image_path.parent.mkdir(parents=True, exist_ok=True)
        mask_path.parent.mkdir(parents=True, exist_ok=True)
        image = np.full((8, 8, 3), 220 - index, dtype=np.uint8)
        image[4:, :4] = 15
        mask = np.zeros((8, 8), dtype=np.uint8)
        mask[4:, :4] = 255
        Image.fromarray(image).save(image_path)
        Image.fromarray(mask).save(mask_path)
        image_sha = hashlib.sha256(image_path.read_bytes()).hexdigest()
        records.append(
            {
                "sample_id": f"sample-{index}",
                "group_id": image_sha,
                "image_path": f"images/sample-{index}.png",
                "mask_path": f"masks/sample-{index}.png",
                "image_sha256": image_sha,
                "mask_sha256": hashlib.sha256(mask_path.read_bytes()).hexdigest(),
                "width": 8,
                "height": 8,
                "foreground_pixels": 16,
                "split": split,
            }
        )
    payload = "".join(
        f"{json.dumps(record, sort_keys=True, separators=(',', ':'))}\n" for record in records
    ).encode()
    manifest = workspace / "manifests" / "samples.jsonl"
    manifest.parent.mkdir(parents=True)
    manifest.write_bytes(payload)
    (workspace / "dataset-report.json").write_text(
        json.dumps({"manifest_sha256": hashlib.sha256(payload).hexdigest()}), encoding="utf-8"
    )
    return workspace


def test_handcrafted_features_and_logistic_baseline_are_deterministic() -> None:
    """The simple model learns only from explicit training features."""
    images, labels = _tiny_images()
    features = extract_handcrafted_features(images)

    first = LogisticBaseline.fit(features, labels, iterations=200)
    second = LogisticBaseline.fit(features, labels, iterations=200)
    scores = first.predict_proba(features)

    assert features.shape == (8, 12)
    assert np.array_equal(first.weights, second.weights)
    assert np.all(scores[:4] < scores[4:])
    assert first.to_dict()["model_type"] == "handcrafted_logistic"


def test_logistic_baseline_rejects_invalid_training_and_prediction_data() -> None:
    """Class, shape, finite-value, and optimizer contracts fail before fitting."""
    from structura.vision.exceptions import ClassificationError

    valid_x = np.array([[0.0], [1.0]])
    valid_y = np.array([0, 1])
    with pytest.raises(ClassificationError, match="shapes"):
        LogisticBaseline.fit(valid_x, np.array([0]))
    with pytest.raises(ClassificationError, match="finite"):
        LogisticBaseline.fit(np.array([[0.0], [np.nan]]), valid_y)
    with pytest.raises(ClassificationError, match="both"):
        LogisticBaseline.fit(valid_x, np.array([0, 0]))
    with pytest.raises(ClassificationError, match="parameters"):
        LogisticBaseline.fit(valid_x, valid_y, iterations=0)
    model = LogisticBaseline.fit(valid_x, valid_y, iterations=1)
    with pytest.raises(ClassificationError, match="match"):
        model.predict_proba(np.zeros((1, 2)))


def test_cnn_forward_shape_seed_and_single_epoch_training() -> None:
    """The compact CNN produces one logit per image and trains reproducibly on CPU."""
    images, labels = _tiny_images()
    seed_everything(11)
    first = CrackCNN()
    seed_everything(11)
    second = CrackCNN()
    assert all(
        torch.equal(left, right)
        for left, right in zip(
            first.state_dict().values(), second.state_dict().values(), strict=True
        )
    )
    assert first(torch.zeros(2, 3, 16, 16)).shape == (2,)

    config = TrainingConfig(epochs=1, batch_size=4, seed=13, device="cpu")
    run_one = train_cnn(images, labels, images, labels, config)
    run_two = train_cnn(images, labels, images, labels, config)

    assert run_one.history == run_two.history
    assert np.array_equal(run_one.validation_scores, run_two.validation_scores)
    assert run_one.parameter_count > 0
    assert all(np.isfinite(run_one.validation_scores))


def test_device_resolution_is_explicit(monkeypatch: pytest.MonkeyPatch) -> None:
    """Unavailable accelerators fail instead of silently changing execution devices."""
    assert resolve_device("cpu").type == "cpu"
    monkeypatch.setattr(torch.backends.mps, "is_available", lambda: False)
    with pytest.raises(ValueError, match="MPS"):
        resolve_device("mps")
    assert resolve_device("auto").type == "cpu"
    with pytest.raises(ValueError, match="CUDA"):
        resolve_device("cuda")
    with pytest.raises(ValueError, match="device"):
        resolve_device("tpu")

    monkeypatch.setattr(torch.cuda, "is_available", lambda: True)
    assert resolve_device("auto").type == "cuda"
    monkeypatch.setattr(torch.cuda, "is_available", lambda: False)
    monkeypatch.setattr(torch.backends.mps, "is_available", lambda: True)
    assert resolve_device("auto").type == "mps"


def test_cnn_configuration_and_training_inputs_are_validated() -> None:
    """Invalid hyperparameters, tensors, labels, and class populations are rejected."""
    with pytest.raises(ValueError, match="positive"):
        TrainingConfig(epochs=0)
    with pytest.raises(ValueError, match="weight_decay"):
        TrainingConfig(weight_decay=-1.0)
    images, labels = _tiny_images()
    with pytest.raises(ValueError, match="uint8"):
        train_cnn(images.astype(np.float32), labels, images, labels, TrainingConfig(epochs=1))
    with pytest.raises(ValueError, match="matching"):
        train_cnn(images, labels[:-1], images, labels, TrainingConfig(epochs=1))
    with pytest.raises(ValueError, match="both classes"):
        train_cnn(images, np.zeros(8), images, labels, TrainingConfig(epochs=1))


def test_checkpoint_round_trip_uses_weight_only_loading(tmp_path: Path) -> None:
    """A checkpoint preserves state and rejects provenance mismatches."""
    seed_everything(3)
    model = CrackCNN()
    path = save_checkpoint(
        model,
        tmp_path / "model.pt",
        metadata={"patch_manifest_sha256": "a" * 64},
    )
    restored, metadata = load_checkpoint(path, expected_manifest_sha256="a" * 64)

    assert metadata["patch_manifest_sha256"] == "a" * 64
    assert all(
        torch.equal(left, right)
        for left, right in zip(
            model.state_dict().values(), restored.state_dict().values(), strict=True
        )
    )
    with pytest.raises(ValueError, match="manifest"):
        load_checkpoint(path, expected_manifest_sha256="b" * 64)


@pytest.mark.parametrize(
    ("payload", "message"),
    [
        ({"schema_version": 2}, "schema"),
        ({"schema_version": 1}, "missing"),
        (
            {
                "schema_version": 1,
                "metadata": {"patch_manifest_sha256": "a" * 64},
                "state_dict": {"bad": torch.tensor(float("nan"))},
            },
            "invalid tensors",
        ),
        (
            {
                "schema_version": 1,
                "metadata": {"patch_manifest_sha256": "a" * 64},
                "state_dict": {"bad": torch.tensor(1.0)},
            },
            "incompatible",
        ),
    ],
)
def test_checkpoint_rejects_unsafe_or_incompatible_payloads(
    tmp_path: Path, payload: dict[str, object], message: str
) -> None:
    """Checkpoint schema, metadata, tensor values, and model shape are fail-closed."""
    path = tmp_path / f"{message}.pt"
    torch.save(payload, path)
    with pytest.raises(ValueError, match=message):
        load_checkpoint(path, expected_manifest_sha256="a" * 64)

    corrupt = tmp_path / "corrupt.pt"
    corrupt.write_bytes(b"not a torch checkpoint")
    with pytest.raises(ValueError, match="safe checkpoint"):
        load_checkpoint(corrupt, expected_manifest_sha256="a" * 64)


def test_classification_engine_compares_models_on_same_sealed_test_patches(
    tmp_path: Path,
) -> None:
    """The complete run writes provenance, two models, metrics, errors, and timings."""
    workspace = _classification_workspace(tmp_path)
    run = CrackClassificationEngine().run(
        workspace,
        tmp_path / "run",
        patch_config=PatchConfig(
            patch_size=4,
            output_size=8,
            min_foreground_pixels=2,
            training_samples_per_class=1,
            seed=5,
        ),
        training_config=TrainingConfig(epochs=1, batch_size=2, seed=5, device="cpu"),
    )

    report = json.loads(run.report_path.read_text(encoding="utf-8"))
    assert report["task"] == "patch_level_crack_presence_classification"
    assert report["scientific_scope"]["source_photo_classification"] is False
    assert set(report["models"]) == {"constant_prevalence", "handcrafted_logistic", "cnn"}
    assert report["models"]["cnn"]["test"]["support"] == 4
    assert report["models"]["handcrafted_logistic"]["test"]["support"] == 4
    assert report["comparison"]["group_bootstrap_95_interval"]["valid_samples"] == 200
    assert run.handcrafted_model_path.is_file()
    assert run.cnn_checkpoint_path.is_file()
