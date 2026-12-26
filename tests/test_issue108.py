"""Forced replacement after upkeep and unplanned mid-turn switch scoring."""

import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from wpa import advise as AD
from wpa.choices import Action


def test_late_perish_faint_is_included_without_revealing_replacement():
    log = (
        "|turn|4\n|move|p1a: A|Protect|p1a: A\n|upkeep\n|\n"
        "|faint|p1a: A\n|\n|switch|p1a: B|B|100/100\n|turn|5"
    )
    out = AD.up_to_switch(log, 4)
    assert "|faint|p1a: A" in out
    assert "|switch|" not in out
    assert "|turn|5" not in out


@pytest.mark.parametrize("trigger", ["Emergency Exit", "Wimp Out", "Eject Button"])
def test_unplanned_switch_is_ranked_from_live_board(monkeypatch, trigger):
    # Both actions are legal according to the current request.
    low = (Action(0, "switch", switch_to=2),)
    high = (Action(0, "switch", switch_to=3),)
    pt = SimpleNamespace(wp=0.4, hidden=True, sides={}, fld=None, bw=None, rv=None)
    monkeypatch.setattr(AD, "_point", lambda *a: pt)
    from wpa import attribution as A

    class Values:
        def __init__(self, *args):
            pass

        def prepare(self, pairs, stop=None):
            return True

        def for_role(self, role):
            return lambda a, b: 0.8 if a == high else 0.2

    monkeypatch.setattr(A, "TurnValues", Values)
    ranked = AD.advise_pivot(
        "tag",
        f"|turn|4\n|-activate|p1a: A|{trigger}",
        "regmd",
        object(),
        "p1",
        [low, high],
        lambda: False,
    )
    assert ranked[0][0] == high


def test_timed_pivot_uses_real_turn_values(monkeypatch):
    low = (Action(0, "switch", switch_to=2),)
    high = (Action(0, "switch", switch_to=3),)

    class RV:
        def replace(self, sides, fld, actions):
            return [SimpleNamespace(prob=1.0, winner=None, choice=actions["p1"])]

    class Stop:
        def __call__(self):
            return False

        def hard(self):
            return False

    pt = SimpleNamespace(
        wp=0.4,
        hidden=True,
        sides={},
        fld=None,
        rv=RV(),
        bw=lambda outcomes: [0.8 if o.choice == high else 0.2 for o in outcomes],
    )
    monkeypatch.setattr(AD, "_point", lambda *a: pt)
    assert (
        AD.advise_pivot("tag", "", "regmd", object(), "p1", [low, high], Stop())[0][0]
        == high
    )


def test_unexpected_trigger_ignores_an_existing_stale_plan():
    from wpa.advise import unexpected_pivot

    log = "|turn|4\n|-activate|p1a: Golisopod|ability: Emergency Exit"
    assert unexpected_pivot(log, "p1")
    assert not unexpected_pivot(log, "p2")
    assert not unexpected_pivot(log + "\n|switch|p1a: A|A|100/100", "p1")
    assert not unexpected_pivot(log + "\n|turn|5", "p1")


def test_pivot_candidates_map_real_showdown_request():
    pytest.importorskip("poke_env")
    from tests.test_bot import IDENTS, _battle_until
    from wpa.bot import legal_orders, pivot_candidates

    battle, _ = _battle_until(3)
    got = pivot_candidates(battle, IDENTS)
    assert got
    assert {o.message for o in got.values()} == {
        o.message for o in legal_orders(battle)
    }
    assert all(j[0].user == 4 for j in got)


# -- the four turns of 25 December (the bot against its twin) ------------------

ROOT = Path(__file__).resolve().parent.parent
TURNS = sorted((ROOT / "tests" / "fixtures" / "twin_switches").glob("*.json"))
BENCH = {
    "run4_game0": {"Talonflame", "Rillaboom"},
    "run8_game15": {"Garchomp", "Rillaboom"},
    "run10_game10": {"Garchomp", "Rillaboom"},
    "run2_game17": {"Floette-Eternal", "Latias", "Heatran"},
}


def _turn(path):
    return json.loads(path.read_text(encoding="utf-8"))


def test_all_four_turns_are_here():
    assert {p.stem for p in TURNS} == set(BENCH)


@pytest.mark.parametrize("path", TURNS, ids=lambda p: p.stem)
def test_the_four_overnight_turns_are_recognized(path):
    """Three Golisopod that left by Emergency Exit in mid-turn, and a Kingambit whose
    Perish Song faint came after the end-of-turn line."""
    from wpa.bot import decision_kind

    t = _turn(path)
    forced = [t["place"] == 0, t["place"] == 1]
    assert decision_kind(t["log"], forced) == t["kind"]
    if t["kind"] == "pivot":
        assert AD.unexpected_pivot(t["log"], t["role"])
    else:
        assert "|faint|p1b: Kingambit" in AD.up_to_switch(t["log"], None)


@pytest.mark.skipif(
    not (ROOT / "models_v4" / "regmd" / "policy.json").exists()
    or not (ROOT / "models_v4_preview" / "regmd").exists()
    or not os.environ.get("WPA_SLOW"),
    reason="needs the trained models (set WPA_SLOW=1)",
)
def test_the_four_overnight_turns_get_advice():
    from wpa import matches as M
    from wpa.replay import has_sheets

    tools = M._tools()
    for path in TURNS:
        t = _turn(path)
        assert has_sheets(t["log"])
        sheet = next(
            x for x in t["log"].split("\n") if x.startswith(f"|showteam|{t['role']}|")
        ).split("|", 3)[3]
        names = [s.split("|")[1] or s.split("|")[0] for s in sheet.split("]")]
        if t["kind"] == "replacement":
            got = AD.advise_replacement(
                t["tag"], AD.up_to_switch(t["log"], None), "regmd", tools, t["role"]
            ).choices
            ranked = [(c[0], c[1]) for c in got]
        else:
            who = names.index("Golisopod")
            bench = [i for i, s in enumerate(names) if s in BENCH[path.stem]]
            choices = [(Action(who, "switch", switch_to=i),) for i in bench]
            ranked = AD.advise_pivot(
                t["tag"], t["log"], "regmd", tools, t["role"], choices, lambda: False
            )
        assert {names[j[0].switch_to or 0] for j, _v in ranked} == BENCH[path.stem]
        values = [v for _j, v in ranked]
        assert values == sorted(values, reverse=True) and values[0] > values[-1]
