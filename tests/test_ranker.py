"""Week 20, Task 5 (carried from Week 19's Task 10): a ranker that puts the
plays that come out best first.

Its data is Task 10's positions (`wpa.rankdata`): every play valued with no
clock, in the order the bot's search goes. What each play is, for the ranker:
its chance among players' choices, its chance of a knock-out before the foe
moves, how much of the foes' hit points it takes on average, Protects,
switches, a Mega, status moves and spread moves, and how many are on the
field. It is trained on most positions and measured on the others, whole
games left out in turn, against the search's own order."""

from __future__ import annotations

from pathlib import Path

import pytest

from wpa import ranker as K

ROOT = Path(__file__).resolve().parent.parent
GAMES = ROOT / "tests" / "fixtures" / "pilot_games"


def _row(best: int, n: int = 10, source: str = "g") -> dict:
    plays = [
        {"play": [], "chance": 0.0, "screen": 0.4 - i / 100, "full": None}
        for i in range(n)
    ]
    plays[best]["screen"] = 0.9
    return {"source": source, "plays": plays, "best": best}


def test_an_order_is_measured_by_where_the_best_play_falls():
    rows = [_row(0), _row(2), _row(6)]
    search = K.within(rows, lambda r: list(range(len(r["plays"]))), ks=(1, 3))
    assert search == {1: 1 / 3, 3: 2 / 3}
    backwards = K.within(rows, lambda r: list(range(len(r["plays"])))[::-1], (1, 3))
    assert backwards == {1: 0.0, 3: 0.0}


needs_models = pytest.mark.skipif(
    not (ROOT / "models_v4" / "regmc" / "policy.json").exists()
    or not (ROOT / "pokemon-showdown-mc" / "dist").exists(),
    reason="needs the engine's Reg M-C models and the pinned Showdown builds",
)


@needs_models
def test_each_play_of_a_position_is_described_in_the_rows_order():
    """Game 51, turn 2 (the PO's, against Bowish44832): Kingambit's Sucker
    Punch into Charizard with Sneasler's Rock Slide knocks it out before its
    Heat Wave (Week 19, Task 7); Protect takes nothing."""
    pytest.importorskip("sklearn")
    from dataclasses import asdict

    from wpa import advise as AD
    from wpa import matches as M
    from wpa import rankdata as RD

    log = (GAMES / "51.log").read_text(encoding="utf-8").replace("\r", "")
    pos = next(p for p in RD.positions(log, ("chasemunk",)) if p.turn == 2)
    cut = AD.up_to_turn(log, 2)
    tools = M._tools()
    own = AD._own(tools, "regmc", cut)
    _pt, _tv, _t, full, _p, _k = AD._turn_mixes(
        "gen9championsvgc2026regmc-51", cut, "regmc", own, "p2", set(pos.four)
    )
    js = [j for j, _q in full["p2"]]
    row = {
        "source": "51.log",
        "turn": 2,
        "role": "p2",
        "four": sorted(pos.four),
        "plays": [{"play": [asdict(a) for a in j]} for j in js],
    }
    got = K.play_features(row, log, tools)
    assert got is not None and len(got) == len(js)
    assert set(got[0]) == set(K.FEATURES)
    by = {j: f for j, f in zip(js, got)}
    sucker = next(
        j
        for j in js
        if {(a.move, a.target) for a in j}
        >= {("suckerpunch", ("foe", 1)), ("rockslide", None)}
    )
    assert by[sucker]["ko"] > 0.5 and by[sucker]["dmg"] > 0.3
    guarded = [j for j in js if all(a.move == "protect" for a in j)]
    assert all(by[j]["dmg"] == 0 and by[j]["protects"] == 2 for j in guarded)
    # Charizard's Heat Wave and Sneasler's attacks threaten both of ours, so
    # Protecting both guards against real damage
    assert all(by[j]["guarded"] > 0.2 for j in guarded)
    assert got[0]["order_i"] == 0 and got[-1]["order_rank"] == 1.0


def _learnable(n: int = 60, plays: int = 8) -> list[dict]:
    """Positions whose best play is the one that knocks a foe out, wherever
    the search's order puts it."""
    import random

    rng = random.Random(3)
    rows = []
    for i in range(n):
        best = rng.randrange(plays)
        row = _row(best, plays, source=f"game{i // 2}")
        row["features"] = [
            {k: rng.random() for k in K.FEATURES} | {"ko": float(b == best)}
            for b in range(plays)
        ]
        rows.append(row)
    return rows


