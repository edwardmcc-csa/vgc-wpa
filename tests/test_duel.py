"""Issue 82: one Pokemon left on each side, the win chance counted turn by turn to
the end instead of asked from the win model.

A small stand-in for the resolver plays the turns. A (ours) and W (theirs): W's
hit takes 0.3 off A, A's hit 0.2 off W, W moves first; a Protect blocks the hit,
and a second one in a row works one time in three. A can also poison W: after
each turn it loses one, two, three ... eighths."""

from __future__ import annotations

import itertools
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pytest

from wpa import duel as D


@dataclass
class Out:
    prob: float
    sides: dict
    field: object = None
    winner: str | None = None


def mon(hp, **kw):
    hp = max(0.0, round(hp, 4))
    return {"hp_fraction": hp, "fainted": hp <= 0, "active": hp > 0, **kw}


def board(a, w, streak=0, tox=0):
    return {"p1": [mon(a, protect_streak=streak)], "p2": [mon(w, tox=tox)]}


@dataclass
class Turns:
    calls: list = field(default_factory=list)

    def resolve(self, sides, fld, acts):
        self.calls.append(acts)
        a, w = sides["p1"][0], sides["p2"][0]
        (mine,), (theirs,) = acts["p1"], acts["p2"]
        streak = a.get("protect_streak", 0)
        works = [(1.0, False)]
        if mine == "protect":
            ok = 1 / 3**streak
            works = [(p, s) for p, s in ((ok, True), (1 - ok, False)) if p > 0]
        outs = []
        for p, safe in works:
            ha, hw, tox = a["hp_fraction"], w["hp_fraction"], w.get("tox", 0)
            if theirs == "hit" and not safe:
                ha -= 0.3
            if round(ha, 4) > 0:
                hw -= 0.2 if mine == "hit" else 0
                tox = max(tox, 1) if mine == "toxic" else tox
            if tox:
                hw -= tox / 8
                tox += 1
            outs.append(Out(p, board(ha, hw, streak + 1 if safe else 0, tox)))
        return outs


FOUR = {"p1": {0}, "p2": {0}}


def plays(*mine):
    return lambda sides, q: [(m,) for m in (mine if q == "p1" else ("hit",))]


def even(outcomes):
    return [0.5 for _ in outcomes]


def duel(*mine, resolver=None, **kw):
    return D.Duel(resolver or Turns(), plays(*mine), even, FOUR, **kw)


def worth(d, a, w, **kw):
    return d.values([Out(1.0, board(a, w, **kw))])[0]


def test_a_race_is_counted_to_its_end():
    # two hits take W out before three take A out
    assert worth(duel("hit"), 0.64, 0.35) == pytest.approx(1.0)
    # and here W is a hit ahead
    assert worth(duel("hit"), 0.55, 0.35) == pytest.approx(0.0)


def test_poison_and_protect_win_a_race_that_hits_would_lose():
    """W poisoned (one eighth gone, 0.3 left), A survives no hit: a Protect takes
    two eighths, and W is out after the second one if that works: one in three."""
    assert worth(duel("hit", "protect"), 0.2, 0.3, tox=2) == pytest.approx(1 / 3)
    # the first Protect in a row always works: with 0.25 left it is enough
    assert worth(duel("hit", "protect"), 0.2, 0.25, tox=2) == pytest.approx(1.0)


def test_guessing_games_are_worth_what_two_good_players_get():
    m = np.array([[[1.0, 0.0], [0.0, 1.0]], [[0.9, 0.2], [0.3, 0.8]]])
    ok = np.ones((2, 2), bool)
    v, x, y = D.fair(m, ok, ok)
    assert v[0] == pytest.approx(0.5, abs=0.01)
    assert v[1] == pytest.approx((0.9 * 0.8 - 0.2 * 0.3) / 1.2, abs=0.01)
    assert x[0] == pytest.approx([0.5, 0.5], abs=0.05)
    # a play that isn't there is never played
    ok2 = np.array([[True, False], [True, True]])
    v, x, _y = D.fair(m, ok2, ok)
    assert x[0][1] == 0 and v[0] == pytest.approx(0.0, abs=0.01)


