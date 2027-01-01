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

TAIL = {"p1": {"tailwind": 3}, "p2": {}}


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


def test_a_tailwind_of_their_own_does_not_stop_ours():
    """It was the only reason in 27% of the sentences (issue 101, 31 December)."""
    ours = [mon("partner", "tailwind")]
    assert say(ours, [mon("other", "tailwind")]) == ""
    both = say(ours, [mon("other", "tailwind", "taunt")])
    assert "Taunt could stop Tailwind" in both and "match" not in both
    assert say(ours, [mon("other", "tailwind")], Field(sides=TAIL)) == ""


def test_a_weather_setter_on_the_field_has_to_leave_first():
    """Its ability only acts when it comes in."""
    ours = [mon("partner", "raindance")]
    foes = [mon("other", ability="sandstream")]
    out = say(ours, foes)
    assert out == (
        "Plan disruptors: Other (Sand Stream could replace rain if it leaves and "
        "comes back)."
    )
    bench = [state(foes[0], active=False)]
    out = say(ours, foes, foe_states=bench)
    assert out == "Plan disruptors: Other on entry (Sand Stream could replace rain)."
    unseen = [state(foes[0], active=False, hp_fraction=0)]
    out = say(ours, foes, foe_states=unseen)
    assert out == "Plan disruptors: Other if brought (Sand Stream could replace rain)."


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
    from tests.test_review_page import TEXT, YOU, P, answer, row

    sentence = "Plan disruptors: Sinistcha can reverse Trick Room."
    review = P.document(
        answer("replay", {"records": [row(1, plan_disruptors=sentence)]}), TEXT, YOU
    )
    assert review["decisions"][0]["plan_disruptors"] == sentence


def test_pinned_move_metadata():
    from pathlib import Path

    import pytest

    from wpa.durations import FORMAT_MODS
    from wpa.team_sheets import load_dex

    root = Path(__file__).resolve().parents[1] / "pokemon-showdown"
    if not (root / "dist" / "sim" / "dex.js").exists():
        pytest.skip("pinned Showdown build not available")
    dex = load_dex(root, FORMAT_MODS["regma"])
    assert dex.moves["irondefense"]["boosts"]["def"] == 2
    assert dex.moves["tailwind"]["boosts"] is None


def test_advice_explanation_is_not_a_numeric_change():
    from dataclasses import replace

    from tests.test_advise import LOG, TAG, X
    from wpa import advise as AD
    from wpa.engine_api import in_words

    baseline = AD.Advice(
        TAG, 2, "p1", 0.6, [(X, 0.7, 0.3)], [], 1.0, False, typical=0.6
    )
    sentence = "Plan disruptors: Gallade could ignore Defense boosts."
    explained = replace(baseline, plan_disruptors=sentence)
    assert sentence in AD.advice_text(explained, LOG)
    assert explained.choices == baseline.choices and explained.wp == baseline.wp
    assert in_words(explained, LOG)["plan_disruptors"] == sentence


def test_fit_is_separate_from_held_out_sets():
    import pytest

    from wpa.disruptor_eval import evaluate

    def row(tag, unit, result, flag):
        return dict(
            tag=tag,
            plan_set=unit,
            role="p1",
            turn=1,
            format="regma",
            before=0.5,
            result=result,
            plan_disruptors="counter" if flag else "",
        )

    train = [row("a", "one", 0, True), row("b", "two", 1, False)]
    good = [row("c", "three", 0, True), row("d", "four", 1, False)]
    reversed_outcome = [row("c", "three", 1, True), row("d", "four", 1, False)]
    score = evaluate(train, good, draws=30)
    opposite = evaluate(train, reversed_outcome, draws=30)
    assert score["fitted_log_odds_offset"] == opposite["fitted_log_odds_offset"] < 0
    assert score["delta_brier"] < 0 < opposite["delta_brier"]
    assert not score["exploratory_improvement"]  # tiny fixture, not validation evidence
    with pytest.raises(ValueError, match="overlap"):
        evaluate(train, [row("another game", "one", 0, True)])


def test_turn_attribution_adds_sentence_without_changing_the_split(monkeypatch):
    from types import SimpleNamespace

    from tests.test_hidden_attribution import _turn, _Values

    _, baseline = _turn(None)
    original = _Values.__init__
    ours = [mon("partner", "trickroom"), mon("tatsugiri", "tackle")]
    foes = [mon("sinistcha", "trickroom"), mon("other", "tackle")]

    def with_board(self):
        original(self)
        self.resolver = SimpleNamespace(sheets={"p1": ours, "p2": foes})
        self.sides = {"p1": [state(m) for m in ours], "p2": [state(m) for m in foes]}
        self.fld = Field(trickroom=3)

    monkeypatch.setattr(_Values, "__init__", with_board)
    _, records = _turn(None)
    assert "Sinistcha" in records[0]["plan_disruptors"]
    for prior, annotated in zip(baseline, records):
        for k in ("before", "after", "choice", "position", "theirs", "dice"):
            assert prior[k] == annotated[k]
    # Closed-sheet records may not reveal the guessed opposing Trick Room.
    _, closed = _turn("p1")
    assert closed[0]["plan_disruptors"] == ""


def test_own_stats_warning_and_plan_disruptor_coexist(tmp_path, monkeypatch):
    """VGC-100 and VGC-101 both annotate advice without changing WP."""
    from dataclasses import replace
    from types import SimpleNamespace

    from tests.test_own_stats import IGNORED, TAG, hp_log
    from wpa import advise as AD
    from wpa.engine_api import in_words

    log = hp_log(tmp_path, monkeypatch, s3=300)
    pt = SimpleNamespace(wp=0.5, hidden=False, own_stats_warnings=[IGNORED])
    tv = SimpleNamespace(for_role=lambda _r: lambda *_: 0.5, prepare=lambda _p: None)
    even = [((), 1.0)]
    baseline = AD._advice(TAG, 1, "p1", pt, tv, even, even, even, 1.0)
    sentence = "Plan disruptors: Gallade could ignore Defense boosts."
    annotated = replace(baseline, plan_disruptors=sentence)
    text = AD.advice_text(annotated, log, {})
    assert IGNORED in text and sentence in text
    assert "300 HP" not in text
    assert annotated.own_stats_warnings == baseline.own_stats_warnings == [IGNORED]
    assert annotated.wp == baseline.wp and annotated.choices == baseline.choices
    assert in_words(annotated, log)["plan_disruptors"] == sentence
