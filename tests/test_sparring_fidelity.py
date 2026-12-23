"""Issue 13's acceptance check: does each scripted sparring player behave like
the people who play its archetype? Each game side gets a profile of what it
did (`profile`), the profiles of one group are added up with an interval
(`rates`), and the scripted player's rates are set beside the people's
(`compare`). Small hand-made logs, no server or dex needed."""

from __future__ import annotations

from wpa.sparring_fidelity import (
    METRICS,
    Rate,
    compare,
    human_style,
    profile,
    rates,
    verdict,
)
from wpa.team_sheets import SheetMon

MOVES = {
    "sunnyday": {"category": "Status", "target": "all"},
    "trickroom": {"category": "Status", "target": "all"},
    "tailwind": {"category": "Status", "target": "allySide"},
    "followme": {"category": "Status", "target": "self"},
    "nastyplot": {"category": "Status", "target": "self"},
    "protect": {"category": "Status", "target": "self"},
    "fakeout": {"category": "Physical", "target": "normal"},
    "heatwave": {"category": "Special", "target": "allAdjacentFoes"},
    "tackle": {"category": "Physical", "target": "normal"},
    "uturn": {"category": "Physical", "target": "normal"},
}


def mon(i, species, ability="", moves=()):
    return SheetMon(i, species, "", ability, tuple(moves), "")


SUN_TEAM = (
    mon(1, "torkoal", "drought", ("heatwave", "protect")),
    mon(2, "incineroar", "intimidate", ("fakeout", "uturn")),
    mon(3, "farigiraf", "armortail", ("trickroom", "protect")),
    mon(4, "whimsicott", "prankster", ("tailwind", "protect")),
)


def log(*body: str) -> str:
    head = ["|player|p1|alice|1400|", "|player|p2|bob|1200|", "|start"]
    return "\n".join(head + list(body)) + "\n"


SUN_GAME = log(
    "|switch|p1a: Torkoal|Torkoal, L50, M|100/100",
    "|switch|p1b: Incineroar|Incineroar, L50, M|100/100",
    "|switch|p2a: Froslass|Froslass, L50, F|100/100",
    "|switch|p2b: Sneasler|Sneasler, L50, F|100/100",
    "|-weather|SunnyDay|[from] ability: Drought|[of] p1a: Torkoal",
    "|turn|1",
    "|move|p1b: Incineroar|Fake Out|p2b: Sneasler",
    "|move|p1a: Torkoal|Heat Wave|p2a: Froslass|[spread] p2a,p2b",
    "|move|p2a: Froslass|Protect|p2a: Froslass",
    "|upkeep",
    "|turn|2",
    "|switch|p1b: Farigiraf|Farigiraf, L50, M|100/100",
    "|-weather|Snowscape|[from] ability: Snow Warning|[of] p2a: Froslass",
    "|move|p1a: Torkoal|Protect|p1a: Torkoal",
    "|upkeep",
    "|turn|3",
    "|move|p1b: Farigiraf|Trick Room|p1b: Farigiraf",
    "|-fieldstart|move: Trick Room|[of] p1b: Farigiraf",
    "|move|p1a: Torkoal|Sunny Day|p1a: Torkoal",
    "|-weather|SunnyDay",
    "|upkeep",
    "|turn|4",
    "|move|p1b: Farigiraf|Trick Room|p1b: Farigiraf",
    "|-fieldend|move: Trick Room",
    "|move|p1a: Torkoal|Outrage|p2a: Froslass|[from]lockedmove",
    "|upkeep",
    "|win|alice",
)


def test_the_profile_counts_what_the_side_chose():
    p = profile(SUN_GAME, "p1", SUN_TEAM, MOVES, weather="sun")
    assert p["actions"] == (7, 7)  # 6 moves (one called move left out) + 1 switch
    assert p["protect"] == (1, 7)
    assert p["switch"] == (1, 7)
    assert p["spread"] == (1, 2)  # of its attacking moves
    assert p["fakeout_t1"] == (1, 1)  # a lead had Fake Out, and used it
    assert p["weather_lead"] == (1, 1)  # the setter led
    assert p["weather_t1"] == (1, 1)  # its weather was up by its doing on turn 1
    assert p["weather_back"] == (1, 1)  # replaced on turn 2, put back on turn 3
    assert p["room_t1"] == (0, 0)  # no Trick Room user led
    assert p["room_reuse"] == (1, 2)  # one of two Trick Rooms ended its own room


def test_the_other_side_is_profiled_on_its_own():
    p = profile(SUN_GAME, "p2", (), MOVES, weather="sun")
    assert p["actions"] == (1, 1)
    assert p["protect"] == (1, 1)
    assert p["weather_lead"] == (0, 0)  # no sheet: nothing known
    assert p["weather_t1"] == (0, 0)


def test_a_switch_after_a_move_is_not_counted_as_a_choice():
    g = log(
        "|switch|p1a: Incineroar|Incineroar, L50, M|100/100",
        "|switch|p2a: Froslass|Froslass, L50, F|100/100",
        "|turn|1",
        "|move|p1a: Incineroar|U-turn|p2a: Froslass",
        "|switch|p1a: Torkoal|Torkoal, L50, M|100/100|[from] U-turn",
        "|upkeep",
        "|faint|p1a: Torkoal",
        "|switch|p1a: Farigiraf|Farigiraf, L50, M|100/100",
        "|turn|2",
    )
    p = profile(g, "p1", SUN_TEAM, MOVES, weather="")
    assert p["actions"] == (1, 1)
    assert p["switch"] == (0, 1)


