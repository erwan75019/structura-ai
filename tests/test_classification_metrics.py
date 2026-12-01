"""Analytical tests for binary crack-classification metrics."""

import numpy as np
import pytest

from structura.vision.classification import (
    ClassificationError,
    evaluate_binary,
    select_f1_threshold,
)


def test_binary_metrics_match_analytical_solution() -> None:
    """Confusion metrics and non-interpolated average precision are exact."""
    labels = np.array([1, 0, 1, 0], dtype=np.int64)
    scores = np.array([0.9, 0.8, 0.7, 0.1], dtype=np.float64)

    metrics = evaluate_binary(labels, scores, threshold=0.75)

    assert metrics.confusion == {
        "true_positive": 1,
        "false_positive": 1,
        "true_negative": 1,
        "false_negative": 1,
    }
    assert metrics.precision == pytest.approx(0.5)
    assert metrics.recall == pytest.approx(0.5)
    assert metrics.f1 == pytest.approx(0.5)
    assert metrics.pr_auc == pytest.approx(5.0 / 6.0)
    assert metrics.pr_auc_method == "average_precision_non_interpolated"


def test_threshold_selection_is_validation_only_and_ties_are_conservative() -> None:
    """The highest threshold wins equal-F1 ties deterministically."""
    labels = np.array([1, 0, 1, 0], dtype=np.int64)
    scores = np.array([0.8, 0.8, 0.4, 0.1], dtype=np.float64)

    threshold = select_f1_threshold(labels, scores)

    candidates = sorted(set(scores.tolist()), reverse=True)
    f1_values = [evaluate_binary(labels, scores, value).f1 for value in candidates]
    assert threshold == max(
        value for value, f1 in zip(candidates, f1_values, strict=True) if f1 == max(f1_values)
    )


@pytest.mark.parametrize(
    ("labels", "scores", "message"),
    [
        ([], [], "non-empty"),
        ([1, 0], [0.5], "same shape"),
        ([2], [0.5], "binary"),
        ([1], [float("nan")], "finite"),
        ([1], [1.1], "between zero and one"),
        ([0, 0], [0.2, 0.1], "positive sample"),
    ],
)
def test_metrics_reject_invalid_or_undefined_inputs(
    labels: list[int], scores: list[float], message: str
) -> None:
    """Invalid arrays never produce fabricated or NaN quality metrics."""
    with pytest.raises(ClassificationError, match=message):
        evaluate_binary(np.asarray(labels), np.asarray(scores), threshold=0.5)


def test_zero_predicted_positive_policy_is_finite() -> None:
    """A classifier with no predicted positives has explicit zero precision and F1."""
    metrics = evaluate_binary(
        np.array([1, 0], dtype=np.int64),
        np.array([0.4, 0.1], dtype=np.float64),
        threshold=0.5,
    )
    assert metrics.precision == 0.0
    assert metrics.recall == 0.0
    assert metrics.f1 == 0.0


def test_metric_threshold_and_feature_validation_are_explicit() -> None:
    """Invalid thresholds and image tensors fail at the public boundary."""
    with pytest.raises(ClassificationError, match="threshold"):
        evaluate_binary(np.array([0, 1]), np.array([0.1, 0.9]), threshold=float("nan"))
    with pytest.raises(ClassificationError, match="shape"):
        from structura.vision.classification import extract_handcrafted_features

        extract_handcrafted_features(np.zeros((2, 2, 2, 3), dtype=np.uint8))
    with pytest.raises(ClassificationError, match="uint8"):
        extract_handcrafted_features(np.zeros((1, 4, 4, 3), dtype=np.float32))
