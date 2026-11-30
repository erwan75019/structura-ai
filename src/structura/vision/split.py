"""Deterministic, group-aware dataset partitioning."""

import hashlib
from dataclasses import dataclass
from math import isclose, isfinite


@dataclass(frozen=True, slots=True)
class SplitPolicy:
    """Stable probability intervals for leakage-resistant group assignment."""

    train: float = 0.7
    validation: float = 0.15
    test: float = 0.15
    seed: int = 20261130

    def __post_init__(self) -> None:
        """Validate that ratios define three non-empty probability intervals."""
        ratios = (self.train, self.validation, self.test)
        if any(not isfinite(value) or value <= 0.0 for value in ratios):
            raise ValueError("split ratios must be finite and greater than zero")
        if not isclose(sum(ratios), 1.0, rel_tol=0.0, abs_tol=1.0e-12):
            raise ValueError("split ratios must sum to 1")

    def to_dict(self) -> dict[str, object]:
        """Return the reproducible split contract."""
        return {
            "algorithm": "sha256_probability_v1",
            "group_key": "image_sha256",
            "seed": self.seed,
            "ratios": {
                "train": self.train,
                "validation": self.validation,
                "test": self.test,
            },
        }


def assign_splits(group_ids: tuple[str, ...], policy: SplitPolicy) -> tuple[str, ...]:
    """Assign complete groups using stable SHA-256 probability intervals."""
    assigned: dict[str, str] = {}
    for group_id in sorted(set(group_ids)):
        digest = hashlib.sha256(f"{policy.seed}\0{group_id}".encode()).digest()
        probability = int.from_bytes(digest, "big") / (1 << (8 * len(digest)))
        if probability < policy.train:
            split = "train"
        elif probability < policy.train + policy.validation:
            split = "validation"
        else:
            split = "test"
        assigned[group_id] = split
    return tuple(assigned[group_id] for group_id in group_ids)
