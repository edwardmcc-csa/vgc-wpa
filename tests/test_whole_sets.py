"""Issue 81: what an opponent can do, from whole hidden sets with their chances."""

from __future__ import annotations

import math
from dataclasses import replace

import pytest

from wpa.choices import Action
from wpa.set_inference import Belief, FullSet, Shown
from wpa.whole_sets import FixedSets, Foe, foes, offered, shared_out, sheet_for_options

SCARF = FullSet(
    ("dragonclaw", "earthquake", "rockslide", "stompingtantrum"), "choicescarf", "x"
)
ORB = FullSet(("dragonclaw", "earthquake", "protect", "rockslide"), "lifeorb", "x")
VEST = FullSet(("dragonclaw", "earthquake", "rockslide", "snarl"), "assaultvest", "x")


def move(name, target=("foe", 0), **kw):
    return Action(0, "move", move=name, target=target, **kw)


OPTS = [
    move("dragonclaw"),
    move("earthquake", None),
    move("rockslide", None),
    move("stompingtantrum"),
    move("protect", None),
    Action(0, "switch", switch_to=3),
]
EVEN = [1 / 6] * 6


def belief(sets, unknown=0.0, other=None, shown=Shown()):
    return Belief("garchomp", sets, unknown, other or {}, {}, shown)


def chance(got, name):
    opts, p = got
    return sum(q for a, q in zip(opts, p) if a.move == name)


def test_a_move_counts_by_the_chance_that_it_is_known():
    foe = Foe(belief({SCARF: 0.5, ORB: 0.5}))
    got = shared_out(OPTS, EVEN, foe, {}, {})
    # on the board (no last move) each set offers its four moves and the switch
    assert chance(got, "protect") == pytest.approx(0.5 / 5)
    assert chance(got, "dragonclaw") == pytest.approx(1 / 5)
    assert math.isclose(sum(got[1]), 1.0)


def test_a_choice_item_locks_only_in_the_sets_that_hold_one():
    foe = Foe(belief({SCARF: 0.4, ORB: 0.6}))
    got = shared_out(OPTS, EVEN, foe, {"last_move": "earthquake"}, {})
    # in the Scarf's share: Earthquake or the switch; in the Life Orb's: all five
    assert chance(got, "earthquake") == pytest.approx(0.4 / 2 + 0.6 / 5)
    assert chance(got, "protect") == pytest.approx(0.6 / 5)
    assert chance(got, "stompingtantrum") == 0


def test_an_assault_vest_has_no_status_moves():
    foe = Foe(belief({VEST: 1.0}))
    moves = {"protect": {"category": "Status"}, "earthquake": {"category": "Physical"}}
    got = shared_out([*OPTS, move("snarl", None)], [1 / 7] * 7, foe, {}, moves)
    assert chance(got, "protect") == 0 and chance(got, "snarl") > 0


def test_a_mega_evolution_needs_its_stone_in_the_set():
    stone = FullSet(ORB.moves, "garchompite", "x")
    opts = [move("dragonclaw"), move("dragonclaw", mega=True)]
    foe = Foe(belief({ORB: 0.75, stone: 0.25}))
    got = shared_out(opts, [0.5, 0.5], foe, {}, {}, stones={"garchompite"})
    mega = sum(p for a, p in zip(*got) if a.mega)
    assert mega == pytest.approx(0.25 / 2)


def test_a_set_nobody_was_seen_with_keeps_its_share():
    foe = Foe(belief({ORB: 0.8}, unknown=0.2, other={"swordsdance": 1.0}))
    opts = [*OPTS, move("swordsdance", None)]
    got = shared_out(opts, [1 / 7] * 7, foe, {}, {})
    # the switch and Swords Dance share the unknown part
    assert chance(got, "swordsdance") == pytest.approx(0.2 / 2)
    assert math.isclose(sum(got[1]), 1.0)


def test_plays_of_no_known_set_are_left_out_unless_nothing_remains():
    foe = Foe(belief({ORB: 1.0}))
    opts, _p = shared_out(OPTS, EVEN, foe, {}, {})
    assert all(a.move != "stompingtantrum" for a in opts)
    only = [move("struggle", None)]
    assert shared_out(only, [1.0], foe, {}, {}) == (only, [1.0])


