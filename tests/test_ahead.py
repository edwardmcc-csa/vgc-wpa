"""Week 19, Task 6 (the PO, 26 Nov: "Yes, add it"; "Need to be able to look
multiple turns ahead too"): boards valued by playing further turns before the
win model is asked. Pilot game 7: Archaludon used Protect for six turns in a
one-on-one against Whimsicott, the model reading 63% for a board its moves
could not win from; looking one turn ahead, a Protect kept that board.

These tests use a small stand-in for the resolver: one Pokemon a side, ours
(A) and theirs (W). W moves first and takes 0.3 off A; A's attack takes 0.2
off W; A's Protect blocks W's hit, and a second Protect in a row works one
time in three. The stand-in model misreads the board as game 7's did: 63%
while A has 0.6 or more, 30% below."""

from __future__ import annotations

from dataclasses import dataclass, field

import pytest

from wpa import ahead as H


@dataclass
class Out:
    prob: float
    sides: dict
    field: object = None
    winner: str | None = None


def mon(hp, **kw):
    return {"hp_fraction": hp, "fainted": False, "active": True, **kw}


def board(a, w, streak=0):
    return {"p1": [mon(a, protect_streak=streak)], "p2": [mon(w)]}


@dataclass
class Race:
    calls: list = field(default_factory=list)

    def resolve(self, sides, fld, acts):
        self.calls.append(acts)
        a, w = sides["p1"][0], sides["p2"][0]
        outs = []
        streak = a.get("protect_streak", 0)
        if acts["p1"] == ("protect",):
            ok = 1.0 / 3**streak
            if ok > 0:
                outs.append(self._after(a, w, ok, protected=True, streak=streak + 1))
            if ok < 1:
                outs.append(self._after(a, w, 1 - ok, protected=False, streak=0))
            return outs
        return [self._after(a, w, 1.0, protected=False, streak=0, attack=True)]

    def _after(self, a, w, p, *, protected, streak, attack=False):
        ah, wh = a["hp_fraction"], w["hp_fraction"]
        if not protected:
            ah = round(ah - 0.3, 4)
        if ah <= 0:
            return Out(p, {"p1": [_down()], "p2": [mon(wh)]}, winner="p2")
        if attack:
            wh = round(wh - 0.2, 4)
        if wh <= 0:
            return Out(p, {"p1": [mon(ah)], "p2": [_down()]}, winner="p1")
        return Out(p, board(ah, wh, streak))


def _down():
    return {"hp_fraction": 0.0, "fainted": True, "active": False}


def choices(sides, role):
    return [("attack",), ("protect",)] if role == "p1" else [("attack",)]


def misread(outcomes):
    return [0.63 if o.sides["p1"][0]["hp_fraction"] >= 0.6 else 0.3 for o in outcomes]


FOUR = {"p1": {0}, "p2": {0}}  # the stand-in's one Pokemon a side


def ahead(depth, **kw):
    return H.Ahead(Race(), choices, misread, FOUR, depth=depth, **kw)


def after(first, a, w):
    """The boards after our first play this turn (W attacks)."""
    return Race().resolve(board(a, w), None, {"p1": first, "p2": ("attack",)})


def worth(h, first, a, w):
    outs = after(first, a, w)
    vals = h.values(outs, board(a, w))
    return sum(o.prob * v for o, v in zip(outs, vals))


def test_one_turn_ahead_keeps_the_fault():
    """Game 7's fault, with the stand-in: one turn ahead, the Protect keeps a
    board the model rates 63%, and attacking looks worse."""
    h = ahead(0, race=0)
    assert worth(h, ("protect",), 0.64, 0.35) == pytest.approx(0.63)
    assert worth(h, ("attack",), 0.64, 0.35) == pytest.approx(0.30)


def test_played_out_the_attack_wins_a_race_it_is_ahead_in():
    """A at 0.64 against W at 0.35: two attacks take W out before W's three
    hits take A out. Played out, the attack is a sure win, and the Protect
    only puts it off."""
    h = ahead(3)
    assert worth(h, ("attack",), 0.64, 0.35) == pytest.approx(1.0)
    assert worth(h, ("attack",), 0.64, 0.35) >= worth(h, ("protect",), 0.64, 0.35)


