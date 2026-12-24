"""Issue 56, criteria 1 and 3: the games downloaded since the corpus, made
ready to train on: none twice, none the repo cannot read, best-of-three sets
whole, and the newest days held back from both the old and the new models."""

from __future__ import annotations

import json

import pytest

from wpa.new_games import cutoff, intake, main, set_of, unseen

BO3 = "gen9championsvgc2026regmdbo3"
BO1 = "gen9championsvgc2026regmd"
DAY = 86_400
HOLD = 1_800_000_000  # the first second of the held-back days


def log(a="A", b="B", sheets=2, set_id=None):
    out = [f"|poke|p1|{a}, L50, M|", f"|poke|p2|{b}, L50, F|"]
    out += [f"|showteam|p{i + 1}|x" for i in range(sheets)]
    if set_id:
        out.append(
            f'|uhtml|bestof|<h2><strong>Game 1</strong> of <a href="/game-bestof3-'
            f'{set_id}">a best-of-3</a></h2>'
        )
    return "\n".join(out)


def rec(tag, when, **kw):
    return {"id": tag, "uploadtime": when, "log": log(**kw)}


def test_a_set_is_read_from_the_games_own_link():
    assert set_of(log(set_id=f"{BO3}-77")) == f"{BO3}-77"
    assert set_of(log()) is None


def test_each_game_is_kept_once_or_left_out_with_its_reason():
    new = [
        rec(f"{BO1}-1", HOLD - DAY),
        rec(f"{BO1}-1", HOLD - DAY),  # saved twice
        rec(f"{BO1}-2", HOLD - DAY),  # in the corpus already
        rec(f"smogtours-{BO3}-3", HOLD - DAY),  # a name the repo cannot read
        rec(f"{BO1}-4", HOLD - DAY, sheets=1),
        rec(f"{BO1}-5", HOLD),
    ]
    got = intake(new, {f"{BO1}-2"}, HOLD)
    assert list(got.keep) == [f"{BO1}-1"]
    assert list(got.held) == [f"{BO1}-5"]
    assert dict(got.left_out) == {
        "already there": 2,
        "a name the repo cannot read": 1,
        "no two team sheets": 1,
    }


def test_a_set_that_runs_into_the_held_back_days_is_held_back_whole():
    sid = f"{BO3}-10"
    new = [
        rec(f"{BO3}-11", HOLD - 60, set_id=sid),
        rec(f"{BO3}-12", HOLD + 60, set_id=sid),
        rec(f"{BO3}-21", HOLD - 60, set_id=f"{BO3}-20"),
    ]
    got = intake(new, set(), HOLD)
    assert set(got.held) == {f"{BO3}-11", f"{BO3}-12"}
    assert set(got.keep) == {f"{BO3}-21"}


def test_a_set_with_a_game_in_the_corpus_is_never_held_back():
    # its other games are what the current models learnt from
    sid = f"{BO3}-10"
    new = [rec(f"{BO3}-12", HOLD + 60, set_id=sid)]
    got = intake(new, {f"{BO3}-11"}, HOLD, corpus_sets={sid})
    assert not got.held
    assert dict(got.left_out) == {"held-back day, but its set is in the corpus": 1}


def test_held_back_games_whose_pairing_was_trained_on_are_marked():
    held = {"g1": [HOLD, log("A", "B")], "g2": [HOLD, log("C", "D")]}
    trained = {"t1": [1, log("B", "A")]}  # the same two teams, sides swapped
    assert unseen(held, trained) == ["g2"]


def test_the_cutoff_is_a_utc_day():
    assert cutoff("2026-12-18") == 1_797_552_000


def test_the_command_writes_the_logs_the_hold_out_and_the_counts(tmp_path):
    old, new, out = tmp_path / "old", tmp_path / "new", tmp_path / "out"
    old.mkdir()
    new.mkdir()
    (old / f"logs_{BO1}.json").write_text(json.dumps({f"{BO1}-1": [1, log("A", "B")]}))
    lines = [
        rec(f"{BO1}-2", cutoff("2026-12-17"), a="E", b="F"),
        rec(f"{BO1}-3", cutoff("2026-12-18"), a="A", b="B"),
        rec(f"{BO1}-4", cutoff("2026-12-19"), a="G", b="H"),
    ]
    text = "".join(json.dumps(x) + "\n" for x in lines) + '{"id": "cut'
    (new / f"logs_{BO1}.jsonl").write_text(text)
    main(
        ["--corpus", str(old), "--new", str(new), "--out", str(out)]
        + ["--hold-from", "2026-12-18"]
    )
    logs = json.loads((out / "battle_logs" / f"logs_{BO1}.json").read_text())
    assert sorted(logs) == [f"{BO1}-1", f"{BO1}-2"]
    held = json.loads((out / "held_out" / f"logs_{BO1}.json").read_text())
    assert sorted(held) == [f"{BO1}-3", f"{BO1}-4"]
    counts = json.loads((out / "counts.json").read_text())
    assert counts["corpus"] == 1 and counts["kept"] == 1 and counts["held_out"] == 2
    assert counts["held_out_new_pairing"] == 1
    assert counts["left_out"] == {"a cut line": 1}
    assert json.loads((out / "held_out" / "new_pairing.json").read_text()) == [
        f"{BO1}-4"
    ]


def test_the_command_never_writes_into_the_corpus(tmp_path):
    here = str(tmp_path)
    args = ["--corpus", here, "--new", here, "--out", here]
    with pytest.raises(SystemExit, match="must not be the corpus"):
        main([*args, "--hold-from", "2026-12-18"])
