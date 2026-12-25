"""Tests for wpa/resolver.py (Week 9 Task 2, the plan's M3): everything that can
happen when both sides' choices play out, each with its chance.

The plan's golden cases are checked against the Smogon calculator run on its
own: a known knock-out range, a 50/50 knock-out roll, an accuracy check, a
critical-hit branch; every list adds up to 1; two different rolls that both leave
the target standing give two different boards, never one averaged board.
"""

from __future__ import annotations

import dataclasses
from fractions import Fraction
from pathlib import Path

import pytest

from wpa import damage as DM
from wpa import resolver as R
from wpa.choices import Action
from wpa.features import _board_state
from wpa.spreads import Spread, damage_request
from wpa.team_sheets import SheetMon, load_dexes

ROOT = Path(__file__).resolve().parent.parent
pytestmark = pytest.mark.skipif(
    not (ROOT / "pokemon-showdown" / "dist").exists()
    or not (ROOT / "calc" / "node_modules").exists(),
    reason="needs the pinned Showdown build and the damage calculator",
)


@pytest.fixture(scope="module")
def dex():
    return load_dexes(ROOT / "pokemon-showdown")["regma"]


@pytest.fixture(scope="module")
def moves():
    return R.load_moves(ROOT / "pokemon-showdown", "championsregma")


@pytest.fixture(scope="module")
def calc():
    c = DM.Calc()
    yield c
    c.close()


FULL = Spread("adamant", (32, 32, 0, 0, 0, 2), 1.0)
BULK = Spread("careful", (32, 0, 32, 0, 0, 2), 1.0)

# p1: Garchomp (attacker) and Kingambit; p2: Incineroar (target) and Whimsicott
SHEETS = {
    "p1": (
        SheetMon(
            1,
            "garchomp",
            "",
            "roughskin",
            ("stoneedge", "dragonclaw", "earthquake", "protect"),
            "",
        ),
        SheetMon(
            2,
            "kingambit",
            "",
            "defiant",
            ("protect", "swordsdance", "kowtowcleave", "suckerpunch"),
            "",
        ),
    ),
    "p2": (
        SheetMon(
            1,
            "incineroar",
            "",
            "blaze",
            ("swordsdance", "protect", "flareblitz", "fakeout"),
            "",
        ),
        SheetMon(
            2,
            "whimsicott",
            "",
            "infiltrator",
            ("protect", "moonblast", "tailwind", "encore"),
            "",
        ),
    ),
}
SPREADS = {("p1", 0): FULL, ("p1", 1): FULL, ("p2", 0): BULK, ("p2", 1): BULK}


def mon(species, hp=1.0):
    return {
        "species": species,
        "hp_fraction": hp,
        "fainted": False,
        "active": True,
        "mega": False,
        "boosts": {},
        "status": "",
        "item": "",
        "moved": False,
        "last_move": "",
        "protect_streak": 0,
        "rev_moves": [],
        "rev_item": "",
        "rev_ability": "",
    }


def board(target_hp=1.0):
    return {
        "p1": [mon("garchomp"), mon("kingambit")],
        "p2": [mon("incineroar", target_hp), mon("whimsicott")],
    }


def resolver(dex, moves, calc):
    return R.Resolver(dex, moves, calc, SHEETS, SPREADS)


def attack(move, target_hp=1.0, *, dex, moves, calc):
    acts = {
        "p1": (
            Action(0, "move", move=move, target=("foe", 0)),
            Action(1, "move", move="protect"),
        ),
        "p2": (
            Action(0, "move", move="swordsdance"),
            Action(1, "move", move="protect"),
        ),
    }
    return resolver(dex, moves, calc).resolve(board(target_hp), R.Field(), acts)


def rolls(calc, dex, move, crit=False, target_hp=1.0):
    st = _board_state(mon("incineroar", target_hp))
    req = damage_request(
        SHEETS["p1"][0],
        _board_state(mon("garchomp")),
        FULL,
        SHEETS["p2"][0],
        st,
        BULK,
        move,
        dex,
        crit=crit,
    )
    ans = calc.run([req])[0]
    return ans["rolls"], ans["max_hp"]


def p_of(outcomes, pred):
    return sum(o.prob for o in outcomes if pred(o))


def test_every_list_of_outcomes_adds_up_to_one(dex, moves, calc):
    for move in ("stoneedge", "dragonclaw", "earthquake"):
        outs = attack(move, dex=dex, moves=moves, calc=calc)
        assert abs(sum(o.prob for o in outs) - 1) < 1e-9


def test_an_accuracy_check_misses_as_often_as_the_move_says(dex, moves, calc):
    # Stone Edge: 80% accurate; Incineroar starts at full, so any hit damages it
    outs = attack("stoneedge", dex=dex, moves=moves, calc=calc)
    untouched = p_of(outs, lambda o: o.sides["p2"][0]["hp_fraction"] == 1.0)
    assert abs(untouched - 0.2) < 1e-9


