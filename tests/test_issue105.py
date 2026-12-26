"""Regression for the pre-turn damage-only search, with no damage yet taken."""

from types import SimpleNamespace

import pytest

from wpa import advise as AD
from wpa import matches as M
from wpa.choices import Action
from wpa.resolver import RETURNS, Resolver


class Rolls:
    _rolls = Resolver._rolls

    def move(self, move):
        return {"category": "Physical"}

    def _targets_all(self, world, role, action, move):
        return [("p2", 0)]

    def _speed(self, world, role, index):
        return 100

    def _priority(self, world, role, action):
        return 0

    def max_hp(self, role, index):
        return 100


@pytest.mark.parametrize("move", sorted(RETURNS))
def test_return_moves_are_not_pre_turn_knockouts(move):
    mon = {"active": True, "fainted": False, "hp_fraction": 1.0}
    tv = SimpleNamespace(
        resolver=Rolls(),
        sides={"p1": [mon], "p2": [mon]},
        fld=SimpleNamespace(trickroom=False),
    )
    choice = (Action(0, "move", move=move, target=("foe", 0)),)
    scores = {}
    assert (
        AD.knockouts_first(
            tv, "p1", [(choice, 1.0)], [((), 1.0)], lambda: False, scores=scores
        )
        == []
    )
    assert scores[choice] == 0
    assert (
        AD._damage_worth(tv.resolver)(AD._world(tv.sides, tv.fld), "p1", choice[0]) == 0
    )


def test_failed_advice_is_reported_by_team():
    row = {
        "vs": "twin",
        "won": False,
        "bot_team": 12,
        "decisions": [
            {"kind": "preview", "seconds": 1, "why": "the advice failed: KeyError"}
        ],
    }
    assert "Advice failures: 1 (team 13: 1)" in M.summary([row])


@pytest.mark.parametrize("move", sorted(RETURNS))
def test_ranker_does_not_estimate_return_damage_before_hit(move):
    from wpa import ranker

    mon = {"active": True, "fainted": False, "hp_fraction": 1.0}
    world = AD._world({"p1": [mon], "p2": [mon]}, SimpleNamespace())
    action = Action(0, "move", move=move, target=("foe", 0))
    assert ranker._dealt(Rolls(), world, "p1", action) == {}


def test_the_twin_report_names_the_team_of_either_side(tmp_path):
    """Both sides' failures in one line, also for games whose twin kept no team."""
    import json

    from wpa import twins as T

    run = T.runs()[0]
    folder = tmp_path / M.run_name(
        M.parser().parse_args(T.argv(run, 1, tmp_path, tmp_path))
    )
    folder.mkdir()
    bad = {"kind": "turn", "seconds": 1, "why": "the advice failed: KeyError"}
    fine = {"kind": "turn", "seconds": 1, "why": ""}
    row = {"k": 0, "vs": folder.name, "won": True, "crashed": "", "bot_team": 3}
    row |= {"opp_team": 27, "decisions": [fine]}
    (folder / "part-0.jsonl").write_text(json.dumps(row))
    text = T.report(tmp_path)
    assert "Advice failures" not in text and "tell Claude" not in text
    twin = {"k": 0, "decisions": [bad, bad, fine]}
    (folder / "opp-part-0.jsonl").write_text(json.dumps(twin))
    assert "Advice failures: 2 (team 28: 2)" in T.report(tmp_path)
