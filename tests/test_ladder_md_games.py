"""Week 21: positions from the M-D ladder sessions, replayed through the
advice (as `test_pilot_games` does for the M-C pilot).

Game 131 (13 Dec, against SunRainCoach): on turn 1 their Regidrago's Dragon
Energy, at full power, took out both our leads from full health. Our Sneasler
had Fake Out, and spent it on the Charizard beside it (which switched out).
Fake Out on Regidrago stops the whole turn's damage; the PO (14 Dec): "identify
fake out & priority moves as good candidates to help with choiced opponents.
Even a resisted priority move can help with a hp-dependent move like dragon
energy". Needs the engine's M-D models and the pinned Showdown builds."""

from __future__ import annotations

import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
GAMES = ROOT / "tests" / "fixtures" / "ladder_md"

pytestmark = pytest.mark.skipif(
    not (ROOT / "models_v4" / "regmd" / "policy.json").exists()
    or not (ROOT / "models_v4_avg" / "regmd").exists()
    or not (ROOT / "pokemon-showdown-md" / "dist").exists(),
    reason="needs the engine's Reg M-D models and the pinned Showdown builds",
)


@pytest.fixture(scope="module")
def tools():
    pytest.importorskip("sklearn")
    from wpa import matches as M

    return M._tools()


def _four(log: str, role: str) -> set[int]:
    sheet = next(x for x in log.split("\n") if x.startswith(f"|showteam|{role}|"))
    six = [e.split("|")[0] for e in sheet[len(f"|showteam|{role}|") :].split("]")]
    came = {
        x.split("|")[3].split(",")[0]
        for x in log.split("\n")
        if x.startswith((f"|switch|{role}", f"|drag|{role}"))
    }
    return {i for i, n in enumerate(six) if n in came}


def test_131_turn_1_fake_out_on_regidrago_is_valued_early(tools):
    from wpa import advise as AD

    log = (GAMES / "131.log").read_text(encoding="utf-8").replace("\r", "")
    cut = AD.up_to_turn(log, 1)
    own = AD._own(tools, "regmd", cut)
    tag = "gen9championsvgc2026regmd-2728721639"
    _pt, tv, _turn, full, _plain, _kept = AD._turn_mixes(
        tag, cut, "regmd", own, "p2", _four(log, "p2"), None, None, ()
    )
    pokes = [
        x.split("|")[3].split(",")[0]
        for x in log.split("\n")
        if x.startswith("|poke|p1|")
    ]
    drago = pokes.index("Regidrago")
    start = time.monotonic()
    firsts = AD.disruptors_first(tv, "p2", full["p2"], full["p1"], lambda: False)
    assert time.monotonic() - start < 2.0
    assert firsts
    assert any(
        a.move == "fakeout" and a.target == ("foe", drago) for j in firsts for a in j
    )