def test_the_critical_hit_branch_has_its_chance_and_its_own_damage(dex, moves, calc):
    # Stone Edge has a high critical-hit ratio: 1 in 8, on the 80% that hit
    normal, max_hp = rolls(calc, dex, "stoneedge")
    crit, _ = rolls(calc, dex, "stoneedge", crit=True)
    assert min(crit) > max(normal)  # the two sets of boards do not overlap
    crit_hp = {round((max_hp - d) / max_hp, 9) for d in crit}
    outs = attack("stoneedge", dex=dex, moves=moves, calc=calc)
    p_crit = p_of(outs, lambda o: round(o.sides["p2"][0]["hp_fraction"], 9) in crit_hp)
    assert abs(p_crit - 0.8 / 8) < 1e-9


def test_a_known_knock_out_range_and_a_50_50_roll(dex, moves, calc):
    # Dragon Claw never misses; put Incineroar where exactly 8 of the 16 rolls
    # knock it out, so a normal hit is a coin flip and a critical hit always does
    normal, max_hp = rolls(calc, dex, "dragonclaw")
    assert normal[7] < normal[8]
    hp = Fraction(normal[8], max_hp)
    outs = attack("dragonclaw", float(hp), dex=dex, moves=moves, calc=calc)
    crit, _ = rolls(calc, dex, "dragonclaw", crit=True, target_hp=float(hp))
    assert min(crit) >= normal[8]
    p_ko = p_of(outs, lambda o: o.sides["p2"][0]["fainted"])
    assert abs(p_ko - (Fraction(23, 24) * Fraction(1, 2) + Fraction(1, 24))) < 1e-9


def test_two_different_rolls_leave_two_different_boards(dex, moves, calc):
    normal, _ = rolls(calc, dex, "dragonclaw")
    outs = attack("dragonclaw", dex=dex, moves=moves, calc=calc)
    standing = {
        o.sides["p2"][0]["hp_fraction"] for o in outs if not o.sides["p2"][0]["fainted"]
    }
    assert len(standing) >= len(set(normal))  # never averaged into one


def test_protect_blocks_the_attack_and_counts_up(dex, moves, calc):
    acts = {
        "p1": (
            Action(0, "move", move="dragonclaw", target=("foe", 0)),
            Action(1, "move", move="swordsdance"),
        ),
        "p2": (Action(0, "move", move="protect"), Action(1, "move", move="protect")),
    }
    outs = resolver(dex, moves, calc).resolve(board(), R.Field(), acts)
    assert all(o.sides["p2"][0]["hp_fraction"] == 1.0 for o in outs)
    assert all(o.sides["p2"][0]["protect_streak"] == 1 for o in outs)
    assert all(o.sides["p1"][1]["boosts"] == {"atk": 2} for o in outs)


def test_protect_blocks_an_allys_attack_too(dex, moves, calc):
    """Week 16 (the resolver check on the bot's games): Showdown's Protect
    blocks every move with the protect flag aimed at the protected Pokemon,
    its ally's too; the resolver let the ally's through."""
    for move, target in (("dragonclaw", ("ally", 1)), ("earthquake", None)):
        acts = {
            "p1": (
                Action(0, "move", move=move, target=target),
                Action(1, "move", move="protect"),
            ),
            "p2": (
                Action(0, "move", move="protect"),
                Action(1, "move", move="protect"),
            ),
        }
        outs = resolver(dex, moves, calc).resolve(board(), R.Field(), acts)
        assert all(o.sides["p1"][1]["hp_fraction"] == 1.0 for o in outs), move


def test_a_second_protect_in_a_row_works_a_third_of_the_time(dex, moves, calc):
    b = board()
    b["p2"][0]["protect_streak"] = 1
    acts = {
        "p1": (
            Action(0, "move", move="dragonclaw", target=("foe", 0)),
            Action(1, "move", move="protect"),
        ),
        "p2": (Action(0, "move", move="protect"), Action(1, "move", move="protect")),
    }
    outs = resolver(dex, moves, calc).resolve(b, R.Field(), acts)
    safe = p_of(outs, lambda o: o.sides["p2"][0]["hp_fraction"] == 1.0)
    assert abs(safe - 1 / 3) < 1e-9


def test_tailwind_lasts_four_turns_counting_this_one(dex, moves, calc):
    acts = {
        "p1": (Action(0, "move", move="protect"), Action(1, "move", move="protect")),
        "p2": (Action(0, "move", move="protect"), Action(1, "move", move="tailwind")),
    }
    outs = resolver(dex, moves, calc).resolve(board(), R.Field(), acts)
    assert {o.field.sides["p2"].get("tailwind") for o in outs} == {3}


def test_a_faster_pokemon_knocked_out_first_does_not_act(dex, moves, calc):
    # Incineroar at 1% is knocked out by Sucker Punch (priority) before Flare Blitz
    b = board(0.01)
    acts = {
        "p1": (
            Action(0, "move", move="protect"),
            Action(1, "move", move="suckerpunch", target=("foe", 0)),
        ),
        "p2": (
            Action(0, "move", move="flareblitz", target=("foe", 1)),
            Action(1, "move", move="protect"),
        ),
    }
    outs = resolver(dex, moves, calc).resolve(b, R.Field(), acts)
    assert all(o.sides["p2"][0]["fainted"] for o in outs)
    assert all(o.sides["p1"][1]["hp_fraction"] == 1.0 for o in outs)


