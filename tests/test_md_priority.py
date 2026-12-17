"""Compare the deterministic hit predicate, not a sampled damage roll."""

import json
import subprocess
from dataclasses import replace
from pathlib import Path

import pytest

from tests.test_resolver import SHEETS, SPREADS, board
from wpa import damage
from wpa import resolver as rules
from wpa.choices import Action
from wpa.team_sheets import load_dexes

ROOT = Path(__file__).resolve().parents[1]
MD = ROOT / "pokemon-showdown-md"


@pytest.mark.parametrize("terrain", ["", "psychicterrain"])
@pytest.mark.parametrize("reply", ["knockoff", "swordsdance", "protect"])
def test_md_sucker_punch(terrain, reply):
    if (
        not (MD / "dist/sim").exists()
        or not (ROOT / "damage-calc-md/calc/dist").exists()
    ):
        pytest.skip("requires built Reg M-D simulator and calculator")
    result = subprocess.run(
        ["node", "scripts/md_priority.js", terrain, reply],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    )
    oracle = json.loads(result.stdout)
    assert oracle["hit"] == (not terrain and reply == "knockoff")
    dex = load_dexes(ROOT / "pokemon-showdown")["regmd"]
    moves = rules.load_moves(MD, "champions")
    calc = damage.Calc(package=ROOT / "damage-calc-md/calc")
    acts = {
        "p1": (
            Action(0, "move", move="protect"),
            Action(1, "move", move="suckerpunch", target=("foe", 0)),
        ),
        "p2": (
            Action(
                0,
                "move",
                move=reply,
                target=("foe", 1) if reply == "knockoff" else None,
            ),
            Action(1, "move", move="protect"),
        ),
    }
    field = rules.Field(terrain=terrain, terrain_left=5 if terrain else 0)
    try:
        incin, whims = SHEETS["p2"]
        sheets = dict(SHEETS, p2=(replace(incin, moves=(reply,)), whims))
        engine = rules.Resolver(dex, moves, calc, sheets, SPREADS)
        outcomes = engine.resolve(board(), field, acts)
    finally:
        calc.close()
    assert sum(o.prob for o in outcomes) == pytest.approx(1, abs=1e-9)
    for outcome in outcomes:
        assert not outcome.partial
        assert outcome.prob >= 0
        assert (outcome.sides["p2"][0]["hp_fraction"] < 1) == oracle["hit"]
        assert outcome.field.terrain_left == oracle["turns"]
        active = [*outcome.sides["p1"], *outcome.sides["p2"]]
        assert len(active) == len(oracle["slots"]) == 4
        for mon, expected in zip(active, oracle["slots"]):
            assert (mon["hp_fraction"] < 1) == expected["damaged"]
            assert mon["fainted"] == expected["fainted"]
            assert mon["boosts"].get("atk", 0) == expected["attack"]
            assert mon["status"] == expected["status"]
