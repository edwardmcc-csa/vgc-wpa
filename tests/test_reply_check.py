"""How well the engine foresees the opponent's play (issues 81 and 84): was the
play they made among the ones it allows for, how likely did it call it, and was
it on the short list its search looks at."""

from __future__ import annotations

import math

import pytest

from wpa import reply_check as RC
from wpa.choices import Action

FAKE = Action(0, "move", move="fakeout", target=("foe", 0))
FAKE2 = Action(0, "move", move="fakeout", target=("foe", 1))
ROOM = Action(1, "move", move="trickroom")
PROT = Action(1, "move", move="protect")
OUT = Action(1, "switch", switch_to=3)
FULL = [((FAKE, ROOM), 0.1), ((FAKE2, ROOM), 0.3), ((FAKE, PROT), 0.6)]


def test_the_chance_of_the_play_they_made():
    seen = RC.look(FULL, [FULL[2]], {0: FAKE, 1: ROOM})
    assert seen.possible and seen.chance == pytest.approx(0.1)
    assert not seen.listed


def test_a_pokemon_that_never_got_to_move_can_have_been_told_anything():
    # Pokemon 1 fainted first: nobody knows what it was told
    seen = RC.look(FULL, [FULL[2]], {0: FAKE, 1: None})
    assert seen.chance == pytest.approx(0.7) and seen.listed


def test_a_play_the_engine_rules_out():
    seen = RC.look(FULL, FULL, {0: FAKE, 1: OUT})
    assert not seen.possible and seen.chance == 0 and not seen.listed


def test_the_target_alone_does_not_make_a_play_impossible():
    ally = Action(0, "move", move="fakeout", target=("ally", 1))
    seen = RC.look(FULL, FULL, {0: ally, 1: ROOM})
    assert seen.possible and seen.chance == 0


def test_the_table_counts_turns_and_games_apart():
    rows = [
        RC.Row("g1", 1, "p1", RC.Seen(True, 0.5, True), 0.1),
        RC.Row("g1", 2, "p1", RC.Seen(True, 0.25, False), 0.1),
        RC.Row("g2", 1, "p2", RC.Seen(False, 0.0, False), 0.4),
    ]
    got = RC.table(rows)
    assert got["turns"] == 3 and got["games"] == 2
    assert got["impossible"] == pytest.approx(1 / 3)
    assert got["on the list"] == pytest.approx(1 / 3)
    floor = RC.FLOOR
    want = (math.log(0.5) + math.log(0.25) + math.log(floor)) / 3
    assert got["log chance"] == pytest.approx(want)
    assert got["seconds"] == pytest.approx(0.2)


def test_two_ways_are_compared_game_by_game():
    a = [RC.Row(f"g{i}", 1, "p1", RC.Seen(True, 0.2, True), 0.1) for i in range(20)]
    b = [RC.Row(f"g{i}", 1, "p1", RC.Seen(True, 0.4, True), 0.1) for i in range(20)]
    gain, lo, hi = RC.gain(a, b)
    assert gain == pytest.approx(math.log(2)) and lo > 0 and hi >= gain


def test_a_series_game_is_read_as_a_ladder_game():
    assert RC.as_ladder("gen9championsvgc2026regmdbo3-12") == (
        "gen9championsvgc2026regmd-12"
    )
    assert (
        RC.as_ladder("gen9championsvgc2026regmd-12") == "gen9championsvgc2026regmd-12"
    )
