"""Issue 11: whether the reading of a board says who goes on to win."""

from __future__ import annotations

import numpy as np

from wpa.win_conditions_check import Look, compare, fit, lost_pairs


def looks(n: int, tells: bool, seed: int = 1) -> list[Look]:
    """Made-up boards: material decides part of it, and the matchups the rest
    (or nothing)."""
    rng = np.random.default_rng(seed)
    out = []
    for k in range(n):
        men, hp, edge = rng.integers(-2, 3), rng.normal(), rng.normal()
        z = 0.8 * men + 0.3 * hp + (1.2 * edge if tells else 0.0)
        won = bool(rng.random() < 1 / (1 + np.exp(-z)))
        out.append(Look(f"set{k // 2}", 1, float(men), float(hp), float(edge), won))
    return out


def test_an_edge_that_tells_is_found_and_one_that_does_not_is_not():
    got = compare(looks(1500, True), looks(800, True, 2))
    assert got.gain[0] > 0.02 and got.gain[1] > 0  # the whole interval above zero
    none = compare(looks(1500, False), looks(800, False, 2))
    assert abs(none.gain[0]) < 0.01 and none.gain[1] < 0


def test_both_sides_of_a_board_get_chances_that_add_to_one():
    w = fit(np.array([[1.0], [-1.0], [2.0], [-2.0]]), np.array([1, 0, 1, 0]), 1.0)
    p = 1 / (1 + np.exp(-(np.array([[1.5], [-1.5]]) @ w)))
    assert abs(p.sum() - 1) < 1e-12


def test_losing_the_only_answer_is_set_against_losing_another():
    a = lost_pairs(
        [("s1", True, 0.5, 0.0), ("s1", False, 0.5, 1.0), ("s2", True, 0.6, 1.0)]
    )
    assert a["keep"][2] == 2 and a["other"][2] == 1
    assert abs(a["keep"][0] - (0.5 - 0.55)) < 1e-9  # won 1 of 2, expected 1.1


def test_a_set_learned_from_is_never_tested_on():
    from wpa.win_conditions_check import Seen, apart

    a, b = looks(4, True), looks(6, True)
    kept = apart(Seen(a, []), Seen(b, [("p1", True, b[0]), ("p2", True, b[5])]))
    assert {x.cluster for x in kept.looks} == {"set2"}
    assert [x.cluster for _s, _k, x in kept.falls] == ["set2"]
