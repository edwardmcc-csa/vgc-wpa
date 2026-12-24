"""#45: what a rating stands for, inside its own ladder only. Every number here is made
up; no real player, game or rating is used."""

from __future__ import annotations

import json
from copy import deepcopy

import pytest

from wpa import rating_standing as S
from wpa.capture_context import histories

DAY = 86400
SHOWDOWN = {
    "platform": "showdown",
    "season": "2026-12",
    "format": "regmd",
    "match_format": "bo3",
}
CHAMPIONS = {**SHOWDOWN, "platform": "champions", "season": "M-4"}


def people(where, ratings, **more):
    return {
        **where,
        "taken": "2026-12-20T00:00:00Z",
        "source": "made up for a test",
        "covers": "everybody",
        "ratings": list(ratings),
        **more,
    }


# 1,000 players each; the same number means something else on each ladder
LOW = people(SHOWDOWN, range(1000, 2000))
HIGH = people(CHAMPIONS, range(1600, 2600))
WHEN = "2026-12-21T12:00:00Z"


def at(rating, where=SHOWDOWN, when=WHEN, populations=(LOW, HIGH), **more):
    return S.standing({**where, "rating": rating, "when": when}, populations, **more)


# ---- a percentile, and when there is none ----------------------------------


def test_a_percentile_is_the_share_of_that_ladder_below():
    s = at(1900)
    assert (s["below"], s["at_or_below"]) == (0.9, 0.901)
    assert s["players"] == 1000
    assert s["source"] == "made up for a test" and s["taken"].startswith("2026-12-20")


def test_the_same_number_on_two_ladders_is_not_the_same_strength():
    here, there = at(1900), at(1900, CHAMPIONS)
    assert here["below"] == 0.9 and there["below"] == 0.3
    # and nothing says they are alike when neither ladder is documented
    a = at(1900, populations=())
    b = at(1900, CHAMPIONS, populations=())
    assert "below" not in a and "below" not in b
    assert a["why_not"] and b["why_not"]


@pytest.mark.parametrize("part", ["platform", "season", "format", "match_format"])
def test_a_population_counts_for_its_own_ladder_only(part):
    other = {**LOW, part: "another"}
    if part == "platform":
        other[part] = "champions"
    s = at(1900, populations=[other])
    assert "below" not in s
    assert "no population is documented for this ladder" in s["why_not"]


@pytest.mark.parametrize("missing", ["taken", "source", "covers"])
def test_a_population_nobody_documented_is_refused(missing):
    bad = deepcopy(LOW)
    bad.pop(missing)
    with pytest.raises(S.StandingError, match=missing):
        at(1900, populations=[bad])


def test_a_rank_alone_gives_no_percentile():
    with pytest.raises(S.StandingError, match="how many players"):
        S.from_rank({**SHOWDOWN, "rank": 50, "when": WHEN}, None)
    top = people(SHOWDOWN, range(1590, 1890), covers="the top 300")
    s = at(1702, populations=[top])
    assert "below" not in s and "only the best players" in s["why_not"]
    # with a documented count of everybody ranked, it does
    s = S.from_rank({**SHOWDOWN, "rank": 50, "when": WHEN}, LOW)
    assert s["below"] == pytest.approx(0.95)
    with pytest.raises(S.StandingError, match="rank"):
        S.from_rank({**SHOWDOWN, "rank": 1001, "when": WHEN}, LOW)


def test_missing_and_old_things_are_left_out_and_say_why():
    assert "no rating" in at(None)["why_not"]
    assert "no date" in at(1900, when=None)["why_not"]
    late = at(1900, when="2027-01-30T00:00:00Z")
    assert "below" not in late and "41 days" in late["why_not"]
    assert "below" in at(1900, when="2027-01-30T00:00:00Z", max_days=60)
    few = people(SHOWDOWN, range(1000, 1050))
    assert "only 50 players" in at(1040, populations=[few])["why_not"]


def test_a_sample_says_it_is_one_and_how_sure():
    some = people(SHOWDOWN, range(1000, 2000, 5), covers="a sample")
    s = at(1900, populations=[some])
    assert s["of"] == "a sample" and s["players"] == 200
    low, high = s["interval"]
    assert low < s["below"] < high and 0.02 < high - low < 0.12
    assert at(1900)["interval"] == [0.9, 0.901]  # everybody: nothing to infer