def test_a_cap_merges_boards_on_a_coarser_grid_and_keeps_every_chance(dex, moves, calc):
    acts = {
        "p1": (Action(0, "move", move="earthquake"), Action(1, "move", move="protect")),
        "p2": (
            Action(0, "move", move="swordsdance"),
            Action(1, "move", move="moonblast", target=("foe", 0)),
        ),
    }
    full = R.Resolver(dex, moves, calc, SHEETS, SPREADS).resolve(
        board(), R.Field(), acts
    )
    rv = R.Resolver(dex, moves, calc, SHEETS, SPREADS, resolution=0.01, cap=4)
    small = rv.resolve(board(), R.Field(), acts)
    assert len(small) < len(full) and rv.coarsest > 0.01
    assert abs(sum(o.prob for o in small) - 1) < 1e-9

    def ko(outs):
        return p_of(outs, lambda o: o.sides["p1"][0]["fainted"])

    assert abs(ko(small) - ko(full)) < 1e-9  # knock-outs are never merged away


def _with(sheets_p2_0):
    sheets = dict(SHEETS, p2=(sheets_p2_0, SHEETS["p2"][1]))
    return sheets


def test_armor_tail_blocks_priority_moves_at_its_side(dex, moves, calc):
    fari = SheetMon(1, "farigiraf", "", "armortail", ("protect", "swordsdance"), "")
    sheets = _with(fari)
    b = board()
    b["p2"][0]["species"] = "farigiraf"
    acts = {
        "p1": (
            Action(0, "move", move="protect"),
            Action(1, "move", move="suckerpunch", target=("foe", 1)),
        ),
        "p2": (
            Action(0, "move", move="swordsdance"),
            Action(1, "move", move="moonblast", target=("foe", 1)),
        ),
    }
    outs = R.Resolver(dex, moves, calc, sheets, SPREADS).resolve(b, R.Field(), acts)
    assert all(
        o.sides["p2"][1]["hp_fraction"] == 1.0 for o in outs
    )  # Whimsicott untouched


def test_psychic_terrain_blocks_priority_moves_at_grounded_targets(dex, moves, calc):
    acts = {
        "p1": (
            Action(0, "move", move="protect"),
            Action(1, "move", move="suckerpunch", target=("foe", 0)),
        ),
        "p2": (
            Action(0, "move", move="knockoff", target=("foe", 1)),
            Action(1, "move", move="protect"),
        ),
    }
    plain = resolver(dex, moves, calc).resolve(board(), R.Field(), acts)
    assert any(o.sides["p2"][0]["hp_fraction"] < 1.0 for o in plain)
    fld = R.Field(terrain="psychicterrain", terrain_left=3)
    outs = resolver(dex, moves, calc).resolve(board(), fld, acts)
    assert all(o.sides["p2"][0]["hp_fraction"] == 1.0 for o in outs)  # grounded


def test_lightning_rod_draws_single_target_electric_moves(dex, moves, calc):
    rod = SheetMon(2, "raichu", "", "lightningrod", ("protect",), "")
    sheets = dict(SHEETS, p2=(SHEETS["p2"][0], rod))
    spreads = dict(SPREADS)
    b = board()
    b["p2"][1]["species"] = "raichu"
    sheets = dict(
        sheets,
        p1=(
            SheetMon(
                1, "archaludon", "", "stamina", ("electroshot", "thunderbolt"), ""
            ),
            SHEETS["p1"][1],
        ),
    )
    b["p1"][0]["species"] = "archaludon"
    acts = {
        "p1": (
            Action(0, "move", move="thunderbolt", target=("foe", 0)),
            Action(1, "move", move="protect"),
        ),
        "p2": (
            Action(0, "move", move="swordsdance"),
            Action(1, "move", move="swordsdance"),
        ),
    }
    outs = R.Resolver(dex, moves, calc, sheets, spreads).resolve(b, R.Field(), acts)
    assert all(o.sides["p2"][0]["hp_fraction"] == 1.0 for o in outs)  # drawn to Raichu
    assert all(o.sides["p2"][1]["hp_fraction"] == 1.0 for o in outs)  # which absorbs it


def test_roar_at_an_ally_that_fell_first_keeps_the_board(dex, moves, calc):
    # Roar moves last; by then the ally it aims at is gone, and the turn goes on
    acts = {
        "p1": (
            Action(0, "move", move="dragonclaw", target=("foe", 0)),
            Action(1, "move", move="protect"),
        ),
        "p2": (
            Action(0, "move", move="swordsdance"),
            Action(1, "move", move="roar", target=("ally", 0)),
        ),
    }
    outs = resolver(dex, moves, calc).resolve(board(target_hp=0.01), R.Field(), acts)
    assert outs
    assert sum(o.prob for o in outs) == pytest.approx(1.0)
    assert all(o.sides["p2"][0]["fainted"] for o in outs)


