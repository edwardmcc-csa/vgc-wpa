"""Week 19, Task 10 (the PO, 26 Nov: "Concur"; 30 Nov: "Do 2, 3, then task
10"): a network that ranks the plays first.

The bot values plays in an order (those that knock a foe out first, then the
likeliest), and when the clock stops it the plays not reached are never
valued. The network is to put the plays that come out best first. Its data:
positions from the bot's own games, every play valued with no clock, kept
with where it stood in the search's order. Before any network is used, that
order is measured: how often its first few hold the play valued best."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from wpa import rankdata as RD
from wpa.advise import rank_within
from wpa.choices import Action

ROOT = Path(__file__).resolve().parent.parent
GAMES = ROOT / "tests" / "fixtures" / "pilot_games"


def _log(n: str) -> str:
    return (GAMES / f"{n}.log").read_text(encoding="utf-8").replace("\r", "")


def test_a_games_positions_are_the_players_turns_as_the_player_saw_them():
    """Game 51 (chasemunk is p2): a position for each turn, with the four the
    player brought; the opponent's sheet, which the bot never saw on the
    ladder (and the local logs keep), is left out of what is valued."""
    log = _log("51")
    got = RD.positions(log, ("chasemunk",))
    turns = sum(1 for x in log.split("\n") if x.startswith("|turn|"))
    assert [p.turn for p in got] == list(range(1, turns + 1))
    assert {p.role for p in got} == {"p2"} and len(got[0].four) == 4
    whole = "|showteam|p1|Garchomp||ClearAmulet|RoughSkin|Earthquake,Protect|Jolly|"
    local = log.replace("|showteam|p1|", whole + "0,32,0,0,0,32|M|||50|]X", 1)
    seen = RD.as_seen(local, "p2")
    assert "|showteam|p1|Garchomp|||||||M|||50|]" in seen
    assert "Earthquake" not in seen and seen.count("|showteam|p2|") == 1
    assert RD.positions(log, ("nobody",)) == []
    local = "|player|p1|wpabot54385w0|1|\n|player|p2|wpaopp54385w0|266|\n"
    assert RD.role_of(local, RD.PLAYERS) == "p1"


def _j(name: str):
    return (Action(0, "move", move=name),)


def test_the_search_keeps_its_order_and_every_plays_value_against_the_likeliest():
    """With 30 plays, the search values every play against their likeliest
    replies, then its finalists against every reply; the order it went in and
    the first pass's values are kept (Search.order, Search.first)."""
    plays = [(_j(f"m{i}"), (30 - i) / 465) for i in range(30)]
    replies = [(_j(f"r{i}"), 0.25) for i in range(4)]

    def value(j, y) -> float:
        return (int(j[0].move[1:]) * 7 % 30) / 30 + int(y[0].move[1:]) / 100

    s = rank_within(value, plays, replies, lambda pairs: True, lambda: False)
    assert s.order == [j for j, _p in plays]
    assert set(s.first) == {j for j, _p in plays} and s.full == 12 + 10 - 4
    assert s.ranked[0][0] == max(s.first, key=lambda j: s.first[j])


class _Labeller:
    def __init__(self) -> None:
        self.asked: list = []

    def __call__(self, pos, log):
        self.asked.append((pos.source, pos.turn))
        if pos.turn == 2:
            return None  # cut by its own limit: not kept
        plays = [
            {"play": [{"move": "a"}], "chance": 0.6, "screen": None, "full": 0.4},
            {"play": [{"move": "b"}], "chance": 0.4, "screen": None, "full": 0.7},
        ]
        return {"plays": plays, "best": 1, "seconds": 1.0}


def test_the_rows_are_kept_and_a_stopped_gathering_carries_on(tmp_path):
    src = tmp_path / "logs"
    src.mkdir()
    (src / "00051.log").write_text(_log("51"), encoding="utf-8")
    out = tmp_path / "plays.jsonl"
    first = _Labeller()
    n = RD.gather([src], out, first, most=2, seed=1)
    assert n == 2 and len(first.asked) == 2
    again = _Labeller()
    RD.gather([src], out, again, most=50, seed=1)
    assert not set(first.asked) & set(again.asked)  # none valued twice
    rows = [json.loads(x) for x in out.read_text().splitlines()]
    kept = {(r["source"], r["turn"]) for r in rows}
    assert len(kept) == len(rows) and all(r["turn"] != 2 for r in rows)
    assert len(rows) + 1 == len(first.asked) + len(again.asked)
    assert rows[0]["role"] == "p2" and rows[0]["best"] == 1


def test_the_search_order_is_measured_by_where_the_best_play_falls():
    def row(best_at: int, n: int = 30) -> dict:
        plays = [
            {"play": [], "chance": 0.0, "screen": 0.5, "full": None} for _ in range(n)
        ]
        plays[best_at]["full"] = 0.9
        plays[0]["full"] = 0.5 if best_at else 0.9
        return {"plays": plays, "best": best_at}

    got = RD.measure([row(0), row(2), row(4), row(20)], ks=(1, 3, 5))
    assert got["positions"] == 4
    assert got["best within"] == {1: 0.25, 3: 0.5, 5: 0.75}
    assert got["lost if only these"][1] == pytest.approx((0 + 0.4 * 3) / 4)


needs_models = pytest.mark.skipif(
    not (ROOT / "models_v4" / "regmc" / "policy.json").exists()
    or not (ROOT / "pokemon-showdown-mc" / "dist").exists(),
    reason="needs the engine's Reg M-C models and the pinned Showdown builds",
)


@needs_models
def test_a_position_is_valued_with_every_play_and_no_clock():
    """Game 7, turn 7 (Archaludon alone against Whimsicott): every play valued
    against every reply, in the search's order, the best one marked."""
    pytest.importorskip("sklearn")
    from wpa import matches as M

    log = _log("7")
    pos = next(p for p in RD.positions(log, ("chasemunk",)) if p.turn == 7)
    row = RD.label(pos, log, M._tools(), fmt="regmc", most=120.0)
    assert row is not None
    plays = row["plays"]
    assert len(plays) >= 4 and all(p["full"] == p["full"] for p in plays)
    best = plays[row["best"]]
    assert best["full"] == max(p["full"] for p in plays)
    assert best["play"][0]["move"] == "protect"  # one turn ahead (Task 6's case)
