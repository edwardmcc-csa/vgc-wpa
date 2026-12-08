"""Week 20 (the PO, 8 Dec: "model #3 and #4"): what the damage calculator
does differently from Showdown (Analytic and Payback by the real order of the
turn, Beat Up's hits), and the rules the resolver check found partly
modelled (Acupressure, Pain Split, Healing Wish, Rest, Doodle, Defog, and an
ally's move aimed at a Pokemon that Ally Switched). Each as Showdown's code
has it (`data/moves.ts`, `data/abilities.ts`, `sim/battle.ts`)."""

from __future__ import annotations

import pytest

from tests.test_resolver import BULK, FULL, ROOT, SHEETS, SPREADS, board, mon
from wpa import resolver as R
from wpa.choices import Action
from wpa.team_sheets import SheetMon

pytestmark = pytest.mark.skipif(
    not (ROOT / "pokemon-showdown" / "dist").exists()
    or not (ROOT / "calc" / "node_modules").exists(),
    reason="needs the pinned Showdown build and the damage calculator",
)


@pytest.fixture(scope="module")
def dex():
    from wpa.team_sheets import load_dexes

    return load_dexes(ROOT / "pokemon-showdown")["regma"]


@pytest.fixture(scope="module")
def moves():
    return R.load_moves(ROOT / "pokemon-showdown", "championsregma")


@pytest.fixture(scope="module")
def calc():
    from wpa import damage as DM

    c = DM.Calc()
    yield c
    c.close()


def _resolver(dex, moves, calc, p1=None, p2=None, spreads=None):
    sheets = {"p1": tuple(p1 or SHEETS["p1"]), "p2": tuple(p2 or SHEETS["p2"])}
    sp = dict(SPREADS)
    for r in ("p1", "p2"):
        for i in range(len(sheets[r])):
            sp.setdefault((r, i), FULL if r == "p1" else BULK)
    sp.update(spreads or {})
    return R.Resolver(dex, moves, calc, sheets, sp)


def _lost(outs, r, i):
    return sorted((round(1.0 - o.sides[r][i]["hp_fraction"], 4), o.prob) for o in outs)


def _mean(pairs):
    tot = sum(p for _d, p in pairs)
    return sum(d * p for d, p in pairs) / tot


# --------------------------------------------------------------------- #3


def _kingambit(ability):
    return SheetMon(
        2, "kingambit", "", ability, ("suckerpunch", "kowtowcleave", "payback"), ""
    )


def _hit(dex, moves, calc, ability, move, their):
    rv = _resolver(dex, moves, calc, p1=(SHEETS["p1"][0], _kingambit(ability)))
    acts = {
        "p1": (
            Action(0, "move", move="protect"),
            Action(1, "move", move=move, target=("foe", 0)),
        ),
        "p2": (their, Action(1, "move", move="protect")),
    }
    return _lost(rv.resolve(board(), R.Field(), acts), "p2", 0)


def test_analytic_only_when_every_other_pokemon_has_moved(dex, moves, calc):
    # Sucker Punch goes first though Kingambit is slower: Incineroar's Flare
    # Blitz is still to come, so no Analytic (the calculator, going by Speed
    # alone, gave it)
    flare = Action(0, "move", move="flareblitz", target=("foe", 1))
    plain = _hit(dex, moves, calc, "defiant", "suckerpunch", flare)
    ana = _hit(dex, moves, calc, "analytic", "suckerpunch", flare)
    hit = [d for d, _p in ana if d > 0]
    assert min(hit) == pytest.approx(min(d for d, _p in plain if d > 0), abs=0.005)
    # moving last (Swords Dance went first): Analytic's 1.3 times
    sd = Action(0, "move", move="swordsdance")
    plain = _mean(_hit(dex, moves, calc, "defiant", "kowtowcleave", sd))
    ana = _mean(_hit(dex, moves, calc, "analytic", "kowtowcleave", sd))
    assert ana / plain == pytest.approx(1.3, abs=0.04)


def test_payback_doubles_only_after_its_target_moved(dex, moves, calc):
    # Kingambit is slower than Incineroar: Payback after Swords Dance, twice
    sd = Action(0, "move", move="swordsdance")
    after = _mean(_hit(dex, moves, calc, "defiant", "payback", sd))
    # under Trick Room Kingambit moves first: 50 power, not 100
    rv = _resolver(dex, moves, calc, p1=(SHEETS["p1"][0], _kingambit("defiant")))
    acts = {
        "p1": (
            Action(0, "move", move="protect"),
            Action(1, "move", move="payback", target=("foe", 0)),
        ),
        "p2": (sd, Action(1, "move", move="protect")),
    }
    first = _mean(_lost(rv.resolve(board(), R.Field(trickroom=3), acts), "p2", 0))
    assert after / first == pytest.approx(2.0, abs=0.12)
    # 100 power, not 200 (the calculator doubles a power it is given when
    # its Speed guess says last: game 2703992079, turn 3): against Kowtow
    # Cleave's 85, the same kind of hit
    kowtow = _mean(_hit(dex, moves, calc, "defiant", "kowtowcleave", sd))
    assert after / kowtow == pytest.approx(100 / 85, abs=0.05)


