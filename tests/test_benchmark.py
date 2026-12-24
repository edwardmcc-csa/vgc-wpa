"""Issue 4: which human games the engine is measured on, fixed before anybody
measures; and how many sets against Day 2 players would show anything."""

from __future__ import annotations

import json

import pytest

from wpa.benchmark import (
    chance_to_pass,
    check,
    choose,
    main,
    rating_shares,
    read_games,
    sets_needed,
    teams_to_play,
)

BO3 = "gen9championsvgc2026regmdbo3"
BO1 = "gen9championsvgc2026regmd"


def log(
    p1, p2, team1, team2, winner="p1", game=None, series=None, ratings=(1400, 1550)
):
    lines = [f"|player|p1|{p1}|1|{ratings[0]}", f"|player|p2|{p2}|2|{ratings[1]}"]
    for role, team in (("p1", team1), ("p2", team2)):
        lines += [f"|poke|{role}|{mon}, L50|" for mon in team]
        lines.append(
            f"|showteam|{role}|" + "]".join(f"{mon}||||Protect" for mon in team)
        )
    if game:
        lines.insert(
            0,
            f"|uhtml|bestof|<h2><strong>Game {game}</strong> of "
            f'<a href="/game-bestof3-{BO3}-{series}">a best-of-3</a></h2>',
        )
    lines += ["|turn|1", f"|win|{p1 if winner == 'p1' else p2}"]
    return "\n".join(lines)


def series(number, p1, p2, t1, t2, winners=("p1", "p1"), **more):
    return {
        f"{BO3}-{number}{i}": [
            100 + i,
            log(p1, p2, t1, t2, w, game=i, series=number, **more),
        ]
        for i, w in enumerate(winners, 1)
    }


A, B, C, D, E = (tuple(f"{x}{i}" for i in range(6)) for x in "ABCDE")


def test_only_games_that_no_model_can_know_are_chosen():
    trained = read_games(series(1, "Old", "Older", A, B))
    held = read_games(
        {
            **series(2, "New", "Newer", A, B),  # a pairing that was trained on
            **series(3, "Old", "Newer", A, C),  # new pairing, known team and player
            **series(4, "Fresh", "Fresher", C, D),  # nothing known
        }
    )
    got = choose(held, trained)
    assert {u: r["strict"] for u, r in got["units"].items()} == {
        f"{BO3}-3": False,
        f"{BO3}-4": True,
    }
    assert got["left_out"] == {"a team pairing the models learnt from": 1}


def test_a_set_with_a_game_missing_is_not_a_set():
    whole = series(5, "a", "b", A, C, ("p1", "p2", "p1"))
    cut = dict(list(series(6, "c", "d", B, D, ("p1", "p2", "p1")).items())[:2])
    unfinished = {f"{BO1}-9": [1, log("e", "f", E, D).replace("|win|e", "")]}
    got = choose(read_games({**whole, **cut, **unfinished}), [])
    assert list(got["units"]) == [f"{BO3}-5"]
    assert got["left_out"] == {"a set not complete": 1, "a game without a result": 1}


def test_no_player_and_no_team_is_in_both_groups():
    held = read_games(
        {
            f"{BO1}-1": [1, log("Solo", "Duo", A, B)],
            **series(2, "SOLO!", "other", C, D),  # the same player, other spelling
            **series(3, "x", "y", A, E),  # the same team
            **series(4, "v", "w", C, E),
        }
    )
    got = choose(held, [])
    assert {u: r["group"] for u, r in got["units"].items()} == {
        f"{BO1}-1": "closed",
        f"{BO3}-4": "bo3",
    }
    assert got["left_out"] == {"a player or team of the closed-sheet games": 2}


def test_a_set_played_under_the_single_game_name_is_a_set():
    held = {
        t.replace(BO3, BO1): [w, x.replace(BO3, BO1)]
        for t, (w, x) in series(4, "v", "w", C, E).items()
    }
    got = choose(read_games(held), [])
    assert [r["group"] for r in got["units"].values()] == ["bo3"]
    assert list(rating_shares(read_games(held), (1500,))) == ["single games"]


