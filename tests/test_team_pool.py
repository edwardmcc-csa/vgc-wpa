"""Week 20, Task 3: the team pool for a new regulation (Reg M-D), as Reg
M-C's was made in Week 15: the commonest teams in training games of players
rated at least a cutoff, each with a sheet as played, for the team choice."""

from __future__ import annotations

from wpa import team_pool as TP


def _log(
    p1: str, r1: int, team1: list[str], p2: str, r2: int, team2: list[str], win: str
) -> str:
    def sheet(team):
        return "]".join(
            f"{s}||Leftovers|Pressure|Protect,Tackle|Bold||||||50|" for s in team
        )

    lines = [
        f"|player|p1|{p1}|1|{r1}",
        f"|player|p2|{p2}|2|{r2}",
        f"|showteam|p1|{sheet(team1)}",
        f"|showteam|p2|{sheet(team2)}",
        *[f"|poke|p1|{s}, L50|" for s in team1],
        *[f"|poke|p2|{s}, L50|" for s in team2],
        "|start",
        f"|win|{win}",
    ]
    return "\n".join(lines)


A = ["Rillaboom", "Sneasler", "Whimsicott", "Heatran", "Regidrago", "Basculegion"]
B = ["Dondozo", "Tatsugiri", "Gholdengo", "Pelipper", "Archaludon", "Incineroar"]


def test_each_side_is_read_with_its_players_rating_and_result():
    got = TP.sides(_log("ann", 1520, A, "bob", 1310, B, "bob"))
    assert [(s["role"], s["rating"], s["won"]) for s in got] == [
        ("p1", 1520, False),
        ("p2", 1310, True),
    ]
    assert got[0]["species"] == tuple(sorted(A))
    assert got[1]["packed"].startswith("Dondozo||Leftovers|")


def test_a_side_with_no_rating_shown_is_read_as_none():
    log = (
        _log("ann", 0, A, "bob", 0, B, "ann")
        .replace("|1|0", "|1|")
        .replace("|2|0", "|2|")
    )
    assert [s["rating"] for s in TP.sides(log)] == [None, None]


def test_the_pool_is_the_commonest_teams_of_rated_players_in_training_games():
    games = [
        ("g1", _log("ann", 1550, A, "bob", 1500, B, "ann")),
        ("g2", _log("cat", 1600, A, "dan", 1200, B, "dan")),
        ("g3", _log("eve", 1510, B, "fay", 1505, A, "eve")),
        ("g4", _log("gus", 1700, B, "hal", 1700, A, "gus")),  # a test game
    ]
    splits = {"g1": "train", "g2": "train", "g3": "train", "g4": "test"}
    got = TP.pool(games, splits, min_rating=1500, top=40)
    assert [t["species"] for t in got] == [sorted(A), sorted(B)]
    assert [(t["count"], t["wins"]) for t in got] == [(3, 1), (2, 1)]
    assert all(t["packed"].count("]") == 5 for t in got)


def test_how_many_rated_sides_each_cutoff_keeps():
    games = [
        ("g1", _log("ann", 1550, A, "bob", 1320, B, "ann")),
        ("g2", _log("cat", 1050, A, "dan", 0, B, "dan")),
    ]
    got = TP.cutoffs(games, {"g1": "train", "g2": "train"}, (1100, 1300, 1500))
    assert got == {1100: 2, 1300: 2, 1500: 1}