def test_beat_up_hits_once_for_each_pokemon_able(dex, moves, calc):
    # Kingambit's Beat Up with Garchomp beside it: a hit from each,
    # 5 + base Attack / 10 power (18 and 18); before, no damage at all
    rv = _resolver(
        dex,
        moves,
        calc,
        p1=(SHEETS["p1"][0], SheetMon(2, "kingambit", "", "defiant", ("beatup",), "")),
    )
    acts = {
        "p1": (
            Action(0, "move", move="protect"),
            Action(1, "move", move="beatup", target=("foe", 0)),
        ),
        "p2": (
            Action(0, "move", move="swordsdance"),
            Action(1, "move", move="protect"),
        ),
    }
    lost = _lost(rv.resolve(board(), R.Field(), acts), "p2", 0)
    assert min(d for d, _p in lost) > 0
    # one Pokemon asleep: it does not join in, so one hit
    sides = board()
    sides["p1"][0]["status"] = "slp"
    one = _lost(rv.resolve(sides, R.Field(), acts), "p2", 0)
    assert _mean(lost) / _mean(one) == pytest.approx(2.0, abs=0.15)


# --------------------------------------------------------------------- #4


def _p1(dex, moves, calc, move, target=None, sides=None, fld=None, p1=None):
    rv = _resolver(dex, moves, calc, p1=p1)
    acts = {
        "p1": (
            Action(0, "move", move=move, target=target),
            Action(1, "move", move="protect"),
        ),
        "p2": (
            Action(0, "move", move="swordsdance"),
            Action(1, "move", move="protect"),
        ),
    }
    outs = rv.resolve(sides or board(), fld or R.Field(), acts)
    assert all(f"move:{move}" not in o.partial for o in outs)
    return rv, outs


def test_acupressure_raises_one_stat_at_random_by_two(dex, moves, calc):
    _rv, outs = _p1(dex, moves, calc, "acupressure")
    raised = {}
    for o in outs:
        b = o.sides["p1"][0]["boosts"]
        assert sorted(b.values()) == [2]
        (k,) = b
        raised[k] = raised.get(k, 0) + o.prob
    assert set(raised) == {"atk", "def", "spa", "spd", "spe", "accuracy", "evasion"}
    assert all(p == pytest.approx(1 / 7) for p in raised.values())
    # a stat at +6 is left out
    sides = board()
    sides["p1"][0]["boosts"] = {"atk": 6}
    _rv, outs = _p1(dex, moves, calc, "acupressure", sides=sides)
    assert all(o.sides["p1"][0]["boosts"]["atk"] == 6 for o in outs)
    assert len({tuple(sorted(o.sides["p1"][0]["boosts"])) for o in outs}) == 6


def test_pain_split_shares_the_hit_points_out(dex, moves, calc):
    sides = board()
    sides["p1"][0]["hp_fraction"] = 0.2
    rv, outs = _p1(dex, moves, calc, "painsplit", ("foe", 0), sides=sides)
    mine, theirs = rv.max_hp("p1", 0), rv.max_hp("p2", 0)
    avg = (round(0.2 * mine) + theirs) // 2
    for o in outs:
        assert round(o.sides["p1"][0]["hp_fraction"] * mine) == min(avg, mine)
        assert round(o.sides["p2"][0]["hp_fraction"] * theirs) == avg


HW = (
    SheetMon(1, "garchomp", "", "roughskin", ("healingwish", "rest", "doodle"), ""),
    SHEETS["p1"][1],
    SheetMon(3, "incineroar", "", "intimidate", ("fakeout",), ""),
)


def _three():
    sides = board()
    sides["p1"].append({**mon("incineroar", 0.3), "active": False, "status": "brn"})
    return sides


def test_healing_wish_faints_its_user_and_heals_the_one_that_comes_in(dex, moves, calc):
    rv, outs = _p1(dex, moves, calc, "healingwish", sides=_three(), p1=HW)
    (o,) = outs
    assert o.sides["p1"][0]["fainted"]
    (back,) = rv.replace(o.sides, o.field, {"p1": (Action(0, "switch", switch_to=2),)})
    x = back.sides["p1"][2]
    assert x["active"] and x["hp_fraction"] == 1.0 and x["status"] == ""
    # with no one left to come in, it fails
    _rv, outs = _p1(dex, moves, calc, "healingwish", p1=HW[:2])
    assert not any(o.sides["p1"][0]["fainted"] for o in outs)