def test_played_out_a_lost_race_is_lost_whatever_it_does():
    """Game 7's numbers: A at 0.64 cannot take W's 0.69 before it falls.
    Played out (eight turns: a Protect can put the end off), neither play is
    worth more than a long shot, where the model read 63%. Without the race at
    the end (below), four turns are not enough to see it past the Protects:
    the deeper, the nearer the truth."""
    assert worth(ahead(8, race=0), ("attack",), 0.64, 0.69) < 0.01
    assert worth(ahead(8, race=0), ("protect",), 0.64, 0.69) < 0.01
    deeper = worth(ahead(6, race=0), ("protect",), 0.64, 0.69)
    assert worth(ahead(4, race=0), ("protect",), 0.64, 0.69) > deeper


def test_a_board_where_a_side_is_out_is_a_win_or_a_loss():
    sides = {"p1": [mon(0.5)], "p2": [_down()]}
    assert H.ended(sides, FOUR) == 1.0
    assert H.ended({"p1": [_down()], "p2": [mon(0.5)]}, FOUR) == 0.0
    assert H.ended(board(0.5, 0.5), FOUR) is None
    assert ahead(3).value(Out(1.0, sides), 3) == 1.0


def test_the_endgame_is_two_or_fewer_on_each_side():
    two = {"p1": [mon(1.0), mon(1.0)], "p2": [mon(1.0)]}
    assert H.endgame(two, {"p1": {0, 1}, "p2": {0}})
    three = {"p1": [mon(1.0), mon(1.0), mon(0.5, active=False)], "p2": [mon(1.0)]}
    assert not H.endgame(three, {"p1": {0, 1, 2}, "p2": {0}})
    # the four: one not brought does not count, one brought not yet seen does
    sheet = [mon(1.0), mon(1.0), mon(0.0, active=False), mon(0.0, active=False)]
    assert H.left(sheet, {0, 1, 2}) == 3


def test_a_side_whose_four_is_not_all_seen_counts_the_unseen_as_there():
    """The look-ahead run of 26 Nov: early in a game the opponent's unseen two
    were counted as gone, so a board after a double knock-out on our side read
    as an endgame and was looked at far past the clock (every turn answered by
    the hard limit). Until all four are seen, a side has four less those
    fainted."""
    seen = [mon(1.0), mon(1.0)] + [mon(0.0, active=False) for _ in range(4)]
    assert H.left(seen, None) == 4
    seen[0] = {"hp_fraction": 0.0, "fainted": True, "active": False}
    assert H.left(seen, None) == 3
    ours = [mon(1.0), mon(1.0)] + [_down(), _down()] + [mon(1.0, active=False)] * 2
    early = {"p1": ours, "p2": seen}
    assert not H.endgame(early, {"p1": {0, 1, 2, 3}, "p2": None})


def test_the_look_ahead_stops_inside_a_turn_when_the_time_is_up():
    """Every pair of a turn looked at is resolved only while there is time."""
    calls = []

    class Counted(Race):
        def resolve(self, sides, fld, acts):
            calls.append(acts)
            return super().resolve(sides, fld, acts)

    def many(sides, role):
        return [("attack",), ("protect",)] * 5 if role == "p1" else [("attack",)] * 5

    h = H.Ahead(Counted(), many, misread, FOUR, depth=2, stop=lambda: len(calls) >= 3)
    h.values(after(("attack",), 0.64, 0.69), board(0.64, 0.69))
    assert len(calls) <= 4


def test_boards_before_the_endgame_go_to_the_model_in_one_batch():
    seen = []

    def model(outcomes):
        seen.append(len(outcomes))
        return [0.5] * len(outcomes)

    big = Out(1.0, {"p1": [mon(1.0)] * 3, "p2": [mon(1.0)] * 3})
    h = H.Ahead(Race(), choices, model, FOUR, depth=3)
    assert h.values([big, big, big]) == [0.5, 0.5, 0.5]
    assert seen == [3] and h.looked == 0


def test_a_board_already_looked_at_is_not_looked_at_again():
    h = ahead(2)
    first = worth(h, ("protect",), 0.64, 0.35)
    looked, calls = h.looked, len(h.resolver.calls)
    assert worth(h, ("protect",), 0.64, 0.35) == first
    assert (h.looked, len(h.resolver.calls)) == (looked, calls)


def test_when_the_time_is_up_the_model_takes_over():
    h = ahead(4, stop=lambda: True)
    assert worth(h, ("attack",), 0.64, 0.35) == pytest.approx(0.30)
    assert h.looked == 0


def test_the_likeliest_boards_reach_the_mass_asked():
    outs = [Out(p, {}) for p in (0.5, 0.3, 0.15, 0.05)]
    kept = H.likeliest(outs, 0.9, 6)
    assert [round(p, 3) for _, p in kept] == [0.526, 0.316, 0.158]
    assert len(H.likeliest(outs, 1.0, 2)) == 2


