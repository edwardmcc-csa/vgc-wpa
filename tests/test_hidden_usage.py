"""Issue 98: training-only hidden-set usage, separate from win-model inputs."""

from __future__ import annotations

import gzip
import json

import numpy as np
import pytest

from tests.test_hidden import DEX
from tests.test_replay import LOG, TAG
from wpa import advise as AD
from wpa import attribution as A
from wpa import features as F
from wpa import hidden as H
from wpa import ladder as L
from wpa import matches as M
from wpa import twins as T
from wpa.durations import Durations
from wpa.spreads import UsageStore
from wpa.team_sheets import SheetMon

MD = "gen9championsvgc2026regmd"
WHEN = "|t:|1796256000\n"
RILLA = "Rillaboom||{}|GrassySurge|FakeOut,GrassyGlide,WoodHammer,Uturn||||||50|"
FLO = "Floette-Eternal||{}|FlowerVeil|Moonblast,Protect,LightofRuin,DazzlingGleam||||||50|"


def log(item, stone="Floettite"):
    return (
        WHEN
        + "|showteam|p1|"
        + RILLA.format(item)
        + "\n|showteam|p2|"
        + FLO.format(stone)
        + "\n"
    )


@pytest.fixture
def corpus(tmp_path):
    folder = tmp_path / "logs"
    folder.mkdir()
    games = {
        f"{MD}-1": ("train", log("AssaultVest")),
        f"{MD}bo3-2": ("train", log("AssaultVest", "ChoiceScarf")),
        f"{MD}-3": ("train", log("ChoiceBand")),
        f"{MD}-4": ("validation", log("ChoiceSpecs")),
        f"{MD}-5": ("test", log("LifeOrb")),
        f"{MD}-6": ("train", "|start\n"),
        "gen9championsvgc2026regmc-7": ("train", log("SitrusBerry")),
    }
    with gzip.open(folder / "part-000.jsonl.gz", "wt") as f:
        for tag, (_, text) in games.items():
            f.write(json.dumps({"tag": tag, "log": text}) + "\n")
    split = tmp_path / "splits.json"
    split.write_text(json.dumps({"games": {t: s for t, (s, _) in games.items()}}))
    return folder, split


def legacy(tmp_path):
    folder = tmp_path / "usage_stats"
    folder.mkdir()
    old = {
        "Rillaboom": {
            "Abilities": {"Grassy Surge": 100},
            "Moves": {"Fake Out": 100, "Protect": 100},
            "Items": {"Sitrus Berry": 100},
            "Spreads": {"Adamant:32/32/0/0/0/2": 100},
        },
        "Garchomp": {
            "Abilities": {"Rough Skin": 10},
            "Items": {"Life Orb": 10},
            "Moves": {"Earthquake": 10},
        },
    }
    (folder / f"2026-11-{MD}-1500.json").write_text(json.dumps({"data": old}))
    return folder


def test_training_only_counts_separate_mega_form_and_add_new_items(corpus):
    from wpa import hidden_usage as U

    built = U.build(*corpus, DEX)
    assert built["games_read"] == 4
    assert built["games"] == 3
    assert built["slots"] == 6
    assert built["data"]["rillaboom"]["Items"] == {"assaultvest": 2, "choiceband": 1}
    sets = H.set_usages(built["data"])
    assert sets["rillaboom"].items["assaultvest"] == pytest.approx(2 / 3)
    assert sets["rillaboom"].abilities == {"grassysurge": 1.0}
    assert sets["floettemega"].count == 2
    assert sets["floetteeternal"].count == 1
    assert sum(built["data"]["floettemega"]["Abilities"].values()) == 2
    assert "Spreads" not in built["data"]["rillaboom"]


def test_stale_numbers_are_not_silent(tmp_path):
    base = H.SetStore(legacy(tmp_path))
    with pytest.warns(RuntimeWarning, match="older season"):
        assert base.for_game(f"{MD}-1", WHEN)["rillaboom"].items == {"sitrusberry": 1.0}


