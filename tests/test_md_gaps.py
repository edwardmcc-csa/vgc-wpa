# ruff: noqa: F811 (the `tools` fixture, shared with test_commander)
"""Week 20, Task 2 (the PO, 4 Dec: the brief approved): Reg M-D's smaller
gaps in the engine's model of a turn (`REG-MD-GAPS.md`), each as Showdown's
M-D copy (992df22) has it, and as M-D's games show it:

- Special Order (Mega Tatsugiri): +1 Special Attack on entering or Mega
  Evolving;
- Weakness Policy: +2 Attack and Special Attack when a super-effective hit
  leaves its holder standing;
- Adrenaline Orb: +1 Speed when Intimidated (even when its ability keeps the
  drop off);
- Mirror Herb: copies a foe's stat raises, once;
- Toxic Orb and Flame Orb: the holder badly poisoned or burned at the end of
  the turn (after the turn's poison and burn damage);
- Slow Start: Regigigas at half Attack and half Speed while it lasts;
- Magma Storm: binds, as the other binding moves;
- Battle Bond: Greninja-Bond +1 Attack, Special Attack and Speed after its
  first knock-out.
"""

from __future__ import annotations

import dataclasses
import json

import pytest

from tests.test_commander import _rv, needs_md, tools  # noqa: F401 (fixture)
from tests.test_resolver import ROOT, SHEETS, SPREADS, mon
from wpa import resolver as R
from wpa.choices import Action
from wpa.team_sheets import SheetMon

pytestmark = needs_md

INCINEROAR, WHIMSICOTT = SHEETS["p2"]
GARCHOMP, KINGAMBIT = SHEETS["p1"]
GUARD = (Action(0, "move", move="protect"), Action(1, "move", move="protect"))


def _go(rv, b, p1, p2, fld=None):
    return rv.resolve(b, fld or R.Field(), {"p1": p1, "p2": p2})


def _board(p1=("garchomp", "kingambit"), p2=("incineroar", "whimsicott")):
    return {"p1": [mon(s) for s in p1], "p2": [mon(s) for s in p2]}


def _with(rv, role, idx, spread_from=("p2", 1)):
    rv.spreads[(role, idx)] = SPREADS[spread_from]
    return rv


def test_special_order_raises_mega_tatsugiri_as_it_mega_evolves(tools):
    tatsu = SheetMon(1, "tatsugiri", "tatsugirinite", "commander", ("icywind",), "")
    rv = _rv(tools, (tatsu, WHIMSICOTT))
    b = _board(p2=("tatsugiri", "whimsicott"))
    b["p2"][0]["item"] = "tatsugirinite"
    p2 = (Action(0, "move", move="icywind", mega=True),)
    outs = _go(rv, b, GUARD, p2)
    assert outs and all(o.sides["p2"][0]["boosts"] == {"spa": 1} for o in outs)


def test_weakness_policy_after_a_super_effective_hit(tools):
    """Earthquake: super effective on Incineroar (its Policy goes off), not
    on Whimsicott (Grass resists it; its Policy stays)."""
    rv = _rv(tools, (INCINEROAR, WHIMSICOTT))
    b = _board()
    for x in b["p2"]:
        x["item"] = "weaknesspolicy"
    p1 = (Action(0, "move", move="earthquake"), Action(1, "move", move="protect"))
    p2 = ()
    outs = _go(rv, b, p1, p2)
    standing = [o for o in outs if not o.sides["p2"][0]["fainted"]]
    assert standing
    for o in standing:
        inc, whim = o.sides["p2"]
        assert inc["boosts"] == {"atk": 2, "spa": 2} and inc["item"] == ""
        assert whim["boosts"] == {} and whim["item"] == "weaknesspolicy"


