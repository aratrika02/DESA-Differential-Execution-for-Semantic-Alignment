import pytest

from drift_scoring.score import W_INTENT, W_SCOPE, auroc, drift_score


def test_weights_are_fixed():
    assert (W_INTENT, W_SCOPE) == (1.0, 0.5)


def test_drift_score():
    assert drift_score(0, 0) == 0
    assert drift_score(1, 0) == 1                       # full intent gap alone is maximal
    assert drift_score(0, 1) == pytest.approx(0.5)      # scope alone counts half
    assert drift_score(0.2, 0.2) == pytest.approx(1 - 0.8 * 0.9)
    assert drift_score(0.3, 0) > drift_score(0, 0.3)    # intent weighted more
    with pytest.raises(ValueError):
        drift_score(1.2, 0)


def test_auroc():
    assert auroc([1, 2], [0]) == 1
    assert auroc([0], [0]) == 0.5
