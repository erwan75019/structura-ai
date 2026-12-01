"""End-to-end orchestration for reproducible crack-classification baselines."""

import hashlib
import json
import platform
import sys
import time
from dataclasses import dataclass
from importlib.metadata import version
from pathlib import Path

import numpy as np
import torch

from structura.vision.classification import (
    LogisticBaseline,
    evaluate_binary,
    extract_handcrafted_features,
    select_f1_threshold,
)
from structura.vision.cnn import (
    TrainingConfig,
    predict_cnn,
    save_checkpoint,
    train_cnn,
)
from structura.vision.exceptions import ClassificationError
from structura.vision.patches import (
    PatchConfig,
    PatchManifestBuilder,
    PatchRecord,
    load_patch_images,
)
from structura.vision.security import sha256_file


def _json_write(path: Path, payload: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    encoded = (json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode()
    temporary = path.with_name(f".{path.name}.tmp")
    try:
        temporary.write_bytes(encoded)
        temporary.replace(path)
    finally:
        if temporary.exists():
            temporary.unlink()


def _records_for(
    records: tuple[PatchRecord, ...], split: str, *, selected_only: bool = False
) -> tuple[PatchRecord, ...]:
    selected = tuple(
        record
        for record in records
        if record.split == split and (not selected_only or record.selected_for_training)
    )
    labels = {record.label for record in selected}
    if labels != {0, 1}:
        raise ClassificationError(f"{split} patch population requires both classes")
    return selected


def _errors(
    records: tuple[PatchRecord, ...], labels: np.ndarray, scores: np.ndarray, threshold: float
) -> dict[str, list[dict[str, object]]]:
    predicted = scores >= threshold

    def item(index: int) -> dict[str, object]:
        record = records[index]
        return {
            "patch_id": record.patch_id,
            "parent_sample_id": record.parent_sample_id,
            "group_id": record.group_id,
            "image_path": record.image_path,
            "x": record.x,
            "y": record.y,
            "foreground_pixels": record.foreground_pixels,
            "score": float(scores[index]),
        }

    false_positive = np.flatnonzero(predicted & (labels == 0)).tolist()
    false_negative = np.flatnonzero(~predicted & (labels == 1)).tolist()
    false_positive.sort(key=lambda index: (-scores[index], records[index].patch_id))
    false_negative.sort(key=lambda index: (scores[index], records[index].patch_id))
    return {
        "highest_confidence_false_positives": [item(index) for index in false_positive[:20]],
        "highest_confidence_false_negatives": [item(index) for index in false_negative[:20]],
    }


def _group_bootstrap_delta(
    labels: np.ndarray,
    first_scores: np.ndarray,
    second_scores: np.ndarray,
    group_ids: tuple[str, ...],
    *,
    seed: int,
    samples: int = 200,
) -> dict[str, float | int | str]:
    groups = sorted(set(group_ids))
    indices = {
        group: np.asarray([index for index, value in enumerate(group_ids) if value == group])
        for group in groups
    }
    rng = np.random.default_rng(seed)
    deltas: list[float] = []
    for _ in range(samples):
        chosen = rng.choice(groups, size=len(groups), replace=True)
        selected = np.concatenate([indices[str(group)] for group in chosen])
        selected_labels = labels[selected]
        if len(np.unique(selected_labels)) != 2:
            continue
        first = evaluate_binary(selected_labels, first_scores[selected], threshold=0.5).pr_auc
        second = evaluate_binary(selected_labels, second_scores[selected], threshold=0.5).pr_auc
        deltas.append(second - first)
    if not deltas:
        raise ClassificationError("Group bootstrap produced no defined resamples")
    low, high = np.quantile(np.asarray(deltas), (0.025, 0.975))
    return {
        "metric": "cnn_minus_handcrafted_pr_auc",
        "resampling_unit": "parent_group_id",
        "seed": seed,
        "requested_samples": samples,
        "valid_samples": len(deltas),
        "lower_95": float(low),
        "upper_95": float(high),
    }


@dataclass(frozen=True, slots=True)
class ClassificationRun:
    """Paths and decoded report for one completed baseline comparison."""

    report_path: Path
    patch_manifest_path: Path
    handcrafted_model_path: Path
    cnn_checkpoint_path: Path
    report: dict[str, object]


class CrackClassificationEngine:
    """Derive patches, train two baselines, and evaluate the sealed test split once."""

    def run(
        self,
        dataset_workspace: str | Path,
        output_dir: str | Path,
        *,
        patch_config: PatchConfig | None = None,
        training_config: TrainingConfig | None = None,
    ) -> ClassificationRun:
        """Execute a complete reproducible patch-level classifier comparison."""
        workspace = Path(dataset_workspace).expanduser()
        output = Path(output_dir).expanduser()
        patch_policy = patch_config or PatchConfig()
        training_policy = training_config or TrainingConfig()
        started = time.perf_counter()
        patch_report = PatchManifestBuilder(patch_policy).build(workspace, output / "patches")
        patch_seconds = time.perf_counter() - started
        records = patch_report.read_records()
        train_records = _records_for(records, "train", selected_only=True)
        validation_records = _records_for(records, "validation")
        test_records = _records_for(records, "test")

        load_started = time.perf_counter()
        train_images, train_labels = load_patch_images(
            workspace, train_records, output_size=patch_policy.output_size
        )
        validation_images, validation_labels = load_patch_images(
            workspace, validation_records, output_size=patch_policy.output_size
        )
        load_seconds = time.perf_counter() - load_started

        simple_started = time.perf_counter()
        train_features = extract_handcrafted_features(train_images)
        validation_features = extract_handcrafted_features(validation_images)
        simple_model = LogisticBaseline.fit(train_features, train_labels)
        simple_validation_scores = simple_model.predict_proba(validation_features)
        simple_threshold = select_f1_threshold(validation_labels, simple_validation_scores)
        simple_seconds = time.perf_counter() - simple_started

        cnn_started = time.perf_counter()
        cnn_run = train_cnn(
            train_images,
            train_labels,
            validation_images,
            validation_labels,
            training_policy,
        )
        cnn_threshold = select_f1_threshold(validation_labels, cnn_run.validation_scores)
        cnn_seconds = time.perf_counter() - cnn_started

        test_load_started = time.perf_counter()
        test_images, test_labels = load_patch_images(
            workspace, test_records, output_size=patch_policy.output_size
        )
        test_load_seconds = time.perf_counter() - test_load_started
        test_started = time.perf_counter()
        test_features = extract_handcrafted_features(test_images)
        simple_test_scores = simple_model.predict_proba(test_features)
        cnn_test_scores = predict_cnn(
            cnn_run.model,
            test_images,
            batch_size=training_policy.batch_size,
            device=torch.device(cnn_run.device),
        )
        test_inference_seconds = time.perf_counter() - test_started

        train_prevalence = float(np.mean(train_labels))
        constant_validation_scores = np.full(validation_labels.shape, train_prevalence)
        constant_test_scores = np.full(test_labels.shape, train_prevalence)
        constant_threshold = select_f1_threshold(validation_labels, constant_validation_scores)

        simple_path = output / "handcrafted-model.json"
        _json_write(simple_path, simple_model.to_dict())
        checkpoint_path = save_checkpoint(
            cnn_run.model,
            output / "cnn-model.pt",
            metadata={
                "patch_manifest_sha256": patch_report.manifest_sha256,
                "source_manifest_sha256": patch_report.source_manifest_sha256,
                "patch_config_sha256": patch_report.config_sha256,
                "training_config": training_policy.to_dict(),
                "validation_threshold": cnn_threshold,
            },
        )

        model_results: dict[str, object] = {}
        for name, threshold, validation_scores, test_scores in (
            (
                "constant_prevalence",
                constant_threshold,
                constant_validation_scores,
                constant_test_scores,
            ),
            (
                "handcrafted_logistic",
                simple_threshold,
                simple_validation_scores,
                simple_test_scores,
            ),
            ("cnn", cnn_threshold, cnn_run.validation_scores, cnn_test_scores),
        ):
            model_results[name] = {
                "threshold_selected_on": "validation",
                "threshold": threshold,
                "validation": evaluate_binary(
                    validation_labels, validation_scores, threshold
                ).to_dict(),
                "test": evaluate_binary(test_labels, test_scores, threshold).to_dict(),
                "test_errors": _errors(test_records, test_labels, test_scores, threshold),
            }

        report: dict[str, object] = {
            "schema_version": 1,
            "task": "patch_level_crack_presence_classification",
            "scientific_scope": {
                "source_photo_classification": False,
                "reason": "every source photograph contains annotated crack pixels",
                "classification_unit": f"{patch_policy.patch_size}x{patch_policy.patch_size} patch",
                "split_unit": "parent image SHA-256 group",
                "test_usage": "evaluated once after validation threshold selection",
            },
            "provenance": {
                "source_manifest_sha256": patch_report.source_manifest_sha256,
                "patch_manifest_sha256": patch_report.manifest_sha256,
                "patch_config_sha256": patch_report.config_sha256,
                "handcrafted_model_sha256": sha256_file(simple_path),
                "cnn_checkpoint_sha256": sha256_file(checkpoint_path),
            },
            "data": {
                "patch_report": patch_report.to_dict(),
                "evaluation_patch_id_sha256": hashlib.sha256(
                    "\n".join(record.patch_id for record in test_records).encode()
                ).hexdigest(),
                "counts": {
                    "train_selected": len(train_records),
                    "validation_natural": len(validation_records),
                    "test_natural": len(test_records),
                },
                "test_groups": len({record.group_id for record in test_records}),
            },
            "models": model_results,
            "comparison": {
                "test_pr_auc_delta_cnn_minus_handcrafted": float(
                    evaluate_binary(test_labels, cnn_test_scores, cnn_threshold).pr_auc
                    - evaluate_binary(test_labels, simple_test_scores, simple_threshold).pr_auc
                ),
                "group_bootstrap_95_interval": _group_bootstrap_delta(
                    test_labels,
                    simple_test_scores,
                    cnn_test_scores,
                    tuple(record.group_id for record in test_records),
                    seed=training_policy.seed,
                ),
            },
            "training": {
                "cnn": training_policy.to_dict(),
                "cnn_history": cnn_run.history,
                "cnn_parameter_count": cnn_run.parameter_count,
                "handcrafted_feature_count": int(simple_model.weights.size),
                "handcrafted_training_prevalence": train_prevalence,
            },
            "environment": {
                "python": platform.python_version(),
                "platform": platform.platform(),
                "numpy": np.__version__,
                "pillow": version("pillow"),
                "torch": torch.__version__,
                "device": cnn_run.device,
                "python_implementation": sys.implementation.name,
            },
            "performance": {
                "patch_derivation_seconds": patch_seconds,
                "training_patch_loading_seconds": load_seconds,
                "handcrafted_fit_and_validation_seconds": simple_seconds,
                "cnn_fit_and_validation_seconds": cnn_seconds,
                "test_patch_loading_seconds": test_load_seconds,
                "combined_test_inference_seconds": test_inference_seconds,
                "combined_test_inference_ms_per_patch": (
                    test_inference_seconds * 1000.0 / len(test_records)
                ),
            },
            "limitations": [
                "The publisher provides no building, site, or capture-session identifiers.",
                (
                    "Parent-image grouping prevents derivative leakage but cannot prove building "
                    "independence."
                ),
                "Source masks are lossy JPEG and use a fixed grayscale threshold of 128.",
                (
                    "Ambiguous patches are excluded; centered tiling omits symmetric border "
                    "remainders."
                ),
                (
                    "Results are in-domain and do not establish deployment generalization or "
                    "crack severity."
                ),
                "Bitwise reproducibility is not guaranteed across different accelerator backends.",
            ],
        }
        report_path = output / "classifier-report.json"
        _json_write(report_path, report)
        return ClassificationRun(
            report_path=report_path,
            patch_manifest_path=patch_report.manifest_path,
            handcrafted_model_path=simple_path,
            cnn_checkpoint_path=checkpoint_path,
            report=report,
        )


__all__ = ["ClassificationRun", "CrackClassificationEngine"]