def test_the_digest_binds_the_games_and_names_nobody():
    held = series(4, "Fresh", "Fresher", C, D)
    one = choose(read_games(held), [])
    assert one == choose(read_games(dict(reversed(held.items()))), [])
    changed = {t: [w, x.replace("Protect", "Detect")] for t, (w, x) in held.items()}
    assert choose(read_games(changed), [])["digest"] != one["digest"]
    assert "fresh" not in json.dumps(one).lower()


def test_check_says_when_a_frozen_game_was_trained_on_or_changed():
    held = read_games(series(4, "Fresh", "Fresher", C, D))
    plan = choose(held, [])
    assert check(plan, held, []) == []
    # the same set, or only the same two teams, among the training games
    again = read_games(series(8, "q", "r", D, C))
    assert "trained on" in check(plan, held, held)[0]
    assert "trained on" in check(plan, held, again)[0]
    other = read_games(series(4, "Fresh", "Fresher", C, D, ("p2", "p2")))
    assert "changed" in check(plan, other, [])[0]
    assert "missing" in check(plan, [], [])[0]


def test_ratings_are_counted_once_per_player():
    held = read_games(
        {
            f"{BO1}-1": [1, log("a", "b", A, B, ratings=(1700, 1200))],
            f"{BO1}-2": [2, log("a", "c", A, B, ratings=(1480, 1500))],  # a's latest
            f"{BO1}-3": [3, log("d", "e", A, B, ratings=("", 1300))],
        }
    )
    got = rating_shares(held, (1300, 1500))["single games"]
    assert got["players"] == 4
    assert got["share_at_least"] == {"1300": 0.75, "1500": 0.25}


def test_teams_to_play_are_new_and_the_best_players_first():
    held = read_games(
        {
            **series(1, "a", "b", A, B, ratings=(1500, 1600)),
            **series(2, "c", "d", C, D, ratings=(1700, 1100)),
        }
    )
    got = teams_to_play(
        choose(held, []),
        held,
        trained=read_games(series(9, "z", "y", B, E)),
        pool=[{"species": list(D)}],
        tags_of=lambda packed: {"sun"} if packed[0] in "ABC" else {"rain"},
        each=1,
    )
    assert [(t["archetype"], tuple(t["species"])) for t in got] == [("sun", C)]
    assert got[0]["packed"].startswith("C0|")


def test_how_many_sets_are_enough():
    # the analysis in wpa.human_sets asks for more than the floor by a margin that
    # shrinks with the number of sets; at 100 an equal player mostly fails it
    assert chance_to_pass(100, 0.5, 0.4) < 0.4
    assert chance_to_pass(1000, 0.5, 0.4) > 0.99
    assert chance_to_pass(100, 0.3, 0.4) < 0.001  # a weaker one never gets through
    n = sets_needed(0.8, 0.5, 0.4)
    assert chance_to_pass(n, 0.5, 0.4) >= 0.8
    assert 150 < n < 400
    # five sets against each opponent say less than one
    assert sets_needed(0.8, 0.5, 0.4, per_opponent=5) > 2 * n


def test_from_the_command_line(tmp_path, capsys):
    held, trained, out = (tmp_path / x for x in ("held", "trained", "out"))
    for folder, games in (
        (held, series(4, "Fresh", "Fresher", C, D)),
        (trained, series(1, "Old", "Older", A, B)),
    ):
        folder.mkdir()
        (folder / f"logs_{BO3}.json").write_text(json.dumps(games), encoding="utf-8")
    args = ["--held", str(held), "--trained", str(trained), "--out", str(out)]
    main([*args, "--no-archetypes"])
    counts = json.loads((out / "counts.json").read_text(encoding="utf-8"))
    assert (
        counts["groups"]["bo3"]["sets"] == 1 and counts["groups"]["bo3"]["games"] == 2
    )
    assert "fresh" not in (out / "counts.json").read_text(encoding="utf-8").lower()
    with pytest.raises(SystemExit):  # a freeze is never written over
        main([*args, "--no-archetypes"])
    main([*args, "--check"])
    assert "Nothing has changed" in capsys.readouterr().out
    with pytest.raises(SystemExit):
        main(
            ["--held", str(held), "--trained", str(held), "--out", str(out), "--check"]
        )