def test_the_sheet_for_options_lists_each_likely_move_the_shown_ones_first():
    b = belief({SCARF: 0.5, ORB: 0.49, VEST: 0.01}, shown=Shown(moves=("rockslide",)))
    from wpa.team_sheets import SheetMon

    base = SheetMon(1, "garchomp", "lifeorb", "x", ORB.moves, "")
    got = sheet_for_options(base, Foe(b), floor=0.02)
    assert got.moves[0] == "rockslide"
    assert set(got.moves) == {*SCARF.moves, "protect"}  # Snarl is too rare
    assert got.item == "lifeorb"


def test_foes_keep_the_engine_s_own_guess_for_a_species_the_book_lacks():
    from wpa.team_sheets import SheetMon

    base = (SheetMon(1, "garchomp", "", "", ("earthquake",), ""),)
    empty = Belief("garchomp", {}, 1.0, {}, {}, Shown())
    assert foes([empty], base) == ([None], base)


def test_a_guessed_choice_item_does_not_lock_what_is_listed():
    from wpa.team_sheets import SheetMon

    sheet = (SheetMon(1, "garchomp", "choicescarf", "x", SCARF.moves, ""),)
    foe = Foe(belief({SCARF: 0.6, ORB: 0.4}))
    guessed = [{"species": "garchomp", "item": "choicescarf", "rev_item": ""}]
    side, listed = offered(guessed, sheet, [foe])
    assert side[0]["item"] == "" and "protect" in listed[0].moves
    # one the game has shown stays, and so does the state it came from
    shown = [{"species": "garchomp", "item": "choicescarf", "rev_item": "choicescarf"}]
    side, _listed = offered(shown, sheet, [foe])
    assert side[0]["item"] == "choicescarf"
    assert guessed[0]["item"] == "choicescarf"
    # without sets of its own a Pokemon is listed as the engine believes it
    assert offered(guessed, sheet, [None]) == (guessed, sheet)


def test_a_worker_gets_the_bot_s_beliefs_whatever_the_log():
    b = [belief({ORB: 1.0})]
    assert FixedSets(b).beliefs("any log", "p1", 3, None) == b


def test_the_runs_and_the_ladder_can_ask_for_whole_sets():
    from pathlib import Path

    from wpa import ladder as L
    from wpa import matches as M

    plain = M.parser().parse_args(["--vs", "engine"])
    assert plain.whole_sets is None and M.run_name(plain) == "engine"
    a = M.parser().parse_args(["--vs", "engine", "--whole-sets", "sets.json"])
    assert a.whole_sets == Path("sets.json") and M.run_name(a) == "engine-wholesets"
    b = L.parser().parse_args(["--whole-sets"])
    assert b.whole_sets == Path("reports/sets_regmd.json")  # where `build` puts it


def test_a_missing_book_says_how_to_build_it(tmp_path):
    import pytest

    from wpa.whole_sets import with_whole_sets

    with pytest.raises(SystemExit, match="set_inference build"):
        with_whole_sets(None, tmp_path / "none.json")


def test_what_this_very_player_showed_before_goes_first():
    """A Pokemon that the opponent book has seen this player bring keeps the
    book's own guess; the others are guessed from everybody's sets."""
    from types import SimpleNamespace

    from wpa.whole_sets import beliefs_for

    both = [belief({ORB: 1.0}), replace(belief({ORB: 1.0}), species="whimsicott")]
    seen = SimpleNamespace(
        mons={"garchomp": SimpleNamespace(games=2), "whimsicott": None}
    )
    seen.mons["whimsicott"] = SimpleNamespace(games=0)
    book = SimpleNamespace(opponent=lambda log: seen)
    tools = SimpleNamespace(whole_sets=FixedSets(both), hidden=book)
    got = beliefs_for(tools, "log", "p1", 1, None)
    assert got is not None and not got[0].sets and got[1].sets
    # no book, or a stranger: everybody's sets for all of them
    for hidden in (SimpleNamespace(), SimpleNamespace(opponent=lambda log: None)):
        tools = SimpleNamespace(whole_sets=FixedSets(both), hidden=hidden)
        assert beliefs_for(tools, "log", "p1", 1, None) == both
    # switched off, or their sheets are open: nothing to guess
    assert beliefs_for(SimpleNamespace(hidden=book), "log", "p1", 1, None) is None
    tools = SimpleNamespace(whole_sets=FixedSets(both), hidden=None)
    assert beliefs_for(tools, "log", "p1", 1, None) is None
