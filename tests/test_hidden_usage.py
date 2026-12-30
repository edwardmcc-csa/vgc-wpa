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
FLO = (
    "Floette-Eternal||{}|FlowerVeil|"
    "Moonblast,Protect,LightofRuin,DazzlingGleam||||||50|"
)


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
        for tag, (partition, text) in games.items():
            # The test partition may exist in the same shard; don't even
            # require its log field in a train or validation-only command.
            row = {"tag": tag} if partition == "test" else {"tag": tag, "log": text}
            f.write(json.dumps(row) + "\n")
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
    from dataclasses import replace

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
        {"regmd": DEX},
        {"regmd": Durations("t", {}, {})},
        {"regmd": {}},
        None,
        EmptyUsage(),
        None,
        None,
        {"regmd": predict},
        groups="A",
    )
    hidden = replace(tools, hidden=H.SetStore(legacy(tmp_path)))
    changed_hidden = U.with_training_usage(hidden, artifact)
    changed = replace(changed_hidden, hidden=None)
    assert U.with_training_usage(tools, artifact) is tools
    assert changed.store is tools.store
    tag = TAG.replace("regma", "regmd")
    replay = AD.up_to_turn(LOG.replace("Reg M-A", "Reg M-D"), 2)
    before = AD._point(tag, replay, "regmd", tools, "p1", "turn")
    after = AD._point(tag, replay, "regmd", changed, "p1", "turn")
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


def test_mega_ability_is_the_pre_evolution_one_and_stale_sibling_is_excluded(
    corpus, tmp_path
):
    from dataclasses import replace

    from wpa import hidden_usage as U

    dex = DEX
    data = U.build(*corpus, dex)
    # Only the Mega variant was observed for this family; its base ability
    # differs from the default. A huge old plain count must not win instead.
    data["data"].pop("floetteeternal")
    data["data"]["floettemega"]["Abilities"] = {"symbiosis": 2}
    artifact = tmp_path / "fresh.json"
    U.write(data, artifact)

    class Old:
        def for_game(self, tag, text):
            return {"floetteeternal": H.SetUsage(100000, {}, {"choicescarf": 1.0}, {})}

    fresh = U.TrainingSetStore(Old(), artifact, dex)
    row = SheetMon(1, "floetteeternal", "", "", (), "")
    sets = fresh.for_game(f"{MD}-1", WHEN)
    assert "floetteeternal" not in sets
    guess = H.belief_sheet([row], sets, dex)[0]
    assert guess.item == "floettite" and guess.ability == "symbiosis"
    from wpa import book as BK

    player = BK.Player(
        mons={
            "floetteeternal": BK.Shown(
                games=1, items={"floettite": 1}, abilities={"flowerveil": 1}
            )
        }
    )
    personal = BK.player_sets(sets, player, dex)
    assert H.belief_sheet([row], personal, dex)[0].ability == "flowerveil"

    assert (
        H.belief_sheet([replace(row, ability="flowerveil")], sets, dex)[0].ability
        == "flowerveil"
    )