def test_last_respects_grows_with_the_fainted_and_is_fully_modelled(dex, moves, calc):
    # Week 10 Task 2: the calculator is told the user's side's fainted count
    plain = attack("lastrespects", dex=dex, moves=moves, calc=calc)
    b = board()
    for _ in range(2):
        b["p1"].append(dict(mon("garchomp", 0.0), fainted=True, active=False))
    sheets = dict(SHEETS, p1=(*SHEETS["p1"], SHEETS["p1"][0], SHEETS["p1"][0]))
    spreads = {**SPREADS, ("p1", 2): FULL, ("p1", 3): FULL}
    acts = {
        "p1": (
            Action(0, "move", move="lastrespects", target=("foe", 0)),
            Action(1, "move", move="protect"),
        ),
        "p2": (
            Action(0, "move", move="swordsdance"),
            Action(1, "move", move="protect"),
        ),
    }
    outs = R.Resolver(dex, moves, calc, sheets, spreads).resolve(b, R.Field(), acts)

    def lost(os):
        return sum(o.prob * (1 - o.sides["p2"][0]["hp_fraction"]) for o in os)

    assert lost(outs) > 2.5 * lost(plain)  # 150 power against 50: about 3 times
    assert not any(o.partial for o in outs) and not any(o.partial for o in plain)


# --------------------------------------------- Perish Song (Week 10 Task 1)

QUIET = {
    "p1": (Action(0, "move", move="protect"), Action(1, "move", move="swordsdance")),
    "p2": (Action(0, "move", move="swordsdance"), Action(1, "move", move="protect")),
}


def test_a_perish_count_of_one_faints_at_the_end_of_the_turn(dex, moves, calc):
    b = board()
    b["p2"][0]["perish"] = 1
    b["p1"][1]["perish"] = 2
    outs = resolver(dex, moves, calc).resolve(b, R.Field(), QUIET)
    assert outs and all(o.sides["p2"][0]["fainted"] for o in outs)
    assert all(o.sides["p1"][1]["perish"] == 1 for o in outs)
    assert all(not o.sides["p1"][1]["fainted"] for o in outs)
    assert not any(o.partial for o in outs)


def test_switching_out_clears_the_count(dex, moves, calc):
    b = board()
    b["p1"].append(mon("garchomp", 0.0))
    b["p1"][2]["active"] = False
    b["p1"][0]["perish"] = 1
    sheets = dict(SHEETS, p1=(*SHEETS["p1"], SHEETS["p1"][0]))
    spreads = {**SPREADS, ("p1", 2): FULL}
    acts = dict(QUIET, p1=(Action(0, "switch", switch_to=2), QUIET["p1"][1]))
    outs = R.Resolver(dex, moves, calc, sheets, spreads).resolve(b, R.Field(), acts)
    assert all(not o.sides["p1"][0]["fainted"] for o in outs)
    assert all("perish" not in o.sides["p1"][0] for o in outs)
    assert all("perish" not in o.sides["p1"][2] for o in outs)


def test_perish_song_starts_the_count_but_not_through_soundproof(dex, moves, calc):
    sheets = dict(
        SHEETS,
        p2=(
            SHEETS["p2"][0],
            SheetMon(2, "whimsicott", "", "soundproof", ("protect",), ""),
        ),
    )
    b = board()
    b["p1"][1]["perish"] = 2  # already counting: unchanged by a new song
    acts = dict(QUIET, p1=(Action(0, "move", move="perishsong"), QUIET["p1"][1]))
    outs = R.Resolver(dex, moves, calc, sheets, SPREADS).resolve(b, R.Field(), acts)
    for o in outs:
        assert o.sides["p1"][0]["perish"] == 3  # 4 when sung, 3 after the turn
        assert o.sides["p1"][1]["perish"] == 1
        assert o.sides["p2"][0]["perish"] == 3  # through Protect too
        assert "perish" not in o.sides["p2"][1]  # Soundproof
    assert not any(o.partial for o in outs)


def test_when_both_last_pokemon_would_fall_the_side_whose_last_goes_first_loses(
    dex, moves, calc
):
    # Showdown counts down in Speed order (Trick Room reverses it) and the game
    # ends as soon as one side has no Pokemon left. Speeds here: Whimsicott,
    # Garchomp, Incineroar, Kingambit.
    b = board()
    for r in ("p1", "p2"):
        for m in b[r]:
            m["perish"] = 1
    outs = resolver(dex, moves, calc).resolve(b, R.Field(), QUIET)
    assert outs and all(
        o.winner == "p1" for o in outs
    )  # Incineroar goes before Kingambit
    assert all(not o.sides["p1"][1]["fainted"] for o in outs)  # the game ended first
    outs = resolver(dex, moves, calc).resolve(b, R.Field(trickroom=3), QUIET)
    assert all(o.winner == "p2" for o in outs)  # Garchomp goes before Whimsicott


# ------------------------------------- moves that switch the user out (Week 10 Task 3)

