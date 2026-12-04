"""Week 20 (the PO, 4 Dec: "Second copy for M-D"): the damage calculator's
release the engine is pinned to (@smogon/calc 0.12.0, September) knows none
of Reg M-D's 32 Pokemon forms, 12 items or 10 moves; the calculator's own
code added them on 4 Dec (smogon/damage-calc `1b27e83`, "Support Champions
M-D"), not yet released. A second copy of the calculator at that commit
(`damage-calc-md`, built on this computer) answers M-D's requests; every
other format keeps 0.12.0, so its damage does not move.

The bridge (`calc/bridge.js`) runs either. The engine tracks every stat
stage from the log, so the stages M-D's calculator would add by itself on
entry (Download, Special Order) are left to the engine; Flash Fire's boost
is given the way M-D's calculator reads it."""

from __future__ import annotations

import argparse
from pathlib import Path

import pytest

from wpa import damage as DM

ROOT = Path(__file__).resolve().parent.parent
CALC = ROOT / "calc"
MD_CALC = ROOT / "damage-calc-md" / "calc"
needs_md_calc = pytest.mark.skipif(
    not (MD_CALC / "dist" / "index.js").exists()
    or not (CALC / "node_modules" / "@smogon" / "calc").exists(),
    reason="needs the M-D copy of the damage calculator, built",
)


def test_each_format_has_its_calculator():
    from wpa.durations import FORMAT_CALCS, calc_for

    assert FORMAT_CALCS == {"regmd": "damage-calc-md/calc"}
    assert calc_for("regmc", ROOT) is None and calc_for("regma", ROOT) is None
    assert calc_for("regmd", ROOT) == ROOT / "damage-calc-md" / "calc"


def test_a_calculator_copy_starts_only_when_asked():
    """Each of the bot's worker processes loads the tools; a copy for a
    format the game is not in costs nothing."""
    c = DM.Calc(CALC, package=ROOT / "nowhere")
    assert c.proc is None
    c.close()


SPA = {"spa": 32, "spe": 32, "hp": 2}
ATK = {"atk": 32, "spe": 32, "hp": 2}
CHOMP = {"species": "garchomp", "nature": "jolly", "sps": ATK, "ability": "roughskin"}


def _rolls(c, attacker, defender, move, field=None):
    r = c.run(
        [
            {
                "attacker": attacker,
                "defender": defender,
                "move": move,
                "spread": False,
                "crit": False,
                "field": field or {},
            }
        ]
    )[0]
    assert "error" not in r, r
    return r["rolls"]


@needs_md_calc
def test_m_ds_pokemon_and_items_are_known_to_its_own_calculator_only():
    heatran = {
        "species": "heatranmega",
        "nature": "modest",
        "sps": SPA,
        "ability": "watercompaction",
        "item": "heatranite",
    }
    with DM.Calc(CALC) as old, DM.Calc(CALC, package=MD_CALC) as new:
        req = {"op": "stats", "mon": heatran}
        assert "error" in old.run([req])[0]
        assert new.run([req])[0]["stats"]["hp"] > 0
        specs = {
            "species": "regieleki",
            "nature": "timid",
            "sps": SPA,
            "ability": "transistor",
            "item": "choicespecs",
        }
        plain = {**specs, "item": ""}
        assert max(_rolls(new, specs, CHOMP, "thundercage")) == 0  # Ground
        assert max(_rolls(new, specs, heatran, "voltswitch")) > max(
            _rolls(new, plain, heatran, "voltswitch")
        )


@needs_md_calc
def test_regidrago_gets_dragons_maw():
    """Dragon's Maw is Regidrago's ability in M-D; M-D's calculator applies it
    but leaves it out of its list of Champions abilities."""
    drago = {
        "species": "regidrago",
        "nature": "modest",
        "sps": SPA,
        "ability": "dragonsmaw",
    }
    with DM.Calc(CALC, package=MD_CALC) as new:
        maw = max(_rolls(new, drago, CHOMP, "dragonpulse"))
        none = max(
            _rolls(new, {**drago, "ability": "illuminate"}, CHOMP, "dragonpulse")
        )
        assert maw > none * 1.4


@needs_md_calc
def test_stages_on_entry_are_the_engines_alone():
    """Special Order (+1 Special Attack on entry) and Download: the log shows
    the raise and the engine keeps it; the calculator adds nothing more."""
    tatsu = {
        "species": "tatsugirimega",
        "nature": "modest",
        "sps": SPA,
        "ability": "specialorder",
    }
    with DM.Calc(CALC, package=MD_CALC) as new:
        plain = _rolls(new, {**tatsu, "ability": "illuminate"}, CHOMP, "dracometeor")
        assert _rolls(new, tatsu, CHOMP, "dracometeor") == plain
        raised = _rolls(new, {**tatsu, "boosts": {"spa": 1}}, CHOMP, "dracometeor")
        assert max(raised) > max(plain)
        pz = {
            "species": "porygonz",
            "nature": "modest",
            "sps": SPA,
            "ability": "download",
        }
        assert _rolls(new, pz, CHOMP, "triattack") == _rolls(
            new, {**pz, "ability": "illuminate"}, CHOMP, "triattack"
        )


@needs_md_calc
def test_flash_fire_boosts_once_on():
    heatran = {
        "species": "heatran",
        "nature": "modest",
        "sps": SPA,
        "ability": "flashfire",
    }
    with DM.Calc(CALC, package=MD_CALC) as new:
        off = max(_rolls(new, heatran, CHOMP, "heatwave"))
        on = max(_rolls(new, {**heatran, "ability_on": True}, CHOMP, "heatwave"))
        assert on > off * 1.4


@needs_md_calc
def test_m_ds_games_use_m_ds_calculator():
    """The engine's tools: M-D's own calculator for M-D's games (beside its
    own models), the shared one for every other format."""
    from wpa.attribution import own_models

    got = own_models(argparse.Namespace())
    assert set(got) >= {"regmd"} and "calc" not in got.get("regmc", {})
    c = got["regmd"]["calc"]
    assert c.package == MD_CALC and c.proc is None
    c.close()


def test_the_fitting_runs_ask_each_games_format_for_its_calculator():
    """The runs that fit the models (features, choice and forced-switch
    examples, the test split) keep one calculator and give each game the one
    for its format: M-D's copy, one per process, kept."""
    base = DM.Calc(CALC, package=ROOT / "nowhere")  # never started
    assert DM.for_format(base, "regmc") is base
    md = DM.for_format(base, "regmd")
    assert md is not base and md.package == ROOT / "damage-calc-md" / "calc"
    assert DM.for_format(base, "regmd") is md


def test_the_damage_check_names_each_cases_format():
    rec = {
        "case": {"format": "gen9championsvgc2026regmdbo3"},
        "showdown": {"rolls": [1] * 16},
        "calc": {"rolls": [1] * 16},
    }
    got = DM.summarise_check([rec])["counts"]
    assert got["regmd every roll the same"] == 1


def test_the_requests_each_formats_calculator_answered_are_counted():
    """The fitting runs report the requests sent to the calculator: M-D's
    copy's too (the first M-D run reported 0)."""
    base = DM.Calc(CALC, package=ROOT / "nowhere")  # never started
    before = DM.all_calls(base)
    DM.for_format(base, "regmd").calls += 5
    assert DM.all_calls(base) == before + 5
