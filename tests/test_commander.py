"""Week 20, Task 2 (the PO, 3 Dec: "Approved on all 3"): Commander, Reg M-D's
largest gap (`REG-MD-GAPS.md`). Dondozo is in 14% of M-D's teams and
Tatsugiri in 13%; Commander is in 263 of the first 1,475 best-of-three games.

Showdown (`data/abilities.ts`, `data/conditions.ts`, the Champions mod's
`scripts.ts` and `moves.ts`, at 992df22): when Tatsugiri (Commander) and
Dondozo are on the field together, Tatsugiri goes inside Dondozo. Tatsugiri
cannot act or be hit (spread moves miss it; a move aimed at it goes to the
other foe); Dondozo gets +2 in every stat and neither can leave the field.
Order Up raises Dondozo's Attack, or its Defense with Tatsugiri-Droopy, or
its Speed with Tatsugiri-Stretchy. When Dondozo faints, Tatsugiri comes out.
"""

from __future__ import annotations

import dataclasses
import json
import shutil

import pytest

from tests.test_resolver import ROOT, SHEETS, SPREADS, mon
from wpa import resolver as R
from wpa.choices import Action
from wpa.team_sheets import SheetMon

MD = ROOT / "pokemon-showdown-md"
needs_md = pytest.mark.skipif(
    shutil.which("node") is None
    or not (MD / "dist" / "sim" / "dex.js").exists()
    or not (ROOT / "damage-calc-md" / "calc" / "dist" / "index.js").exists(),
    reason="needs Node, and the built Reg M-D copies of Showdown's code and of "
    "the damage calculator",
)
pytestmark = needs_md

TATSUGIRI = SheetMon(
    1, "tatsugiri", "", "commander", ("dracometeor", "icywind", "protect"), ""
)
DROOPY = dataclasses.replace(TATSUGIRI, species="tatsugiridroopy")
STRETCHY = dataclasses.replace(TATSUGIRI, species="tatsugiristretchy")
DONDOZO = SheetMon(
    2, "dondozo", "", "unaware", ("orderup", "wavecrash", "protect", "yawn"), ""
)
WHIMSICOTT = SHEETS["p2"][1]
DANCE = (Action(0, "move", move="swordsdance"), Action(1, "move", move="swordsdance"))
INSIDE = Action(0, "move", move="commanding")
FULL5 = {"atk": 2, "def": 2, "spa": 2, "spd": 2, "spe": 2}


@pytest.fixture(scope="module")
def tools():
    from wpa import damage as DM
    from wpa.durations import calc_for
    from wpa.team_sheets import load_dexes

    dex = load_dexes(ROOT / "pokemon-showdown")["regmd"]
    moves = R.load_moves(MD, "champions")
    c = DM.Calc(package=calc_for("regmd", ROOT))
    yield dex, moves, c
    c.close()


def _rv(tools, p2, p1=None):
    dex, moves, calc = tools
    sheets = {"p1": tuple(p1 or SHEETS["p1"]), "p2": tuple(p2)}
    spreads = {**SPREADS, ("p2", 2): SPREADS[("p2", 1)]}
    return R.Resolver(dex, moves, calc, sheets, spreads)


def _inside(hp: float = 1.0) -> dict:
    """p1 Garchomp and Kingambit; p2 Tatsugiri inside Dondozo."""
    return {
        "p1": [mon("garchomp"), mon("kingambit")],
        "p2": [
            dict(mon("tatsugiri"), commanding=1),
            dict(mon("dondozo", hp), commanded=0, boosts=dict(FULL5)),
        ],
    }


def _go(rv, b, p1, p2):
    return rv.resolve(b, R.Field(), {"p1": p1, "p2": p2})


def test_dondozo_coming_in_beside_tatsugiri_takes_it_inside(tools):
    """Whimsicott switches out for Dondozo: Tatsugiri goes inside before it
    can use Draco Meteor (Showdown cancels its action), and Dondozo gets +2
    in every stat."""
    rv = _rv(tools, (TATSUGIRI, WHIMSICOTT, DONDOZO))
    b = {
        "p1": [mon("garchomp"), mon("kingambit")],
        "p2": [mon("tatsugiri"), mon("whimsicott"), dict(mon("dondozo"), active=False)],
    }
    p2 = (
        Action(0, "move", move="dracometeor", target=("foe", 0)),
        Action(1, "switch", switch_to=2),
    )
    outs = _go(rv, b, DANCE, p2)
    assert outs
    for o in outs:
        t, _w, d = o.sides["p2"]
        assert t.get("commanding") and d.get("commanded") == 0
        assert d["active"] and d["boosts"] == FULL5
        assert o.sides["p1"][0]["hp_fraction"] == 1.0  # no Draco Meteor


def test_tatsugiri_inside_is_out_of_reach(tools):
    """Earthquake hits Dondozo, not Tatsugiri; Kowtow Cleave aimed at
    Tatsugiri goes to Dondozo; Tatsugiri does nothing."""
    rv = _rv(tools, (TATSUGIRI, DONDOZO))
    p1 = (
        Action(0, "move", move="earthquake"),
        Action(1, "move", move="kowtowcleave", target=("foe", 0)),
    )
    p2 = (INSIDE, Action(1, "move", move="yawn", target=("foe", 0)))
    outs = _go(rv, _inside(), p1, p2)
    assert outs
    for o in outs:
        t, d = o.sides["p2"]
        assert t["hp_fraction"] == 1.0 and t.get("commanding")
        assert d["hp_fraction"] < 1.0


