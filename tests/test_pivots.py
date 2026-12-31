"""Moves that switch the user out (Week 10 Task 3): which Pokemon came in is part
of the switching player's choice.

- the log's choice records the Pokemon a switching move brought in;
- for likely replies and alternatives, each switching option is spread over the
  bench by the opponent model's chances for switching to each Pokemon;
- two Pokemon cannot both bring in the same one.
"""

# ruff: noqa: E501

from __future__ import annotations

from dataclasses import replace

import pytest

from tests.test_board_actions import log
from wpa import attribution as A
from wpa import choices as C
from wpa.choices import Action

UTURN = "|t:|1\n|move|p1a: Whim|U-turn|p2a: Inci\n|-damage|p2a: Inci|80/100\n|switch|p1a: Back|Back, L50|100/100"


def test_the_log_shows_which_pokemon_a_switching_move_brought_in():
    (t1,) = [t for t in C.turns(log(UTURN)) if t.turn == 1 and t.role == "p1"]
    act = t1.taken[0]
    assert isinstance(act, Action) and act.move == "uturn"
    assert act.switch_to == 2  # Back, third on the sheet
    assert C.base(act) == Action(0, "move", move="uturn", target=act.target)


def test_a_switching_option_is_spread_over_the_bench_by_the_switch_chances():
    u = Action(0, "move", move="uturn", target=("foe", 0))
    opts = {
        0: [
            u,
            Action(0, "move", move="protect"),
            Action(0, "switch", switch_to=2),
            Action(0, "switch", switch_to=3),
        ]
    }
    ch = {0: [0.4, 0.2, 0.3, 0.1]}
    o2, c2 = A.expand_pivots(opts, ch)
    got = dict(zip(o2[0], c2[0]))
    assert got[
        Action(0, "move", move="uturn", target=("foe", 0), switch_to=2)
    ] == pytest.approx(0.3)
    assert got[
        Action(0, "move", move="uturn", target=("foe", 0), switch_to=3)
    ] == pytest.approx(0.1)
    assert got[Action(0, "move", move="protect")] == pytest.approx(0.2)
    assert sum(c2[0]) == pytest.approx(1.0)
    # nothing on the bench: the option stays as it is
    o3, c3 = A.expand_pivots({0: [u]}, {0: [1.0]})
    assert o3[0] == [u] and c3[0] == [1.0]


def test_two_pokemon_cannot_both_bring_in_the_same_one():
    a = Action(0, "move", move="uturn", target=("foe", 0), switch_to=2)
    b = Action(1, "switch", switch_to=2)
    c = Action(1, "move", move="voltswitch", target=("foe", 1), switch_to=2)
    d = Action(1, "move", move="voltswitch", target=("foe", 1), switch_to=3)
    pairs = C.joint({0: [a], 1: [b, c, d]})
    assert (a, b) not in pairs and (a, c) not in pairs
    assert set(pairs) == {
        (a, d),
        (Action(0, "move", move="uturn", target=("foe", 0), switch_to=1), b),
    }


SUB1 = "|t:|1\n|move|p1a: Whim|Substitute|p1a: Whim\n|-start|p1a: Whim|Substitute\n|-damage|p1a: Whim|75/100"
SUB2 = "|t:|2\n|move|p2a: Inci|Fake Out|p1a: Whim\n|-activate|p1a: Whim|Substitute|[damage]"
SUB3 = "|t:|3\n|move|p2a: Inci|Fake Out|p1a: Whim\n|-end|p1a: Whim|Substitute"


def test_the_board_knows_a_substitute_is_up_and_whether_it_was_hit():
    from tests.test_board_effects import at_turn_start

    s = at_turn_start(log(SUB1, SUB2, SUB3), 2)
    whim = s["our_pokemon"][0]
    assert whim["sub_up"] == "full"
    assert "hits" not in whim  # paying for a substitute is not being hit
    assert at_turn_start(log(SUB1, SUB2, SUB3), 3)["our_pokemon"][0]["sub_up"] == "hit"
    assert "sub_up" not in at_turn_start(log(SUB1, SUB2, SUB3), 4)["our_pokemon"][0]