def test_opponent_book_and_multicore_turn_get_the_same_hidden_store(
    corpus, tmp_path, monkeypatch
):
    import pickle
    from types import SimpleNamespace

    from wpa import book as BK
    from wpa import cores as K
    from wpa import hidden_usage as U

    artifact = tmp_path / "fresh.json"
    U.write(U.build(*corpus, DEX), artifact)
    old = H.SetStore(legacy(tmp_path))
    tools = A.Tools({"regmd": DEX}, {}, {}, None, object(), None, None, {}, hidden=old)
    monkeypatch.setattr(M, "_tools", lambda models: tools)
    options = M.parser().parse_args(["--training-hidden-usage", str(artifact)])
    changed = M.side_tools(options)
    player = BK.Player(
        "Other", games=1, mons={"rillaboom": BK.Shown(games=1, items={"choiceband": 1})}
    )
    book = BK.BookStore(changed.hidden, BK.Book({"other": player}), DEX, ["Me"])
    tag = f"{MD}-1"
    text = WHEN + "|player|p1|Me|1|\n|player|p2|Other|2|\n"
    sets = book.for_game(tag, text)
    assert sets["rillaboom"].items["assaultvest"] > 0
    assert sets["rillaboom"].items["choiceband"] == 1.0
    # The real worker entry point consumes the exact serialized matching
    # snapshot, after the book overlay, instead of reloading stale usage.
    turn = pickle.loads(pickle.dumps(K.Turn(tag, text, "regmd", "p1", sets)))

    def point(tag, log, fmt, worker, role, at):
        assert worker.store is tools.store
        assert worker.hidden.for_game(tag, log) == sets
        return SimpleNamespace(rv=None, sides={}, fld=None, bw=None)

    monkeypatch.setattr(AD, "_point", point)
    built = K.build_turn(tools, turn)
    assert built.tools.hidden.for_game(tag, text) == sets


def test_validation_scores_exact_item_share_and_rejects_nonvalidation_turns(
    corpus, tmp_path
):
    from wpa import hidden_usage as U

    folder, split = corpus
    tag = f"{MD}-101"
    sample = (
        LOG.replace("Reg M-A", "Reg M-D")
        .replace("BlackGlasses", "AssaultVest")
        .replace("\n|start", "\n|\n|start")
    )
    with gzip.open(folder / "part-001.jsonl.gz", "wt") as f:
        f.write(json.dumps({"tag": f"{MD}-100", "log": sample}) + "\n")
        f.write(json.dumps({"tag": tag, "log": sample}) + "\n")
    where = json.loads(split.read_text())
    where["games"].update({f"{MD}-100": "train", tag: "validation"})
    split.write_text(json.dumps(where))
    artifact = tmp_path / "fresh.json"
    U.write(U.build(folder, split, DEX), artifact)
    old = H.SetStore(legacy(tmp_path))
    fresh = U.TrainingSetStore(old, artifact, DEX)
    stores = {"old": old, "training": fresh}
    table = Durations("t", {}, {})
    games = [(tag, sample)]
    got = U.evaluate(games, stores, DEX, table, [(tag, 1, "p2")])
    assert got["positions"] == 1
    assert got["scores"]["old"]["av_miss_rate"] == 1
    assert got["scores"]["training"]["av_miss_rate"] == 0
    assert (
        got["scores"]["training"]["mean_real_item_probability"]
        > got["scores"]["old"]["mean_real_item_probability"]
    )
    with pytest.raises(ValueError, match="not in validation"):
        U.evaluate(games, stores, DEX, table, [(f"{MD}-100", 1, "p2")])


def test_stale_fallback_notice_after_other_formats_usage_is_cached(tmp_path):
    import warnings

    folder = legacy(tmp_path)
    old = folder / f"2026-11-{MD}-1500.json"
    old.rename(folder / "2026-10-gen9championsvgc2026regmc-1500.json")
    store = H.SetStore(folder)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        store.for_game("gen9championsvgc2026regmc-1", WHEN)
    assert not caught
    with pytest.warns(RuntimeWarning, match="older season"):
        store.for_game(f"{MD}-1", WHEN)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        store.for_game(f"{MD}-2", WHEN)
    assert not caught


# --------------------------------------------------------------------------
# Each player's team counts once (review of pull request 130)
# --------------------------------------------------------------------------


def named(text, p1="Ann", p2="Bob"):
    return f"|player|p1|{p1}|1|\n|player|p2|{p2}|2|\n" + text


