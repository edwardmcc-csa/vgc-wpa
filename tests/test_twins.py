"""Issue 56, criterion 6: the bot against its twin. Both sides are the same bot;
each thing under test (the new models, a switch) is on for exactly one of them,
so every game says something about each of them."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

import pytest

from wpa import matches as M
from wpa import twins as T


def _parse(*argv: str):
    return M.parser().parse_args(list(argv))


# -- the bot's own models ------------------------------------------------------


def test_the_bot_can_play_with_another_folder_of_models():
    a = _parse("--vs", "engine", "--models", "models_md2")
    assert M.run_name(a) == "engine-models_md2"
    o = M.engine_options("models_md2")
    new = Path("models_md2")
    assert o.models == new / "win" and o.public_models == new / "hidden"
    for name in ("bring", "policy", "leads", "replace"):
        assert getattr(o, name) == new / f"{name}.json"


def test_without_it_the_models_are_the_ones_of_today():
    assert M.run_name(_parse("--vs", "engine")) == "engine"
    o = M.engine_options()
    assert o.policy == Path("models_v4/policy.json")
    assert o.public_models == Path("models_v4_preview")


def test_the_workers_load_the_same_models_as_the_bot(monkeypatch):
    """`--cores`: a turn's pairs are worked out by processes with tools of their own."""
    from wpa import cores as K

    asked = []
    monkeypatch.setattr(M, "_tools", lambda models=None: asked.append(models))
    K.default_tools("models_md2")
    K.default_tools()
    assert asked == ["models_md2", None]


def test_a_missing_folder_of_models_is_said_plainly(tmp_path):
    with pytest.raises(SystemExit, match="models_nowhere"):
        M.check_models(tmp_path / "models_nowhere")
    (tmp_path / "win" / "regmd").mkdir(parents=True)
    (tmp_path / "policy.json").write_text("{}")
    M.check_models(tmp_path)  # enough of them


# -- the twin ------------------------------------------------------------------


def test_the_twin_is_the_same_bot_with_its_own_switches():
    a = _parse(
        *("--vs", "twin", "--cores", "2", "--mega-four", "--lead-turns"),
        *("--format", "regmd", "--duels", "--theirs", "--whole-sets --skip-rare"),
    )
    b = M.twin_of(a)
    assert (b.duels, bool(b.whole_sets), b.skip_rare, b.models) == (
        False,
        True,
        True,
        None,
    )
    assert (b.cores, b.mega_four, b.lead_turns, b.format) == (2, True, True, "regmd")
    assert a.duels and not a.whole_sets  # the bot's own are left alone
    assert M.run_name(a).endswith("-duels-against-wholesets-skiprare")


def test_a_twin_without_switches_is_the_plain_bot():
    a = _parse("--vs", "twin", "--duels")
    assert M.run_name(a) == "twin-duels-against-plain"
    assert not M.twin_of(a).duels


def test_only_what_is_under_test_can_differ():
    a = _parse("--vs", "twin", "--theirs", "--cores 6")
    with pytest.raises(SystemExit, match="--cores"):
        M.twin_of(a)


def test_a_twin_that_runs_out_of_time_has_lost():
    row = {
        "k": 0,
        "vs": "twin-duels-against-plain",
        "won": True,
        "inactive": "opponent",
        "crashed": "",
        "decisions": [],
    }
    assert "1 wins of 1 games" in M.summary([row])
    assert "0 wins of 0 games" in M.summary([{**row, "vs": "engine"}])


# -- which games ---------------------------------------------------------------


def test_each_thing_is_on_for_exactly_one_side_of_every_run():
    for run in T.runs():
        assert set(run.ours) | set(run.theirs) == set(T.SWITCHES)
        assert not set(run.ours) & set(run.theirs)


def test_a_round_is_fair_to_every_thing_under_test():
    """In a round each thing is on for the bot as often as for its twin, and any
    two are together as often as apart."""
    every = T.runs()
    assert len(every) == 16 and len({r.ours for r in every}) == 16
    for part in (every[:8], every[8:]):
        for s in T.SWITCHES:
            assert sum(s in r.ours for r in part) == 4
            for t in T.SWITCHES:
                if s != t:
                    both = sum((s in r.ours) == (t in r.ours) for r in part)
                    assert both == 4