BENCH = SheetMon(3, "dragonite", "", "multiscale", ("extremespeed", "protect"), "")


def with_bench():
    """p1 with Dragonite on the bench (third on the sheet)."""
    b = board()
    b["p1"].append(dict(mon("dragonite"), active=False))  # seen on the bench
    sheets = dict(SHEETS, p1=(*SHEETS["p1"], BENCH))
    spreads = {**SPREADS, ("p1", 2): FULL}
    return b, sheets, spreads


def run(acts1, acts2, b, sheets, spreads, *, dex, moves, calc, fld=None):
    return R.Resolver(dex, moves, calc, sheets, spreads).resolve(
        b, fld or R.Field(), {"p1": acts1, "p2": acts2}
    )


def test_u_turn_brings_in_the_chosen_pokemon_after_its_hit(dex, moves, calc):
    b, sh, sp = with_bench()
    u = Action(0, "move", move="uturn", target=("foe", 0), switch_to=2)
    outs = run(
        (u, QUIET["p1"][1]), QUIET["p2"], b, sh, sp, dex=dex, moves=moves, calc=calc
    )
    for o in outs:
        assert o.sides["p1"][2]["active"] and not o.sides["p1"][0]["active"]
        assert o.sides["p2"][0]["hp_fraction"] < 1.0
    assert not any(o.partial for o in outs)


def unseen(b):
    """The board with p1's bench not seen yet: no hit points shown, as in a log
    before a Pokemon's first time on the field."""
    b["p1"][2]["hp_fraction"] = 0.0
    return b


@pytest.mark.parametrize("move", ["uturn", "partingshot", "flipturn", "voltswitch"])
def test_a_switching_move_brings_in_a_pokemon_that_was_not_seen_yet(
    move, dex, moves, calc
):
    """From the Registeel video, 24 Dec: Flip Turn on turn 1 left its user on the
    field, as nobody on the bench had been out yet."""
    b, sh, sp = with_bench()
    go = Action(0, "move", move=move, target=("foe", 0), switch_to=2)
    outs = run(
        (go, QUIET["p1"][1]),
        QUIET["p2"],
        unseen(b),
        sh,
        sp,
        dex=dex,
        moves=moves,
        calc=calc,
    )
    for o in outs:
        assert o.sides["p1"][2]["active"] and not o.sides["p1"][0]["active"]
        assert o.sides["p1"][2]["hp_fraction"] == 1.0
    assert not any(o.partial for o in outs)


def test_the_chosen_one_comes_in_and_not_the_one_seen_before(dex, moves, calc):
    b, sh, sp = with_bench()
    b["p1"].append(dict(mon("garchomp"), active=False))  # seen; not the choice
    sheets = dict(sh, p1=(*sh["p1"], dataclasses.replace(sh["p1"][0], position=4)))
    u = Action(0, "move", move="uturn", target=("foe", 0), switch_to=2)
    outs = run(
        (u, QUIET["p1"][1]),
        QUIET["p2"],
        unseen(b),
        sheets,
        {**sp, ("p1", 3): FULL},
        dex=dex,
        moves=moves,
        calc=calc,
    )
    assert all(o.sides["p1"][2]["active"] for o in outs)
    assert not any(o.sides["p1"][3]["active"] for o in outs)


def test_shed_tail_works_with_nobody_seen_on_the_bench(dex, moves, calc):
    b, sh, sp = with_bench()
    s = Action(0, "move", move="shedtail", switch_to=2)
    outs = run(
        (s, QUIET["p1"][1]),
        QUIET["p2"],
        unseen(b),
        sh,
        sp,
        dex=dex,
        moves=moves,
        calc=calc,
    )
    assert all(o.sides["p1"][2]["active"] and o.sides["p1"][2]["sub"] for o in outs)


def test_nobody_comes_in_for_a_choice_that_fell_or_is_out(dex, moves, calc):
    b, sh, sp = with_bench()
    b["p1"][2].update(fainted=True, hp_fraction=0.0)
    u = Action(0, "move", move="uturn", target=("foe", 0), switch_to=2)
    outs = run(
        (u, QUIET["p1"][1]), QUIET["p2"], b, sh, sp, dex=dex, moves=moves, calc=calc
    )
    assert all(o.sides["p1"][0]["active"] for o in outs)


def test_no_switch_when_the_hit_did_not_land(dex, moves, calc):
    b, sh, sp = with_bench()
    u = Action(
        0, "move", move="uturn", target=("foe", 1), switch_to=2
    )  # Whimsicott protects
    outs = run(
        (u, QUIET["p1"][1]), QUIET["p2"], b, sh, sp, dex=dex, moves=moves, calc=calc
    )
    assert all(o.sides["p1"][0]["active"] for o in outs)
    # Volt Switch into a Ground type: immune, so no switch either
    sheets = dict(
        sh, p2=(SheetMon(1, "garchomp", "", "roughskin", ("protect",), ""), sh["p2"][1])
    )
    b2, _sh, _sp = with_bench()
    b2["p2"][0]["species"] = "garchomp"
    v = Action(0, "move", move="voltswitch", target=("foe", 0), switch_to=2)
    outs = run(
        (v, QUIET["p1"][1]),
        QUIET["p2"],
        b2,
        sheets,
        sp,
        dex=dex,
        moves=moves,
        calc=calc,
    )
    assert all(o.sides["p1"][0]["active"] for o in outs)


