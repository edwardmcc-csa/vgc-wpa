"""Issue 12: the search within a budget, over several ideas of their sheet at once."""

from __future__ import annotations

import random

import pytest

from wpa import adaptive_search as S


def world(values, replies=None, chance=None, strength=0.0, **more):
    """A table: `values[j][y]`, the player's win chance with play j against reply y."""
    n, m = len(values), len(values[0])
    chance = chance or [1 / n] * n
    replies = replies or [1 / m] * m
    return S.World(
        plays=[(f"j{i}", p) for i, p in enumerate(chance)],
        usual=[(f"j{i}", p) for i, p in enumerate(chance[:3])],
        replies=[(f"y{k}", q) for k, q in enumerate(replies)],
        strength=strength,
        value=lambda j, y: values[int(j[1:])][int(y[1:])],
        **more,
    )


def grid(n=60, m=8, seed=0, best=None):
    """Plays worth about the same, each reply shifting them all, one play better."""
    rng = random.Random(seed)
    base = [rng.uniform(-0.15, 0.15) for _ in range(m)]
    rows = [
        [0.45 + b + rng.gauss(0, 0.03) + 0.04 * rng.random() for b in base]
        for _ in range(n)
    ]
    if best is not None:
        rows[best] = [v + 0.15 for v in rows[best]]
    return rows


def test_with_room_enough_it_finds_the_best_play():
    rows = grid(best=41)
    got = S.search([(1.0, world(rows))], budget=10_000)
    assert got.pick == "j41"
    exact = sum(rows[41]) / 8
    assert got.ranked[0][1] == pytest.approx(exact)
    assert got.asked <= 60 * 8  # and never asks the same twice
    assert got.opened == 60 and got.stopped is False


def test_the_budget_holds():
    calls = []
    w = world(grid())
    w.value = lambda j, y, f=w.value: calls.append((j, y)) or f(j, y)
    got = S.search([(1.0, w)], budget=100)
    assert got.asked == len(calls) == len(set(calls)) <= 100
    assert got.stopped and 3 < got.opened < 60


def test_a_play_that_shows_promise_gets_the_time():
    # the good play is among the unlikely ones; the rest are soon given up
    hits = 0
    for seed in range(20):
        rows = grid(seed=seed, best=30)
        chance = [0.9**i for i in range(60)]
        got = S.search([(1.0, world(rows, chance=chance))], budget=240)
        hits += got.pick == "j30"
        full = [n for _j, _v, n in got.ranked if n == 8]
        assert len(full) < got.opened  # not everybody is asked everything
    assert hits >= 18


def test_the_answer_covers_every_idea_of_their_sheet():
    # j0 wins if they hold what is likeliest and loses badly if not; j1 is steady
    held, other = [[0.8, 0.8], [0.6, 0.6]], [[0.1, 0.1], [0.6, 0.6]]
    assert S.search([(1.0, world(held))], budget=99).pick == "j0"
    both = [(0.6, world(held)), (0.4, world(other))]
    got = S.search(both, budget=99)
    assert got.pick == "j1"
    assert dict((j, v) for j, v, _n in got.ranked)["j0"] == pytest.approx(0.52)


def test_strong_replies_are_weighed_more():
    # against y1 every play does badly, and a strong player finds it
    rows = [[0.9, 0.2], [0.55, 0.45]]
    even = S.search([(1.0, world(rows))], budget=99)
    assert even.pick == "j0"
    keen = S.search([(1.0, world(rows, strength=9.0))], budget=99)
    assert keen.pick == "j1"


def test_nothing_in_time_gives_the_likeliest_play():
    got = S.search(
        [(1.0, world(grid(), chance=[0.1, 0.8] + [0.1 / 58] * 58))], budget=0
    )
    assert got.pick == "j1" and got.asked == 0 and got.stopped


def test_plays_to_try_first_are_opened_first():
    rows = grid()
    w = world(rows, chance=[0.9**i for i in range(60)], firsts=["j50"])
    got = S.search([(1.0, w)], budget=60)
    assert "j50" in {j for j, _v, n in got.ranked if n}
    # the likeliest play stays the very first, also when it is one of those
    w.firsts = ["j50", "j0"]
    assert S.search([(1.0, w)], budget=1).pick == "j0"


def test_a_stop_in_the_middle_is_kept():
    left = [40]

    def stop():
        left[0] -= 1
        return left[0] < 0

    got = S.search([(1.0, world(grid()))], budget=10_000, stop=stop)
    assert got.stopped and got.asked <= 41


def test_a_play_that_one_idea_lacks_is_left_out():
    full, less = grid(n=6, best=5), grid(n=5)
    got = S.search([(0.5, world(full)), (0.5, world(less))], budget=999)
    assert {j for j, _v, _n in got.ranked} == {f"j{i}" for i in range(5)}


def test_a_cell_cut_short_by_the_clock_ends_the_search():
    calls = []

    def value(j, y):  # the engine's hard stop: no value for this one
        calls.append((j, y))
        return 0.5 if len(calls) < 30 else None

    w = world(grid())
    w.value = value
    got = S.search([(1.0, w)], budget=10_000)
    assert got.stopped and got.asked == 29 and len(calls) == 30


