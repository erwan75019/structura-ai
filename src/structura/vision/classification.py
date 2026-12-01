"""Deterministic handcrafted baseline and crack-classification metrics."""

from dataclasses import dataclass

import numpy as np

from structura.vision.exceptions import ClassificationError


def _validate_binary_inputs(
    labels: np.ndarray, scores: np.ndarray, *, require_positive: bool = True
) -> tuple[np.ndarray, np.ndarray]:
    labels_array = np.asarray(labels)
    scores_array = np.asarray(scores, dtype=np.float64)
    if labels_array.ndim != 1 or scores_array.ndim != 1 or labels_array.size == 0:
        raise ClassificationError("labels and scores must be non-empty one-dimensional arrays")
    if labels_array.shape != scores_array.shape:
        raise ClassificationError("labels and scores must have the same shape")
    if not np.all(np.isin(labels_array, (0, 1))):
        raise ClassificationError("labels must be binary values zero or one")
    if not np.all(np.isfinite(scores_array)):
        raise ClassificationError("scores must be finite")
    if np.any((scores_array < 0.0) | (scores_array > 1.0)):
        raise ClassificationError("scores must be between zero and one")
    labels_array = labels_array.astype(np.int64, copy=False)
    if require_positive and not np.any(labels_array == 1):
        raise ClassificationError("PR-AUC requires at least one positive sample")
    return labels_array, scores_array


@dataclass(frozen=True, slots=True)
class BinaryMetrics:
    """Binary metrics at one threshold plus non-interpolated average precision."""

    threshold: float
    precision: float
    recall: float
    f1: float
    pr_auc: float
    support: int
    positive_support: int
    prevalence: float
    confusion: dict[str, int]
    pr_auc_method: str = "average_precision_non_interpolated"

    def to_dict(self) -> dict[str, object]:
        """Return a JSON-serializable metric record."""
        return {
            "threshold": self.threshold,
            "precision": self.precision,
            "recall": self.recall,
            "f1": self.f1,
            "pr_auc": self.pr_auc,
            "pr_auc_method": self.pr_auc_method,
            "support": self.support,
            "positive_support": self.positive_support,
            "prevalence": self.prevalence,
            "confusion": self.confusion,
        }


def _average_precision(labels: np.ndarray, scores: np.ndarray) -> float:
    order = np.argsort(-scores, kind="stable")
    sorted_labels = labels[order]
    sorted_scores = scores[order]
    distinct_ends = np.flatnonzero(np.r_[sorted_scores[1:] != sorted_scores[:-1], True])
    true_positives = np.cumsum(sorted_labels)[distinct_ends].astype(np.float64)
    false_positives = (distinct_ends + 1).astype(np.float64) - true_positives
    precision = true_positives / (true_positives + false_positives)
    recall = true_positives / np.count_nonzero(labels == 1)
    recall_delta = np.diff(np.r_[0.0, recall])
    return float(np.sum(recall_delta * precision))


def evaluate_binary(labels: np.ndarray, scores: np.ndarray, threshold: float) -> BinaryMetrics:
    """Evaluate inclusive ``score >= threshold`` predictions.

    PR-AUC is the non-interpolated average precision: the precision at every
    distinct score is weighted by the increase in recall at that score.
    """
    labels_array, scores_array = _validate_binary_inputs(labels, scores)
    if not np.isfinite(threshold) or not 0.0 <= threshold <= 1.0:
        raise ClassificationError("threshold must be finite and between zero and one")
    predicted = scores_array >= threshold
    positive = labels_array == 1
    true_positive = int(np.count_nonzero(predicted & positive))
    false_positive = int(np.count_nonzero(predicted & ~positive))
    true_negative = int(np.count_nonzero(~predicted & ~positive))
    false_negative = int(np.count_nonzero(~predicted & positive))
    precision = true_positive / (true_positive + false_positive) if np.any(predicted) else 0.0
    recall = true_positive / (true_positive + false_negative)
    f1 = 2.0 * precision * recall / (precision + recall) if precision + recall else 0.0
    return BinaryMetrics(
        threshold=float(threshold),
        precision=float(precision),
        recall=float(recall),
        f1=float(f1),
        pr_auc=_average_precision(labels_array, scores_array),
        support=int(labels_array.size),
        positive_support=int(np.count_nonzero(positive)),
        prevalence=float(np.mean(positive)),
        confusion={
            "true_positive": true_positive,
            "false_positive": false_positive,
            "true_negative": true_negative,
            "false_negative": false_negative,
        },
    )


def select_f1_threshold(labels: np.ndarray, scores: np.ndarray) -> float:
    """Select a validation-only F1 threshold with a conservative high-threshold tie break."""
    labels_array, scores_array = _validate_binary_inputs(labels, scores)
    candidates = np.unique(scores_array)[::-1]
    results = [evaluate_binary(labels_array, scores_array, float(value)) for value in candidates]
    best_f1 = max(result.f1 for result in results)
    return max(result.threshold for result in results if np.isclose(result.f1, best_f1))