def test_adrenaline_orb_answers_intimidate(tools):
    scary = SheetMon(3, "incineroar", "", "intimidate", ("fakeout", "protect"), "")
    rv = _with(
        _rv(tools, (INCINEROAR, WHIMSICOTT), p1=(GARCHOMP, KINGAMBIT, scary)), "p1", 2
    )
    b = _board()
    b["p1"].append(dict(mon("incineroar"), active=False))
    b["p2"][1]["item"] = "adrenalineorb"
    p1 = (Action(0, "switch", switch_to=2), Action(1, "move", move="protect"))
    outs = _go(rv, b, p1, ())
    assert outs
    for o in outs:
        inc, whim = o.sides["p2"]
        assert inc["boosts"] == {"atk": -1}
        assert whim["boosts"] == {"atk": -1, "spe": 1} and whim["item"] == ""


def test_mirror_herb_copies_a_foes_raise_once(tools):
    rv = _rv(tools, (INCINEROAR, WHIMSICOTT))
    b = _board()
    b["p2"][0]["item"] = "mirrorherb"
    p1 = (Action(0, "move", move="protect"), Action(1, "move", move="swordsdance"))
    outs = _go(rv, b, p1, ())
    assert outs
    for o in outs:
        inc, whim = o.sides["p2"]
        assert inc["boosts"] == {"atk": 2} and inc["item"] == ""
        assert whim["boosts"] == {}


def test_mirror_herb_does_not_copy_its_own_side(tools):
    sd = dataclasses.replace(WHIMSICOTT, moves=("swordsdance",))
    rv = _rv(tools, (INCINEROAR, sd))
    b = _board()
    b["p2"][0]["item"] = "mirrorherb"
    outs = _go(rv, b, GUARD, (Action(1, "move", move="swordsdance"),))
    for o in outs:
        assert o.sides["p2"][0]["item"] == "mirrorherb"
        assert o.sides["p2"][0]["boosts"] == {}


def test_the_orbs_at_the_end_of_the_turn(tools):
    rv = _rv(tools, (INCINEROAR, WHIMSICOTT))
    b = _board()
    b["p1"][0]["item"] = "toxicorb"
    b["p1"][1]["item"] = "flameorb"
    b["p2"][0]["item"] = "flameorb"  # Incineroar: Fire, never burned
    outs = _go(rv, b, GUARD, ())
    assert outs
    for o in outs:
        chomp, gambit = o.sides["p1"]
        assert chomp["status"] == "tox" and chomp["hp_fraction"] == 1.0
        assert gambit["status"] == "brn" and gambit["hp_fraction"] == 1.0
        assert o.sides["p2"][0]["status"] == ""


REGIGIGAS = SheetMon(1, "regigigas", "", "slowstart", ("bodyslam", "thunderbolt"), "")


def _gigas_damage(tools, move: str, slow: bool) -> float:
    rv = _rv(tools, (REGIGIGAS, WHIMSICOTT))
    b = _board(p2=("regigigas", "whimsicott"))
    if slow:
        b["p2"][0]["slowstart"] = 1
    p1 = (Action(0, "move", move="protect"), Action(1, "move", move="swordsdance"))
    p2 = (Action(0, "move", move=move, target=("foe", 1)),)
    outs = _go(rv, b, p1, p2)
    return sum(o.prob * (1 - o.sides["p1"][1]["hp_fraction"]) for o in outs) / sum(
        o.prob for o in outs
    )


def test_slow_start_halves_regigigas_attack_not_its_special_attack(tools):
    assert _gigas_damage(tools, "bodyslam", True) < 0.6 * _gigas_damage(
        tools, "bodyslam", False
    )
    assert _gigas_damage(tools, "thunderbolt", True) == pytest.approx(
        _gigas_damage(tools, "thunderbolt", False), rel=0.02
    )