def test_shares_published_at_a_few_ratings_give_a_range():
    table = {k: v for k, v in LOW.items() if k != "ratings"}
    table |= {"players": 1000, "share_at_least": {"1300": 0.7, "1500": 0.5}}
    s = at(1400, populations=[table])
    assert (s["below"], s["at_or_below"]) == (0.3, 0.5)
    assert at(1600, populations=[table])["below"] == 0.5
    assert at(1600, populations=[table])["at_or_below"] == 1.0
    table["share_at_least"]["1500"] = 0.9  # more players higher up: impossible
    with pytest.raises(S.StandingError, match="falls"):
        at(1400, populations=[table])


def test_the_replay_counts_of_the_benchmark_are_a_sample():
    shares = {
        "sets": {
            "players": 1089,
            "from": 1797206400,
            "to": 1797379200,
            "share_at_least": {"1300": 0.07, "1500": 0.004},
        }
    }
    (p,) = S.from_benchmark(shares, season="2026-12", fmt="regmd")
    assert (p["platform"], p["match_format"]) == ("showdown", "bo3")
    assert p["covers"] == "a sample" and "public replay" in p["source"]


@pytest.mark.parametrize("rating", [True, "1900", float("nan"), -1])
def test_a_rating_that_is_no_number_is_refused(rating):
    with pytest.raises(S.StandingError, match="rating"):
        at(rating)


def test_raw_ratings_stay_in_their_own_histories():
    rows = [
        {**SHOWDOWN, "rating": 1500},
        {**CHAMPIONS, "rating": 1688.125},
        {**SHOWDOWN, "match_format": "bo1", "rating": 1700},
    ]
    kept = histories(rows)
    assert [h["peak_rating"] for h in kept] == [1500, 1688.125, 1700]
    assert all("below" not in h and "percentile" not in h for h in kept)


# ---- the two ladders side by side ------------------------------------------


def games(where, first, n=20, each=6, regret=0.03, foes=40, rating=None, day2=()):
    """`n` made-up players at the 90th to 98th percentile of their own ladder."""
    base = 1000 if where is SHOWDOWN else 1600
    out = []
    for i in range(n):
        for g in range(each):
            out.append(
                {
                    **where,
                    "player": f"{first}{i}",
                    "opponent": f"foe{(i * each + g) % foes}",
                    "rating": rating or base + 900 + i * 4,
                    "when": WHEN,
                    "regret": regret + (g % 3 - 1) * 0.01 + (i % 5 - 2) * 0.002,
                    "tournament": {"verified": True, "day2": i in day2}
                    if i < 12
                    else None,
                }
            )
    return out


BAND = (0.88, 0.985)


def test_players_of_the_same_percentile_are_compared():
    rows = games(SHOWDOWN, "a", day2=(1, 2, 3)) + games(CHAMPIONS, "b", regret=0.06)
    r = S.compare(rows, [LOW, HIGH], BAND, margin=0.01)
    a, b = r["cohorts"]
    assert (a["players"], a["games"], a["opponents"]) == (20, 120, 40)
    assert a["opponent_diversity"] == pytest.approx(40, abs=0.5)
    assert a["regret"] == pytest.approx(0.03, abs=0.001)
    low, high = a["regret_interval"]
    assert low < a["regret"] < high
    assert (a["verified_tournaments"], a["day2"]) == (12, 3)
    (d,) = r["differences"]
    assert d["regret"] == pytest.approx(0.03, abs=0.002)
    assert d["interval"][0] > 0 and d["says"].startswith("different")


def test_no_difference_found_is_not_called_the_same():
    rows = games(SHOWDOWN, "a", n=10, each=5) + games(CHAMPIONS, "b", n=10, each=5)
    (d,) = S.compare(rows, [LOW, HIGH], BAND, margin=0.0001)["differences"]
    assert d["says"].startswith("not told apart")
    (d,) = S.compare(rows, [LOW, HIGH], BAND, margin=0.02)["differences"]
    assert d["says"].startswith("alike within")


