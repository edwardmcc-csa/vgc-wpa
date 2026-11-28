"""Week 19, Task 7 (the PO, 26 Nov: "Yep, let's add that as a task"): a play
that knocks a foe out before it moves is valued before the rest, so the clock
never cuts it.

Pilot game 51, turn 2: Kingambit's Sucker Punch with Sneasler's Rock Slide
would have taken out Charizard before its Mega Heat Wave knocked out both;
with every play valued the engine ranks the Sucker Punch plays first and
second (81%, 79%), but the clock had valued only 3 of its 98 plays, the
likeliest by the choice model first, and they were not among them.

The check, from the damage alone (nothing resolved, so it costs the search
nothing): for each foe on the field, our hits that land before it moves (a
move of raised priority, or a faster user) and the chance that together they
take its hit points. Game 51 itself: tests/test_pilot_games.py."""

from __future__ import annotations

import pytest

from tests.test_bot_clock import Counting, _j, _mix, _value, _y
from wpa import advise as AD


def test_plays_to_value_first_go_before_the_likeliest():
    full = _mix(60, _j)
    replies = _mix(12, _y, seed=2)
    rare = min(full, key=lambda x: x[1])[0]  # the least likely play
    c = Counting(limit=3)
    got = AD.rank_within(_value, full, replies, c.prepare, c.stop, firsts=[rare])
    asked = list(dict.fromkeys(j for batch in c.pairs for j, _y in batch))
    assert asked[0] == rare
    valued = [j for j, v, _p in got.ranked if v == v]
    assert rare in valued


def test_the_hits_that_land_first_add_up_to_the_knock_out():
    """Each hit as (chance, damage); a hit that can miss lands at its accuracy;
    the chance that together they take at least the foe's hit points."""
    first = [(0.5, 40), (0.5, 60)]
    second = [(1.0, 50)]
    assert AD.ko_chance([first, second], [1.0, 1.0], 100) == pytest.approx(0.5)
    assert AD.ko_chance([first, second], [1.0, 0.9], 100) == pytest.approx(0.45)
    assert AD.ko_chance([second], [1.0], 50) == pytest.approx(1.0)
    assert AD.ko_chance([], [], 10) == 0.0