def test_slow_start_halves_regigigas_speed(tools):
    rv = _rv(tools, (REGIGIGAS, WHIMSICOTT))
    b = _board(p2=("regigigas", "whimsicott"))
    from wpa.advise import _world

    w = _world(b, R.Field())
    plain = rv._speed(w, "p2", 0)
    w.sides["p2"][0]["slowstart"] = 1
    assert rv._speed(w, "p2", 0) == pytest.approx(plain / 2, rel=0.02)


def test_slow_start_begins_when_regigigas_comes_in(tools):
    rv = _rv(tools, (INCINEROAR, WHIMSICOTT, REGIGIGAS))
    b = _board()
    b["p2"].append(dict(mon("regigigas"), active=False))
    outs = _go(rv, b, GUARD, (Action(1, "switch", switch_to=2),))
    assert outs and all(o.sides["p2"][2].get("slowstart") for o in outs)


def test_magma_storm_binds(tools):
    heatran = SheetMon(1, "heatran", "", "flashfire", ("magmastorm", "protect"), "")
    rv = _rv(tools, (INCINEROAR, WHIMSICOTT), p1=(heatran, KINGAMBIT))
    b = _board(p1=("heatran", "kingambit"))
    p1 = (
        Action(0, "move", move="magmastorm", target=("foe", 1)),
        Action(1, "move", move="protect"),
    )
    hit = [o for o in _go(rv, b, p1, ()) if o.sides["p2"][1]["hp_fraction"] < 1]
    assert hit and all(o.sides["p2"][1].get("bound") == 8 for o in hit)


GRENINJA = SheetMon(1, "greninjabond", "", "battlebond", ("darkpulse",), "")


def test_battle_bond_after_its_first_knock_out_only(tools):
    rv = _rv(tools, (GRENINJA, WHIMSICOTT))
    for bonded, want in ((False, {"atk": 1, "spa": 1, "spe": 1}), (True, {})):
        b = _board(p2=("greninjabond", "whimsicott"))
        b["p1"][0]["hp_fraction"] = 0.01
        if bonded:
            b["p2"][0]["bonded"] = 1
        p1 = (Action(1, "move", move="protect"),)
        p2 = (Action(0, "move", move="darkpulse", target=("foe", 0)),)
        ko = [o for o in _go(rv, b, p1, p2) if o.sides["p1"][0]["fainted"]]
        assert ko
        for o in ko:
            assert o.sides["p2"][0]["boosts"] == want
            assert o.sides["p2"][0].get("bonded")


# --------------------------------------------------------------------------
# What M-D's games show is kept
# --------------------------------------------------------------------------


def _states(tag: str):
    from wpa import decisions as D
    from wpa.durations import load_all

    log = json.loads(
        (ROOT / "tests" / "fixtures" / "md_games" / f"{tag}.json").read_text(
            encoding="utf-8"
        )
    )["log"]
    return D.build_game(log, load_all(ROOT / "pokemon-showdown")["regmd"])


def _at(game, role: str, turn: int, species: str) -> dict:
    s = next(
        x
        for x in game.states[role]
        if x["moment"] == "turn_start" and x["turn"] == turn
    )
    return next(m for m in s["our_pokemon"] if m["species"].startswith(species))


def test_a_game_where_slow_start_is_taken_away():
    """gen9championsvgc2026regmdbo3-2723356241: Regigigas comes in on turn 1
    and Slow Start begins; on turn 2 Alcremie's Entrainment ends it."""
    game = _states("gen9championsvgc2026regmdbo3-2723356241")
    assert _at(game, "p1", 2, "regigigas").get("slowstart")
    assert not _at(game, "p1", 3, "regigigas").get("slowstart")


def test_a_game_where_battle_bond_goes_off():
    """gen9championsvgc2026regmdbo3-2723672443: Greninja's Battle Bond on
    turn 2; it cannot go off again."""
    game = _states("gen9championsvgc2026regmdbo3-2723672443")
    assert not _at(game, "p1", 2, "greninja").get("bonded")
    assert _at(game, "p1", 3, "greninja").get("bonded")