@pytest.mark.parametrize("move", ["flipturn", "uturn", "partingshot", "voltswitch"])
@pytest.mark.parametrize("pivot", [0, 1])
def test_switch_and_pivot_reuse_the_pokemon_that_left(move, pivot):
    """One bench slot, on either side and in either field position (issue 92)."""
    partner = 1 - pivot
    a = Action(pivot, "move", move=move, target=("foe", 0))
    hold = Action(partner, "move", move="protect")
    switch = Action(partner, "switch", switch_to=2)
    opts = {pivot: [a, Action(pivot, "switch", switch_to=2)], partner: [hold, switch]}
    ch = {pivot: [0.8, 0.2], partner: [0.25, 0.75]}

    def ordered(*acts):
        return tuple(sorted(acts, key=lambda act: act.user))

    returned = replace(a, switch_to=partner)
    combo = ordered(returned, switch)
    assert combo in C.joint(opts)  # deeper search uses raw options

    expanded, weights = A.expand_pivots(opts, ch)
    mix = dict(A.mixture({i: list(zip(o, weights[i])) for i, o in expanded.items()}))
    assert combo in mix
    assert ordered(returned, hold) not in mix
    assert ordered(replace(a, switch_to=2), switch) not in mix
    assert mix[combo] == pytest.approx(0.8 * 0.75 / 0.85)
    assert sum(mix.values()) == pytest.approx(1)


def test_two_bench_choices_keep_their_mass_and_offer_the_return():
    a = Action(0, "move", move="flipturn", target=("foe", 0))

    to2, to3 = replace(a, switch_to=2), replace(a, switch_to=3)
    switch = Action(1, "switch", switch_to=2)
    hold = Action(1, "move", move="protect")
    returned = replace(a, switch_to=1)
    mix = dict(
        A.mixture({0: [(to2, 0.7), (to3, 0.3)], 1: [(switch, 0.5), (hold, 0.5)]})
    )
    assert mix == pytest.approx(
        {
            (returned, switch): 0.35,
            (to3, switch): 0.15,
            (to2, hold): 0.35,
            (to3, hold): 0.15,
        }
    )


def test_trapped_pivot_can_reuse_its_switching_partner():
    # The pivot user may not hard switch but can leave via its move.
    a = Action(0, "move", move="flipturn", target=("foe", 0))
    switch = Action(1, "switch", switch_to=2)

    assert A.mixture({0: [(a, 1.0)], 1: [(switch, 1.0)]}) == [
        ((replace(a, switch_to=1), switch), 1.0)
    ]


def test_a_pivot_cannot_bring_in_an_active_partner_that_stays():
    a = Action(0, "move", move="flipturn", target=("foe", 0), switch_to=1)
    assert C.joint({0: [a], 1: [Action(1, "move", move="protect")]}) == []


def test_recycled_route_respects_known_four_and_log_attribution():
    a = Action(0, "move", move="uturn", target=("foe", 0))
    switch = Action(1, "switch", switch_to=2)
    other = Action(1, "switch", switch_to=3)
    opts = {
        0: [a, Action(0, "switch", switch_to=2), Action(0, "switch", switch_to=3)],
        1: [switch, other],
    }
    ch = {0: [0.6, 0.3, 0.1], 1: [0.75, 0.25]}
    expanded, weights = A.only_brought(*A.expand_pivots(opts, ch), {0, 1, 2, 5})
    expected = (replace(a, switch_to=1), switch)
    assert A.mixture({i: list(zip(o, weights[i])) for i, o in expanded.items()}) == [
        (expected, 1.0)
    ]
    # Both actual choices are known: do not reinterpret the already valid return.
    assert A.taken_mixture(
        {0: expected[0], 1: expected[1]}, set(), expanded, weights
    ) == [(expected, 1.0)]