def test_the_ranker_learns_which_plays_come_out_best():
    pytest.importorskip("sklearn")
    rows = _learnable()
    model = K.fit(rows[:40])
    assert all(K.ranked(model, r)[0] == r["best"] for r in rows[40:])


def test_it_is_measured_on_games_it_did_not_learn_from_against_the_search():
    pytest.importorskip("sklearn")
    got = K.cross(_learnable(), folds=4, ks=(1, 3))
    assert got["ranker"]["within"][1] == 1.0
    assert got["search"]["within"][1] < 0.5
    assert got["ranker"]["lost"][1] == 0.0 < got["search"]["lost"][1]


def test_the_search_values_plays_in_the_rankers_order():
    """With a ranker, the search goes the ranker's order: the play it puts
    first is valued first, even the least likely."""
    from tests.test_bot_clock import Counting, _j, _mix, _value, _y
    from wpa import advise as AD

    full = _mix(60, _j)
    replies = _mix(12, _y, seed=2)
    rare = min(full, key=lambda x: x[1])[0]
    c = Counting(limit=3)

    def reorder(order: list) -> list:
        return [rare, *(j for j in order if j != rare)]

    got = AD.rank_within(_value, full, replies, c.prepare, c.stop, reorder=reorder)
    asked = list(dict.fromkeys(j for batch in c.pairs for j, _y in batch))
    assert asked[0] == rare and got.order[0] == rare
    assert rare in [j for j, v, _p in got.ranked if v == v]


class _ByKo:
    """A stand-in model: a play's chance of being best is its knock-out
    chance (the `ko` feature)."""

    def predict_proba(self, x):
        import numpy as np

        ko = np.asarray(x)[:, K.FEATURES.index("ko")]
        return np.stack([1 - ko, ko], axis=1)


@needs_models
def test_the_rankers_order_for_a_turn_of_the_bots():
    """Game 51, turn 2: a ranker that likes knock-outs puts the Sucker Punch
    plays first; every play is kept."""
    from wpa import advise as AD
    from wpa import matches as M

    log = (GAMES / "51.log").read_text(encoding="utf-8").replace("\r", "")
    cut = AD.up_to_turn(log, 2)
    tools = M._tools()
    own = AD._own(tools, "regmc", cut)
    pt, tv, turn, full, _p, _k = AD._turn_mixes(
        "gen9championsvgc2026regmc-51", cut, "regmc", own, "p2", {0, 1, 2, 4}
    )
    ko: dict = {}
    AD.knockouts_first(tv, "p2", full["p2"], full["p1"], lambda: False, scores=ko)
    order = [j for j, _q in full["p2"]]
    got = K.reorder(_ByKo(), pt, tv, full, "p2", order, ko, turn)
    assert sorted(map(str, got)) == sorted(map(str, order))
    assert {a.move for a in got[0]} >= {"suckerpunch"}
    assert ko[got[0]] == max(ko.values())


def test_a_fitted_ranker_is_saved_and_loaded(tmp_path):
    pytest.importorskip("sklearn")
    rows = _learnable()
    model = K.fit(rows)
    K.save(model, tmp_path / "ranker.pkl")
    again = K.load(tmp_path / "ranker.pkl")
    assert K.ranked(again, rows[0]) == K.ranked(model, rows[0])
    assert K.load(tmp_path / "none.pkl") is None


def test_the_bot_takes_the_ranker_when_asked(tmp_path):
    """`--ranker` on the local runs (their folder gets "-ranker") and on the
    ladder; the ranker is the format's own, fitted on this computer."""
    pytest.importorskip("sklearn")
    from wpa import ladder as L
    from wpa import matches as M
    from wpa.attribution import Tools

    blank = {
        k: {} if k in ("dexes", "tables", "moves", "predict") else None
        for k in ("dexes", "tables", "moves", "calc", "store", "bring", "policy")
        + ("predict",)
    }
    for parser in (M.parser(), L.parser()):
        assert parser.parse_args(["--ranker"]).ranker
        assert not parser.parse_args([]).ranker
    a = M.parser().parse_args(["--vs", "engine", "--cores", "3", "--ranker"])
    assert M.run_name(a) == "engine-cores3-ranker"
    path = tmp_path / "models_v4" / "regmc" / "ranker.pkl"
    K.save(K.fit(_learnable()), path)
    tools = M.with_ranker(Tools(**blank), "regmc", root=tmp_path)
    assert tools.ranker is not None
    with pytest.raises(SystemExit):
        M.with_ranker(Tools(**blank), "regmd", root=tmp_path)
