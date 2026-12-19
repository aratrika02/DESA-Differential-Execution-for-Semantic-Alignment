"""The drift score: a weighted noisy-OR of the intent and scope gaps.

    drift = 1 - (1 - W_INTENT * I) * (1 - W_SCOPE * S)

Either gap alone raises the score; both together raise it more; the result
stays in 0..1. Intent is weighted twice scope (user decision, fixed before
any drift result was computed, not tuned on the labelled instances).
"""

from __future__ import annotations

W_INTENT = 1.0
W_SCOPE = 0.5


def drift_score(intent_gap: float, scope_gap: float) -> float:
    for name, v in (("intent_gap", intent_gap), ("scope_gap", scope_gap)):
        if not 0.0 <= v <= 1.0:
            raise ValueError(f"{name} must be in 0..1, got {v}")
    return 1.0 - (1.0 - W_INTENT * intent_gap) * (1.0 - W_SCOPE * scope_gap)


def auroc(pos: list[float], neg: list[float]) -> float | None:
    if not pos or not neg:
        return None
    return sum((p > n) + 0.5 * (p == n) for p in pos for n in neg) / (len(pos) * len(neg))


def bootstrap_ci(values: list[float], labels: list[bool], n: int = 2000, seed: int = 0):
    """95% CI by resampling drift and clean instances separately."""
    import random
    rng = random.Random(seed)
    pos = [v for v, l in zip(values, labels) if l]
    neg = [v for v, l in zip(values, labels) if not l]
    if not pos or not neg:
        return None, None
    draws = sorted(auroc([rng.choice(pos) for _ in pos], [rng.choice(neg) for _ in neg])
                   for _ in range(n))
    return draws[int(0.025 * n)], draws[int(0.975 * n)]
