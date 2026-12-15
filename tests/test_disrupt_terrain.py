"""Week 21 (15 Dec): `disruptors_first` and Psychic Terrain. Indeedee-F's
Psychic Surge sets Psychic Terrain, and a priority move (Fake Out, Sucker
Punch, Grassy Glide) then fails against a grounded foe. The search was told to
value such a play first anyway, with a clock that runs out. A fake resolver
stands in for the engine's, so no models are needed."""

from __future__ import annotations

from types import SimpleNamespace

from wpa import advise as AD
from wpa import resolver as R
from wpa.choices import Action

PRIORITY = {"fakeout": 3, "suckerpunch": 1}


class _Resolver:
    """The few things `disruptors_first` asks of the engine's resolver."""

    def move(self, name):
        return {"category": "Physical", "flags": ["contact"]}

    def _priority(self, w, role, a):
        return PRIORITY.get(a.move, 0)

    def _targets_all(self, w, role, a, m):
        return [("p2", 0)]

    def _accuracy(self, w, role, a, m, tgt):
        return 1.0

    def max_hp(self, role, idx):
        return 100

    def ability(self, role, idx, st):
        return ""

    def _blocked(self, w, role, a, m, tgt, spread):
        foe = w.sides[tgt[0]][tgt[1]]
        return (
            w.fld.terrain == "psychicterrain"
            and self._priority(w, role, a) > 0
            and "Flying" not in foe["types"]
        )

    def _rolls(self, w, role, a, m, tgt, spread):
        return [(1.0, 60)]


def _board(types=("Dragon",)):
    foe = {
        "active": True,
        "fainted": False,
        "hp_fraction": 1.0,
        "item": "",
        "types": list(types),
    }
    mine = dict(foe, types=["Normal"])
    return {"p1": [mine, dict(mine)], "p2": [foe, dict(foe)]}


def _firsts(terrain: str, types=("Dragon",)):
    tv = SimpleNamespace(
        resolver=_Resolver(),
        sides=_board(types),
        fld=R.Field(terrain=terrain, terrain_left=5 if terrain else 0),
    )
    eruption = (Action(0, "move", move="eruption", target=("foe", 0)),)
    fake = (Action(0, "move", move="fakeout", target=("foe", 0)),)
    punch = (Action(0, "move", move="suckerpunch", target=("foe", 0)),)
    ours = [(fake, 0.5), (punch, 0.5)]
    return AD.disruptors_first(tv, "p1", ours, [(eruption, 1.0)], lambda: False)


def _moves(firsts):
    return {a.move for j in firsts for a in j}


def test_fake_out_and_priority_are_valued_first_without_a_terrain():
    assert _moves(_firsts("")) == {"fakeout", "suckerpunch"}


def test_psychic_terrain_stops_fake_out_and_priority_on_a_grounded_foe():
    assert _firsts("psychicterrain") == []


def test_psychic_terrain_does_not_stop_them_on_a_flying_foe():
    assert _moves(_firsts("psychicterrain", ("Flying", "Dragon"))) == {
        "fakeout",
        "suckerpunch",
    }


def test_another_terrain_does_not_stop_them():
    assert _moves(_firsts("grassyterrain")) == {"fakeout", "suckerpunch"}