def test_the_other_sides_plays_are_weighed_by_their_worth():
    q = H.quantal([0.2, 0.7], 10.0)
    assert q[1] > 0.99 * 0.99 and sum(q) == pytest.approx(1.0)
    assert H.quantal([0.2, 0.7], 0.0) == [0.5, 0.5]


def test_a_turn_where_nothing_changes_does_not_use_up_the_look_ahead():
    """Two turns ahead, the won race is seen through a Protect: the turn it
    blocked changed no hit points, so it is looked at past the two."""
    assert worth(ahead(2, race=0), ("protect",), 0.64, 0.35) == pytest.approx(1.0)


def test_at_the_end_of_the_look_ahead_the_race_is_played_out():
    """Where the looking stops, the board is not left to the model: each side
    plays on with its strongest attack until one is out. One turn ahead is
    then enough to see game 7's one-on-one as lost, Protect or not, and the
    race A is ahead in as won."""
    assert worth(ahead(1), ("attack",), 0.64, 0.69) < 0.05
    assert worth(ahead(1), ("protect",), 0.64, 0.69) < 0.05
    assert worth(ahead(1, race=0), ("protect",), 0.64, 0.69) == pytest.approx(0.3)
    assert worth(ahead(1), ("attack",), 0.64, 0.35) == pytest.approx(1.0)


def test_each_sides_strongest_attack_is_the_one_that_takes_most_hit_points():
    h = ahead(1)
    kept = {
        (a, b): H.likeliest(
            Race().resolve(board(0.64, 0.69), None, {"p1": a, "p2": b}), 0.9, 6
        )
        for a in choices(None, "p1")
        for b in choices(None, "p2")
    }
    assert h._strongest(kept, board(0.64, 0.69)) == {
        "p1": ("attack",),
        "p2": ("attack",),
    }


def test_a_protect_that_only_puts_off_does_not_win_a_near_tie():
    """No credit for delay: at the top of the ranking, a play that only
    protects gives way to another play valued within a point of it."""
    ranked = [(("protect",), 0.500, 1.0), (("attack",), 0.495, 1.0)]
    assert H.delay_last(ranked)[0][0] == ("attack",)
    apart = [(("protect",), 0.50, 1.0), (("attack",), 0.40, 1.0)]
    assert H.delay_last(apart) == apart


def test_the_look_ahead_is_a_switch_for_the_local_runs_and_the_ladder():
    """Off unless asked: `--ahead N` (turns looked at further in the endgame)
    for the local runs, in their own folder, and for the ladder."""
    import inspect

    from wpa import bot as B
    from wpa import ladder as L
    from wpa import matches as M

    a = M.parser().parse_args(["--vs", "before", "--ahead", "2"])
    assert a.ahead == 2 and M.run_name(a) == "before-ahead2"
    assert M.parser().parse_args([]).ahead == 0
    assert L.parser().parse_args(["--ahead", "1"]).ahead == 1
    assert L.parser().parse_args([]).ahead == 0
    assert inspect.signature(B.EngineBot.__init__).parameters["ahead"].default == 0


def test_with_no_turn_of_every_play_the_race_alone_is_played_out():
    """`--ahead 1`: the boards after this turn are raced out at once."""
    assert worth(ahead(0), ("attack",), 0.64, 0.69) < 0.05
    assert worth(ahead(0), ("protect",), 0.64, 0.69) < 0.05
    assert worth(ahead(0), ("attack",), 0.64, 0.35) == pytest.approx(1.0)


def test_each_sides_strongest_attack_can_come_from_the_damage_alone():
    """The look-ahead run of 27 Nov (team 40 won 68 of 200, from 115): the race
    found each side's strongest attack by resolving every pair of plays on
    the first board of each kind, 49 of a turn's 61 seconds on one board
    (local game 9, turn 4), so the search valued none of its plays. Given a
    `strongest` (from the damage alone, `wpa.advise`), no pair is resolved for
    it: only the race's own turns."""
    plain, quick = Race(), Race()
    slow = H.Ahead(plain, choices, misread, FOUR, depth=0)
    fast = H.Ahead(
        quick,
        choices,
        misread,
        FOUR,
        depth=0,
        strongest=lambda sides, fld: {"p1": ("attack",), "p2": ("attack",)},
    )
    outs = after(("attack",), 0.64, 0.35)
    assert fast.values(outs, board(0.64, 0.35)) == slow.values(outs, board(0.64, 0.35))
    assert len(quick.calls) < len(plain.calls)
    assert all(c == {"p1": ("attack",), "p2": ("attack",)} for c in quick.calls)
