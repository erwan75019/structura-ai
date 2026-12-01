"""Small reproducible PyTorch baseline for patch-level crack classification."""

import os
import pickle
import random
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import torch
from torch import nn

from structura.vision.classification import evaluate_binary


def seed_everything(seed: int) -> None:
    """Seed Python, NumPy, and PyTorch and request deterministic kernels."""
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)
    torch.use_deterministic_algorithms(True)


def resolve_device(requested: str) -> torch.device:
    """Resolve an explicit or automatic accelerator without silent fallback."""
    normalized = requested.lower()
    if normalized == "auto":
        if torch.cuda.is_available():
            return torch.device("cuda")
        if torch.backends.mps.is_available():
            return torch.device("mps")
        return torch.device("cpu")
    if normalized == "cuda" and not torch.cuda.is_available():
        raise ValueError("CUDA was requested but is unavailable")
    if normalized == "mps" and not torch.backends.mps.is_available():
        raise ValueError("MPS was requested but is unavailable")
    if normalized not in {"cpu", "cuda", "mps"}:
        raise ValueError("device must be auto, cpu, cuda, or mps")
    return torch.device(normalized)


class CrackCNN(nn.Module):
    """Three-block convolutional classifier returning one raw logit per image."""

    def __init__(self) -> None:
        super().__init__()
        self.features = nn.Sequential(
            nn.Conv2d(3, 16, kernel_size=3, padding=1),
            nn.ReLU(),
            nn.MaxPool2d(2),
            nn.Conv2d(16, 32, kernel_size=3, padding=1),
            nn.ReLU(),
            nn.MaxPool2d(2),
            nn.Conv2d(32, 64, kernel_size=3, padding=1),
            nn.ReLU(),
            nn.MaxPool2d(2),
            nn.AdaptiveAvgPool2d(1),
        )
        self.classifier = nn.Linear(64, 1)

    def forward(self, images: torch.Tensor) -> torch.Tensor:
        """Map normalized ``(N, 3, H, W)`` images to ``(N,)`` logits."""
        return self.classifier(self.features(images).flatten(1)).squeeze(1)


@dataclass(frozen=True, slots=True)
class TrainingConfig:
    """Hyperparameters required to reproduce one CNN training run."""

    epochs: int = 12
    batch_size: int = 64
    learning_rate: float = 1.0e-3
    weight_decay: float = 1.0e-4
    seed: int = 20261130
    device: str = "auto"

    def __post_init__(self) -> None:
        if self.epochs <= 0 or self.batch_size <= 0:
            raise ValueError("epochs and batch_size must be positive")
        if self.learning_rate <= 0.0 or self.weight_decay < 0.0:
            raise ValueError("learning_rate must be positive and weight_decay non-negative")

    def to_dict(self) -> dict[str, object]:
        """Return JSON-ready hyperparameters."""
        return {
            "epochs": self.epochs,
            "batch_size": self.batch_size,
            "learning_rate": self.learning_rate,
            "weight_decay": self.weight_decay,
            "seed": self.seed,
            "device": self.device,
        }


@dataclass(slots=True)
class CNNTrainingRun:
    """Best validation-selected model and deterministic training evidence."""

    model: CrackCNN
    history: list[dict[str, float | int]]
    validation_scores: np.ndarray
    device: str
    parameter_count: int