def test_turn_one_key_moves_need_a_lead_that_has_them():
    g = log(
        "|switch|p1a: Farigiraf|Farigiraf, L50, M|100/100",
        "|switch|p1b: Whimsicott|Whimsicott, L50, M|100/100",
        "|switch|p2a: Froslass|Froslass, L50, F|100/100",
        "|turn|1",
        "|move|p1b: Whimsicott|Tailwind|p1b: Whimsicott",
        "|move|p1a: Farigiraf|Protect|p1a: Farigiraf",
        "|upkeep",
        "|turn|2",
    )
    p = profile(g, "p1", SUN_TEAM, MOVES, weather="")
    assert p["room_t1"] == (0, 1)
    assert p["tailwind_t1"] == (1, 1)
    assert p["fakeout_t1"] == (0, 0)
    assert p["weather_lead"] == (0, 0)  # not a weather style


def test_setup_turn_one():
    team = (
        mon(1, "clefable", "unaware", ("followme", "protect")),
        mon(2, "gholdengo", "goodasgold", ("nastyplot", "heatwave")),
    )
    g = log(
        "|switch|p1a: Clefable|Clefable, L50, M|100/100",
        "|switch|p1b: Gholdengo|Gholdengo, L50|100/100",
        "|turn|1",
        "|move|p1a: Clefable|Follow Me|p1a: Clefable",
        "|move|p1b: Gholdengo|Nasty Plot|p1b: Gholdengo",
        "|upkeep",
        "|turn|2",
    )
    p = profile(g, "p1", team, MOVES, weather="")
    assert p["redirect_t1"] == (1, 1)
    assert p["setup_t1"] == (1, 1)


def test_a_mega_or_forme_on_the_field_matches_its_sheet_entry():
    team = (mon(1, "greninjabond", "battlebond", ("fakeout",)),)
    g = log(
        "|switch|p1a: Greninja|Greninja, L50, M|100/100",
        "|turn|1",
        "|move|p1a: Greninja|Fake Out|p2a: X",
        "|upkeep",
    )
    assert profile(g, "p1", team, MOVES, weather="")["fakeout_t1"] == (1, 1)


def test_rates_add_up_the_games_with_an_interval():
    games = [{"protect": (1, 4)}, {"protect": (3, 4)}, {"protect": (0, 0)}]
    r = rates(games)["protect"]
    assert r.num == 4 and r.den == 8 and r.games == 2
    assert r.rate == 0.5
    assert r.lo is not None and r.hi is not None
    assert 0.0 <= r.lo < 0.5 < r.hi <= 1.0


def test_a_rate_with_nothing_to_count_is_empty():
    r = rates([{"protect": (0, 0)}])["protect"]
    assert r.den == 0 and r.rate is None


def test_the_verdict():
    people = Rate(50, 100, 40, 0.5, 0.4, 0.6)
    assert verdict(people, Rate(10, 20, 20, 0.5, 0.3, 0.7)) == "like people"
    assert verdict(people, Rate(19, 20, 20, 0.95, 0.85, 1.0)) == "differs"
    assert verdict(people, Rate(14, 20, 20, 0.7, 0.55, 0.85)) == "unclear"
    few = Rate(5, 10, 5, 0.5, 0.2, 0.8)
    assert verdict(few, Rate(10, 20, 20, 0.5, 0.3, 0.7)) == "too few human games"
    assert verdict(people, Rate(1, 1, 1, 1.0, 1.0, 1.0)) == "too few scripted games"
    assert verdict(people, Rate(0, 0, 0, None, None, None)) == "not seen"


def test_which_human_teams_count_for_each_style():
    assert human_style("sun", frozenset({"sun", "balance"}))
    assert human_style("room", frozenset({"tailroom"}))
    assert human_style("room", frozenset({"hardtrickroom"}))
    assert human_style("setup", frozenset({"protectthequeen"}))
    assert human_style("offense", frozenset({"hyperoffense"}))
    assert human_style("balance", frozenset({"balance"}))
    assert not human_style("balance", frozenset({"balance", "sun"}))  # pure only
    assert not human_style("rain", frozenset({"sun"}))


def test_compare_lists_each_metric_with_a_verdict():
    people = [{"protect": (1, 4)} for _ in range(30)]
    bot = [{"protect": (0, 4)} for _ in range(30)]
    rows = compare(people, bot)
    row = next(r for r in rows if r[0] == "protect")
    assert row[3] == "differs"
    assert [r[0] for r in rows] == [m for m in METRICS]


# ---- games downloaded after the corpus (wpa.fetch_replays, 20 Dec): every
# one is independent of the models and of the corpus splits ------------------


def test_fresh_games_are_read_from_the_downloads_and_skip_the_corpus(tmp_path):
    import json

    from wpa.sparring_fidelity import fresh_games

    lines = [
        {"id": "gen9championsvgc2026regmdbo3-1", "uploadtime": 2, "log": "a"},
        {"id": "gen9championsvgc2026regmdbo3-2", "uploadtime": 1, "log": "b"},
    ]
    (tmp_path / "logs_gen9championsvgc2026regmdbo3.jsonl").write_text(
        "".join(json.dumps(x) + "\n" for x in lines) + '{"id": "cut',  # a cut line
        encoding="utf-8",
    )
    (tmp_path / "logs_gen9championsvgc2026regmd.jsonl").write_text(
        json.dumps({"id": "gen9championsvgc2026regmd-3", "log": "c"}) + "\n",
        encoding="utf-8",
    )
    got = fresh_games(tmp_path, skip={"gen9championsvgc2026regmdbo3-2"})
    assert sorted(got) == [
        ("gen9championsvgc2026regmd-3", "c"),
        ("gen9championsvgc2026regmdbo3-1", "a"),
    ]


def test_no_fresh_folder_means_no_fresh_games(tmp_path):
    from wpa.sparring_fidelity import fresh_games

    assert fresh_games(tmp_path / "missing", skip=set()) == []