def test_the_rounds_go_on_where_the_last_night_stopped():
    first = T.plan(rounds=1, games=20)
    assert [n for _r, n in first] == [20] * 8
    four = T.plan(rounds=4, games=20)
    assert four[:8] == first
    assert Counter(n for _r, n in four) == {20: 16, 40: 16}
    assert [r for r, _n in four[16:]] == [r for r, _n in four[:16]]


def test_a_run_is_played_by_the_matches_as_asked():
    run = T.runs()[0]
    argv = T.argv(run, 20, Path("reports/twins"), Path("logs"), models="models_md2")
    a = M.parser().parse_args(argv)
    assert (a.vs, a.games, a.format) == ("twin", 20, "regmd")
    on = {"models": bool(a.models), "whole-sets": bool(a.whole_sets)}
    on |= {"duels": a.duels, "skip-rare": a.skip_rare}
    assert {k for k, v in on.items() if v} == set(run.ours)
    b = M.twin_of(a)
    on = {"models": bool(b.models), "whole-sets": bool(b.whole_sets)}
    on |= {"duels": b.duels, "skip-rare": b.skip_rare}
    assert {k for k, v in on.items() if v} == set(run.theirs)


# -- what they say -------------------------------------------------------------


def _run(folder: Path, run, results: str) -> None:
    a = M.parser().parse_args(T.argv(run, 20, folder, folder / "logs"))
    out = folder / M.run_name(a)
    out.mkdir(parents=True)
    turn = {"kind": "turn", "seconds": 30.0, "stopped": True, "why": ""}
    rows = [
        {
            "k": k,
            "vs": M.run_name(a),
            "won": {"w": True, "l": False, "?": None}[x],
            "crashed": "" if x != "?" else "unfinished",
            "decisions": [turn, {**turn, "seconds": 10.0}],
        }
        for k, x in enumerate(results)
    ]
    text = "\n".join(json.dumps(r) for r in rows)
    (out / "part-0.jsonl").write_text(text, encoding="utf-8")


def test_a_game_counts_for_the_side_that_had_the_thing_on(tmp_path):
    every = T.runs()
    ours = next(r for r in every if "duels" in r.ours and "models" in r.theirs)
    _run(tmp_path, ours, "wwwl?")
    got = T.count(tmp_path)
    assert got["duels"].wins == 3 and got["duels"].games == 4
    assert got["models"].wins == 1 and got["models"].games == 4


def test_the_time_of_both_sides_is_reported(tmp_path):
    """The bot thinks 30 s and 10 s, its twin 4 s: with a thing on for the bot,
    "with it" is the bot's time and "without" the twin's."""
    run = T.runs()[0]
    _run(tmp_path, run, "wl")
    folder = next(tmp_path.glob("twin-*"))
    theirs = {"kind": "turn", "seconds": 4.0, "stopped": False, "why": "late"}
    rows = [json.dumps({"k": k, "decisions": [theirs]}) for k in range(2)]
    (folder / "opp-part-0.jsonl").write_text("\n".join(rows), encoding="utf-8")
    text = T.report(tmp_path)
    line = next(x for x in text.split("\n") if x.startswith("  " + T.SWITCHES["duels"]))
    assert line.split()[-4:] == ["20,", "100%", "4,", "0%"]
    assert "2 of 6 choices weren't the engine's own" in text


def test_the_report_says_plainly_what_is_known(tmp_path):
    _run(tmp_path, T.runs()[0], "w" * 40)
    text = T.report(tmp_path)
    on = T.runs()[0].ours[0]
    assert T.SWITCHES[on] in text and "40 of 40" in text and "wins more" in text
    assert "games with no result" not in text
    assert T.report(tmp_path / "nothing") == "No games played yet."


def test_a_close_result_is_not_called_a_win(tmp_path):
    _run(tmp_path, T.runs()[0], "wl" * 10)
    assert "not told apart" in T.report(tmp_path)
    assert "wins more" not in T.report(tmp_path)