def extract_handcrafted_features(images: np.ndarray) -> np.ndarray:
    """Extract twelve fixed luminance, contrast, and gradient features.

    Parameters
    ----------
    images:
        RGB uint8 images with shape ``(N, H, W, 3)``.
    """
    array = np.asarray(images)
    if array.ndim != 4 or array.shape[-1] != 3 or array.shape[1] < 3 or array.shape[2] < 3:
        raise ClassificationError("images must have shape (N, H>=3, W>=3, 3)")
    if array.shape[0] == 0 or array.dtype != np.uint8:
        raise ClassificationError("images must be a non-empty uint8 array")
    rgb = array.astype(np.float32) / 255.0
    gray = rgb[..., 0] * 0.2126 + rgb[..., 1] * 0.7152 + rgb[..., 2] * 0.0722
    gx = gray[:, 1:-1, 2:] - gray[:, 1:-1, :-2]
    gy = gray[:, 2:, 1:-1] - gray[:, :-2, 1:-1]
    gradient = np.sqrt(gx**2 + gy**2)
    center = gray[:, 1:-1, 1:-1]
    neighbor_mean = (
        gray[:, 1:-1, :-2] + gray[:, 1:-1, 2:] + gray[:, :-2, 1:-1] + gray[:, 2:, 1:-1]
    ) / 4.0
    dark_residual = np.maximum(neighbor_mean - center, 0.0)
    laplacian = np.abs(4.0 * center - 4.0 * neighbor_mean)
    axes = (1, 2)
    features = np.column_stack(
        (
            np.mean(gray, axis=axes),
            np.std(gray, axis=axes),
            np.quantile(gray, 0.1, axis=axes),
            np.quantile(gray, 0.25, axis=axes),
            np.mean(gray < 0.25, axis=axes),
            np.mean(gray > 0.8, axis=axes),
            np.mean(np.abs(gx), axis=axes),
            np.mean(np.abs(gy), axis=axes),
            np.quantile(gradient, 0.9, axis=axes),
            np.mean(laplacian, axis=axes),
            np.mean(dark_residual, axis=axes),
            np.quantile(dark_residual, 0.95, axis=axes),
        )
    )
    return features.astype(np.float64)


@dataclass(frozen=True, slots=True)
class LogisticBaseline:
    """A deterministic standardized logistic regression implemented in NumPy."""

    mean: np.ndarray
    scale: np.ndarray
    weights: np.ndarray
    bias: float
    learning_rate: float
    iterations: int
    l2: float

    @classmethod
    def fit(
        cls,
        features: np.ndarray,
        labels: np.ndarray,
        *,
        learning_rate: float = 0.1,
        iterations: int = 500,
        l2: float = 1.0e-3,
    ) -> "LogisticBaseline":
        """Fit standardization and coefficients using training samples only."""
        x = np.asarray(features, dtype=np.float64)
        y = np.asarray(labels)
        if x.ndim != 2 or x.shape[0] == 0 or y.shape != (x.shape[0],):
            raise ClassificationError("features and labels have incompatible training shapes")
        if not np.all(np.isfinite(x)) or not np.all(np.isin(y, (0, 1))):
            raise ClassificationError("training features must be finite and labels binary")
        if len(np.unique(y)) != 2:
            raise ClassificationError("training requires both binary classes")
        if learning_rate <= 0.0 or iterations <= 0 or l2 < 0.0:
            raise ClassificationError("logistic optimization parameters are invalid")
        mean = np.mean(x, axis=0)
        scale = np.std(x, axis=0)
        scale = np.where(scale > 1.0e-12, scale, 1.0)
        standardized = (x - mean) / scale
        weights = np.zeros(x.shape[1], dtype=np.float64)
        bias = 0.0
        y_float = y.astype(np.float64)
        for _ in range(iterations):
            logits = np.clip(standardized @ weights + bias, -30.0, 30.0)
            probabilities = 1.0 / (1.0 + np.exp(-logits))
            residual = probabilities - y_float
            weights -= learning_rate * (standardized.T @ residual / x.shape[0] + l2 * weights)
            bias -= learning_rate * float(np.mean(residual))
        return cls(mean, scale, weights, bias, learning_rate, iterations, l2)

    def predict_proba(self, features: np.ndarray) -> np.ndarray:
        """Return positive-class probabilities for fixed handcrafted features."""
        x = np.asarray(features, dtype=np.float64)
        if x.ndim != 2 or x.shape[1] != self.weights.size or not np.all(np.isfinite(x)):
            raise ClassificationError("prediction features do not match the fitted model")
        logits = np.clip((x - self.mean) / self.scale @ self.weights + self.bias, -30.0, 30.0)
        return 1.0 / (1.0 + np.exp(-logits))

    def to_dict(self) -> dict[str, object]:
        """Serialize the model without executable pickle content."""
        return {
            "schema_version": 1,
            "model_type": "handcrafted_logistic",
            "feature_count": int(self.weights.size),
            "mean": self.mean.tolist(),
            "scale": self.scale.tolist(),
            "weights": self.weights.tolist(),
            "bias": self.bias,
            "optimization": {
                "learning_rate": self.learning_rate,
                "iterations": self.iterations,
                "l2": self.l2,
            },
        }


__all__ = [
    "BinaryMetrics",
    "ClassificationError",
    "LogisticBaseline",
    "evaluate_binary",
    "extract_handcrafted_features",
    "select_f1_threshold",
]
