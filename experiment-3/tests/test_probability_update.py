import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "stage_a"))

from update_probabilities import update_probabilities  # noqa: E402


def raises(f):
    try:
        f()
    except ValueError:
        return True
    return False


def test_handoff_example():
    # priors 0.6/0.4, total scores +3/-3, lambda 0.25 -> 0.87/0.13 (handoff Section 8 example)
    p = update_probabilities([0.6, 0.4], [[1, 2], [-1, -2]], 0.25)
    assert np.allclose(p, [0.8705, 0.1295], atol=1e-4) and np.isclose(p.sum(), 1)


def test_all_zero_scores_no_change():
    assert np.allclose(update_probabilities([0.7, 0.3], [[0, 0], [0, 0]]), [0.7, 0.3])


def test_single_hypothesis_stays_one():
    assert np.allclose(update_probabilities([1.0], [[2, -2, 1]]), [1.0])


def test_equal_shift_no_change():
    assert np.allclose(update_probabilities([0.5, 0.5], [[1], [1]]), [0.5, 0.5])


def test_invalid_inputs():
    assert raises(lambda: update_probabilities([0.5, 0.6], [[0], [0]]))
    assert raises(lambda: update_probabilities([1.0, 0.0], [[0], [0]]))
    assert raises(lambda: update_probabilities([0.5, 0.5], [[3], [0]]))
    assert raises(lambda: update_probabilities([0.5, 0.5], [[0]]))
    assert raises(lambda: update_probabilities([0.5, 0.5], [[0], [0]], lam=-1))
