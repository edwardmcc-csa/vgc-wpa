"""Week 20 (the PO, 10 Dec: "Yes", the Charizard review): the plays that might
knock a foe out first take turns with the likeliest plays, so the likeliest
play is always among the first two valued.

Pilot game 15, turn 1: against Charizard and Grimmsnarl, the knock-out tries
(Mega Froslass and Sneasler both into Charizard) were each about ten times
slower to work out than a plain play; the 45 seconds ran out after two of
them, both knock-out tries, and the bot played the better one (58% with every
play valued, 9th of 12). The likeliest play, Blizzard with Fake Out, was worth
66%. In game 30 nothing was valued in time, the likeliest play was played,
and it was the best. CHARIZARD-LOSSES.md."""

from __future__ import annotations

from tests.test_bot_clock import Counting, _j, _mix, _theirs, _value, _y
from wpa import advise as AD


def test_knock_out_tries_take_turns_with_the_likeliest_plays():
    firsts, rest = ["k1", "k2", "k3"], ["a", "b", "c", "d"]
    assert AD.take_turns(firsts, rest) == ["k1", "a", "k2", "b", "k3", "c", "d"]
    assert AD.take_turns([], rest) == rest
    assert AD.take_turns(firsts, []) == firsts


def test_the_likeliest_play_is_valued_second_after_a_knock_out_try():
    full = _mix(60, _j)
    replies = _mix(12, _y, seed=2)
    by_chance = [j for j, _p in sorted(full, key=lambda x: -x[1])]
    rare = by_chance[-3:]  # three unlikely plays that might knock a foe out
    c = Counting(limit=4)
    AD.rank_within(_value, full, replies, c.prepare, c.stop, firsts=rare)
    asked = list(dict.fromkeys(j for batch in c.pairs for j, _y in batch))
    likeliest = [j for j in by_chance if j not in rare]
    assert asked[:4] == [rare[0], likeliest[0], rare[1], likeliest[1]]


def test_weighing_their_replies_takes_the_likeliest_play_second():
    plain = {"p1": _mix(8, _j), "p2": _mix(8, _y, seed=3)}
    by_chance = [j for j, _ in sorted(plain["p1"], key=lambda x: -x[1])]
    tries = by_chance[-2:]  # the two least likely of our likely plays
    asked = []

    class TV:
        def prepare(self, pairs, stop=None):
            asked.append(list(pairs))

        def __call__(self, p1, p2):
            return _value(p1, p2)

        def for_role(self, r):
            return self if r == "p1" else _theirs

    _got, used = AD.strong_within(
        TV(), plain, 9.6, "p1", lambda: len(asked) >= 2, firsts=tries
    )
    assert used == [tries[0], by_chance[0]]  # the likelier try, then the likeliest play
    assert [b[0][0] for b in asked] == used


def test_the_likeliest_play_is_judged_by_its_own_chance_not_its_draw_share():
    """The likely plays (`attribution.likely`) are the likeliest few at their
    own chances and draws from the rest sharing what is left; on a turn whose
    chances are spread thin (game 15's turn 1: 5% at most) a draw's share
    (13% there) is above any real play's chance, and "likeliest first" took
    the draws first. Ordered by each play's own chance, the likeliest play
    comes second, after the knock-out try."""
    a, b, c, d, e = (_j(k) for k in range(5))
    plain = {
        "p1": [(a, 0.05), (b, 0.04), (c, 0.30), (d, 0.30), (e, 0.31)],
        "p2": _mix(6, _y, seed=3),
    }
    chance = {a: 0.05, b: 0.04, c: 0.01, d: 0.005, e: 0.002}
    asked = []

    class TV:
        def prepare(self, pairs, stop=None):
            asked.append(list(pairs))

        def __call__(self, p1, p2):
            return _value(p1, p2)

        def for_role(self, r):
            return self if r == "p1" else _theirs

    _got, used = AD.strong_within(
        TV(), plain, 9.6, "p1", lambda: len(asked) >= 2, firsts=[d], chance=chance
    )
    assert used == [d, a]