def test_parting_shot_lowers_both_attacks_then_switches(dex, moves, calc):
    b, sh, sp = with_bench()
    ps = Action(0, "move", move="partingshot", target=("foe", 0), switch_to=2)
    outs = run(
        (ps, QUIET["p1"][1]), QUIET["p2"], b, sh, sp, dex=dex, moves=moves, calc=calc
    )
    for o in outs:
        assert o.sides["p2"][0]["boosts"].get("atk") == 1  # Swords Dance +2, then -1
        assert o.sides["p2"][0]["boosts"].get("spa") == -1
        assert o.sides["p1"][2]["active"]
    into = Action(0, "move", move="partingshot", target=("foe", 1), switch_to=2)
    outs = run(
        (into, QUIET["p1"][1]), QUIET["p2"], b, sh, sp, dex=dex, moves=moves, calc=calc
    )
    assert all(o.sides["p1"][0]["active"] for o in outs)  # protected: no switch


def test_baton_pass_hands_over_stat_changes_the_perish_count_and_a_substitute(
    dex, moves, calc
):
    b, sh, sp = with_bench()
    b["p1"][0].update(boosts={"atk": 2, "spe": 1}, perish=2, sub=40)
    bp = Action(0, "move", move="batonpass", switch_to=2)
    outs = run(
        (bp, QUIET["p1"][1]), QUIET["p2"], b, sh, sp, dex=dex, moves=moves, calc=calc
    )
    for o in outs:
        new = o.sides["p1"][2]
        assert new["active"] and new["boosts"] == {"atk": 2, "spe": 1}
        assert new["perish"] == 1  # passed at 2, counted down at the end of the turn
        assert new["sub"] == 40
        assert "sub" not in o.sides["p1"][0] and not o.sides["p1"][0]["boosts"]


def test_chilly_reception_sets_snow_then_switches(dex, moves, calc):
    b, sh, sp = with_bench()
    cr = Action(0, "move", move="chillyreception", switch_to=2)
    outs = run(
        (cr, QUIET["p1"][1]), QUIET["p2"], b, sh, sp, dex=dex, moves=moves, calc=calc
    )
    for o in outs:
        assert o.field.weather == "snowscape" and o.sides["p1"][2]["active"]


def test_shed_tail_costs_half_and_leaves_a_substitute(dex, moves, calc):
    b, sh, sp = with_bench()
    st = Action(0, "move", move="shedtail", switch_to=2)
    rv = R.Resolver(dex, moves, calc, sh, sp)
    outs = rv.resolve(b, R.Field(), {"p1": (st, QUIET["p1"][1]), "p2": QUIET["p2"]})
    quarter = rv.max_hp("p1", 0) // 4
    for o in outs:
        assert o.sides["p1"][0]["hp_fraction"] == pytest.approx(0.5, abs=0.01)
        assert o.sides["p1"][2]["active"] and o.sides["p1"][2]["sub"] == quarter
    b["p1"][0]["hp_fraction"] = 0.5  # half or less: it fails
    outs = rv.resolve(b, R.Field(), {"p1": (st, QUIET["p1"][1]), "p2": QUIET["p2"]})
    assert all(
        o.sides["p1"][0]["active"] and o.sides["p1"][0]["hp_fraction"] == 0.5
        for o in outs
    )


def test_a_substitute_takes_the_hit_and_blocks_status_but_not_sound(dex, moves, calc):
    b = board()
    b["p2"][0]["sub"] = 30  # Incineroar's substitute, 30 hit points
    hit = Action(0, "move", move="dragonclaw", target=("foe", 0))
    outs = attack_with(b, (hit, QUIET["p1"][1]), dex=dex, moves=moves, calc=calc)
    for o in outs:
        assert o.sides["p2"][0]["hp_fraction"] == 1.0  # behind the substitute
        assert "sub" not in o.sides["p2"][0] or o.sides["p2"][0]["sub"] < 30
    wisp = Action(1, "move", move="willowisp", target=("foe", 0))
    outs = attack_with(b, (QUIET["p1"][0], wisp), dex=dex, moves=moves, calc=calc)
    assert all(o.sides["p2"][0]["status"] == "" for o in outs)  # blocked
    voice = Action(0, "move", move="hypervoice")  # a sound move goes through
    outs = attack_with(b, (voice, QUIET["p1"][1]), dex=dex, moves=moves, calc=calc)
    assert any(o.sides["p2"][0]["hp_fraction"] < 1.0 for o in outs)
    # making one: a quarter of its hit points
    b2 = board()
    rv = resolver(dex, moves, calc)
    sub = Action(0, "move", move="substitute")
    outs = rv.resolve(b2, R.Field(), {"p1": (sub, QUIET["p1"][1]), "p2": QUIET["p2"]})
    for o in outs:
        assert o.sides["p1"][0]["sub"] == rv.max_hp("p1", 0) // 4
        assert o.sides["p1"][0]["hp_fraction"] == pytest.approx(0.75, abs=0.01)


