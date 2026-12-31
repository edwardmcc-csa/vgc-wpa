"""VGC-101: board-level reconstructions of the two reported video examples.

These fixtures encode only the stated tactical facts, not the unseen video logs.
"""

from wpa.resolver import Field
from wpa.team_sheets import Dex, SheetMon

MOVES = {
    "trickroom": {"name": "Trick Room", "category": "Status"},
    "sacredsword": {"name": "Sacred Sword", "category": "Physical"},
    "irondefense": {
        "name": "Iron Defense",
        "category": "Status",
        "boosts": {"def": 2},
        "target": "self",
    },
    "tailwind": {"name": "Tailwind", "category": "Status"},
    "taunt": {"name": "Taunt", "category": "Status"},
    "haze": {"name": "Haze", "category": "Status"},
    "wideguard": {"name": "Wide Guard", "category": "Status"},
    "raindance": {"name": "Rain Dance", "category": "Status"},
    "heatwave": {
        "name": "Heat Wave",
        "category": "Special",
        "target": "allAdjacentFoes",
    },
    "followme": {"name": "Follow Me", "category": "Status"},
    "ragepowder": {"name": "Rage Powder", "category": "Status"},
    "tackle": {"name": "Tackle", "category": "Physical", "target": "normal"},
}
DEX = Dex(
    {
        s.lower(): {"name": s, "types": ["Normal"]}
        for s in ("Tatsugiri", "Sinistcha", "Registeel", "Gallade", "Partner", "Other")
    },
    MOVES,
    {},
)


def mon(species, *moves, ability="", item=""):
    return SheetMon(1, species, item, ability, moves, "")


def state(m, **overrides):
    return {
        "species": m.species,
        "active": True,
        "fainted": False,
        "hp_fraction": 1.0,
        "boosts": {},
        **overrides,
    }


def say(ours, foes, fld=None, *, own_states=None, foe_states=None, hidden=False):
    from wpa.plan_disruptors import describe

    sheets = {"p1": ours, "p2": foes}
    sides = {
        "p1": own_states if own_states is not None else [state(m) for m in ours],
        "p2": foe_states if foe_states is not None else [state(m) for m in foes],
    }
    return describe(sheets, sides, fld or Field(), DEX, "p1", hidden=hidden)


def test_video_tatsugiri_sinistcha_can_reverse_running_trick_room():
    ours = [mon("partner", "trickroom"), mon("tatsugiri", "tackle")]
    foes = [mon("sinistcha", "trickroom"), mon("other", "tackle")]
    sentence = say(ours, foes, Field(trickroom=3))
    assert "Sinistcha" in sentence and "reverse Trick Room" in sentence
    assert "Other" not in sentence
    assert sentence.endswith(".")


def test_video_registeel_gallade_ignores_defense_not_all_boosts():
    ours = [mon("registeel", "irondefense")]
    foes = [mon("gallade", "sacredsword")]
    sentence = say(ours, foes, own_states=[state(ours[0], boosts={"def": 4})])
    assert "Gallade" in sentence and "ignore Defense boosts" in sentence
    # Move mechanics, not the species name, decide the answer.
    substitute = [mon("other", "sacredsword")]
    sentence = say(ours, substitute, own_states=[state(ours[0], boosts={"def": 4})])
    assert "Other" in sentence and "Gallade" not in sentence
    assert not say(
        [mon("registeel", "tackle")],
        foes,
        own_states=[state(ours[0], boosts={"atk": 4})],
    )


def test_ready_plans_and_structurally_relevant_counters():
    ours = [mon("partner", "tailwind", "raindance", "heatwave", "followme")]
    foes = [
        mon("sinistcha", "trickroom", "taunt", "wideguard", "heatwave"),
        mon("other", ability="drought"),
    ]
    sentence = say(ours, foes)
    for phrase in (
        "Tailwind",
        "Taunt",
        "Wide Guard",
        "spread",
        "redirection",
        "Drought",
        "rain",
    ):
        assert phrase.lower() in sentence.lower()


def test_haze_and_no_fainted_or_unrevealed_counter():
    ours = [mon("registeel", "irondefense")]
    foes = [mon("gallade", "sacredsword"), mon("other", "haze")]
    assert not say(ours, foes, hidden=True)
    sentence = say(
        ours,
        foes,
        hidden=True,
        foe_states=[
            state(foes[0], rev_moves=["sacredsword"], fainted=True),
            state(foes[1], rev_moves=["haze"]),
        ],
    )
    assert "Other" in sentence and "Haze" in sentence and "Gallade" not in sentence


def test_unbrought_foe_is_conditional_and_taunt_not_cancel_running_room():
    ours = [mon("partner", "trickroom")]
    foes = [mon("sinistcha", "trickroom"), mon("other", "taunt")]
    sentence = say(
        ours,
        foes,
        Field(trickroom=3),
        foe_states=[state(foes[0], active=False, hp_fraction=0), state(foes[1])],
    )
    assert "if brought" in sentence
    assert "Taunt" not in sentence


def test_review_page_preserves_explanation():
    from tests.test_review_page import P, TEXT, YOU, answer, row

    sentence = "Plan disruptors: Sinistcha can reverse Trick Room."
    review = P.document(
        answer("replay", {"records": [row(1, plan_disruptors=sentence)]}), TEXT, YOU
    )
    assert review["decisions"][0]["plan_disruptors"] == sentence