def test_fresh_store_replaces_species_without_touching_spreads(corpus, tmp_path):
    from wpa import hidden_usage as U

    folder = legacy(tmp_path)
    original = UsageStore(folder)
    artifact = tmp_path / "fresh.json"
    U.write(U.build(*corpus, DEX), artifact)
    old = H.SetStore(folder)
    tools = A.Tools({"regmd": DEX}, {}, {}, None, original, None, None, {}, hidden=old)
    changed = U.with_training_usage(tools, artifact)
    assert changed.store is original and changed.hidden is not old
    assert changed.predict is tools.predict
    sets = changed.hidden.for_game(f"{MD}-1", WHEN)
    assert sets["rillaboom"].items == pytest.approx(
        {"assaultvest": 2 / 3, "choiceband": 1 / 3}
    )
    assert sets["garchomp"].items == {"lifeorb": 1.0}  # unseen family fallback
    (guess,) = H.belief_sheet([SheetMon(1, "rillaboom", "", "", (), "")], sets, DEX)
    assert guess.item == "assaultvest"
    assert tools.hidden.for_game(f"{MD}-1", WHEN)["rillaboom"].items == {
        "sitrusberry": 1.0
    }
    assert original.for_game(f"{MD}-1", WHEN) == changed.store.for_game(f"{MD}-1", WHEN)
    with pytest.raises(ValueError, match="usage_stats"):
        U.write(U.build(*corpus, DEX), folder / "unsafe.json")


def test_known_sheet_turn_prediction_is_exactly_unchanged(
    monkeypatch, corpus, tmp_path
):
    from wpa import hidden_usage as U

    artifact = tmp_path / "fresh.json"
    U.write(U.build(*corpus, DEX), artifact)

    # Real turn parser, real features and board valuation, fixed predictor in
    # place of the PC-only fitted model. No calculator needed for group A.
    class EmptyUsage:
        def for_game(self, tag, text):
            return {}

    def context(tag, text, game, sheets, dex, calc, store, bring):
        return {
            r: [F.DamageContext(None, {}) for _ in rows]
            for r, rows in game.states.items()
        }

    monkeypatch.setattr(F, "damage_contexts", context)

    def predict(X):
        return 1 / (1 + np.exp(-X.mean(axis=1) / 50))

    tools = A.Tools(
        {"regma": DEX, "regmd": DEX},
        {"regma": Durations("t", {}, {})},
        {"regma": {}},
        None,
        EmptyUsage(),
        None,
        None,
        {"regma": predict},
        groups="A",
    )
    changed = U.with_training_usage(tools, artifact)
    assert changed.hidden is None and changed.store is tools.store
    before = AD._point(TAG, AD.up_to_turn(LOG, 2), "regma", tools, "p1", "turn")
    after = AD._point(TAG, AD.up_to_turn(LOG, 2), "regma", changed, "p1", "turn")
    assert before.wp == after.wp
    assert np.array_equal(
        before.bw.boards([(before.sides["p1"], before.sides["p2"], before.fld)]),
        after.bw.boards([(after.sides["p1"], after.sides["p2"], after.fld)]),
    )


def test_opt_in_switch_and_twin_command_are_not_defaults():
    from wpa.hidden_usage import DEFAULT

    flag = "--training-hidden-usage"
    assert M.parser().parse_args([]).training_hidden_usage is None
    assert L.parser().parse_args([]).training_hidden_usage is None
    assert M.parser().parse_args([flag]).training_hidden_usage == DEFAULT
    assert L.parser().parse_args([flag]).training_hidden_usage == DEFAULT
    a = M.parser().parse_args([flag, "--vs", "twin"])
    assert M.twin_of(a).training_hidden_usage is None
    a.theirs = flag
    assert M.twin_of(a).training_hidden_usage == DEFAULT
    assert "training-hidden-usage" in T.NAMES
    assert "training-hidden-usage" not in T.SWITCHES
    assert T._on(["training-hidden-usage"], T.MODELS) == [flag]


def test_validation_filter_refuses_test_and_training_mixes(corpus):
    from wpa import hidden_usage as U

    assert [tag for tag, _ in U.split_games(*corpus, "validation")] == [f"{MD}-4"]
    with pytest.raises(ValueError, match="test"):
        list(U.split_games(*corpus, "test"))
