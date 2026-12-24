"""Week 20 (the PO, 10 Dec: "Yes", the Charizard review): the board's
fingerprint, quicker and the same. On a slow turn (pilot game 15, turn 1)
two thirds of the resolver's time went on merging identical boards, a third
on the fingerprint the merge takes of each board, about 50 details for each
of 12 Pokemon. Most details are rarely there (only the slot was, on a third
of the Pokemon), so a Pokemon with none of them takes its part from a ready
template. The fingerprint must be exactly what it was, so the boards merged,
and every chance, stay the same."""

from __future__ import annotations

import itertools

import pytest

from wpa import resolver as R


def _reference(m, hp):
    """The fingerprint of one Pokemon as `_World.key` took it before Week 20."""
    return (
        hp(m["hp_fraction"]),
        m["fainted"],
        m["active"],
        m["status"],
        tuple(sorted(m["boosts"].items())),
        m["item"],
        m["mega"],
        m["moved"],
        m["last_move"],
        m["protect_streak"],
        m.get("perish", 0),
        m.get("sub", 0),
        m.get("confused", -1),
        m.get("charging", ""),
        m.get("encore", ""),
        m.get("slp_n", 0),
        m.get("frz_n", 0),
        m.get("tox_n", 0),
        m.get("seeded", -2),
        m.get("taunt", 0),
        m.get("drowsy", -1),
        m.get("disabled", ""),
        tuple(m.get("types") or ()),
        m.get("typeadd", ""),
        m.get("protean", 0),
        m.get("roost", 0),
        m.get("bound", 0),
        m.get("ability", ""),
        m.get("cursed", 0),
        m.get("stockpile", 0),
        m.get("saltcure", 0),
        m.get("healblock", 0),
        m.get("focusenergy", 0),
        m.get("imprison", 0),
        m.get("destinybond", 0),
        m.get("attract", -1),
        tuple(m.get("transform") or ()),
        m.get("slot", ""),
        m.get("recharge", 0),
        m.get("glaiverush", 0),
        m.get("flashfire", 0),
        m.get("eaten", ""),
        m.get("bound_by", -1),
        m.get("bound_for", -1),
        m.get("afloat", 0),
        m.get("commanding", 0),
        m.get("commanded", -1),
        m.get("slowstart", 0),
        m.get("bonded", 0),
        m.get("rest_sleep", 0),
        m.get("healingwish", 0),
        m.get("bare", 0),
        m.get("throatchop", 0),
        m.get("failed", 0),
        m.get("form", ""),
        m.get("futuresight", 0),
        m.get("rampage", 0),
    )


def _mon(**extra):
    m = {
        "_brought": True,
        "_who": "p1: X",
        "active": True,
        "boosts": {"spe": 1, "atk": -1},
        "fainted": False,
        "gender": "M",
        "gimmick": "",
        "hp_fraction": 0.4737,
        "item": "lifeorb",
        "last_move": "heatwave",
        "mega": False,
        "moved": True,
        "protect_streak": 0,
        "rev_ability": "",
        "rev_item": "",
        "rev_moves": ["heatwave"],
        "species": "heatran",
        "status": "",
    }
    m.update(extra)
    return m


# a value for every optional detail, none of them its default
OTHER = {
    "perish": 2, "sub": 0.25, "confused": 3, "charging": "solarbeam",
    "encore": "protect", "slp_n": 1, "frz_n": 1, "tox_n": 2, "seeded": 1,
    "taunt": 2, "drowsy": 1, "disabled": "earthpower", "types": ["fire"],
    "typeadd": "grass", "protean": 1, "roost": 1, "bound": 3,
    "ability": "flashfire", "cursed": 1, "stockpile": 2, "saltcure": 1,
    "healblock": 2, "focusenergy": 1, "imprison": 1, "destinybond": 1,
    "attract": 1, "transform": ["heatran", 4], "slot": "a", "recharge": 1,
    "glaiverush": 1, "flashfire": 1, "eaten": "sitrusberry", "bound_by": 2,
    "bound_for": 1, "afloat": 3,
    "commanding": 1, "commanded": 3, "slowstart": 4, "bonded": 1,
    "rest_sleep": 2, "healingwish": 1, "bare": 1, "throatchop": 2,
    "failed": 1, "form": "palafinhero", "futuresight": 1,
    "rampage": 1,
}  # fmt: skip

# the same details at their defaults, put in explicitly
DEFAULT = {
    "perish": 0, "sub": 0, "confused": -1, "charging": "", "encore": "",
    "slp_n": 0, "frz_n": 0, "tox_n": 0, "seeded": -2, "taunt": 0,
    "drowsy": -1, "disabled": "", "types": [], "typeadd": "", "protean": 0,
    "roost": 0, "bound": 0, "ability": "", "cursed": 0, "stockpile": 0,
    "saltcure": 0, "healblock": 0, "focusenergy": 0, "imprison": 0,
    "destinybond": 0, "attract": -1, "transform": None, "slot": "",
    "recharge": 0, "glaiverush": 0, "flashfire": 0, "eaten": "",
    "bound_by": -1, "bound_for": -1, "afloat": 0,
    "commanding": 0, "commanded": -1, "slowstart": 0,
    "bonded": 0, "rest_sleep": 0, "healingwish": 0, "bare": 0,
    "throatchop": 0, "failed": 0, "form": "", "futuresight": 0,
    "rampage": 0,
}  # fmt: skip


def _grids():
    yield lambda x: round(x, 12)
    yield lambda x: round(x / 0.05) * 0.05
    yield lambda x: round(x / 0.01) >> 2


def test_every_optional_detail_is_covered():
    assert set(OTHER) == set(DEFAULT) == {k for k, _d in R.MON_DETAILS}


@pytest.mark.parametrize("hp", list(_grids()))
def test_the_fingerprint_is_what_it_was(hp):
    cases = [_mon(), _mon(slot="a"), _mon(slot="b", active=False)]
    for k in OTHER:
        cases += [_mon(**{k: OTHER[k]}), _mon(**{"slot": "a", k: OTHER[k]})]
        cases += [_mon(**{k: DEFAULT[k]}), _mon(**{"slot": "b", k: DEFAULT[k]})]
    for a, b in itertools.combinations(sorted(OTHER), 2):
        cases.append(_mon(**{a: OTHER[a], b: OTHER[b]}))
    cases += [_mon(**OTHER), _mon(**DEFAULT)]
    for m in cases:
        assert R._mon_print(m, hp) == _reference(m, hp), m


def test_the_template_is_not_shared_into_a_changed_board():
    hp = lambda x: round(x, 12)  # noqa: E731
    plain = R._mon_print(_mon(slot="a"), hp)
    taunted = R._mon_print(_mon(slot="a", taunt=2), hp)
    assert plain != taunted
    assert R._mon_print(_mon(slot="a"), hp) == plain