def test_boards_met_again_are_counted_once():
    r = Turns()
    d = duel("hit", "protect", resolver=r)
    worth(d, 1.0, 1.0)
    first = len(r.calls)
    worth(d, 1.0, 1.0)
    assert len(r.calls) == first and first == 2 * d.opened


def test_the_time_is_kept_and_what_is_left_goes_to_the_model():
    ticks = itertools.count()
    d = duel("hit", "protect", stop=lambda: next(ticks) > 3)
    v = worth(d, 1.0, 1.0)
    assert 0 < v < 1 and d.opened <= 4 and d.cut
    # no time at all: today's number
    assert worth(duel("hit", stop=lambda: True), 0.64, 0.35) == 0.5


def test_no_more_boards_than_asked_for():
    d = duel("hit", "protect", "toxic", most=5)
    worth(d, 1.0, 1.0)
    assert d.opened == 5 and d.cut


def test_only_one_against_one():
    two = {"p1": [mon(0.5), mon(0.4)], "p2": [mon(0.3)]}
    d = D.Duel(Turns(), plays("hit"), even, {"p1": {0, 1}, "p2": {0}})
    assert d.values([Out(1.0, two)]) == [0.5] and d.opened == 0
    over = Out(1.0, {"p1": [mon(0.5)], "p2": [mon(0.0)]})
    assert duel("hit").values([over]) == [1.0]
    assert D.one_each(board(1, 1), FOUR) and not D.one_each(two, {"p1": {0, 1}})


def test_the_most_likely_way_is_followed_first():
    """With room for only a few boards, those that good play reaches are opened:
    the sure win is found though a hundred others could have been opened."""
    d = duel("protect", "toxic", "hit", most=12, batch=2)
    assert worth(d, 0.64, 0.35) > 0.9


def test_a_board_already_counted_is_not_counted_again_when_the_time_is_up():
    """The search asks for its pairs in several goes. All of a turn's boards are
    counted at once first, so that later goes compare like with like."""
    over = [False]
    d = duel("hit", stop=lambda: over[0])
    first = [Out(1.0, board(0.64, 0.35)), Out(1.0, board(0.55, 0.35))]
    assert d.values(first) == pytest.approx([1.0, 0.0])
    over[0] = True
    assert d.values(first[:1]) == pytest.approx([1.0])  # not the model's 0.5


def test_a_share_of_the_time_that_is_left():
    from wpa.advise import Budget

    now = [0.0]
    stop = D.share_of(Budget(40, clock=lambda: now[0]).stop(), 0.6)
    now[0] = 23.9
    assert not stop()
    now[0] = 24.1
    assert stop()
    assert D.share_of(None, 0.6) is None

    def plain():
        return True

    assert D.share_of(plain, 0.6) is plain  # a stop without a clock: as it is


def test_a_turns_values_are_counted_only_with_one_left_each():
    from types import SimpleNamespace as NS

    asked = []
    pt = NS(rv=Turns(), sides=board(0.64, 0.35), fld=None, bw=even)
    joints = {"p1": [(("hit",), 1.0)], "p2": [(("hit",), 1.0)]}

    def go(four, sides=None):
        pt.sides = sides or pt.sides
        return D.counted(pt, plays("hit"), four, joints, 100, None)

    d = go(FOUR)
    assert d is not None and d.opened and len(d.resolver.calls) >= 1
    tv = D.turn_values(pt, d)
    hit: Any = ("hit",)
    assert tv(hit, hit) == pytest.approx(1.0)
    two = {"p1": [mon(0.5), mon(0.4)], "p2": [mon(0.3)]}
    assert go({"p1": {0, 1}, "p2": {0}}, two) is None
    assert not asked


def test_the_runs_and_the_ladder_can_ask_for_it():
    from wpa import ladder as L
    from wpa import matches as M

    plain = M.parser().parse_args(["--vs", "engine"])
    assert not plain.duels and M.run_name(plain) == "engine"
    a = M.parser().parse_args(["--vs", "engine", "--duels"])
    assert a.duels and M.run_name(a) == "engine-duels"
    assert L.parser().parse_args(["--duels"]).duels