def test_cells_are_asked_for_together():
    # the engine values several boards at once much quicker than one by one
    asked = []
    w = world(grid(best=7))
    one = w.value

    def many(pairs):
        asked.append(list(pairs))
        return [one(j, y) for j, y in pairs]

    w.many = many
    got = S.search([(1.0, w)], budget=100)
    flat = [x for part in asked for x in part]
    assert got.asked == len(flat) == len(set(flat)) == 100
    assert max(map(len, asked)) <= 8 and len(asked) <= 20
    assert got.pick == "j7"


def test_a_batch_cut_short_keeps_what_was_valued():
    w = world(grid())
    one, left = w.value, [20]

    def many(pairs):
        out = []
        for j, y in pairs:
            left[0] -= 1
            out.append(one(j, y) if left[0] >= 0 else None)
        return out

    w.many = many
    got = S.search([(1.0, w)], budget=10_000)
    assert got.stopped and got.asked == 20


def test_the_engine_as_a_world():
    """The engine's own table for player 2: pairs are (p1's, p2's), values p1's."""
    asked = []

    class Values:
        def __init__(self):
            self.outcomes = {}

        def prepare(self, pairs, stop=None):
            asked.extend(pairs)
            cut = stop is not None and stop()
            self.outcomes.update(dict.fromkeys(pairs[: 1 if cut else None], ()))
            return not cut

        def for_role(self, role):
            assert role == "p2"
            return lambda mine, theirs: 0.1 * mine + 0.01 * theirs

    full = {"p1": [(1, 0.5), (2, 0.5)], "p2": [(3, 0.9), (4, 0.1)]}
    plain = {"p1": [(1, 1.0)], "p2": [(3, 1.0)]}
    w = S.from_engine(Values(), full, plain, "p2", {"p1": 7.0, "p2": 2.0}, firsts=[4])
    assert (w.plays, w.usual, w.replies) == (full["p2"], plain["p2"], plain["p1"])
    assert (w.strength, w.firsts) == (7.0, [4])  # how strongly the other side picks
    assert w.value(4, 1) == pytest.approx(0.41) and asked == [(1, 4)]
    assert S.search([(1.0, w)], budget=9).pick == 4
    late = S.from_engine(Values(), full, plain, "p2", None, stop=lambda: True)
    assert late.many is not None
    assert late.many([(3, 1), (4, 1)]) == [pytest.approx(0.31), None]
    assert late.strength == 0.0


def test_regret_and_its_interval():
    truth = world([[0.6, 0.6], [0.5, 0.5], [0.4, 0.4]])
    worth = S.worths(truth)
    assert worth == pytest.approx({"j0": 0.6, "j1": 0.5, "j2": 0.4})
    assert S.regret(worth, "j1") == pytest.approx(0.1)
    # a play the table doesn't have counts as its worst
    assert S.regret(worth, "elsewhere") == pytest.approx(0.2)
    mean, low, high = S.interval([0.0, 0.1, 0.2, 0.1] * 20)
    assert mean == pytest.approx(0.1) and low < 0.1 < high


def test_only_plays_that_may_still_be_the_best_get_a_second_turn():
    # far ahead and seen in full: nothing to look at
    clear = S.search([(1.0, world([[0.8] * 4, [0.5] * 4, [0.4] * 4]))], budget=99)
    assert S.second_turn_plays(clear) == []
    # two within a point of each other, the third far behind
    close = S.search([(1.0, world([[0.60] * 4, [0.595] * 4, [0.4] * 4]))], budget=99)
    assert S.second_turn_plays(close) == ["j0", "j1"]
    # at most so many, and a play that was hardly seen is still in it
    flat = S.search([(1.0, world(grid()))], budget=60)
    assert len(S.second_turn_plays(flat, most=3)) == 3
    # nothing seen: nothing to compare
    assert S.second_turn_plays(S.search([(1.0, world(grid()))], budget=0)) == []


def test_a_drawn_sheet_is_one_that_is_believed():
    from types import SimpleNamespace as N

    from wpa.team_sheets import SheetMon

    def held(item, *moves):
        return SheetMon(1, "One", item, "Drought", moves, "")

    full = held("Life Orb", "A", "B", "C", "D")
    other = held("Sitrus Berry", "A", "B", "C", "E")
    nothing = N(item="", ability="", moves=(), nature="")
    seen = N(item="", ability="", moves=("Z",), nature="")
    beliefs = [
        N(species="One", shown=nothing, sets={full: 0.7, other: 0.3}, unknown=0.0,
          other_moves={}, other_items={}),
        # only ever seen with the first one's likelier item
        N(species="Two", shown=nothing, sets={full: 1.0}, unknown=0.0,
          other_moves={}, other_items={}),
        # no set known: put together around the move that was shown
        N(species="Three", shown=seen, sets={}, unknown=1.0,
          other_moves={"Z": 1.0, "P": 0.9, "Q": 0.8, "R": 0.7, "S": 0.0001},
          other_items={"Focus Sash": 1.0}),
    ]  # fmt: skip
    rng = random.Random(1)
    first = []
    for _ in range(200):
        one, two, three = S.draw_sheet(beliefs, rng, tries=1)
        assert one.moves in (full.moves, other.moves)
        assert (one.item == "Life Orb") == (one.moves == full.moves)  # sets stay whole
        assert two.species == "Two" and three.item == "Focus Sash"
        assert three.moves[0] == "Z" and len(set(three.moves)) == 4
        first.append(one.item == "Life Orb")
    assert 0.6 < sum(first) / 200 < 0.8