def test_rest_heals_fully_and_sleeps_two_turns(dex, moves, calc):
    sides = board()
    sides["p1"][0].update(hp_fraction=0.4, status="brn")
    rv, outs = _p1(dex, moves, calc, "rest", sides=sides, p1=HW)
    (o,) = outs
    g = o.sides["p1"][0]
    assert (g["hp_fraction"], g["status"], g.get("rest_sleep")) == (1.0, "slp", 1)
    # it sleeps through two tries and wakes on the third, for sure
    for tries, woke in ((0, 0.0), (1, 0.0), (2, 1.0)):
        sides = board()
        sides["p1"][0].update(status="slp", slp_n=tries, rest_sleep=1)
        _rv, outs = _p1(dex, moves, calc, "doodle", ("foe", 0), sides=sides, p1=HW)
        awake = sum(o.prob for o in outs if o.sides["p1"][0]["status"] != "slp")
        assert awake == pytest.approx(woke)
    # at full hit points it fails
    _rv, outs = _p1(dex, moves, calc, "rest", p1=HW)
    assert all(o.sides["p1"][0]["status"] == "" for o in outs)


def test_doodle_gives_the_user_and_its_ally_the_targets_ability(dex, moves, calc):
    _rv, outs = _p1(dex, moves, calc, "doodle", ("foe", 0), p1=HW)
    for o in outs:
        assert o.sides["p1"][0].get("ability") == "blaze"
        assert o.sides["p1"][1].get("ability") == "blaze"


def test_defog_clears_screens_hazards_and_terrain(dex, moves, calc):
    fld = R.Field(terrain="grassyterrain", terrain_left=4)
    fld.sides["p2"].update(reflect=3, stealthrock=1)
    fld.sides["p1"].update(spikes=2, tailwind=2)
    _rv, outs = _p1(dex, moves, calc, "defog", ("foe", 0), fld=fld)
    for o in outs:
        assert o.field.terrain == ""
        assert "reflect" not in o.field.sides["p2"]
        assert "stealthrock" not in o.field.sides["p2"]
        assert "spikes" not in o.field.sides["p1"]
        assert "tailwind" in o.field.sides["p1"]  # not a screen or hazard
        assert o.sides["p2"][0]["boosts"].get("evasion") == -1


def test_an_allys_move_aimed_at_a_pokemon_that_ally_switched(dex, moves, calc):
    # Ally Switch goes first; the ally's Pollen Puff was aimed at its place,
    # now its own: it fails (Showdown's getTarget). Acupressure, which can
    # target its user, goes to the user.
    p1 = (
        SheetMon(1, "garchomp", "", "roughskin", ("allyswitch",), ""),
        SheetMon(2, "kingambit", "", "defiant", ("pollenpuff", "acupressure"), ""),
    )
    rv = _resolver(dex, moves, calc, p1=p1)
    sides = board()
    sides["p1"][0]["hp_fraction"] = 0.5
    for mv, who in (("pollenpuff", None), ("acupressure", 1)):
        acts = {
            "p1": (
                Action(0, "move", move="allyswitch"),
                Action(1, "move", move=mv, target=("ally", 0)),
            ),
            "p2": (
                Action(0, "move", move="swordsdance"),
                Action(1, "move", move="protect"),
            ),
        }
        outs = rv.resolve(sides, R.Field(), acts)
        assert all(
            "ally switch: the ally's move aimed at it" not in o.partial for o in outs
        )
        for o in outs:
            assert o.sides["p1"][0]["hp_fraction"] == 0.5  # Pollen Puff missed it
            assert not o.sides["p1"][0]["boosts"]
            if who is not None:
                assert o.sides["p1"][who]["boosts"]


# ----------------------------------------------------- read from the log


def test_the_log_keeps_rest_sleep_and_a_healing_wish_waiting():
    from tests.test_board_actions import log
    from tests.test_board_effects import at_turn_start
    from tests.test_board_effects import mon as on_board

    rest = (
        "|t:|1\n|move|p2a: Inci|Rest|p2a: Inci\n"
        "|-status|p2a: Inci|slp|[from] move: Rest\n"
        "|-heal|p2a: Inci|100/100 slp|[silent]"
    )
    s = at_turn_start(log(rest), 2)
    assert on_board(s, "their", 0).get("rest_sleep") == 1
    woke = "|t:|2\n|-curestatus|p2a: Inci|slp|[msg]\n|move|p2a: Inci|Fake Out|p1a: Whim"
    s = at_turn_start(log(rest, woke), 3)
    assert "rest_sleep" not in on_board(s, "their", 0)
    wish = "|t:|1\n|move|p2b: Fini|Healing Wish|p2b: Fini\n|faint|p2b: Fini"
    s = at_turn_start(log(wish), 2)
    assert on_board(s, "their", 1).get("healingwish") == 1
