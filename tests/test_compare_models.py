"""Issue 56: the present models against new ones, on games neither has learnt from."""

from __future__ import annotations

import gzip
import json

import numpy as np
import pytest

from wpa import compare_models as C


def games(n=3000, rows=6, seed=0):
    """Rows of `n` sets: who won, what a good model says, and what a worse one says."""
    rng = np.random.default_rng(seed)
    unit = np.repeat([f"set-{i}" for i in range(n)], rows)
    true = np.repeat(rng.uniform(0.1, 0.9, n), rows)
    y = np.repeat(rng.uniform(size=n), rows) < true
    good = np.clip(true + rng.normal(0, 0.02, n * rows), 0.01, 0.99)
    poor = np.clip(0.5 + 1.6 * (true - 0.5), 0.01, 0.99)  # far too sure
    return good, poor, y.astype(float), unit


def test_a_difference_with_its_interval_draws_whole_sets():
    good, poor, y, unit = games()
    got = C.difference(C.losses(good, y)["brier"] - C.losses(poor, y)["brier"], unit)
    assert got["low"] < got["difference"] < got["high"] < 0
    # ten copies of every row are not ten times the evidence
    copies = np.tile(C.losses(good, y)["brier"] - C.losses(poor, y)["brier"], 10)
    again = C.difference(copies, np.tile(unit, 10))
    assert again["low"] == pytest.approx(got["low"], abs=2e-4)
    assert got["sets"] == 3000


def test_what_a_measure_says():
    def said(low, high, higher=False):
        return C.says({"difference": 0, "low": low, "high": high}, higher)

    assert said(-0.02, -0.01) == "better"
    assert said(0.01, 0.02) == "worse"
    assert said(-0.01, 0.02) == "not told apart"
    few = {"difference": -1, "low": -2, "high": -1, "sets": 12}
    assert C.says(few) == "too few sets"
    # for a share right, more is better
    assert said(0.01, 0.02, higher=True) == "better"
    assert said(-0.02, -0.01, higher=True) == "worse"


def test_the_win_model_is_judged_whole_by_turn_and_by_rating():
    good, poor, y, unit = games()
    turn = np.tile(np.arange(1, 7), 3000)
    rating = np.repeat(np.where(np.arange(3000) % 3 == 0, 1550, 1250), 6)
    got = C.win_model(good, poor, y, unit, turn, rating)
    assert got["all"]["brier"]["says"] == "better"
    assert got["all"]["log loss"]["says"] == "better"
    assert got["all"]["calibration"]["new"] < got["all"]["calibration"]["old"]
    assert set(got) >= {"all", "turn 1", "turns 2-3", "turns 4-6", "1500+", "1300+"}
    assert got["1500+"]["brier"]["sets"] == 1000
    # the same model twice is not told apart, and gives no difference
    same = C.win_model(good, good, y, unit, turn, rating)["all"]["brier"]
    assert (same["difference"], same["says"]) == (0, "not told apart")


def test_choices_are_paired_one_by_one():
    # each: the chance given to every option, and the one chosen
    new = [([0.7, 0.3], 0), ([0.2, 0.8], 1), ([0.6, 0.4], 0)] * 40
    old = [([0.5, 0.5], 0), ([0.5, 0.5], 1), ([0.5, 0.5], 0)] * 40
    unit = [f"s{i}" for i in range(120)]
    got = C.choices(new, old, unit)
    assert got["log chance"]["says"] == "better" and got["log chance"]["sets"] == 120
    assert got["likeliest right"]["new"] == 1
    with pytest.raises(ValueError, match="not the same choices"):
        C.choices(new[:-1], old, unit)
    with pytest.raises(ValueError, match="not the same choices"):
        C.choices([([0.7, 0.3], 1), *new[1:]], old, unit)


def measures(**change):
    base = {
        "win model": {"all": {"brier": "better", "log loss": "better"}},
        "leads": {"all": {"log chance": "not told apart"}},
    }
    base["win model"]["all"].update(change)
    return {
        part: {
            what: {
                group: {k: {"says": v} for k, v in m.items()} for group, m in g.items()
            }
            for what, g in base.items()
        }
        for part in ("validation", "hold-out")
    }


def test_the_rule_of_the_ticket():
    good = C.verdict(measures())
    assert good["recommend"] and not good["why"]
    # a win model that isn't clearly better is not enough
    got = C.verdict(measures(brier="not told apart"))
    assert not got["recommend"] and "win model" in got["why"][0]
    # nor is one that is worse anywhere
    worse = measures()
    worse["hold-out"]["leads"]["all"]["log chance"]["says"] = "worse"
    got = C.verdict(worse)
    assert not got["recommend"] and got["why"] == ["hold-out, leads, all: log chance"]
    # small groups are reported, and do not decide
    small = measures()
    small["hold-out"]["win model"]["1500+"] = {"brier": {"says": "worse"}}
    assert C.verdict(small)["recommend"]


def test_the_games_to_compare_on_are_put_apart(tmp_path):
    held = tmp_path / "held_out"
    held.mkdir()
    log = "|player|p1|A|1|1400\n|player|p2|B|1|1420\n|win|A\n"
    name = "logs_gen9championsvgc2026regmd.json"
    tags = [f"gen9championsvgc2026regmd-{i}" for i in range(9)]
    (held / name).write_text(json.dumps({t: [1, log] for t in tags[:5]}), "utf-8")
    (held / "new_pairing.json").write_text(json.dumps(tags[:3]), "utf-8")
    kinds = dict(zip(tags[5:], ("train", "validation", "test", "validation")))
    kinds["gen9championsvgc2026regmc-1"] = "validation"  # another format's
    (tmp_path / "splits.json").write_text(json.dumps({"games": kinds}), "utf-8")
    (tmp_path / "logs").mkdir()
    with gzip.open(tmp_path / "logs/part-000.jsonl.gz", "wt", encoding="utf-8") as f:
        f.writelines(json.dumps({"tag": t, "log": log}) + "\n" for t in kinds)

    out = tmp_path / "compare"
    n = C.prepare(tmp_path, out, shards=2)
    assert n == {"hold-out": 3, "validation": 2, "a pairing that was trained on": 2}

    def written(part):
        splits = json.loads((out / part / "splits.json").read_text("utf-8"))["games"]
        assert set(splits.values()) == {"validation"}
        seen = []
        for g in sorted((out / part / "logs").glob("part-*.jsonl.gz")):
            with gzip.open(g, "rt", encoding="utf-8") as lines:
                seen += [json.loads(x)["tag"] for x in lines]
        assert sorted(seen) == sorted(splits)
        return sorted(seen)

    assert written("held") == tags[:3]
    # neither a training game nor one of the closed test split
    assert written("val") == [tags[6], tags[8]]
    # a hold-out game must not be in the split file the new models learnt from
    kinds[tags[0]] = "train"
    (tmp_path / "splits.json").write_text(json.dumps({"games": kinds}), "utf-8")
    with pytest.raises(ValueError, match="1 held-back game is in the split file"):
        C.prepare(tmp_path, out, shards=2)


def test_the_report_says_it_in_words():
    good, poor, y, unit = games()
    turn, rating = np.ones(len(y), int), np.full(len(y), 1400)
    win = C.win_model(good, poor, y, unit, turn, rating)
    parts = {"validation": {"win model": win}, "hold-out": {"win model": win}}
    text = C.in_words({"parts": parts, "verdict": C.verdict(parts)})
    assert "The new models are better by the ticket's rule" in text
    assert "hold-out" in text and "Brier" in text and "better" in text
    # which decides nothing by itself
    assert "Ed decides" not in text and "product owner decides" in text