def test_order_up_raises_dondozo_by_tatsugiris_form(tools):
    for sheet, stat in ((TATSUGIRI, "atk"), (DROOPY, "def"), (STRETCHY, "spe")):
        rv = _rv(tools, (sheet, DONDOZO))
        p2 = (INSIDE, Action(1, "move", move="orderup", target=("foe", 0)))
        outs = _go(rv, _inside(), DANCE, p2)
        assert outs
        for o in outs:
            assert o.sides["p2"][1]["boosts"] == {**FULL5, stat: 3}


def test_order_up_raises_nothing_without_tatsugiri_inside(tools):
    rv = _rv(tools, (TATSUGIRI, DONDOZO))
    b = {
        "p1": [mon("garchomp"), mon("kingambit")],
        "p2": [dict(mon("tatsugiri"), fainted=True, active=False), mon("dondozo")],
    }
    p2 = (Action(1, "move", move="orderup", target=("foe", 0)),)
    for o in _go(rv, b, DANCE, p2):
        assert o.sides["p2"][1]["boosts"] == {}


def test_when_dondozo_faints_tatsugiri_comes_out(tools):
    """Dragon Claw knocks Dondozo out: Tatsugiri comes out at once, so the
    Kowtow Cleave aimed at Dondozo goes to it (Showdown's Commander updates
    after the faint; the M-D game 2723703781, turn 14, shows Tatsugiri
    missed only while Dondozo stood)."""
    rv = _rv(tools, (TATSUGIRI, DONDOZO))
    p1 = (
        Action(0, "move", move="dragonclaw", target=("foe", 1)),
        Action(1, "move", move="kowtowcleave", target=("foe", 1)),
    )
    p2 = (INSIDE, Action(1, "move", move="yawn", target=("foe", 0)))
    outs = _go(rv, _inside(hp=0.05), p1, p2)
    gone = [o for o in outs if o.sides["p2"][1]["fainted"]]
    assert gone
    for o in gone:
        t = o.sides["p2"][0]
        assert not t.get("commanding") and t["active"]
    assert any(o.sides["p2"][0]["hp_fraction"] < 1.0 for o in gone)


def test_neither_can_be_forced_out(tools):
    """Roar on Dondozo fails while Tatsugiri is inside."""
    roar = dataclasses.replace(SHEETS["p1"][0], moves=("roar", "protect"))
    rv = _rv(tools, (TATSUGIRI, DONDOZO, WHIMSICOTT), p1=(roar, SHEETS["p1"][1]))
    b = _inside()
    b["p2"].append(dict(mon("whimsicott"), active=False))
    p1 = (
        Action(0, "move", move="roar", target=("foe", 1)),
        Action(1, "move", move="swordsdance"),
    )
    p2 = (INSIDE, Action(1, "move", move="yawn", target=("foe", 0)))
    for o in _go(rv, b, p1, p2):
        assert o.sides["p2"][1]["active"] and not o.sides["p2"][2]["active"]


# --------------------------------------------------------------------------
# From M-D's games: what the log shows is tracked, and the choices follow
# --------------------------------------------------------------------------


def _game(tag: str):
    from wpa import decisions as D
    from wpa.durations import load_all
    from wpa.team_sheets import sheets_from_log

    log = json.loads(
        (ROOT / "tests" / "fixtures" / "md_games" / f"{tag}.json").read_text(
            encoding="utf-8"
        )
    )["log"]
    return D.build_game(log, load_all(ROOT / "pokemon-showdown")["regmd"]), (
        sheets_from_log(log)
    )


def _turn(game, n: int, role: str):
    return next(
        s for s in game.states[role] if s["moment"] == "turn_start" and s["turn"] == n
    )


@pytest.fixture(scope="module")
def dex():
    from wpa.team_sheets import load_dexes

    return load_dexes(ROOT / "pokemon-showdown")["regmd"]


def test_a_game_where_dondozo_comes_in_beside_tatsugiri(dex):
    """gen9championsvgc2026regmdbo3-2723715725, turn 1: Dondozo switches in
    beside Tatsugiri. At turn 2 Tatsugiri is inside: its only choice is to
    stay there, and Dondozo cannot switch."""
    from wpa import choices as C

    game, sheets = _game("gen9championsvgc2026regmdbo3-2723715725")
    s = _turn(game, 2, "p2")
    ours = s["our_pokemon"]
    t = next(i for i, m in enumerate(ours) if m["species"].startswith("tatsugiri"))
    d = next(i for i, m in enumerate(ours) if m["species"] == "dondozo")
    assert ours[t].get("commanding") and ours[d].get("commanded") == t
    assert ours[d]["boosts"] == FULL5
    opts = C.options(ours, s["opp_pokemon"], sheets["p2"], dex)
    assert opts[t] == [Action(t, "move", move="commanding")]
    assert opts[d] and all(a.kind == "move" for a in opts[d])


def test_a_game_where_dondozo_faints_and_tatsugiri_comes_out(dex):
    """gen9championsvgc2026regmdbo3-2723703781: Tatsugiri-Droopy goes inside
    on turn 13, Dondozo faints on turn 14; at turn 15 Tatsugiri chooses its
    moves again (it Mega Evolves)."""
    from wpa import choices as C

    game, sheets = _game("gen9championsvgc2026regmdbo3-2723703781")
    s14 = _turn(game, 14, "p2")
    assert s14["our_pokemon"][0].get("commanding")
    assert s14["our_pokemon"][1].get("commanded") == 0
    s15 = _turn(game, 15, "p2")
    t = s15["our_pokemon"][0]
    assert t["active"] and not t.get("commanding")
    opts = C.options(s15["our_pokemon"], s15["opp_pokemon"], sheets["p2"], dex)
    assert {a.move for a in opts[0]} >= {"icywind", "dracometeor"}