def test_the_uses_left_of_a_move_count():
    """Two boards alike but for the uses left of a move that is running out are
    two boards; with plenty left they are one."""
    pp = {"lastrespects": 8, "bodypress": 16}

    def key(**used):
        m = {"species": "basculegion", "hp_fraction": 0.5, "fainted": False}
        m |= {"active": True, "status": "", "boosts": {}, "item": "", "mega": False}
        m |= {"moved": True, "last_move": "", "protect_streak": 0, "pp_used": used}
        return D.board_print({"p1": [m], "p2": [m]}, None, pp)

    assert key(lastrespects=4) != key(lastrespects=5)
    assert key(bodypress=1) == key(bodypress=2)
    assert key(bodypress=1) == key()


def test_a_move_that_runs_out_ends_the_attacks():
    """W has two hits left, then nothing: A, which two hits don't take out, wins
    by waiting."""

    def two_hits(sides, q):
        if q == "p1":
            return [("wait",)]
        out = sides["p2"][0].get("pp_used", {}).get("hit", 0) >= 2
        return [("struggle",)] if out else [("hit",)]

    class Uses(Turns):
        def resolve(self, sides, fld, acts):
            outs = super().resolve(sides, fld, acts)
            w = sides["p2"][0]
            used = dict(w.get("pp_used") or {})
            for o in outs:
                n = o.sides["p2"][0]
                if acts["p2"] == ("struggle",):
                    n["hp_fraction"] = round(w["hp_fraction"] - 0.25, 4)
                    if n["hp_fraction"] <= 0:
                        n.update(fainted=True, active=False)
                else:
                    used["hit"] = used.get("hit", 0) + 1
                n["pp_used"] = dict(used)
            return outs

    d = D.Duel(Uses(), two_hits, even, FOUR)
    assert worth(d, 0.7, 1.0) == pytest.approx(1.0)
    assert worth(d, 0.55, 1.0) == pytest.approx(0.0)


def test_the_model_is_asked_about_few_of_the_boards_left_closed():
    """On the bot's clock the model took longer over the boards left closed than
    the count itself (24 Dec: 48 s of 40). Only those met most often are asked."""
    asked = []

    def model(outcomes):
        asked.append(len(outcomes))
        return [0.5 for _ in outcomes]

    d = D.Duel(Turns(), plays("hit", "protect", "toxic"), model, FOUR, most=30)
    worth(d, 1.0, 1.0)
    assert d.cut and sum(asked) <= D.ASKED


def test_the_search_after_a_count_does_not_look_at_the_clock(monkeypatch):
    """The count has valued every pair of plays: what follows must not be cut
    short, which would leave the bot without any number."""
    from wpa import advise as AD

    assert AD.after_count(None) is None
    stop = AD.after_count(lambda: True)
    assert stop is not None and not stop() and getattr(stop, "hard", None) is None


def test_a_closed_boards_guess_leans_the_way_the_model_does():
    """Where the model likes A more than its hit points say, the boards that
    nobody opened are taken to be better for A too."""

    def likes_a(outcomes):
        return [0.9 for _ in outcomes]

    got = []
    for model in (likes_a, lambda os: [0.1 for _ in os]):
        d = D.Duel(Turns(), plays("hit", "protect", "toxic"), model, FOUR, most=3)
        got.append(worth(d, 1.0, 1.0))
        shut = [n.worth for n in d.nodes if n.cells is None and not n.over]
        assert shut and all((w > 0.5) == (model is likes_a) for w in shut)
    assert got[0] > got[1]


def test_both_new_switches_can_be_used_together():
    from pathlib import Path

    from wpa import ladder as L
    from wpa import matches as M

    a = M.parser().parse_args(["--vs", "engine", "--whole-sets", "s.json", "--duels"])
    assert a.duels and a.whole_sets == Path("s.json")
    assert M.run_name(a) == "engine-wholesets-duels"
    b = L.parser().parse_args(["--whole-sets", "--duels"])
    assert b.duels and b.whole_sets is not None
