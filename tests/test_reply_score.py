import pytest

from wpa.endgame_plan import rank_replies


def test_protect_and_spread_change_the_best_line():
    matrix = {
        "focus": {"protect": (0, 0.2), "spread": (1, 0)},
        "split": {"protect": (0.6, 0), "spread": (0.5, 0)},
    }
    assert rank_replies(matrix, {"protect": 1, "spread": 1})[0].action == "split"
    best = rank_replies(matrix, {"protect": 1, "spread": 9})[0]
    assert best.action == "focus"
    assert best.worst == 0
    assert best.unresolved == pytest.approx(0.02)
    with pytest.raises(ValueError):
        rank_replies(matrix, {"spread": 1})