def _validate_images(images: np.ndarray, labels: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    array = np.asarray(images)
    targets = np.asarray(labels)
    if array.ndim != 4 or array.shape[-1] != 3 or array.shape[0] == 0 or array.dtype != np.uint8:
        raise ValueError("images must be a non-empty uint8 (N, H, W, 3) array")
    if targets.shape != (array.shape[0],) or not np.all(np.isin(targets, (0, 1))):
        raise ValueError("labels must be a matching binary vector")
    return array, targets.astype(np.int64, copy=False)


def _tensor_batch(images: np.ndarray, indices: np.ndarray, device: torch.device) -> torch.Tensor:
    batch = torch.from_numpy(images[indices].copy()).permute(0, 3, 1, 2).float()
    return ((batch / 255.0) - 0.5).div_(0.25).to(device)


def predict_cnn(
    model: CrackCNN,
    images: np.ndarray,
    *,
    batch_size: int,
    device: torch.device,
) -> np.ndarray:
    """Predict ordered positive-class scores without stochastic transforms."""
    model.eval()
    scores: list[np.ndarray] = []
    with torch.inference_mode():
        for start in range(0, images.shape[0], batch_size):
            indices = np.arange(start, min(start + batch_size, images.shape[0]))
            logits = model(_tensor_batch(images, indices, device))
            scores.append(torch.sigmoid(logits).cpu().numpy())
    return np.concatenate(scores).astype(np.float64)


def train_cnn(
    train_images: np.ndarray,
    train_labels: np.ndarray,
    validation_images: np.ndarray,
    validation_labels: np.ndarray,
    config: TrainingConfig,
) -> CNNTrainingRun:
    """Fit the CNN using train data and select epochs using validation PR-AUC only."""
    train_x, train_y = _validate_images(train_images, train_labels)
    validation_x, validation_y = _validate_images(validation_images, validation_labels)
    if len(np.unique(train_y)) != 2 or len(np.unique(validation_y)) != 2:
        raise ValueError("training and validation each require both classes")
    seed_everything(config.seed)
    device = resolve_device(config.device)
    model = CrackCNN().to(device)
    optimizer = torch.optim.AdamW(
        model.parameters(), lr=config.learning_rate, weight_decay=config.weight_decay
    )
    loss_function = nn.BCEWithLogitsLoss()
    history: list[dict[str, float | int]] = []
    best_pr_auc = -1.0
    best_state: dict[str, torch.Tensor] | None = None
    rng = np.random.default_rng(config.seed)
    for epoch in range(config.epochs):
        model.train()
        order = rng.permutation(train_x.shape[0])
        cumulative_loss = 0.0
        for start in range(0, train_x.shape[0], config.batch_size):
            indices = order[start : start + config.batch_size]
            batch = _tensor_batch(train_x, indices, device)
            targets = torch.from_numpy(train_y[indices].astype(np.float32)).to(device)
            optimizer.zero_grad(set_to_none=True)
            loss = loss_function(model(batch), targets)
            loss.backward()
            nn.utils.clip_grad_norm_(model.parameters(), max_norm=5.0)
            optimizer.step()
            cumulative_loss += float(loss.detach().cpu()) * indices.size
        validation_scores = predict_cnn(
            model, validation_x, batch_size=config.batch_size, device=device
        )
        pr_auc = evaluate_binary(validation_y, validation_scores, threshold=0.5).pr_auc
        history.append(
            {
                "epoch": epoch + 1,
                "training_loss": cumulative_loss / train_x.shape[0],
                "validation_pr_auc": pr_auc,
            }
        )
        if pr_auc > best_pr_auc:
            best_pr_auc = pr_auc
            best_state = {
                name: tensor.detach().cpu().clone() for name, tensor in model.state_dict().items()
            }
    if best_state is None:
        raise RuntimeError("CNN training produced no checkpoint")
    model.load_state_dict(best_state)
    model.to(device)
    validation_scores = predict_cnn(
        model, validation_x, batch_size=config.batch_size, device=device
    )
    return CNNTrainingRun(
        model=model,
        history=history,
        validation_scores=validation_scores,
        device=device.type,
        parameter_count=sum(parameter.numel() for parameter in model.parameters()),
    )


def save_checkpoint(model: CrackCNN, path: str | Path, *, metadata: dict[str, Any]) -> Path:
    """Atomically save tensor-only state plus primitive provenance metadata."""
    destination = Path(path).expanduser()
    destination.parent.mkdir(parents=True, exist_ok=True)
    state = {name: tensor.detach().cpu() for name, tensor in model.state_dict().items()}
    payload = {"schema_version": 1, "state_dict": state, "metadata": metadata}
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            dir=destination.parent,
            prefix=f".{destination.name}.",
            suffix=".tmp",
            delete=False,
        ) as temporary:
            temporary_path = Path(temporary.name)
        torch.save(payload, temporary_path)
        os.replace(temporary_path, destination)
        temporary_path = None
    finally:
        if temporary_path is not None and temporary_path.exists():
            temporary_path.unlink()
    return destination


def load_checkpoint(
    path: str | Path, *, expected_manifest_sha256: str
) -> tuple[CrackCNN, dict[str, Any]]:
    """Load a tensor-only checkpoint and fail closed on provenance mismatch."""
    try:
        payload = torch.load(Path(path).expanduser(), map_location="cpu", weights_only=True)
    except (OSError, RuntimeError, EOFError, pickle.UnpicklingError) as error:
        raise ValueError(f"Cannot load safe checkpoint: {error}") from error
    if not isinstance(payload, dict) or payload.get("schema_version") != 1:
        raise ValueError("Unsupported checkpoint schema")
    metadata = payload.get("metadata")
    state_dict = payload.get("state_dict")
    if not isinstance(metadata, dict) or not isinstance(state_dict, dict):
        raise ValueError("Checkpoint is missing state or metadata")
    if metadata.get("patch_manifest_sha256") != expected_manifest_sha256:
        raise ValueError("Checkpoint patch manifest does not match the requested manifest")
    if any(
        not isinstance(value, torch.Tensor) or not torch.isfinite(value).all()
        for value in state_dict.values()
    ):
        raise ValueError("Checkpoint state contains invalid tensors")
    model = CrackCNN()
    try:
        model.load_state_dict(state_dict, strict=True)
    except RuntimeError as error:
        raise ValueError(f"Checkpoint state is incompatible: {error}") from error
    return model, metadata


__all__ = [
    "CNNTrainingRun",
    "CrackCNN",
    "TrainingConfig",
    "load_checkpoint",
    "predict_cnn",
    "resolve_device",
    "save_checkpoint",
    "seed_everything",
    "train_cnn",
]
