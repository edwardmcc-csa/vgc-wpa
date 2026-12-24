"""Issue 3: rules the comparison with Showdown (`wpa.mechanics_diff`) found the
engine getting wrong. Each is what Showdown's Reg M-D does."""

from __future__ import annotations

import copy
from dataclasses import replace
from pathlib import Path

import pytest

from wpa import choices as C
from wpa import damage as DM
from wpa import decisions as D
from wpa import resolver as R
from wpa.choices import Action
from wpa.durations import load_all
from wpa.spreads import Spread
from wpa.team_sheets import SheetMon, load_dexes

from .test_resolver import mon

ROOT = Path(__file__).resolve().parents[1]
pytestmark = pytest.mark.skipif(
    not (ROOT / "pokemon-showdown-md/dist/sim").exists()
    or not (ROOT / "damage-calc-md/calc/dist").exists(),
    reason="needs the built Reg M-D simulator and calculator",
)
EVEN = Spread("serious", (0, 0, 0, 0, 0, 0), 1.0)


@pytest.fixture(scope="module")
def rules():
    calc = DM.Calc(package=ROOT / "damage-calc-md/calc")
    dex = load_dexes(ROOT / "pokemon-showdown")["regmd"]
    yield dex, R.load_moves(ROOT / "pokemon-showdown-md", "champions"), calc
    calc.close()


def sheet(species, ability, *moves, item=""):
    return SheetMon(1, species, item, ability, moves, "")


ME = sheet("garchomp", "roughskin", "protect", "earthquake")
ALLY = sheet("whimsicott", "infiltrator", "protect")
FOE = sheet("incineroar", "blaze", "protect")
FOE2 = sheet("kingambit", "defiant", "protect")


def play(rules, p1, p2, acts, field=None, **state):
    """The boards of a turn; `state` changes the start: p1_0={"hp_fraction": .5}."""
    dex, moves, calc = rules
    sheets = {"p1": p1, "p2": p2}
    sides = {
        r: [dict(mon(m.species), item=m.item) for m in sheets[r]] for r in ("p1", "p2")
    }
    for where, change in state.items():
        role, i = where.split("_")
        sides[role][int(i)].update(change)
    spreads = {(r, i): EVEN for r in sheets for i in range(len(sheets[r]))}
    rv = R.Resolver(dex, moves, calc, sheets, spreads)
    everyone = {r: list(acts.get(r, ())) for r in sheets}
    for r, done in everyone.items():
        for i in range(2):
            if all(a.user != i for a in done):
                done.append(Action(i, "move", move="protect"))
    out = rv.resolve(sides, field or R.Field(), everyone)
    assert sum(o.prob for o in out) == pytest.approx(1)
    return out, rv


def hp(o, rv, role, i):
    return round(o.sides[role][i]["hp_fraction"] * rv.max_hp(role, i))


def test_no_guard_never_misses_and_is_never_missed(rules):
    cannon = sheet("raichu", "noguard", "zapcannon", "protect")
    target = sheet("incineroar", "blaze", "swordsdance", "focusblast")
    acts = {
        "p1": [Action(0, "move", move="zapcannon", target=("foe", 0))],
        "p2": [Action(0, "move", move="swordsdance")],
    }
    out, _ = play(rules, (cannon, ALLY), (target, FOE2), acts)
    assert all(o.sides["p2"][0]["hp_fraction"] < 1 for o in out)
    acts = {
        "p1": [Action(0, "move", move="zapcannon", target=("foe", 1))],
        "p2": [Action(0, "move", move="focusblast", target=("foe", 0))],
    }
    out, _ = play(rules, (cannon, ALLY), (target, FOE2), acts)
    assert all(o.sides["p1"][0]["hp_fraction"] < 1 for o in out)


def test_fake_out_can_only_be_chosen_in_the_first_turn_out(rules):
    dex, _, _ = rules
    team = [sheet("incineroar", "blaze", "fakeout", "knockoff")]
    foes = [mon("garchomp")]
    first = C.options([mon("incineroar")], foes, team, dex)[0]
    later = C.options([dict(mon("incineroar"), moved=True)], foes, team, dex)[0]
    assert {a.move for a in first} == {"fakeout", "knockoff"}
    assert {a.move for a in later} == {"knockoff"}


def test_a_berry_that_weakens_a_hit_is_eaten(rules):
    heatran = sheet("heatran", "flashfire", "protect", "calmmind", item="shucaberry")
    acts = {
        "p1": [Action(0, "move", move="earthquake")],
        "p2": [Action(0, "move", move="calmmind")],
    }
    out, _ = play(rules, (ME, ALLY), (heatran, FOE2), acts)
    assert {o.sides["p2"][0]["item"] for o in out if o.sides["p2"][0]["active"]} == {""}
    # not by a hit it does not weaken
    other = replace(heatran, item="occaberry")
    out, _ = play(rules, (ME, ALLY), (other, FOE2), acts)
    standing = [o for o in out if o.sides["p2"][0]["active"]]
    assert {o.sides["p2"][0]["item"] for o in standing} <= {"occaberry"}


def test_toxic_debris_lays_toxic_spikes(rules):
    glimmora = sheet("glimmora", "toxicdebris", "protect", "calmmind")
    acts = {
        "p1": [Action(0, "move", move="earthquake")],
        "p2": [Action(0, "move", move="calmmind")],
    }
    out, _ = play(rules, (ME, ALLY), (glimmora, FOE2), acts)
    assert all(o.field.sides["p1"] == {"toxicspikes": 1} for o in out)


def test_a_one_hit_knockout_move_can_hit(rules):
    kingambit = sheet("kingambit", "defiant", "guillotine", "protect")
    target = sheet("incineroar", "blaze", "swordsdance", "protect")
    acts = {
        "p1": [Action(0, "move", move="guillotine", target=("foe", 0))],
        "p2": [Action(0, "move", move="swordsdance")],
    }
    out, _ = play(rules, (kingambit, ALLY), (target, FOE2), acts)
    gone = sum(o.prob for o in out if o.sides["p2"][0]["fainted"])
    assert gone == pytest.approx(0.3)
    ghost = sheet("gengar", "cursedbody", "nastyplot", "protect")
    acts["p2"] = [Action(0, "move", move="nastyplot")]
    out, _ = play(rules, (kingambit, ALLY), (ghost, FOE2), acts)
    assert not any(o.sides["p2"][0]["fainted"] for o in out)