def attack_with(b, p1, *, dex, moves, calc):
    return resolver(dex, moves, calc).resolve(
        b, R.Field(), {"p1": p1, "p2": QUIET["p2"]}
    )


def test_a_switch_in_the_choice_does_not_name_is_partly_modelled(dex, moves, calc):
    b, sh, sp = with_bench()
    u = Action(0, "move", move="uturn", target=("foe", 0))  # no switch_to
    outs = run(
        (u, QUIET["p1"][1]), QUIET["p2"], b, sh, sp, dex=dex, moves=moves, calc=calc
    )
    assert all("switch-in after a pivot move" in o.partial for o in outs)


def test_eject_button_and_eject_pack_are_marked_partly_modelled(dex, moves, calc):
    b = board()
    b["p2"][0]["item"] = "ejectbutton"
    b["p2"].append(dict(mon("garchomp"), active=False))  # something to switch to
    sheets = dict(SHEETS, p2=(*SHEETS["p2"], SHEETS["p1"][0]))
    rv = R.Resolver(dex, moves, calc, sheets, {**SPREADS, ("p2", 2): BULK})
    hit = Action(0, "move", move="dragonclaw", target=("foe", 0))
    outs = rv.resolve(b, R.Field(), {"p1": (hit, QUIET["p1"][1]), "p2": QUIET["p2"]})
    assert any(o.sides["p2"][2]["active"] for o in outs)
    assert all(
        "eject button" in o.partial for o in outs if o.sides["p2"][0]["hp_fraction"] < 1
    )
    b = board()
    b["p2"][0]["item"] = "ejectpack"
    ps = Action(
        0, "move", move="partingshot", target=("foe", 0)
    )  # nothing to switch to
    outs = attack_with(b, (ps, QUIET["p1"][1]), dex=dex, moves=moves, calc=calc)
    assert all("eject pack" in o.partial for o in outs)


def test_a_substitute_already_up_holds_a_quarter_and_a_hit_one_some_of_it(
    dex, moves, calc
):
    """Week 13: a substitute the log shows hit has a quarter, a half or three
    quarters of its hit points left, each as likely (the log never shows what
    is left); it was marked partly modelled (7 Reg M-A turns)."""
    b = board()
    b["p2"][0]["sub_up"] = "full"
    hit = Action(0, "move", move="dragonclaw", target=("foe", 0))
    rv = resolver(dex, moves, calc)
    outs = rv.resolve(b, R.Field(), {"p1": (hit, QUIET["p1"][1]), "p2": QUIET["p2"]})
    assert all(o.sides["p2"][0]["hp_fraction"] == 1.0 for o in outs)
    assert not any(o.partial for o in outs)
    b["p2"][0]["sub_up"] = "hit"
    outs = rv.resolve(b, R.Field(), {"p1": (hit, QUIET["p1"][1]), "p2": QUIET["p2"]})
    assert not any(o.partial for o in outs)
    assert all(o.sides["p2"][0]["hp_fraction"] == 1.0 for o in outs)
    full = rv.max_hp("p2", 0) // 4
    quiet = (Action(0, "move", move="protect"), QUIET["p1"][1])
    outs = rv.resolve(b, R.Field(), {"p1": quiet, "p2": QUIET["p2"]})
    left = {o.sides["p2"][0]["sub"]: o.prob for o in outs}
    assert set(left) == {round(full * f) for f in (0.25, 0.5, 0.75)}
    assert all(p == pytest.approx(1 / 3) for p in left.values())


def test_a_pokemon_stopped_by_a_flinch_has_had_its_first_turn(dex, moves, calc):
    # Week 20: Showdown counts the try before a flinch stops it (runMove's
    # activeMoveActions), so the next turn its Fake Out is gone
    acts = {
        "p1": (Action(0, "move", move="earthquake"), Action(1, "move", move="protect")),
        "p2": (
            Action(0, "move", move="fakeout", target=("foe", 0)),
            Action(1, "move", move="protect"),
        ),
    }
    outs = resolver(dex, moves, calc).resolve(board(), R.Field(), acts)
    assert outs and all(o.sides["p1"][0]["moved"] for o in outs)


ARCHALUDON = SheetMon(
    1, "archaludon", "leftovers", "stamina", ("electroshot", "protect"), ""
)


def _electro_shot(dex, moves, calc, fld, user):
    sheets = {"p1": (ARCHALUDON, SHEETS["p1"][1]), "p2": SHEETS["p2"]}
    rv = R.Resolver(dex, moves, calc, sheets, SPREADS)
    sides = board()
    sides["p1"][0] = {**mon("archaludon"), **user}
    acts = {
        "p1": (
            Action(0, "move", move="electroshot", target=("foe", 0)),
            Action(1, "move", move="protect"),
        ),
        "p2": (
            Action(0, "move", move="swordsdance"),
            Action(1, "move", move="protect"),
        ),
    }
    outs = rv.resolve(sides, fld, acts)
    lost = sorted(1.0 - o.sides["p2"][0]["hp_fraction"] for o in outs)
    return outs, lost


