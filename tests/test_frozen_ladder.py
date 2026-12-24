"""Issue 2: a ladder run tied to one frozen engine. The 223 games of 9 to 14
December were played by an engine that changed along the way, and no row says
which version played it."""

from __future__ import annotations

import json

import pytest

from wpa import baseline_manifest as BM
from wpa import ladder as L
from wpa.baseline_export import summarize


@pytest.fixture
def engine(monkeypatch):
    """The engine as `snapshot` would find it, changed by the test."""
    now = {"commit": "aaa", "inputs": {"models": "1"}, "changed_files": {}}

    def snapshot(settings, inputs=()):
        return {**now, "settings": dict(settings)}

    monkeypatch.setattr(BM, "snapshot", snapshot)
    return now


def options(*args):
    return L.settings(L.parser().parse_args(["--format", "regmd", *args]))


def test_the_first_run_writes_the_freeze_and_the_next_plays_under_it(tmp_path, engine):
    path = tmp_path / "freeze.json"
    a = options("--freeze", str(path), "--games", "40")
    first = L.frozen(a)
    assert path.exists() and first == BM.freeze_id(path)
    # more games of the same engine: the number of games is not a setting
    assert L.frozen(options("--freeze", str(path), "--games", "10")) == first


def test_a_changed_engine_does_not_play_under_an_old_freeze(tmp_path, engine):
    path = tmp_path / "freeze.json"
    L.frozen(options("--freeze", str(path)))
    engine["commit"] = "bbb"
    with pytest.raises(SystemExit, match="commit: aaa -> bbb"):
        L.frozen(options("--freeze", str(path)))
    engine["commit"] = "aaa"
    with pytest.raises(SystemExit, match="mega_four"):
        L.frozen(options("--freeze", str(path), "--mega-four"))


def test_a_run_without_a_freeze_has_none():
    assert L.frozen(options()) is None


def row(tag, won, freeze=None, opp="x", rating=1550):
    got = {"tag": tag, "won": won, "opponent": opp, "opp_rating": rating}
    return {**got, "freeze": freeze} if freeze else got


def test_the_export_keeps_runs_of_different_engines_apart():
    rows = [row("1", True), row("2", False, "f1"), row("3", True, "f1")]
    got = summarize(rows)
    assert got["games_by_freeze"] == {"not recorded": 1, "f1": 2}
    only = summarize(rows, freeze="f1")
    assert only["games"] == 2 and only["games_by_freeze"] == {"f1": 2}
    with pytest.raises(ValueError, match="f2"):
        summarize(rows, freeze="f2")


def test_win_rates_have_intervals_and_say_how_often_an_opponent_came_back():
    rows = [row(str(i), i < 5, opp="same" if i < 4 else f"o{i}") for i in range(10)]
    got = summarize(rows)
    lo, hi = got["win_rate_95"]
    assert 0.23 < lo < 0.24 and 0.76 < hi < 0.77  # Wilson, 5 of 10
    assert got["opponent_bands"]["1500+"]["win_rate_95"] == [lo, hi]
    assert got["opponent_bands"]["<1100"]["win_rate_95"] is None
    assert got["distinct_opponents"] == 7
    assert got["most_games_against_one"] == 4
    assert "same" not in json.dumps(got)


def test_the_export_command_takes_the_freeze_file(tmp_path):
    from wpa.baseline_export import main

    freeze = tmp_path / "freeze.json"
    freeze.write_text("{}")
    fid = BM.freeze_id(freeze)
    games = tmp_path / "games.jsonl"
    games.write_text(
        "".join(json.dumps(r) + "\n" for r in [row("1", True), row("2", True, fid)])
    )
    out = tmp_path / "out.json"
    main(
        [str(games), "--format", "regmd", "--revision", "r", "--out", str(out)]
        + ["--freeze", str(freeze)]
    )
    got = json.loads(out.read_text())
    assert got["freeze"] == fid and got["summary"]["games"] == 1