@pytest.fixture
def repeated(tmp_path):
    """Ann plays the same six in three games, once with another item; Cyd has the same
    six Pokemon. Bob is always the other side."""
    folder = tmp_path / "logs"
    folder.mkdir()
    texts = [
        named(log("Leftovers")),
        named(log("Leftovers")),
        named(log("LifeOrb"), "ANN "),
        named(log("AssaultVest"), "Cyd"),
    ]
    with gzip.open(folder / "part-000.jsonl.gz", "wt") as f:
        for n, text in enumerate(texts):
            f.write(json.dumps({"tag": f"{MD}-{n}", "log": text}) + "\n")
    split = tmp_path / "splits.json"
    split.write_text(json.dumps({"games": {f"{MD}-{n}": "train" for n in range(4)}}))
    return folder, split


def test_a_players_team_counts_once_however_often_it_was_played(repeated):
    from wpa import hidden_usage as U

    built = U.build(*repeated, DEX)
    assert built["data"]["rillaboom"]["Items"] == {"leftovers": 1, "assaultvest": 1}
    assert built["data"]["floettemega"]["Raw count"] == 1  # Bob's, four times the same
    assert (built["games"], built["teams"], built["repeats"]) == (4, 3, 5)
    assert built["slots"] == 3


def test_no_name_is_written(repeated, tmp_path):
    from wpa import hidden_usage as U

    path = tmp_path / "fresh.json"
    U.write(U.build(*repeated, DEX), path)
    text = path.read_text(encoding="utf-8").lower()
    assert not any(name in text for name in ("ann", "bob", "cyd"))


def test_a_game_without_names_always_counts(corpus):
    from wpa import hidden_usage as U

    built = U.build(*corpus, DEX)
    assert (built["teams"], built["repeats"]) == (6, 0)


def test_the_check_counts_a_players_team_once_too(tmp_path):
    from wpa import hidden_usage as U

    sample = LOG.replace("Reg M-A", "Reg M-D").replace("\n|start", "\n|\n|start")
    stores = {"old": H.SetStore(legacy(tmp_path))}
    table = Durations("t", {}, {})

    def score(games, turns=None):
        got = U.evaluate(games, stores, DEX, table, turns)
        return got["positions"], got["scores"]["old"]["rare_total"], got["repeats"]

    once = score([(f"{MD}-1", sample)])
    assert once[2] == 0 < once[0]
    assert score([(f"{MD}-1", sample), (f"{MD}-2", sample)]) == (*once[:2], 2)
    # named turns are what was asked for: all of them count
    asked = [(f"{MD}-1", 1, "p2"), (f"{MD}-2", 1, "p2")]
    assert score([(f"{MD}-1", sample), (f"{MD}-2", sample)], asked)[0] == 2


def test_with_the_new_numbers_the_notice_is_only_about_the_gaps(corpus, tmp_path):
    import warnings

    from wpa import hidden_usage as U

    artifact = tmp_path / "fresh.json"
    U.write(U.build(*corpus, DEX), artifact)
    old = H.SetStore(legacy(tmp_path))
    fresh = U.TrainingSetStore(old, artifact, DEX)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        fresh.for_game(f"{MD}-1", WHEN)
        fresh.for_game(f"{MD}-2", WHEN)
    (told,) = [str(w.message) for w in caught]
    assert told.startswith("Only Pokemon that this season's games don't have")
    # and the old numbers by themselves still say what they are
    with pytest.warns(RuntimeWarning, match="may be stale"):
        old.for_game(f"{MD}-1", WHEN)


def test_the_click_file_has_windows_line_endings():
    from pathlib import Path

    raw = Path(__file__).parents[1] / "scripts" / "verify_hidden_usage.cmd"
    lines = raw.read_bytes().split(b"\n")[:-1]
    assert lines and all(x.endswith(b"\r") for x in lines)


def test_a_file_counted_the_old_way_asks_to_be_built_again(corpus, tmp_path):
    from wpa import hidden_usage as U

    path = tmp_path / "old.json"
    data = U.build(*corpus, DEX)
    U.write({**data, "schema": 1}, path)
    with pytest.raises(ValueError, match="build it again"):
        U.load(path)
    U.write(data, path)
    assert U.load(path) == data