def _lowest_roll(dex, calc, weather=None):
    """Electro Shot's lowest roll from Archaludon at +0 into Incineroar, which
    the calculator takes as the +1 the charge gives."""
    req = damage_request(
        ARCHALUDON,
        _board_state(mon("archaludon")),
        FULL,
        SHEETS["p2"][0],
        _board_state(mon("incineroar")),
        BULK,
        "electroshot",
        dex,
        field={"weather": weather},
    )
    ans = calc.run([req])[0]
    return min(ans["rolls"]) / ans["max_hp"]


def test_electro_shot_in_rain_counts_its_raise_once(dex, moves, calc):
    # Week 20: the calculator adds Electro Shot's and Meteor Beam's +1 Special
    # Attack itself (calc's champions.ts); the engine added it too, so in rain
    # its hit came out as +2 (Archaludon into Kingambit: 66-77% where
    # Showdown did 50%)
    outs, lost = _electro_shot(
        dex, moves, calc, R.Field(weather="raindance", weather_left=5), {}
    )
    assert abs(lost[0] - _lowest_roll(dex, calc, "raindance")) < 0.01
    assert all(o.sides["p1"][0]["boosts"].get("spa") == 1 for o in outs)


def test_electro_shot_released_after_its_charge_counts_its_raise_once(dex, moves, calc):
    # the turn after it charged (no rain): the +1 is already on the board
    charged = {"charging": "electroshot", "boosts": {"spa": 1}}
    outs, lost = _electro_shot(dex, moves, calc, R.Field(), charged)
    assert abs(lost[0] - _lowest_roll(dex, calc)) < 0.01
    assert all(o.sides["p1"][0]["boosts"].get("spa") == 1 for o in outs)


def test_electro_shot_at_a_turns_start_in_rain_keeps_the_calculators_raise(
    dex, moves, calc
):
    # the damage the bot's quick checks read before the turn (KO first): the
    # +1 is not on the board yet, and the calculator's own +1 is the one
    sheets = {"p1": (ARCHALUDON, SHEETS["p1"][1]), "p2": SHEETS["p2"]}
    rv = R.Resolver(dex, moves, calc, sheets, SPREADS)
    sides = board()
    sides["p1"][0] = mon("archaludon")
    w = R._World(
        1.0,
        {r: [dict(m) for m in sides[r]] for r in ("p1", "p2")},
        R.Field(weather="raindance", weather_left=5),
        set(),
    )
    a = Action(0, "move", move="electroshot", target=("foe", 0))
    rolls = rv._rolls(w, "p1", a, rv.move("electroshot"), ("p2", 0), False)
    least = min(d for _p, d in rolls) / rv.max_hp("p2", 0)
    assert abs(least - _lowest_roll(dex, calc, "raindance")) < 0.01


@pytest.mark.parametrize("ability, charge", [("megasol", False), ("overgrow", True)])
def test_solar_beam_in_rain(dex, moves, calc, ability, charge):
    state = board()
    state["p1"][0]["ability"] = ability
    actions = {
        "p1": (
            Action(0, "move", move="solarbeam", target=("foe", 0)),
            Action(1, "move", move="protect"),
        ),
        "p2": (
            Action(0, "move", move="swordsdance"),
            Action(1, "move", move="protect"),
        ),
    }
    field = R.Field(weather="raindance", weather_left=3)
    outcomes = resolver(dex, moves, calc).resolve(state, field, actions)
    assert outcomes
    for outcome in outcomes:
        assert outcome.field.weather == "raindance"
        assert (outcome.sides["p1"][0].get("charging") == "solarbeam") == charge
        assert (outcome.sides["p2"][0]["hp_fraction"] == 1) == charge


def test_rare_boards_can_be_left_out_and_the_rest_still_adds_up(dex, moves, calc):
    """Issue 90: four Blizzards give every mix of freezes, misses and critical
    hits, most of them next to impossible."""
    blow = {
        q: tuple(Action(i, "move", move="blizzard") for i in (0, 1))
        for q in ("p1", "p2")
    }

    def play(rare):
        rv = R.Resolver(
            dex, moves, calc, SHEETS, SPREADS, resolution=0.05, cap=300, prune=rare
        )
        return rv, rv.resolve(board(), R.Field(), blow)

    (_all, every), (rv, most) = play(0.0), play(1e-5)
    assert len(most) < len(every)
    assert sum(o.prob for o in most) == pytest.approx(1.0)
    assert 0 < rv.dropped < 0.03

    def left(outs, q):
        return sum(o.prob * sum(m["hp_fraction"] for m in o.sides[q]) for o in outs)

    for q in ("p1", "p2"):
        assert left(most, q) == pytest.approx(left(every, q), abs=0.01)