def test_a_cohort_is_matched_by_percentile_and_never_by_the_number():
    # everybody at 1900: the 90th percentile on one ladder, the 30th on the other
    rows = games(SHOWDOWN, "a", rating=1900) + games(CHAMPIONS, "b", rating=1900)
    r = S.compare(rows, [LOW, HIGH], BAND, margin=0.01)
    assert [c["players"] for c in r["cohorts"]] == [20, 0]
    assert r["differences"] == []
    assert any("champions" in w and "players" in w for w in r["left_out"])


def test_players_without_a_percentile_are_counted_not_guessed():
    rows = games(SHOWDOWN, "a") + games(CHAMPIONS, "b")
    r = S.compare(rows, [LOW], BAND, margin=0.01)
    assert r["differences"] == []
    assert r["without_a_percentile"] == {
        "no population is documented for this ladder": 20
    }


@pytest.mark.parametrize(
    "change, words",
    [({"n": 5}, "players"), ({"each": 2}, "games"), ({"foes": 6}, "opponents")],
)
def test_too_little_is_not_compared(change, words):
    rows = games(SHOWDOWN, "a") + games(CHAMPIONS, "b", **change)
    r = S.compare(rows, [LOW, HIGH], BAND, margin=0.01)
    assert r["differences"] == []
    assert any(words in w for w in r["left_out"])


def test_one_players_many_games_are_one_piece_of_evidence():
    rows = games(SHOWDOWN, "a")
    few = S.compare(rows, [LOW, HIGH], BAND, margin=0.01)["cohorts"][0]
    many = S.compare(rows * 9, [LOW, HIGH], BAND, margin=0.01)["cohorts"][0]
    width = [c["regret_interval"][1] - c["regret_interval"][0] for c in (few, many)]
    assert width[1] == pytest.approx(width[0], rel=0.15)


def test_a_result_nobody_verified_does_not_count():
    rows = games(SHOWDOWN, "a", day2=(1, 2))
    for r in rows:
        if r["tournament"]:
            r["tournament"]["verified"] = False
    got = S.compare(rows, [LOW, HIGH], BAND, margin=0.01)["cohorts"][0]
    assert (got["verified_tournaments"], got["day2"]) == (0, 0)
    assert got["day2_interval"] is None


def test_different_regulations_are_never_put_side_by_side():
    old = {**CHAMPIONS, "format": "regmc"}
    rows = games(SHOWDOWN, "a") + [{**r, **old} for r in games(CHAMPIONS, "b")]
    r = S.compare(rows, [LOW, {**HIGH, "format": "regmc"}], BAND, margin=0.01)
    assert len(r["cohorts"]) == 2 and r["differences"] == []


def test_nothing_that_names_a_player_comes_out():
    rows = games(SHOWDOWN, "secret") + games(CHAMPIONS, "hidden")
    said = json.dumps(S.compare(rows, [LOW, HIGH], BAND, margin=0.01))
    for word in ("secret", "hidden", "foe"):
        assert word not in said


def test_the_demonstration_runs(capsys):
    S.main(["--demo"])
    said = capsys.readouterr().out
    assert "1900 on showdown" in said and "1900 on champions" in said
    assert "no percentile" in said and "Made-up numbers" in said


def test_files_are_read_and_what_is_wrong_is_said(tmp_path, capsys):
    pop, played = tmp_path / "pop.json", tmp_path / "games.jsonl"
    pop.write_text(json.dumps([LOW, HIGH]), encoding="utf-8")
    rows = games(SHOWDOWN, "a") + games(CHAMPIONS, "b")
    played.write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")
    ask = ["--population", str(pop), "--games", str(played)]
    S.main([*ask, "--band", "88", "98.5", "--margin", "1"])
    said = capsys.readouterr().out
    assert "20 players" in said and "40 opponents" in said
    pop.write_text("[]", encoding="utf-8")
    S.main([*ask, "--band", "88", "98.5", "--margin", "1"])
    assert "no population is documented" in capsys.readouterr().out
    pop.write_text("{", encoding="utf-8")
    with pytest.raises(SystemExit, match="Not compared"):
        S.main([*ask, "--band", "88", "98.5", "--margin", "1"])