def test_hit_points_healed_are_whole_and_rounded_down(rules):
    field = R.Field(terrain="grassyterrain", terrain_left=3)
    ape = sheet("rillaboom", "grassysurge", "protect")
    half = {"hp_fraction": 87 / 175}
    out, rv = play(rules, (ape, ALLY), (FOE, FOE2), {}, field, p1_0=half)
    full, before = rv.max_hp("p1", 0), 87
    assert full == 175  # 10 and 15/16 a turn
    assert {hp(o, rv, "p1", 0) for o in out} == {before + full // 16}


def test_follow_me_draws_a_move_aimed_at_ones_own_partner(rules):
    fan = sheet("clefable", "unaware", "followme", "protect")
    acts = {
        "p1": [Action(0, "move", move="dragonclaw", target=("ally", 1))],
        "p2": [Action(0, "move", move="followme")],
    }
    me = sheet("kingambit", "defiant", "ironhead", "protect")
    acts["p1"] = [Action(0, "move", move="ironhead", target=("ally", 1))]
    out, _ = play(
        rules,
        (me, sheet("incineroar", "blaze", "swordsdance")),
        (fan, FOE2),
        {**acts, "p1": [*acts["p1"], Action(1, "move", move="swordsdance")]},
    )
    assert all(o.sides["p1"][1]["hp_fraction"] == 1 for o in out)
    assert all(o.sides["p2"][0]["hp_fraction"] < 1 for o in out)


def test_a_new_terrain_takes_the_place_of_the_old_one():
    """Showdown prints no end line for the old one."""
    table = load_all(ROOT / "pokemon-showdown")["regmd"]
    log = "\n".join(
        [
            "|player|p1|A|1|",
            "|player|p2|B|2|",
            "|poke|p1|Rillaboom, L50|",
            "|poke|p2|Indeedee-F, L50|",
            "|teampreview",
            "|showteam|p1|Rillaboom|||GrassySurge|Protect||||||50|",
            "|showteam|p2|Indeedee-F|||PsychicSurge|Protect||||||50|",
            "|",
            "|start",
            "|switch|p1a: Rillaboom|Rillaboom, L50|100/100",
            "|switch|p2a: Indeedee|Indeedee-F, L50|100/100",
            "|-fieldstart|move: Psychic Terrain|[from] ability: Psychic Surge",
            "|-fieldstart|move: Grassy Terrain|[from] ability: Grassy Surge",
            "|turn|1",
            "|",
            "|t:|0",
        ]
    )
    game = D.build_game(log, table)
    k = max(i for i, s in enumerate(game.states["p1"]) if s["moment"] == "turn_start")
    field = R.field_from_timers(game.joined["p1"][k], "p1")
    assert (field.terrain, field.terrain_left) == ("grassyterrain", 5)


# ---- the second round ------------------------------------------------------


def one(rules, move, me, target, aim=("foe", 0), **more):
    acts = {"p1": [Action(0, "move", move=move, target=aim)], **more.pop("acts", {})}
    return play(rules, (me, more.pop("ally", ALLY)), (target, FOE2), acts, **more)


SITS = {"p2": [Action(0, "move", move="calmmind")]}


def test_body_press_hits_with_defense(rules):
    def damage(points, boosts):
        dex, moves, calc = rules
        sheets = {"p1": (sheet("registeel", "clearbody", "bodypress"),), "p2": (FOE,)}
        spreads = {("p1", 0): points, ("p2", 0): EVEN}
        rv = R.Resolver(dex, moves, calc, sheets, spreads)
        sides = {
            "p1": [dict(mon("registeel"), boosts=boosts)],
            "p2": [mon("incineroar")],
        }
        out = rv.resolve(
            sides,
            R.Field(),
            {
                "p1": (Action(0, "move", move="bodypress", target=("foe", 0)),),
                "p2": (Action(0, "move", move="splash"),),
            },
        )
        return 1 - sum(o.prob * o.sides["p2"][0]["hp_fraction"] for o in out)

    plain = damage(EVEN, {})
    assert damage(Spread("serious", (0, 32, 0, 0, 0, 0), 1.0), {}) == pytest.approx(
        plain
    )
    assert damage(Spread("serious", (0, 0, 32, 0, 0, 0), 1.0), {}) > 1.1 * plain
    assert damage(EVEN, {"def": 1}) > 1.3 * plain


def test_dire_claw_poisons_paralyses_or_puts_to_sleep(rules):
    me = sheet("sneasler", "unburden", "direclaw", "protect")
    target = sheet("garchomp", "roughskin", "calmmind", "protect")
    out, _ = one(rules, "direclaw", me, target, acts=SITS)
    got = {"": 0.0, "psn": 0.0, "par": 0.0, "slp": 0.0}
    for o in out:
        got[o.sides["p2"][0]["status"]] += o.prob
    assert got == pytest.approx({"": 0.7, "psn": 0.1, "par": 0.1, "slp": 0.1}, abs=0.01)
    assert not any(o.partial for o in out)


def test_knock_off_takes_the_item_but_not_a_mega_stone(rules):
    me = sheet("incineroar", "blaze", "knockoff", "protect")
    for item, left in (("leftovers", ""), ("garchompite", "garchompite")):
        target = sheet("garchomp", "roughskin", "calmmind", "protect", item=item)
        out, _ = one(rules, "knockoff", me, target, acts=SITS)
        standing = [o for o in out if not o.sides["p2"][0]["fainted"]]
        assert {o.sides["p2"][0]["item"] for o in standing} == {left}
    target = sheet("garchomp", "stickyhold", "calmmind", item="leftovers")
    out, _ = one(rules, "knockoff", me, target, acts=SITS)
    assert {o.sides["p2"][0]["item"] for o in out} == {"leftovers"}


def test_a_lum_berry_cures_at_once(rules):
    me = sheet("amoonguss", "effectspore", "spore", "protect")
    target = sheet("incineroar", "blaze", "calmmind", item="lumberry")
    out, _ = one(rules, "spore", me, target, acts=SITS)
    assert all(o.sides["p2"][0]["status"] == "" for o in out)
    assert all(o.sides["p2"][0]["item"] == "" for o in out)


def test_aurora_veil_does_not_start_again_while_it_is_up(rules):
    me = sheet("ninetalesalola", "snowwarning", "auroraveil", item="lightclay")
    field = R.Field(
        weather="snowscape", weather_left=3, sides={"p1": {"auroraveil": 6}, "p2": {}}
    )
    out, _ = one(rules, "auroraveil", me, FOE, aim=None, field=field)
    assert all(o.field.sides["p1"]["auroraveil"] == 5 for o in out)


def test_touching_spiky_shield_hurts(rules):
    me = sheet("rillaboom", "grassysurge", "woodhammer", "protect")
    target = sheet("chesnaught", "bulletproof", "spikyshield")
    acts = {"p2": [Action(0, "move", move="spikyshield")]}
    out, rv = one(rules, "woodhammer", me, target, acts=acts)
    full = rv.max_hp("p1", 0)
    assert {hp(o, rv, "p1", 0) for o in out} == {full - full // 8}


def test_both_wings_touch_rough_skin(rules):
    me = sheet("talonflame", "galewings", "dualwingbeat", "protect")
    target = sheet("garchomp", "roughskin", "calmmind")
    out, rv = one(rules, "dualwingbeat", me, target, acts=SITS)
    full = rv.max_hp("p1", 0)
    assert min(hp(o, rv, "p1", 0) for o in out) == full - 2 * (full // 8)


def test_beat_ups_hits_are_rounded_one_by_one(rules):
    """Each member's hit is a hit of its own, not one of their power together."""
    dex, moves, calc = rules
    me = sheet("incineroar", "blaze", "beatup")
    team = (me, sheet("whimsicott", "infiltrator", "splash"))
    rv = R.Resolver(dex, moves, calc, {"p1": team, "p2": (ME,)}, {})
    sides = {"p1": [mon(m.species) for m in team], "p2": [mon("garchomp")]}
    w = R._World(1.0, sides, R.Field(), set())
    hit = Action(0, "move", move="beatup", target=("foe", 0))
    powers = rv._beat_up_powers(w, "p1", 0)
    assert len(powers) == 2 and powers[0] > powers[1]
    both = rv._damage(w, "p1", hit, ("p2", 0), False, False)["rolls"]
    lone = {
        "p1": [sides["p1"][0], dict(sides["p1"][1], status="brn")],
        "p2": sides["p2"],
    }
    first = rv._damage(
        R._World(1.0, lone, R.Field(), set()), "p1", hit, ("p2", 0), False, False
    )["rolls"]
    assert all(a < b for a, b in zip(first, both))


def test_competitive_answers_each_stat_that_fell_but_not_its_partner(rules):
    me = sheet("incineroar", "intimidate", "partingshot", "protect")
    target = sheet("milotic", "competitive", "calmmind", "protect")
    acts = {"p2": [Action(0, "move", move="splash")]}
    out, _ = one(rules, "partingshot", me, target, acts=acts)
    assert all(o.sides["p2"][0]["boosts"]["spa"] == 3 for o in out)  # -1, then +4
    ally = sheet("kingambit", "defiant", "splash")
    acts = {"p1": [Action(0, "move", move="snarl"), Action(1, "move", move="splash")]}
    me = sheet("incineroar", "blaze", "partingshot")
    acts = {
        "p1": [
            Action(0, "move", move="partingshot", target=("ally", 1)),
            Action(1, "move", move="splash"),
        ]
    }
    out, _ = play(rules, (me, ally), (FOE, FOE2), acts)
    assert all(o.sides["p1"][1]["boosts"] == {"atk": -1, "spa": -1} for o in out)


def test_speed_boost_waits_a_turn(rules):
    bird = sheet("blaziken", "speedboost", "protect")
    p2 = (FOE, FOE2, bird)
    acts = {"p2": [Action(0, "switch", switch_to=2)]}
    out, _ = play(
        rules, (ME, ALLY), p2, acts, p2_2={"active": False, "hp_fraction": 1.0}
    )
    assert all(o.sides["p2"][2]["boosts"] == {} for o in out)


def test_struggle_hurts_its_user(rules):
    acts = {"p2": [Action(i, "move", move="calmmind") for i in (0, 1)]}
    out, rv = one(rules, "struggle", ME, FOE, aim=None, acts=acts)
    full = rv.max_hp("p1", 0)
    assert {hp(o, rv, "p1", 0) for o in out} == {full - int(full / 4 + 0.5)}


def test_a_move_follows_the_place_it_was_aimed_at(rules):
    """The Pokemon aimed at leaves, and comes back in the other place."""
    tiger = sheet("incineroar", "blaze", "uturn", "protect")
    other = sheet("whimsicott", "infiltrator", "protect")
    third = sheet("garchomp", "roughskin", "protect")
    slow = sheet("registeel", "clearbody", "ironhead", "protect")
    acts = {
        "p1": [
            Action(0, "switch", switch_to=2),
            Action(1, "move", move="uturn", target=("foe", 1), switch_to=0),
        ],
        "p2": [Action(0, "move", move="ironhead", target=("foe", 0))],
    }
    out, _ = play(
        rules,
        (other, tiger, third),
        (slow, sheet("kingambit", "defiant", "splash")),
        {**acts, "p2": [*acts["p2"], Action(1, "move", move="splash")]},
        p1_2={"active": False, "hp_fraction": 1.0},
    )
    came_back = [o for o in out if o.sides["p1"][0]["active"]]
    assert came_back and all(o.sides["p1"][2]["hp_fraction"] < 1 for o in came_back)
    assert all(o.sides["p1"][0]["hp_fraction"] == 1 for o in came_back)


def test_magma_storm_keeps_a_pokemon_in(rules):
    dex, _, _ = rules
    team = [
        sheet("incineroar", "blaze", "knockoff"),
        sheet("garchomp", "roughskin", "x"),
    ]
    bench = dict(mon("garchomp"), active=False)

    def kinds(**more):
        ours = [dict(mon("incineroar"), **more), bench]
        return {a.kind for a in C.options(ours, [mon("heatran")], team, dex)[0]}

    assert kinds() == {"move", "switch"}
    assert kinds(bound=8) == {"move"}


HEAD = [
    "|player|p1|A|1|",
    "|player|p2|B|2|",
    "|poke|p1|Sneasler, L50|",
    "|poke|p1|Slowking, L50|",
    "|poke|p2|Garchomp, L50|",
    "|teampreview",
    "|showteam|p1|Sneasler||WhiteHerb|Unburden|Protect||||||50|]"
    "Slowking||Leftovers|Regenerator|SolarBeam||||||50|",
    "|showteam|p2|Garchomp|||RoughSkin|Protect||||||50|",
    "|",
    "|start",
    "|switch|p1a: Sneasler|Sneasler, L50|100/100",
    "|switch|p2a: Garchomp|Garchomp, L50|100/100",
    "|turn|1",
    "|",
]


def read(*lines):
    table = load_all(ROOT / "pokemon-showdown")["regmd"]
    game = D.build_game("\n".join([*HEAD, *lines, "|", "|t:|0"]), table)
    states = [s for s in game.states["p1"] if s["moment"] == "turn_start"]
    return states[-1]["our_pokemon"]


def test_a_flinch_ends_a_run_of_protects():
    protect = ["|move|p1a: Sneasler|Protect|p1a: Sneasler", "|turn|2", "|"]
    assert read(*protect)[0]["protect_streak"] == 1
    flinch = ["|cant|p1a: Sneasler|flinch", "|turn|3"]
    assert read(*protect, *flinch)[0]["protect_streak"] == 0


def test_unburden_ends_when_its_holder_leaves(rules):
    dex, moves, calc = rules
    lost = ["|-enditem|p1a: Sneasler|White Herb", "|turn|2"]
    left = [
        *lost,
        "|",
        "|switch|p1a: Slowking|Slowking, L50|100/100",
        "|turn|3",
        "|",
        "|switch|p1a: Sneasler|Sneasler, L50|100/100",
        "|turn|4",
    ]
    team = (sheet("sneasler", "unburden", "protect", item="whiteherb"),)
    rv = R.Resolver(dex, moves, calc, {"p1": team, "p2": team}, {("p1", 0): EVEN})

    def speed(ours):
        sides = {"p1": [dict(ours[0])], "p2": []}
        return rv._speed(R._World(1.0, sides, R.Field(), set()), "p1", 0)

    assert speed(read(*lost)) == 2 * speed(read(*left))


def test_regenerator_is_not_counted_twice():
    out = [
        "|switch|p1a: Slowking|Slowking, L50|50/100",
        "|turn|2",
        "|",
        "|-heal|p1a: Slowking|83/100|[from] ability: Regenerator|[silent]",
        "|switch|p1a: Sneasler|Sneasler, L50|100/100",
        "|turn|3",
    ]
    assert read(*out)[1]["hp_fraction"] == 0.83


def test_throat_chop_stops_sound_moves(rules):
    dex, _, _ = rules
    me = sheet("incineroar", "blaze", "throatchop", "protect")
    target = sheet("primarina", "liquidvoice", "hypervoice", "calmmind")
    acts = {"p2": [Action(0, "move", move="hypervoice")]}
    slow = {"boosts": {"spe": -6}}
    out, _ = one(rules, "throatchop", me, target, acts=acts, p2_0=slow)
    assert all(o.sides["p1"][1]["hp_fraction"] == 1 for o in out)
    after = out[0].sides["p2"][0]
    listed = C.options([after], [mon("incineroar")], [target], dex)[0]
    assert {a.move for a in listed} == {"calmmind"}
    assert not any(o.partial for o in out)


def test_super_fang_takes_half_of_what_is_left(rules):
    me = sheet("incineroar", "blaze", "superfang", "protect")
    target = sheet("garchomp", "roughskin", "calmmind")
    out, rv = one(
        rules, "superfang", me, target, acts=SITS, p2_0={"hp_fraction": 100 / 183}
    )
    assert rv.max_hp("p2", 0) == 183
    assert {hp(o, rv, "p2", 0) for o in out if o.prob > 0.5} == {50}


def test_a_drain_comes_before_a_rocky_helmet(rules):
    me = sheet("incineroar", "blaze", "drainpunch", "protect")
    target = sheet("garchomp", "infiltrator", "calmmind", item="rockyhelmet")
    out, rv = one(rules, "drainpunch", me, target, acts=SITS)
    full = rv.max_hp("p1", 0)
    assert {hp(o, rv, "p1", 0) for o in out} == {full - full // 6}


def test_knock_off_takes_a_sitrus_berry_before_it_is_eaten(rules):
    me = sheet("incineroar", "blaze", "knockoff", "protect")
    target = sheet("garchomp", "infiltrator", "calmmind", item="sitrusberry")
    out, rv = one(rules, "knockoff", me, target, acts=SITS, p2_0={"hp_fraction": 0.6})
    out = [o for o in out if not o.sides["p2"][0]["fainted"]]
    assert out and all(hp(o, rv, "p2", 0) < 0.6 * rv.max_hp("p2", 0) - 20 for o in out)
    assert {o.sides["p2"][0]["item"] for o in out} == {""}


def test_ice_body_heals_in_snow(rules):
    ice = sheet("regice", "icebody", "protect")
    field = R.Field(weather="snowscape", weather_left=3)
    out, rv = play(
        rules, (ice, ALLY), (FOE, FOE2), {}, field, p1_0={"hp_fraction": 0.5}
    )
    full = rv.max_hp("p1", 0)
    assert {hp(o, rv, "p1", 0) for o in out} == {round(0.5 * full) + full // 16}


# ---- the third round -------------------------------------------------------


def test_the_weather_of_the_slower_mega_stays(rules):
    dex, _, _ = rules
    char = sheet("charizard", "blaze", "protect", item="charizarditey")
    lass = sheet("froslass", "snowcloak", "protect", item="froslassite")
    for me, foe in ((char, lass), (lass, char)):
        acts = {
            "p1": [Action(0, "move", move="protect", mega=True)],
            "p2": [Action(0, "move", move="protect", mega=True)],
        }
        out, _ = play(rules, (me, ALLY), (foe, FOE2), acts)
        assert {o.field.weather for o in out} == {"sunnyday"}  # 100 against 110
        slow = R.Field(trickroom=3)
        out, _ = play(rules, (me, ALLY), (foe, FOE2), acts, slow)
        assert {o.field.weather for o in out} == {"snowscape"}


def test_flower_veil_keeps_drops_and_status_off_a_grass_partner(rules):
    floette = sheet("floetteeternal", "flowerveil", "protect")
    ape = sheet("rillaboom", "grassysurge", "calmmind")
    cat = sheet("incineroar", "intimidate", "protect")
    acts = {
        "p1": [Action(0, "switch", switch_to=2)],
        "p2": [Action(i, "move", move="protect") for i in (0, 1)],
    }
    out, _ = play(
        rules,
        (ME, ALLY, cat),
        (floette, ape),
        acts,
        p1_2={"active": False, "hp_fraction": 1.0},
    )
    assert all(o.sides["p2"][0]["boosts"] == {"atk": -1} for o in out)
    assert all(o.sides["p2"][1]["boosts"] == {} for o in out)


def test_a_fake_out_held_by_encore_is_struggle(rules):
    dex, _, _ = rules
    team = [sheet("incineroar", "blaze", "fakeout", "knockoff")]
    held = dict(mon("incineroar"), moved=True, last_move="fakeout", encore="fakeout")
    acts = C.options([held], [mon("garchomp")], team, dex)[0]
    assert {a.move for a in acts} == {"struggle"}
    acts = {
        "p1": [Action(0, "move", move="struggle")],
        "p2": [Action(i, "move", move="splash") for i in (0, 1)],
    }
    out, rv = play(rules, (team[0], ALLY), (FOE, FOE2), acts, p1_0=held)
    assert all(o.sides["p1"][0]["hp_fraction"] < 1 for o in out)


def test_mirror_coat_gives_back_twice_a_special_hit(rules):
    me = sheet("regice", "clearbody", "mirrorcoat", "protect")
    for move, back in (("moonblast", True), ("earthquake", False)):
        foe = sheet("garchomp", "infiltrator", move)
        acts = {
            "p1": [Action(0, "move", move="mirrorcoat")],
            "p2": [Action(0, "move", move=move, target=("foe", 0))],
        }
        out, rv = play(rules, (me, ALLY), (foe, FOE2), acts)
        for o in out:
            took = rv.max_hp("p1", 0) - hp(o, rv, "p1", 0)
            gave = rv.max_hp("p2", 0) - hp(o, rv, "p2", 0)
            assert gave == (min(2 * took, rv.max_hp("p2", 0)) if back else 0)


def test_feint_opens_the_way(rules):
    me = sheet("garchomp", "roughskin", "earthquake")
    ally = sheet("incineroar", "blaze", "feint")
    acts = {
        "p1": [
            Action(0, "move", move="earthquake"),
            Action(1, "move", move="feint", target=("foe", 0)),
        ]
    }
    out, _ = play(rules, (me, ally), (FOE, FOE2), acts)
    # Feint alone takes little; Earthquake after it knocks a Fire type about
    assert all(o.sides["p2"][0]["hp_fraction"] < 0.7 for o in out)


def test_a_protect_after_wide_guard_may_fail(rules):
    guard = ["|move|p1a: Sneasler|Wide Guard|p1a: Sneasler", "|turn|2"]
    assert read(*guard)[0]["protect_streak"] == 1
    me = sheet("garchomp", "roughskin", "wideguard")
    out, _ = play(
        rules,
        (me, ALLY),
        (FOE, FOE2),
        {"p1": [Action(0, "move", move="wideguard")]},
        p1_0={"protect_streak": 2},
    )
    assert all(o.sides["p1"][0]["protect_streak"] == 3 for o in out)


def test_poison_that_gets_worse_counts_in_whole_sixteenths(rules):
    full = 175  # 10 and 15/16
    out, rv = play(
        rules,
        (sheet("rillaboom", "grassysurge", "protect"), ALLY),
        (FOE, FOE2),
        {},
        p1_0={"status": "tox", "tox_n": 2},
    )
    assert rv.max_hp("p1", 0) == full
    assert {hp(o, rv, "p1", 0) for o in out} == {full - 3 * 10}


# ---- the fourth round, from real teams -------------------------------------


def test_expanding_force_hits_both_on_psychic_terrain(rules):
    me = sheet("gardevoir", "trace", "expandingforce")
    acts = {"p1": [Action(0, "move", move="expandingforce", target=("foe", 0))]}
    acts["p2"] = [Action(i, "move", move="splash") for i in (0, 1)]
    foes = (sheet("garchomp", "infiltrator"), sheet("corviknight", "pressure"))
    out, _ = play(rules, (me, ALLY), foes, acts)
    assert all(o.sides["p2"][1]["hp_fraction"] == 1 for o in out)
    psychic = R.Field(terrain="psychicterrain", terrain_left=4)
    out, _ = play(rules, (me, ALLY), foes, acts, psychic)
    assert all(o.sides["p2"][1]["hp_fraction"] < 1 for o in out)


def test_stomping_tantrum_after_a_failed_move(rules):
    missed = ["|move|p1a: Sneasler|Dire Claw|p2a: X|[miss]", "|-miss|p1a: Sneasler|p2a"]
    assert read(*missed, "|upkeep", "|turn|2")[0]["failed"] == 1
    hit = ["|move|p1a: Sneasler|Dire Claw|p2a: X", "|-damage|p2a: X|50/100"]
    assert "failed" not in read(*hit, "|upkeep", "|turn|2")[0]
    flinched = ["|cant|p1a: Sneasler|flinch", "|upkeep", "|turn|2"]
    assert read(*flinched)[0]["failed"] == 1
    assert "failed" not in read(*flinched, "|upkeep", "|turn|3")[0]
    me = sheet("garchomp", "infiltrator", "stompingtantrum")
    foe = sheet("snorlax", "gluttony")
    acts = {
        "p1": [Action(0, "move", move="stompingtantrum", target=("foe", 0))],
        "p2": [Action(i, "move", move="splash") for i in (0, 1)],
    }
    lost = []
    for state in ({}, {"failed": 1}):
        out, rv = play(rules, (me, ALLY), (foe, FOE2), acts, p1_0=state)
        full = rv.max_hp("p2", 0)
        lost.append(sum(o.prob * (full - hp(o, rv, "p2", 0)) for o in out))
    assert lost[1] == pytest.approx(2 * lost[0], rel=0.05)


def test_mirror_armor_sends_a_drop_back(rules):
    bird = sheet("corviknight", "mirrorarmor")
    acts = {
        "p1": [Action(0, "move", move="partingshot", target=("foe", 0))],
        "p2": [Action(i, "move", move="splash") for i in (0, 1)],
    }
    me = sheet("incineroar", "blaze", "partingshot")
    out, _ = play(rules, (me, ALLY), (bird, FOE2), acts)
    assert all(o.sides["p2"][0]["boosts"] == {} for o in out)
    assert all(o.sides["p1"][0]["boosts"] == {"atk": -1, "spa": -1} for o in out)


def test_forms_are_read_and_change(rules):
    dex, _, _ = rules
    blade = read("|-formechange|p1a: Sneasler|Aegislash-Blade|", "|turn|2")
    assert blade[0]["form"] == "aegislashblade"
    back = read(
        "|-formechange|p1a: Sneasler|Aegislash-Blade|",
        "|-formechange|p1a: Sneasler|Aegislash|",
        "|turn|2",
    )
    assert "form" not in back[0]
    me = sheet("aegislash", "stancechange", "shadowsneak", "kingsshield")
    calm = {"p2": [Action(i, "move", move="splash") for i in (0, 1)]}
    strike = {"p1": [Action(0, "move", move="shadowsneak", target=("foe", 0))], **calm}
    out, _ = play(rules, (me, ALLY), (FOE, FOE2), strike)
    assert all(o.sides["p1"][0]["form"] == "aegislashblade" for o in out)
    shield = {"p1": [Action(0, "move", move="kingsshield")], **calm}
    out, _ = play(
        rules, (me, ALLY), (FOE, FOE2), shield, p1_0={"form": "aegislashblade"}
    )
    assert all(not o.sides["p1"][0].get("form") for o in out)
    fish = sheet("palafin", "zerotohero", "jetpunch")
    leave = {"p1": [Action(0, "switch", switch_to=2)], **calm}
    out, _ = play(
        rules,
        (fish, ALLY, ME),
        (FOE, FOE2),
        leave,
        p1_2={"active": False, "hp_fraction": 1.0},
    )
    assert all(o.sides["p1"][0]["form"] == "palafinhero" for o in out)


def test_disguise_takes_one_hit(rules):
    ghost = sheet("mimikyu", "disguise")
    acts = {
        "p1": [Action(0, "move", move="shadowclaw", target=("foe", 0))],
        "p2": [Action(i, "move", move="splash") for i in (0, 1)],
    }
    out, rv = play(rules, (ME, ALLY), (ghost, FOE2), acts)
    full = rv.max_hp("p2", 0)
    assert {hp(o, rv, "p2", 0) for o in out} == {full - full // 8}
    out, _ = play(
        rules, (ME, ALLY), (ghost, FOE2), acts, p2_0={"form": "mimikyubusted"}
    )
    assert all(hp(o, rv, "p2", 0) < full - full // 8 for o in out)


def test_a_focus_sash_stops_one_hit_not_two(rules):
    frail = sheet("weavile", "pressure", item="focussash")
    me = sheet("aerodactyl", "pressure", "stoneedge", "dualwingbeat")
    for move, stands in (("stoneedge", True), ("dualwingbeat", False)):
        acts = {
            "p1": [Action(0, "move", move=move, target=("foe", 0))],
            "p2": [Action(i, "move", move="splash") for i in (0, 1)],
        }
        start = {"boosts": {"atk": 6}}
        out, _ = play(rules, (me, ALLY), (frail, FOE2), acts, p1_0=start)
        hit = [o.sides["p2"][0] for o in out if o.sides["p2"][0]["hp_fraction"] < 1]
        assert {m["fainted"] for m in hit} == {not stands}


def test_every_hit_of_triple_axel_can_miss(rules):
    me = sheet("weavile", "pressure", "tripleaxel")
    acts = {
        "p1": [Action(0, "move", move="tripleaxel", target=("foe", 0))],
        "p2": [Action(i, "move", move="splash") for i in (0, 1)],
    }
    foe = sheet("snorlax", "gluttony")
    out, rv = play(rules, (me, ALLY), (foe, FOE2), acts)
    full = rv.max_hp("p2", 0)
    untouched = sum(o.prob for o in out if hp(o, rv, "p2", 0) == full)
    assert untouched == pytest.approx(0.1)
    least = min(full - hp(o, rv, "p2", 0) for o in out if hp(o, rv, "p2", 0) < full)
    most = max(full - hp(o, rv, "p2", 0) for o in out)
    assert most > 4 * least  # one hit of 20 power against 20 + 40 + 60


def test_powers_that_follow_from_the_board(rules):
    from wpa.spreads import damage_request

    dex, _, calc = rules

    def ask(user, move, **state):
        foe = sheet("snorlax", "gluttony")
        st = {"hp": 1.0, "boosts": {}, "item": "", **state}
        at = {"hp": 1.0, "boosts": {}, "item": ""}
        req = damage_request(user, st, EVEN, foe, at, EVEN, move, dex)
        return calc.run([req])[0]["rolls"][0]

    rat = sheet("zangoose", "toxicboost", "facade")
    assert ask(rat, "closecombat", status="tox") > 1.8 * ask(rat, "closecombat")
    bird = sheet("corviknight", "pressure", "powertrip")
    raised = {"atk": 0, "def": 3, "spd": 2}
    assert ask(bird, "powertrip", boosts=raised) > 5 * ask(bird, "powertrip")


def test_terrain_and_weather_that_moves_and_abilities_take_away(rules):
    psychic = R.Field(terrain="psychicterrain", terrain_left=4)
    me = sheet("garchomp", "infiltrator", "icespinner", "steelroller")
    calm = {"p2": [Action(i, "move", move="splash") for i in (0, 1)]}
    for move in ("icespinner", "steelroller"):
        hit = {"p1": [Action(0, "move", move=move, target=("foe", 0))], **calm}
        out, _ = play(rules, (me, ALLY), (FOE2, FOE), hit, psychic)
        assert {o.field.terrain for o in out} == {""}
    out, rv = play(rules, (me, ALLY), (FOE2, FOE), hit)  # Steel Roller, no terrain
    assert all(o.sides["p2"][0]["hp_fraction"] == 1 for o in out)
    snow = R.Field(weather="snowscape", weather_left=4)
    storm = sheet("froslass", "snowcloak", "blizzard")
    acts = {"p1": [Action(0, "move", move="blizzard")], **calm}
    for ability, misses in (("pressure", 0.0), ("cloudnine", 0.3)):
        foe = sheet("altaria", ability)
        out, _ = play(rules, (storm, ALLY), (FOE, foe), acts, snow)
        safe = sum(o.prob for o in out if o.sides["p2"][1]["hp_fraction"] == 1)
        assert safe == pytest.approx(misses)


def test_moves_that_fail_or_spare(rules):
    calm = {"p2": [Action(i, "move", move="splash") for i in (0, 1)]}
    # Upper Hand: only against a priority move
    me = sheet("lopunny", "limber", "upperhand")
    for reply, works in (("suckerpunch", True), ("knockoff", False)):
        acts = {
            "p1": [Action(0, "move", move="upperhand", target=("foe", 0))],
            "p2": [Action(0, "move", move=reply, target=("foe", 0)), calm["p2"][1]],
        }
        out, _ = play(rules, (me, ALLY), (FOE2, FOE), acts)
        assert all((o.sides["p2"][0]["hp_fraction"] < 1) == works for o in out)
    # Roar does not move Good as Gold
    gold = sheet("gholdengo", "goodasgold")
    roar = {"p1": [Action(0, "move", move="roar", target=("foe", 0))], **calm}
    out, _ = play(
        rules,
        (sheet("hippowdon", "sandforce", "roar"), ALLY),
        (gold, FOE2, FOE),
        roar,
        p2_2={"active": False, "hp_fraction": 1.0},
    )
    assert all(o.sides["p2"][0]["active"] for o in out)
    # Roost at full hit points fails: it keeps its Flying type
    bird = sheet("corviknight", "pressure", "roost")
    acts = {
        "p1": [Action(0, "move", move="roost")],
        "p2": [Action(0, "move", move="earthquake"), Action(1, "move", move="splash")],
    }
    slow = {"boosts": {"spe": -6}}
    out, _ = play(rules, (bird, ALLY), (ME, FOE2), acts, p2_0=slow)
    assert all(o.sides["p1"][0]["hp_fraction"] == 1 for o in out)


def test_what_a_move_costs_its_user(rules):
    calm = {"p2": [Action(i, "move", move="protect") for i in (0, 1)]}
    metal = sheet("metagross", "clearbody", "steelbeam")
    acts = {"p1": [Action(0, "move", move="steelbeam", target=("foe", 0))], **calm}
    out, rv = play(rules, (metal, ALLY), (FOE, FOE2), acts)
    full = rv.max_hp("p1", 0)
    assert {hp(o, rv, "p1", 0) for o in out} == {full - round(full / 2)}
    dragon = sheet("kommoo", "overcoat", "clangingscales")
    acts = {"p1": [Action(0, "move", move="clangingscales")], **calm}
    out, _ = play(rules, (dragon, ALLY), (FOE, FOE2), acts)
    assert all(o.sides["p1"][0]["boosts"] == {} for o in out)  # both protected
    acts["p2"] = [Action(0, "move", move="splash"), calm["p2"][1]]
    out, _ = play(rules, (dragon, ALLY), (FOE, FOE2), acts)
    assert all(o.sides["p1"][0]["boosts"] == {"def": -1} for o in out)


def test_rest_with_a_berry_wakes_at_once(rules):
    fish = sheet("dondozo", "unaware", "rest", item="chestoberry")
    acts = {"p1": [Action(0, "move", move="rest")]}
    out, _ = play(rules, (fish, ALLY), (FOE, FOE2), acts, p1_0={"hp_fraction": 0.4})
    for o in out:
        me = o.sides["p1"][0]
        assert (me["status"], me["item"], me["hp_fraction"]) == ("", "", 1.0)


def test_poison_heal_heals(rules):
    crab = sheet("gliscor", "poisonheal", "protect")
    out, rv = play(
        rules,
        (crab, ALLY),
        (FOE, FOE2),
        {},
        p1_0={"status": "tox", "tox_n": 3, "hp_fraction": 0.5},
    )
    full = rv.max_hp("p1", 0)
    assert {hp(o, rv, "p1", 0) for o in out} == {round(full / 2) + full // 8}


def test_choices_that_showdown_refuses(rules):
    dex, _, _ = rules
    me = [sheet("snorlax", "gluttony", "curse", "protect", "trickroom")]
    foe = [sheet("gengar", "cursedbody", "imprison", "trickroom")]
    ours, theirs = [mon("snorlax")], [dict(mon("gengar"), imprison=1)]
    acts = C.options(ours, theirs, me, dex, None, foe)[0]
    assert {a.move for a in acts} == {"curse", "protect"}
    assert all(a.target is None for a in acts if a.move == "curse")
    # a Mega Gengar traps, whatever ability it showed before
    shown = dict(mon("gengar"), mega=True, rev_ability="cursedbody", item="gengarite")
    bench = dict(mon("incineroar"), active=False)
    team = [*me, sheet("incineroar", "blaze", "protect")]
    acts = C.options([mon("snorlax"), bench], [shown], team, dex)[0]
    assert all(a.kind != "switch" for a in acts)


# ---- the fifth round: what the engine had never named ----------------------

CALM = {"p2": [Action(i, "move", move="splash") for i in (0, 1)]}
CALM_P1 = {"p1": CALM["p2"]}


def test_trace_takes_either_foes_ability(rules):
    gard = sheet("gardevoir", "trace", "protect")
    rain, sun = sheet("pelipper", "drizzle"), sheet("torkoal", "drought")
    acts = {"p1": [Action(0, "switch", switch_to=2)], **CALM}
    out, _ = play(
        rules,
        (ME, ALLY, gard),
        (rain, sun),
        acts,
        p1_2={"active": False, "hp_fraction": 1.0},
    )
    chance = {}
    for o in out:
        key = (o.sides["p1"][2]["ability"], o.field.weather)
        chance[key] = chance.get(key, 0) + o.prob
    assert chance == {
        ("drizzle", "raindance"): pytest.approx(0.5),
        ("drought", "sunnyday"): pytest.approx(0.5),
    }
    seen = read(
        "|-ability|p1a: Sneasler|Drizzle|Trace|[from] ability: Trace|[of] p2a: Incin",
        "|turn|2",
    )
    assert seen[0]["ability"] == "drizzle"


def test_synchronize_gives_the_status_back(rules):
    me = sheet("incineroar", "blaze", "thunderwave")
    foe = sheet("umbreon", "synchronize")
    acts = {"p1": [Action(0, "move", move="thunderwave", target=("foe", 0))], **CALM}
    out, _ = play(rules, (me, ALLY), (foe, FOE2), acts)
    for o in out:
        assert o.sides["p1"][0]["status"] == o.sides["p2"][0]["status"]
    assert any(o.sides["p1"][0]["status"] == "par" for o in out)


def test_snow_cloak_dodges_in_snow(rules):
    foe = sheet("froslass", "snowcloak")
    acts = {"p1": [Action(0, "move", move="flashcannon", target=("foe", 0))], **CALM}
    me = sheet("metagross", "clearbody", "flashcannon")
    for weather, missed in (("", 0), ("snowscape", 0.2)):
        fld = R.Field(weather=weather, weather_left=4 if weather else 0)
        out, _ = play(rules, (me, ALLY), (foe, FOE2), acts, fld)
        safe = sum(o.prob for o in out if o.sides["p2"][0]["hp_fraction"] == 1)
        assert safe == pytest.approx(missed)


def test_electro_ball_goes_by_both_speeds(rules):
    me = sheet("raichu", "lightningrod", "electroball")
    slow, fast = sheet("snorlax", "gluttony"), sheet("snorlax", "gluttony")
    acts = {"p1": [Action(0, "move", move="electroball", target=("foe", 0))], **CALM}
    lost = []
    for tail in ({}, {"tailwind": 3}):
        fld = R.Field(sides={"p1": {}, "p2": dict(tail)})
        out, rv = play(rules, (me, ALLY), (slow, fast), acts, fld)
        lost.append(max(rv.max_hp("p2", 0) - hp(o, rv, "p2", 0) for o in out))
    assert lost[0] > 1.2 * lost[1]  # 80 power, then 60


def test_a_nature_that_changes_both_stats_a_move_uses(rules):
    from wpa.spreads import damage_request

    dex, _, _ = rules
    foe, me = sheet("snorlax", "gluttony"), sheet("umbreon", "innerfocus", "foulplay")
    st = {"hp": 1.0, "boosts": {}, "item": ""}
    bold = Spread("bold", (0, 0, 0, 0, 0, 0), 1.0)
    req = damage_request(me, st, EVEN, foe, st, bold, "foulplay", dex)
    assert req["defender"]["nature"] == "bold"  # Defense up and Attack down


def test_small_rules_of_rarer_abilities(rules):
    # Costar takes its ally's stat changes
    bird = sheet("flamigo", "costar", item="whiteherb")
    acts = {"p1": [Action(0, "switch", switch_to=2)], **CALM}
    out, _ = play(
        rules,
        (ME, ALLY, bird),
        (FOE, FOE2),
        acts,
        p1_1={"boosts": {"spa": 2, "def": -1}},
        p1_2={"active": False, "hp_fraction": 1.0},
    )
    assert all(o.sides["p1"][2]["boosts"] == {"spa": 2} for o in out)
    assert all(o.sides["p1"][2]["item"] == "" for o in out)
    # Natural Cure leaves its status behind
    bell = sheet("altaria", "naturalcure")
    away = {"active": False, "hp_fraction": 1.0}
    out, _ = play(
        rules, (bell, ALLY, ME), (FOE, FOE2), acts, p1_0={"status": "par"}, p1_2=away
    )
    assert all(o.sides["p1"][0]["status"] == "" for o in out)
    # Damp: nothing explodes
    boom = {"p1": [Action(0, "move", move="explosion")], **CALM}
    bomb = sheet("metagross", "clearbody", "explosion")
    frog = sheet("politoed", "damp")
    out, _ = play(rules, (bomb, ALLY), (frog, FOE2), boom)
    assert all(not o.sides["p1"][0]["fainted"] for o in out)


def test_clangorous_soul_costs_a_third(rules):
    dragon = sheet("kommoo", "overcoat", "clangoroussoul")
    acts = {"p1": [Action(0, "move", move="clangoroussoul")]}
    out, rv = play(rules, (dragon, ALLY), (FOE, FOE2), acts)
    full = rv.max_hp("p1", 0)
    for o in out:
        assert hp(o, rv, "p1", 0) == full - full * 33 // 100
        assert o.sides["p1"][0]["boosts"] == dict.fromkeys(
            ("atk", "def", "spa", "spd", "spe"), 1
        )


def test_armor_tail_stopping_a_move_is_not_its_holders_turn():
    lines = [
        "|move|p1a: Sneasler|Protect|p1a: Sneasler",
        "|cant|p1a: Sneasler|ability: Armor Tail|Fake Out|[of] p2a: Incin",
        "|upkeep",
        "|turn|2",
    ]
    assert read(*lines)[0]["protect_streak"] == 1


def test_moves_with_no_uses_left_are_not_offered(rules):
    dex, _, _ = rules
    team = [sheet("ditto", "imposter", "transform", item="choicescarf")]
    copied = dict(
        mon("ditto"),
        transform=[0, 0],
        moves=["protect", "closecombat"],
        item="choicescarf",
        last_move="protect",
        pp_used={"protect": 4},
    )
    foes = [mon("sneasler")]
    acts = C.options([copied], foes, team, dex)[0]
    assert {a.move for a in acts} == {"protect"}
    spent = dict(copied, pp_used={"protect": 5})
    assert {a.move for a in C.options([spent], foes, team, dex)[0]} == {"struggle"}
    hammer = [sheet("tinkaton", "owntempo", "gigatonhammer", "protect")]
    again = dict(mon("tinkaton"), last_move="gigatonhammer", moved=True)
    acts = C.options([again], foes, hammer, dex)[0]
    assert {a.move for a in acts} == {"protect"}


# ---- the sixth round -------------------------------------------------------


def test_good_as_gold_refuses_an_allys_help(rules):
    gold = sheet("gholdengo", "goodasgold", "makeitrain")
    lost = []
    for ability in ("goodasgold", "pressure"):
        me = sheet("gholdengo", ability, "makeitrain")
        acts = {
            "p1": [
                Action(0, "move", move="makeitrain"),
                Action(1, "move", move="helpinghand"),
            ],
            **CALM,
        }
        foe = sheet("snorlax", "gluttony")
        out, rv = play(rules, (me, ALLY), (foe, FOE2), acts)
        lost.append(max(rv.max_hp("p2", 0) - hp(o, rv, "p2", 0) for o in out))
    assert lost[1] > 1.4 * lost[0]
    lift = {"p1": [Action(1, "move", move="coaching", target=("ally", 0))], **CALM}
    lift["p1"].append(Action(0, "move", move="makeitrain"))
    out, _ = play(rules, (gold, ALLY), (FOE, FOE2), lift)
    assert all("atk" not in o.sides["p1"][0]["boosts"] for o in out)


def test_unnerve_keeps_a_berry_in_the_bag(rules):
    eater = sheet("incineroar", "blaze", item="sitrusberry")
    acts = {"p1": [Action(0, "move", move="earthquake")], **CALM}
    for ability, eaten in (("roughskin", True), ("unnerve", False)):
        me = sheet("garchomp", ability, "earthquake")
        out, _ = play(rules, (me, ALLY), (eater, FOE2), acts, p2_0={"hp_fraction": 0.9})
        alive = [o.sides["p2"][0] for o in out if not o.sides["p2"][0]["fainted"]]
        assert alive and all((m["item"] == "") == eaten for m in alive)


def test_a_berry_got_by_trick_is_eaten(rules):
    me = sheet("gardevoir", "synchronize", "trick", item="choicescarf")
    foe = sheet("incineroar", "blaze", item="sitrusberry")
    acts = {"p1": [Action(0, "move", move="trick", target=("foe", 0))], **CALM}
    out, rv = play(rules, (me, ALLY), (foe, FOE2), acts, p1_0={"hp_fraction": 0.4})
    full = rv.max_hp("p1", 0)
    for o in out:
        assert o.sides["p1"][0]["item"] == ""
        assert hp(o, rv, "p1", 0) == round(0.4 * full) + full // 4


def test_armor_tail_does_not_stop_its_own_side(rules):
    tail = sheet("farigiraf", "armortail")
    hitter = sheet("incineroar", "blaze", "fakeout")
    own = {"p1": [Action(1, "move", move="fakeout", target=("ally", 0))], **CALM}
    own["p1"].append(Action(0, "move", move="splash"))
    out, _ = play(rules, (tail, hitter), (FOE, FOE2), own)
    assert all(o.sides["p1"][0]["hp_fraction"] < 1 for o in out)


def test_a_speed_tie_that_comes_up_in_the_turn_is_drawn(rules):
    """After each move the rest are sorted again: those as fast as each other then
    go in either order."""
    wind = sheet("whimsicott", "prankster", "tailwind")
    slow = sheet("torkoal", "shellarmor", "bodypress")
    acts = {
        "p1": [
            Action(0, "move", move="tailwind"),
            Action(1, "move", move="bodypress", target=("foe", 0)),
        ],
        "p2": [Action(0, "move", move="splash"), Action(1, "move", move="splash")],
    }
    out, rv = play(rules, (wind, slow), (FOE, FOE2), acts)
    w = R._World(
        1.0,
        {r: [dict(m) for m in out[0].sides[r]] for r in ("p1", "p2")},
        R.Field(),
        set(),
    )
    tail = (("p1", acts["p1"][1]), ("p2", acts["p2"][1]))
    rv._speed = lambda _w, r, i, _s=None: 50.0
    assert set(rv._ties(w, tail)) == {tail, tail[::-1]}
    rv._speed = lambda _w, r, i, _s=None: {"p1": 50.0, "p2": 51.0}[r]
    assert rv._ties(w, tail) == [tail]


def test_tatsugiri_goes_inside_before_it_can_mega_evolve(rules):
    fish = sheet("dondozo", "unaware", "wavecrash")
    sushi = sheet("tatsugiri", "commander", "muddywater", item="tatsugirinite")
    acts = {
        "p1": [
            Action(0, "switch", switch_to=2),
            Action(1, "move", move="muddywater", mega=True),
        ],
        **CALM,
    }
    away = {"active": False, "hp_fraction": 1.0}
    out, _ = play(rules, (ME, sushi, fish), (FOE, FOE2), acts, p1_2=away)
    assert all(o.sides["p1"][1]["commanding"] for o in out)
    assert all(not o.sides["p1"][1]["mega"] for o in out)


# ---- the seventh round -----------------------------------------------------


def test_dragon_darts_hits_each_foe_once(rules):
    me = sheet("dragapult", "clearbody", "dragondarts")
    wall, other = sheet("snorlax", "gluttony"), sheet("snorlax", "gluttony", "protect")
    darts = Action(0, "move", move="dragondarts", target=("foe", 0))

    def lost(acts):
        out, rv = play(rules, (me, ALLY), (wall, other), {"p1": [darts], **acts})
        full = rv.max_hp("p2", 0)
        return [sum(o.prob * (full - hp(o, rv, "p2", i)) for o in out) for i in (0, 1)]

    left, right = lost(CALM)
    assert left == pytest.approx(right, rel=0.01) and left > 0
    guard = [Action(0, "move", move="splash"), Action(1, "move", move="protect")]
    both = lost({"p2": guard})  # the other protects itself: both hit the first
    assert both[1] == 0 and both[0] == pytest.approx(2 * left, rel=0.05)


def test_a_fire_move_thaws(rules):
    me = sheet("incineroar", "blaze", "flamethrower", "darkestlariat")
    ice = {"status": "frz", "frz_n": 0}
    foe = sheet("snorlax", "gluttony", "splash")
    for move, thaws in (("flamethrower", True), ("darkestlariat", False)):
        acts = {
            "p1": [Action(0, "move", move=move, target=("foe", 0))],
            "p2": [Action(0, "move", move="splash"), CALM["p2"][1]],
        }
        out, _ = play(rules, (me, ALLY), (foe, FOE2), acts, p2_0=ice)
        frozen = sum(o.prob for o in out if o.sides["p2"][0]["status"] == "frz")
        assert frozen == pytest.approx(0 if thaws else 0.75)


def test_intimidate_stops_at_a_substitute(rules):
    cat = sheet("incineroar", "intimidate")
    away = {"active": False, "hp_fraction": 1.0}
    acts = {"p1": [Action(0, "switch", switch_to=2)], **CALM}
    out, _ = play(
        rules, (ME, ALLY, cat), (FOE, FOE), acts, p1_2=away, p2_0={"sub_up": "full"}
    )
    assert all(o.sides["p2"][0]["boosts"] == {} for o in out)
    assert all(o.sides["p2"][1]["boosts"] == {"atk": -1} for o in out)


def test_a_pokemon_brought_back_is_not_fainted():
    lines = ["|-damage|p1a: Sneasler|0 fnt", "|faint|p1a: Sneasler"]
    assert read(*lines, "|turn|2")[0]["fainted"]
    back = read(*lines, "|-heal|p1: Sneasler|50/100|[silent]", "|turn|2")[0]
    assert not back["fainted"] and back["hp_fraction"] == 0.5


# ---- the last rounds -------------------------------------------------------


def test_only_a_pokemon_on_the_ground_is_kept_awake_by_electric_terrain(rules):
    fld = R.Field(terrain="electricterrain", terrain_left=4)
    me = sheet("amoonguss", "effectspore", "spore")
    acts = {"p1": [Action(0, "move", move="spore", target=("foe", 0))], **CALM}
    bird, cat = sheet("staraptor", "intimidate"), sheet("incineroar", "blaze")
    for foe, sleeps in ((bird, True), (cat, False)):
        out, _ = play(rules, (me, ALLY), (foe, FOE2), acts, fld)
        assert all((o.sides["p2"][0]["status"] == "slp") == sleeps for o in out)


def test_mega_heatran_keeps_the_fire_it_took_in(rules):
    tran = sheet("heatran", "flashfire", "heatwave", item="heatranite")
    acts = {"p1": [Action(0, "move", move="heatwave", mega=True)], **CALM}
    lost = []
    for state in ({}, {"flashfire": 1}):
        foe = sheet("snorlax", "gluttony")
        out, rv = play(rules, (tran, ALLY), (foe, FOE), acts, p1_0=state)
        lost.append(max(rv.max_hp("p2", 0) - hp(o, rv, "p2", 0) for o in out))
    assert lost[1] > 1.4 * lost[0]


def test_unseen_fist_reaches_through_protect(rules):
    me = sheet("golurk", "ironfist", "drainpunch", item="golurkite")
    foe = sheet("snorlax", "gluttony", "protect")
    hits = []
    for mega in (False, True):
        acts = {
            "p1": [Action(0, "move", move="drainpunch", target=("foe", 0), mega=mega)],
            "p2": [Action(0, "move", move="protect"), CALM["p2"][1]],
        }
        out, rv = play(rules, (me, ALLY), (foe, FOE2), acts)
        hits.append(min(hp(o, rv, "p2", 0) for o in out) / rv.max_hp("p2", 0))
    assert hits[0] == 1 and 0.6 < hits[1] < 1


def test_expanding_force_at_one_foe_is_not_weakened(rules):
    psychic = R.Field(terrain="psychicterrain", terrain_left=4)
    me = sheet("armarouge", "weakarmor", "expandingforce")
    acts = {"p1": [Action(0, "move", move="expandingforce", target=("foe", 0))]}
    wall = sheet("snorlax", "gluttony")
    most = []
    for gone in (False, True):
        state = {"p2_1": {"fainted": True, "active": False, "hp_fraction": 0.0}}
        them = [Action(0, "move", move="splash")]
        if not gone:
            state, them = {}, CALM["p2"]
        dex, moves, calc = rules
        sheets = {"p1": (me, ALLY), "p2": (wall, FOE)}
        sides = {
            r: [dict(mon(m.species), item=m.item) for m in sheets[r]] for r in sheets
        }
        sides["p2"][1].update(state.get("p2_1", {}))
        spreads = {(r, i): EVEN for r in sheets for i in (0, 1)}
        rv = R.Resolver(dex, moves, calc, sheets, spreads)
        ours = [*acts["p1"], Action(1, "move", move="protect")]
        out = rv.resolve(sides, psychic, {"p1": ours, "p2": them})
        most.append(max(rv.max_hp("p2", 0) - hp(o, rv, "p2", 0) for o in out))
    assert most[1] == pytest.approx(most[0] / 0.75, rel=0.03)


def test_moves_that_come_to_nothing(rules):
    # Parting Shot at an ally that has fallen: it stays in
    me = sheet("incineroar", "blaze", "partingshot", "healingwish")
    away = {"active": False, "hp_fraction": 1.0, "_brought": True}
    down = {"active": False, "fainted": True, "hp_fraction": 0.0}
    acts = {"p1": [Action(0, "move", move="partingshot", target=("ally", 1))], **CALM}
    dex, moves, calc = rules
    sheets = {"p1": (me, ALLY, ME), "p2": (FOE, FOE2)}
    sides = {r: [dict(mon(m.species), item=m.item) for m in sheets[r]] for r in sheets}
    sides["p1"][1].update(down)
    sides["p1"][2].update(away)
    spreads = {(r, i): EVEN for r in sheets for i in range(len(sheets[r]))}
    rv = R.Resolver(dex, moves, calc, sheets, spreads)
    out = rv.resolve(sides, R.Field(), acts)
    assert all(o.sides["p1"][0]["active"] for o in out)
    # Healing Wish with nobody left to come in: it does not faint
    sides["p1"][2].update(down)
    wish = {"p1": [Action(0, "move", move="healingwish")], **CALM}
    out = rv.resolve(sides, R.Field(), wish)
    assert all(not o.sides["p1"][0]["fainted"] for o in out)


def test_an_ability_the_log_says_was_changed():
    line = "|-ability|p1a: Sneasler|Levitate|Unburden|[from] move: Doodle|[of] p2a: X"
    assert read(line, "|turn|2")[0]["ability"] == "levitate"
    shown = "|-ability|p1a: Sneasler|Intimidate|boost"
    assert "ability" not in read(shown, "|turn|2")[0]


def test_sucker_punch_finds_nothing_in_one_that_must_rest(rules):
    me = sheet("kingambit", "defiant", "suckerpunch")
    foe = sheet("snorlax", "gluttony", "hyperbeam")
    acts = {
        "p1": [Action(0, "move", move="suckerpunch", target=("foe", 0))],
        "p2": [Action(0, "move", move="recharge"), CALM["p2"][1]],
    }
    out, _ = play(rules, (me, ALLY), (foe, FOE2), acts, p2_0={"recharge": 1})
    assert all(o.sides["p2"][0]["hp_fraction"] == 1 for o in out)


def test_outrage_goes_on_for_two_or_three_turns(rules):
    dex, _, _ = rules
    me = sheet("garchomp", "infiltrator", "outrage", "protect")
    wall = sheet("snorlax", "gluttony")
    acts = {"p1": [Action(0, "move", move="outrage")], **CALM}
    for before, after in (
        (None, {(1, False): 1.0}),
        (1, {(2, False): 0.5, (None, True): 0.5}),
        (2, {(None, True): 1.0}),
    ):
        start = {} if before is None else {"rampage": before, "last_move": "outrage"}
        out, _ = play(rules, (me, ALLY), (wall, wall), acts, p1_0=start)
        got: dict = {}
        for o in out:
            st = o.sides["p1"][0]
            key = (st.get("rampage"), "confused" in st)
            got[key] = got.get(key, 0) + o.prob
        assert got == pytest.approx(after)
    # which foe it strikes is chance
    out, rv = play(rules, (me, ALLY), (wall, wall), acts)
    full = rv.max_hp("p2", 0)
    left = sum(o.prob for o in out if hp(o, rv, "p2", 0) < full)
    assert left == pytest.approx(0.5)
    hit = ["|move|p1a: Sneasler|Outrage|p2a: X", "|-damage|p2a: X|50/100"]
    again = [x.replace("X|50", "X|20") for x in hit]
    assert read(*hit, "|upkeep", "|turn|2")[0]["rampage"] == 1
    assert read(*hit, "|turn|2", *again, "|turn|3")[0]["rampage"] == 2
    tired = "|-start|p1a: Sneasler|confusion|[fatigue]"
    assert "rampage" not in read(*hit, "|turn|2", *again, tired, "|turn|3")[0]
    held = dict(mon("garchomp"), rampage=1, last_move="outrage")
    bench = dict(mon("incineroar"), active=False)
    team = [me, sheet("incineroar", "blaze")]
    acts2 = C.options([held, bench], [mon("snorlax")], team, dex)[0]
    assert {(a.kind, a.move) for a in acts2} == {("move", "outrage")}


def test_thief_and_what_a_substitute_slips(rules):
    me = sheet("whimsicott", "infiltrator", "thief")
    foe = sheet("snorlax", "gluttony", item="leftovers")
    acts = {"p1": [Action(0, "move", move="thief", target=("foe", 0))], **CALM}
    out, _ = play(rules, (me, ALLY), (foe, FOE2), acts)
    assert all(o.sides["p1"][0]["item"] == "leftovers" for o in out)
    assert all(o.sides["p2"][0]["item"] == "" for o in out)
    held = {"bound": 8, "bound_by": 0}
    away = {"p1": [Action(0, "move", move="substitute")], **CALM}
    out, rv = play(rules, (ME, ALLY), (FOE, FOE2), away, p1_0=held)
    full = rv.max_hp("p1", 0)
    assert {hp(o, rv, "p1", 0) for o in out} == {full - full // 4}


def test_salt_cure_in_champions(rules):
    out, rv = play(rules, (ME, ALLY), (FOE, FOE2), {}, p1_0={"saltcure": 1})
    full = rv.max_hp("p1", 0)
    assert {hp(o, rv, "p1", 0) for o in out} == {full - full // 16}


def test_psychic_fangs_breaks_the_screens_first(rules):
    me = sheet("basculegion", "adaptability", "psychicfangs")
    foe = sheet("snorlax", "gluttony")
    acts = {"p1": [Action(0, "move", move="psychicfangs", target=("foe", 0))], **CALM}
    bare, rv = play(rules, (me, ALLY), (foe, FOE2), acts)
    for screen in ("auroraveil", "reflect", "lightscreen"):
        up = R.Field(sides={"p1": {}, "p2": {screen: 4}})
        out, _ = play(rules, (me, ALLY), (foe, FOE2), acts, field=up)
        assert all(screen not in o.field.sides["p2"] for o in out)
        assert {hp(o, rv, "p2", 0) for o in out} == {hp(o, rv, "p2", 0) for o in bare}
    # one it cannot touch keeps them
    dark = sheet("incineroar", "blaze")
    up = R.Field(sides={"p1": {}, "p2": {"auroraveil": 4}})
    out, _ = play(rules, (me, ALLY), (dark, FOE2), acts, field=up)
    assert all("auroraveil" in o.field.sides["p2"] for o in out)


def test_aurora_veil_fails_under_cloud_nine(rules):
    me = sheet("ninetalesalola", "snowwarning", "auroraveil")
    foe = sheet("altaria", "cloudnine")
    acts = {"p1": [Action(0, "move", move="auroraveil")], **CALM}
    for them, up in (((foe, FOE2), False), ((FOE, FOE2), True)):
        snow = R.Field(weather="snowscape", weather_left=4)
        out, _ = play(rules, (me, ALLY), them, acts, field=snow)
        assert all(("auroraveil" in o.field.sides["p1"]) is up for o in out)


def test_bug_bite_eats_the_berry(rules):
    me = sheet("scizor", "technician", "bugbite")
    foe = sheet("snorlax", "gluttony", item="sitrusberry")
    acts = {"p1": [Action(0, "move", move="bugbite", target=("foe", 0))], **CALM}
    out, rv = play(
        rules,
        (me, ALLY),
        (foe, FOE2),
        acts,
        p1_0={"hp_fraction": 0.5},
        p2_0={"hp_fraction": 0.55},
    )
    full = rv.max_hp("p1", 0)
    half = round(0.5 * full)
    assert {hp(o, rv, "p1", 0) for o in out} == {half + full // 4}
    start = round(0.55 * rv.max_hp("p2", 0))
    assert all(o.sides["p2"][0]["item"] == "" for o in out)
    assert all(hp(o, rv, "p2", 0) < start for o in out)
    chople = sheet("snorlax", "gluttony", item="chopleberry")
    out, _ = play(rules, (me, ALLY), (chople, FOE2), acts)
    assert all(o.sides["p2"][0]["item"] == "" for o in out)


def test_a_spread_move_is_worked_out_before_it_does_anything(rules):
    # burned by the first one it hits (Spicy Spray), it still hits the second in full
    me = sheet("garchomp", "roughskin", "earthquake")
    burns = sheet("scovillain", "spicyspray")
    calm = sheet("scovillain", "chlorophyll")
    beside = sheet("snorlax", "gluttony")
    acts = {"p1": [Action(0, "move", move="earthquake")], **CALM}
    hurt = {}
    for first in (burns, calm):
        out, rv = play(rules, (me, ALLY), (first, beside), acts)
        hurt[first.ability] = {hp(o, rv, "p2", 1) for o in out}
    assert hurt["spicyspray"] == hurt["chlorophyll"]
    # Fairy Aura is there for both, whoever falls first
    gleam = sheet("floetteeternal", "flowerveil", "dazzlinggleam")
    aura = sheet("floetteeternal", "fairyaura")
    acts = {"p2": [Action(0, "move", move="dazzlinggleam")], **CALM_P1}
    left = []
    for low in (1.0, 0.01):
        out, rv = play(
            rules, (aura, beside), (gleam, FOE2), acts, p1_0={"hp_fraction": low}
        )
        left.append({hp(o, rv, "p1", 1) for o in out})
    assert left[0] == left[1]


def test_big_root_gives_a_third_more_of_the_rounded_half(rules):
    dex, moves, calc = rules
    team = (sheet("sinistcha", "hospitality", "matchagotcha", item="bigroot"), ALLY)
    sheets = {"p1": team, "p2": (FOE, FOE2)}
    spreads = {(r, i): EVEN for r in sheets for i in range(2)}
    rv = R.Resolver(dex, moves, calc, sheets, spreads)
    full = rv.max_hp("p1", 0)
    for dealt, back in ((11, 8), (10, 6), (13, 9)):
        sides = {
            r: [dict(mon(m.species), item=m.item) for m in sheets[r]] for r in sheets
        }
        sides["p1"][0]["hp_fraction"] = 0.5
        w = R._World(1.0, sides, R.Field(), set())
        before = round(0.5 * full)
        a = Action(0, "move", move="matchagotcha")
        w.sides["p1"][0]["hp_fraction"] = before / full
        rv._drains(w, "p1", a, moves["matchagotcha"], ("p2", 0), dealt)
        assert round(w.sides["p1"][0]["hp_fraction"] * full) == before + back


def test_a_berry_is_eaten_once_unnerve_is_gone(rules):
    nervous = sheet("tyranitar", "unnerve")
    me = sheet("machamp", "noguard", "closecombat", "splash", item="sitrusberry")
    for move, eaten in (("closecombat", True), ("splash", False)):
        aim = ("foe", 0) if eaten else None
        acts = {"p1": [Action(0, "move", move=move, target=aim)], **CALM}
        start = {"p1_0": {"hp_fraction": 0.4}, "p2_0": {"hp_fraction": 0.05}}
        out, _ = play(rules, (me, ALLY), (nervous, FOE2), acts, **start)
        assert all((o.sides["p1"][0]["item"] == "") is eaten for o in out)


def test_tatsugiri_inside_dondozo_does_not_switch(rules):
    dex, moves, calc = rules
    fish = sheet("tatsugiri", "commander", "protect")
    big = sheet("dondozo", "unaware", "protect")
    sheets = {"p1": (fish, ALLY, big, ME), "p2": (FOE, FOE2)}
    sides = {
        "p1": [
            mon("tatsugiri"),
            mon("whimsicott"),
            dict(mon("dondozo"), active=False),
            dict(mon("garchomp"), active=False),
        ],
        "p2": [mon("incineroar"), mon("kingambit")],
    }
    spreads = {(r, i): EVEN for r in sheets for i in range(len(sheets[r]))}
    rv = R.Resolver(dex, moves, calc, sheets, spreads)
    acts = {
        "p1": [Action(0, "switch", switch_to=3), Action(1, "switch", switch_to=2)],
        "p2": [Action(0, "move", move="protect"), Action(1, "move", move="protect")],
    }
    out = rv.resolve(sides, R.Field(), acts)  # Whimsicott, the faster, goes first
    assert all(
        o.sides["p1"][0]["active"] and o.sides["p1"][0]["commanding"] for o in out
    )
    assert not any(o.sides["p1"][3]["active"] for o in out)


def test_a_flinch_ends_a_charge(rules):
    me = sheet("incineroar", "blaze", "fakeout")
    foe = sheet("archaludon", "stamina", "electroshot")
    acts = {
        "p1": [Action(0, "move", move="fakeout", target=("foe", 0))],
        "p2": [Action(0, "move", move="electroshot", target=("foe", 0)), CALM["p2"][1]],
    }
    out, _ = play(
        rules, (me, ALLY), (foe, FOE2), acts, p2_0={"charging": "electroshot"}
    )
    assert not any(o.sides["p2"][0].get("charging") for o in out)
    lines = ["|move|p1a: Sneasler|Electro Shot||[still]"]
    lines += ["|-prepare|p1a: Sneasler|Electro Shot", "|turn|2"]
    assert read(*lines)[0]["charging"] == "electroshot"
    assert "charging" not in read(*lines, "|cant|p1a: Sneasler|flinch", "|turn|3")[0]


def test_unaware_does_not_see_accuracy(rules):
    dex, moves, calc = rules
    sure = {"accuracy": 1}
    for ability, chance in (("unaware", 0.85), ("gluttony", 1.0)):
        me = sheet("milotic", "competitive", "muddywater")
        sheets = {"p1": (me, ALLY), "p2": (sheet("snorlax", ability), FOE2)}
        spreads = {(r, i): EVEN for r in sheets for i in range(2)}
        rv = R.Resolver(dex, moves, calc, sheets, spreads)
        sides = {r: [mon(m.species) for m in sheets[r]] for r in sheets}
        sides["p1"][0]["boosts"] = dict(sure)
        w = R._World(1.0, sides, R.Field(), set())
        a = Action(0, "move", move="muddywater")
        got = rv._accuracy(w, "p1", a, moves["muddywater"], ("p2", 0))
        assert got == pytest.approx(chance)


def test_destiny_bond_that_failed_is_over(rules):
    first = ["|move|p1a: Sneasler|Destiny Bond|p1a: Sneasler"]
    first += ["|-singlemove|p1a: Sneasler|Destiny Bond", "|turn|2"]
    again = ["|move|p1a: Sneasler|Destiny Bond||[still]", "|-fail|p1a: Sneasler"]
    assert read(*first)[0]["destinybond"] == 1
    assert "destinybond" not in read(*first, *again, "|turn|3")[0]


def test_binding_moves_end(rules):
    held = {"bound": 8, "bound_by": 0}
    for so_far, want in (
        (3, {True: 1.0}),
        (4, {True: 0.5, False: 0.5}),
        (5, {False: 1.0}),
    ):
        out, rv = play(
            rules, (ME, ALLY), (FOE, FOE2), {}, p1_0=dict(held, bound_for=so_far)
        )
        full = rv.max_hp("p1", 0)
        got: dict = {}
        for o in out:
            still = bool(o.sides["p1"][0].get("bound"))
            assert hp(o, rv, "p1", 0) == full - (full // 8 if still else 0)
            got[still] = got.get(still, 0) + o.prob
        assert got == pytest.approx(want)
    lines = ["|-activate|p1a: Sneasler|move: Infestation|[of] p2a: X"]
    hurt = "|-damage|p1a: Sneasler|80/100|[from] move: Infestation|[partiallytrapped]"
    got = read(*lines, hurt, "|turn|2", hurt, "|turn|3")[0]
    assert (got["bound"], got["bound_for"]) == (8, 2)


def test_a_failed_last_move_counts_before_the_end_of_the_turn():
    # the blank line ends the move: the rain going on is not something it did
    lines = ["|move|p1a: Sneasler|Stomping Tantrum|p2a: X", "|-immune|p2a: X", "|"]
    lines += ["|-weather|RainDance|[upkeep]", "|upkeep", "|turn|2"]
    assert read(*lines)[0]["failed"] == 1


def test_spiky_shield_does_nothing_to_a_move_the_terrain_stopped(rules):
    me = sheet("basculegion", "adaptability", "aquajet", "liquidation")
    foe = sheet("glimmora", "toxicdebris", "spikyshield")
    shield = [Action(0, "move", move="spikyshield"), CALM["p2"][1]]
    field = R.Field(terrain="psychicterrain", terrain_left=3)
    for move, hurt in (("aquajet", False), ("liquidation", True)):
        acts = {"p1": [Action(0, "move", move=move, target=("foe", 0))], "p2": shield}
        out, rv = play(rules, (me, ALLY), (foe, FOE2), acts, field=field)
        full = rv.max_hp("p1", 0)
        assert {hp(o, rv, "p1", 0) for o in out} == {full - (full // 8 if hurt else 0)}


def test_mortal_spin_and_rapid_spin_clear_the_way(rules):
    held = {"bound": 8, "bound_by": 0, "bound_for": 1, "seeded": 0}
    for move in ("mortalspin", "rapidspin"):
        me = sheet("glimmora", "toxicdebris", move)
        acts = {"p1": [Action(0, "move", move=move, target=("foe", 0))], **CALM}
        field = R.Field(sides={"p1": {"spikes": 2, "stealthrock": 1}, "p2": {}})
        wall = sheet("snorlax", "gluttony")
        out, _ = play(rules, (me, ALLY), (wall, FOE2), acts, field=field, p1_0=held)
        for o in out:
            st = o.sides["p1"][0]
            assert not st.get("bound") and "seeded" not in st
            assert not o.field.sides["p1"]


def test_heal_pulse_rounds_up(rules):
    me = sheet("blastoise", "torrent", "healpulse")
    ally = sheet("kingambit", "defiant")
    pulse = Action(0, "move", move="healpulse", target=("ally", 1))
    acts = {"p1": [pulse, CALM["p2"][1]], **CALM}
    out, rv = play(rules, (me, ally), (FOE, FOE2), acts, p1_1={"hp_fraction": 0.01})
    full = rv.max_hp("p1", 1)
    assert full % 2 == 1
    assert {hp(o, rv, "p1", 1) for o in out} == {round(0.01 * full) + (full + 1) // 2}


def test_a_mega_without_regenerator_gets_nothing_back():
    out = ["|switch|p1a: Slowking|Slowking, L50|40/100", "|turn|2", "|"]
    mega = ["|-mega|p1a: Slowking|Slowking|Slowkingite", "|turn|3", "|"]
    back = ["|switch|p1a: Sneasler|Sneasler, L50|100/100", "|turn|4"]
    assert read(*out, *mega, *back)[1]["hp_fraction"] == pytest.approx(0.4)


def test_illusion_over_gives_each_its_own_back():
    table = load_all(ROOT / "pokemon-showdown")["regmd"]
    head = [
        "|player|p1|A|1|",
        "|player|p2|B|2|",
        "|poke|p1|Zoroark-Hisui, L50|",
        "|poke|p1|Slowking, L50|",
        "|poke|p1|Sneasler, L50|",
        "|poke|p2|Garchomp, L50|",
        "|teampreview",
        "|showteam|p1|Zoroark-Hisui||LifeOrb|Illusion|Protect||||||50|]"
        "Slowking||Leftovers|Oblivious|SolarBeam||||||50|]"
        "Sneasler||WhiteHerb|Unburden|Protect||||||50|",
        "|showteam|p2|Garchomp|||RoughSkin|Protect||||||50|",
        "|",
        "|start",
        "|switch|p1a: Sneasler|Sneasler, L50|100/100",
        "|switch|p1b: Slowking|Slowking, L50|100/100",
        "|switch|p2a: Garchomp|Garchomp, L50|100/100",
        "|turn|1",
        "|",
        "|move|p2a: Garchomp|Protect|p2a: Garchomp",
        "|move|p1a: Sneasler|Nasty Plot|p1a: Sneasler",
        "|-boost|p1a: Sneasler|spa|2",
        "|-item|p1a: Sneasler|Life Orb|[from] ability: Frisk|[of] p2a: Garchomp",
        "|-damage|p1a: Sneasler|30/100",
        "|replace|p1a: Zoroark|Zoroark-Hisui, L50",
        "|-end|p1a: Zoroark|Illusion",
        "|",
        "|upkeep",
        "|turn|2",
        "|",
        "|t:|0",
    ]
    game = D.build_game("\n".join(head), table)
    states = [s for s in game.states["p1"] if s["moment"] == "turn_start"]
    fox, _, real = states[-1]["our_pokemon"]
    assert fox["active"] and fox["hp_fraction"] == pytest.approx(0.3)
    assert fox["boosts"] == {"spa": 2} and fox["last_move"] == "nastyplot"
    assert fox["item"] == "lifeorb"
    assert not real["active"] and real["item"] == "whiteherb"
    assert real["hp_fraction"] == 0  # it has not been in
    assert real["boosts"] == {} and real["rev_moves"] == []


def test_magnet_rise_lifts_off_the_ground(rules):
    me = sheet("regieleki", "transistor", "magnetrise")
    foe = sheet("garchomp", "roughskin", "earthquake")
    acts = {
        "p1": [Action(0, "move", move="magnetrise")],
        "p2": [Action(0, "move", move="earthquake"), CALM["p2"][1]],
    }
    grass = R.Field(terrain="grassyterrain", terrain_left=3)
    out, rv = play(rules, (me, ALLY), (foe, FOE2), acts, field=grass)
    full = rv.max_hp("p1", 0)
    assert {hp(o, rv, "p1", 0) for o in out} == {full}
    assert all(o.sides["p1"][0]["afloat"] == 4 and not o.partial for o in out)
    out, _ = play(rules, (me, ALLY), (FOE, FOE2), {}, p1_0={"afloat": 1})
    assert not any(o.sides["p1"][0].get("afloat") for o in out)
    lines = ["|-start|p1a: Sneasler|Magnet Rise", "|", "|upkeep", "|turn|2", "|"]
    assert read(*lines)[0]["afloat"] == 4
    assert "afloat" not in read(*lines, "|-end|p1a: Sneasler|Magnet Rise", "|turn|3")[0]


def test_follow_me_draws_a_move_at_a_random_foe(rules):
    me = sheet("garchomp", "infiltrator", "outrage")
    drawer = sheet("clefable", "magicguard", "followme")
    wall = sheet("snorlax", "gluttony")
    acts = {
        "p1": [Action(0, "move", move="outrage")],
        "p2": [CALM["p2"][0], Action(1, "move", move="followme")],
    }
    out, rv = play(rules, (me, ALLY), (wall, drawer), acts)
    assert {hp(o, rv, "p2", 0) for o in out} == {rv.max_hp("p2", 0)}


def test_each_hit_can_set_off_flame_body(rules):
    me = sheet("staraptor", "reckless", "dualwingbeat")
    hot = sheet("volcarona", "flamebody")
    tough = {"p2_0": {"hp_fraction": 1.0, "boosts": {"def": 6}}}
    acts = {"p1": [Action(0, "move", move="dualwingbeat", target=("foe", 0))], **CALM}
    out, _ = play(rules, (me, ALLY), (hot, FOE2), acts, **tough)
    burned = sum(o.prob for o in out if o.sides["p1"][0]["status"] == "brn")
    assert burned == pytest.approx(0.9 * (1 - 0.7**2))
    axel = sheet("weavile", "pressure", "tripleaxel")
    acts["p1"] = [Action(0, "move", move="tripleaxel", target=("foe", 0))]
    out, _ = play(rules, (axel, ALLY), (hot, FOE2), acts, **tough)
    assert any(o.partial for o in out)  # how many of the three land is not listed


def test_a_berry_eaten_between_two_hits(rules):
    dex, moves, calc = rules
    me = sheet("staraptor", "reckless", "dualwingbeat")
    foe = sheet("snorlax", "gluttony", item="sitrusberry")
    sheets = {"p1": (me, ALLY), "p2": (foe, FOE2)}
    spreads = {(r, i): EVEN for r in sheets for i in range(2)}
    rv = R.Resolver(dex, moves, calc, sheets, spreads)
    full = rv.max_hp("p2", 0)
    sides = {r: [dict(mon(m.species), item=m.item) for m in sheets[r]] for r in sheets}
    a = Action(0, "move", move="dualwingbeat", target=("foe", 0))
    half = full // 2
    for start, damage, left in (
        (half + 20, half + 30, 20 - 30 + full // 4),  # eaten after the first
        (half + 20, 2 * half + 60, 0),  # the first is not enough, the two are too much
    ):
        w = R._World(1.0, copy.deepcopy(sides), R.Field(), set())
        w.sides["p2"][0]["hp_fraction"] = start / full
        rv._apply_hit(w, "p1", a, moves["dualwingbeat"], ("p2", 0), damage)
        assert round(w.sides["p2"][0]["hp_fraction"] * full) == max(0, left)


def test_a_resist_berry_does_not_help_a_substitute(rules):
    me = sheet("garchomp", "roughskin", "earthpower")
    acts = {"p1": [Action(0, "move", move="earthpower", target=("foe", 0))], **CALM}
    left = {}
    for item in ("shucaberry", ""):
        foe = sheet("heatran", "flamebody", item=item)
        out, _ = play(rules, (me, ALLY), (foe, FOE2), acts, p2_0={"sub": 5000})
        left[item] = {o.sides["p2"][0].get("sub") for o in out}
        assert all(o.sides["p2"][0]["item"] == item for o in out)
    assert left["shucaberry"] == left[""]


def test_storm_drain_takes_in_its_partners_life_dew(rules):
    me = sheet("milotic", "competitive", "lifedew")
    drain = sheet("swampert", "stormdrain")
    acts = {"p1": [Action(0, "move", move="lifedew"), CALM["p2"][1]], **CALM}
    out, rv = play(rules, (me, drain), (FOE, FOE2), acts, p1_1={"hp_fraction": 0.5})
    assert all(o.sides["p1"][1]["boosts"] == {"spa": 1} for o in out)
    assert {hp(o, rv, "p1", 1) for o in out} == {round(0.5 * rv.max_hp("p1", 1))}


def test_knock_off_takes_the_item_through_a_disguise(rules):
    me = sheet("incineroar", "blaze", "knockoff")
    doll = sheet("mimikyu", "disguise", item="lifeorb")
    acts = {"p1": [Action(0, "move", move="knockoff", target=("foe", 0))], **CALM}
    out, _ = play(rules, (me, ALLY), (doll, FOE2), acts)
    for o in out:
        assert o.sides["p2"][0]["form"] == "mimikyubusted"
        assert o.sides["p2"][0]["item"] == ""


def test_mirror_herb_acts_before_its_holder_pivots_out(rules):
    me = sheet("incineroar", "blaze", "partingshot", item="mirrorherb")
    foe = sheet("kingambit", "defiant")
    acts = {"p1": [Action(0, "move", move="partingshot", target=("foe", 0))], **CALM}
    out, _ = play(
        rules,
        (me, ALLY, ME),
        (foe, FOE2),
        acts,
        p1_2={"active": False, "hp_fraction": 1.0},
    )
    assert all(o.sides["p1"][2]["active"] for o in out)
    assert all(o.sides["p1"][0]["item"] == "" for o in out)


def test_a_partner_bound_by_its_own_side_is_held_by_it(rules):
    # its binder's place is on its own side, not the foe's fainted Pokemon
    lines = ["|-activate|p1a: Sneasler|move: Infestation|[of] p1b: Slowking", "|turn|2"]
    got = read("|switch|p1b: Slowking|Slowking, L50|100/100", *lines)[0]
    assert got["bound"] == 8 and "bound_by" not in got


def test_a_crash_costs_half(rules):
    # High Jump Kick and the like, missed, blocked or at something immune
    for species, ability, move in (
        ("lopunny", "limber", "highjumpkick"),
        ("raichu", "static", "supercellslam"),
    ):
        me = sheet(species, ability, move)
        acts = {
            "p1": [Action(0, "move", move=move, target=("foe", 0))],
            "p2": [Action(0, "move", move="protect"), CALM["p2"][1]],
        }
        out, rv = play(rules, (me, ALLY), (FOE, FOE2), acts)
        full = rv.max_hp("p1", 0)
        assert {hp(o, rv, "p1", 0) for o in out} == {full - full // 2}
        acts["p2"] = CALM["p2"]
        out, rv = play(rules, (me, ALLY), (FOE, FOE2), acts)
        missed = [o for o in out if hp(o, rv, "p2", 0) == rv.max_hp("p2", 0)]
        assert missed and {hp(o, rv, "p1", 0) for o in missed} == {full - full // 2}
        landed = [o for o in out if hp(o, rv, "p2", 0) < rv.max_hp("p2", 0)]
        assert landed and {hp(o, rv, "p1", 0) for o in landed} == {full}


def test_a_nature_that_raises_speed_leaves_the_attack_alone(rules):
    # Electro Ball's power comes from Speed: a Timid user's Special Attack is even
    dex, moves, calc = rules
    me = sheet("regieleki", "transistor", "electroball", "thunderbolt")
    wall = sheet("snorlax", "gluttony")
    sheets = {"p1": (me, ALLY), "p2": (wall, FOE2)}
    top = {}
    for nature in ("timid", "jolly"):
        spreads = {(r, i): EVEN for r in sheets for i in range(2)}
        spreads["p1", 0] = Spread(nature, (0, 0, 0, 0, 0, 0), 1.0)
        rv = R.Resolver(dex, moves, calc, sheets, spreads)
        sides = {r: [mon(m.species) for m in sheets[r]] for r in sheets}
        w = R._World(1.0, sides, R.Field(), set())
        a = Action(0, "move", move="electroball", target=("foe", 0))
        top[nature] = max(rv._damage(w, "p1", a, ("p2", 0), False, False)["rolls"])
    assert top["timid"] > top["jolly"]


def test_download_raises_what_the_foes_are_weaker_to(rules):
    me = sheet("porygonz", "download", "protect")
    acts = {"p1": [Action(0, "switch", switch_to=2)], **CALM}
    for foes, raised in (
        ((sheet("skarmory", "sturdy"), sheet("aggron", "sturdy")), "spa"),
        ((sheet("milotic", "competitive"), sheet("clefable", "magicguard")), "atk"),
    ):
        out, _ = play(
            rules,
            (ME, ALLY, me),
            foes,
            acts,
            p1_2={"active": False, "hp_fraction": 1.0},
        )
        assert all(o.sides["p1"][2]["boosts"] == {raised: 1} for o in out)


def test_a_sash_not_needed_is_not_used_up(rules):
    # a roll that leaves one hit point is not one that the Focus Sash stopped
    dex, moves, calc = rules
    sheets = {
        "p1": (ME, ALLY),
        "p2": (sheet("snorlax", "gluttony", item="focussash"), FOE2),
    }
    spreads = {(r, i): EVEN for r in sheets for i in range(2)}
    rv = R.Resolver(dex, moves, calc, sheets, spreads)
    full = rv.max_hp("p2", 0)
    rv._hit_distribution = lambda *a, **k: [(0.5, full - 1), (0.5, full + 9)]
    sides = {r: [dict(mon(m.species), item=m.item) for m in sheets[r]] for r in sheets}
    w = R._World(1.0, sides, R.Field(), set())
    a = Action(0, "move", move="earthquake")
    got = rv._grouped(w, "p1", a, moves["earthquake"], ("p2", 0), False)
    assert sorted(got) == [(0.5, full - 1), (0.5, full + 9)]
