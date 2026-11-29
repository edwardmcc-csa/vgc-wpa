"""Pilot, 28 Nov (the PO: "Concur on both"): SilverGale24 beat the bot 10
times in 12 with Mega Gengar (Shadow Tag) and Perish Song. In game 100, turn 4,
Sneasler and Salamence had one turn left before Perish Song took them; the
bot valued switching them out (44%), which Showdown refused: Shadow Tag traps
every foe that is not a Ghost. Trapping was not tracked (`wpa.choices`), so a
trapped Pokemon was offered its switches, and its board valued as if it
could leave."""

from __future__ import annotations

from pathlib import Path

import pytest

from wpa import choices as C
from wpa import decisions as D

ROOT = Path(__file__).resolve().parent.parent
GAMES = ROOT / "tests" / "fixtures" / "pilot_games"

pytestmark = pytest.mark.skipif(
    not (ROOT / "pokemon-showdown-mc" / "dist").exists(),
    reason="needs the Reg M-C copy of Showdown (the dex)",
)


@pytest.fixture(scope="module")
def dex():
    from wpa.durations import FORMAT_MODS, showdown_for
    from wpa.team_sheets import load_dex

    return load_dex(
        showdown_for("regmc", ROOT / "pokemon-showdown"), FORMAT_MODS["regmc"]
    )


@pytest.fixture(scope="module")
def game100():
    from wpa.durations import load_all
    from wpa.team_sheets import sheets_from_log

    log = (GAMES / "100.log").read_text(encoding="utf-8")
    game = D.build_game(log, load_all(ROOT / "pokemon-showdown")["regmc"])
    return game, sheets_from_log(log)


def _turn(game, n: int, role: str = "p1"):
    return next(
        s for s in game.states[role] if s["moment"] == "turn_start" and s["turn"] == n
    )


def _switches(opts) -> dict[int, list[int]]:
    return {
        i: [a.switch_to for a in acts if a.kind == "switch"] for i, acts in opts.items()
    }


def test_shadow_tag_leaves_no_switch_to_a_foe_that_is_not_a_ghost(dex, game100):
    """Turn 4: Mega Gengar on the field; Sneasler and Salamence (with
    Archaludon and Basculegion behind) cannot switch."""
    game, sheets = game100
    s = _turn(game, 4)
    opts = C.options(
        s["our_pokemon"], s["opp_pokemon"], sheets["p1"], dex, {0, 1, 2, 3}
    )
    assert opts and all(not sw for sw in _switches(opts).values())


def test_before_gengar_mega_evolves_nothing_is_trapped(dex, game100):
    """Turn 1: Gengar has not Mega Evolved (its own ability is Cursed Body)."""
    game, sheets = game100
    s = _turn(game, 1)
    opts = C.options(
        s["our_pokemon"], s["opp_pokemon"], sheets["p1"], dex, {0, 1, 2, 3}
    )
    assert all(sw for sw in _switches(opts).values())


def test_a_ghost_or_a_shed_shell_is_never_trapped(dex):
    gengar = {"species": "gengar", "mega": True, "active": True, "fainted": False}
    assert C.trapped({"species": "sneasler"}, [gengar], dex)
    assert not C.trapped({"species": "basculegion"}, [gengar], dex)
    assert not C.trapped({"species": "froslass", "mega": True}, [gengar], dex)
    assert not C.trapped({"species": "sneasler", "item": "shedshell"}, [gengar], dex)
    assert not C.trapped({"species": "sneasler"}, [dict(gengar, mega=False)], dex)
    assert not C.trapped({"species": "sneasler"}, [dict(gengar, active=False)], dex)
