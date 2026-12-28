"""Issue 123: the bot can search a turn with the search of issue 12
(`wpa.adaptive_search`), a switch, off."""

from __future__ import annotations

import json
import random
import time
from collections.abc import Sequence
from dataclasses import fields
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from tests.test_adaptive_search import grid, world
from tests.test_cores import StandIn, _board_wp, _j, stand_in_tools, stand_in_turn
from wpa import adaptive_search as S
from wpa import advise as AD
from wpa import attribution as A
from wpa import cores as K
from wpa import ladder as L
from wpa import matches as M
from wpa import twins as T

NEVER = 10**9


# -- the switch ----------------------------------------------------------------


def test_the_new_search_is_off_unless_asked():
    assert next(f for f in fields(A.Tools) if f.name == "adaptive").default is False
    plain = M.parser().parse_args(["--vs", "engine"])
    assert not plain.adaptive and M.run_name(plain) == "engine"
    on = M.parser().parse_args(["--vs", "engine", "--adaptive"])
    assert on.adaptive and M.run_name(on) == "engine-adaptive"
    assert not L.settings(L.parser().parse_args([])).adaptive
    assert L.settings(L.parser().parse_args(["--adaptive"])).adaptive


@pytest.mark.parametrize("program", [M, L])
def test_it_does_not_go_with_the_ranker(program):
    """The ranker names the order of today's search; the new one has its own."""
    with pytest.raises(SystemExit):
        M.search_of(program.parser().parse_args(["--adaptive", "--ranker"]))


def test_the_twin_can_have_it():
    a = M.parser().parse_args(["--vs", "twin", "--theirs=--adaptive --skip-rare"])
    assert not a.adaptive and M.twin_of(a).adaptive
    assert M.run_name(a) == "twin-against-skiprare-adaptive"


# -- which cells it asks for as cores come free --------------------------------


def feeding(w: S.World, workers: int, order=None, most: int = NEVER):
    """`w` with a feed that has `workers` cells under way at once and hands them
    back in the order `order` gives (the oldest first), until `most` are done."""
    log = SimpleNamespace(asked=[], most=0)

    def feed(more, took):
        under_way: list = []
        while True:
            while len(under_way) < workers:
                got = more(workers - len(under_way))
                if not got:
                    break
                assert len(got) <= workers - len(under_way)
                under_way += got
                log.asked += got
            log.most = max(log.most, len(under_way))
            if not under_way:
                return True
            if len(log.asked) - len(under_way) >= most:
                return False
            k = order(len(under_way)) if order else 0
            j, y = under_way.pop(k)
            took(j, y, w.value(j, y))

    w.feed = feed
    return log


@pytest.mark.parametrize("workers", [1, 2, 6])
def test_with_time_for_everything_it_is_the_same_on_any_number_of_cores(workers):
    rows = grid(best=41)
    exact = S.search([(1.0, world(rows, strength=3.0))], NEVER)
    w = world(rows, strength=3.0)
    rng = random.Random(4)
    log = feeding(w, workers, order=rng.randrange)
    got = S.search([(1.0, w)], NEVER)
    assert got.pick == exact.pick == "j41" and not got.stopped
    assert dict((j, v) for j, v, _n in got.ranked) == pytest.approx(
        dict((j, v) for j, v, _n in exact.ranked)
    )
    assert len(log.asked) == len(set(log.asked)) == got.asked == 60 * 8


def test_no_core_waits_while_there_is_something_to_ask():
    """The first play is seen against every reply before others are judged. With more
    cores than cells left of it, the next plays are opened meanwhile."""
    w = world(grid(m=8))
    log = feeding(w, 6)
    S.search([(1.0, w)], NEVER)
    first = [j for j, _y in log.asked[:14]]
    assert first[:8] == ["j0"] * 8  # the likeliest play's own cells come first
    assert len(set(first[8:])) == 6  # then each of another play
    assert log.most == 6


def test_a_play_under_way_is_not_asked_twice_while_others_wait():
    rows = grid(best=3)
    w = world(rows)
    log = feeding(w, 6)
    S.search([(1.0, w)], NEVER)
    after = log.asked[14:]
    for k in range(0, 60, 6):
        assert len({j for j, _y in after[k : k + 6]}) >= 4


def test_a_play_that_shows_promise_gets_the_time_on_six_cores_too():
    hits = 0
    for seed in range(20):
        chance = [0.9**i for i in range(60)]
        w = world(grid(seed=seed, best=30), chance=chance)
        feeding(w, 6, most=240)
        got = S.search([(1.0, w)], NEVER)
        assert got.stopped
        hits += got.pick == "j30"
    assert hits >= 18


@pytest.mark.parametrize("most", range(0, 16))
def test_it_always_has_an_answer_however_early_it_is_cut(most):
    w = world(grid(m=8), chance=[0.9**i for i in range(60)])
    feeding(w, 6, order=lambda n: n - 1, most=most)
    got = S.search([(1.0, w)], NEVER)
    assert got.stopped and got.asked == most
    assert len(got.ranked) == 60 and got.pick == got.ranked[0][0]
    if not most:
        assert got.pick == "j0"


def test_the_budget_holds_with_cells_under_way():
    w = world(grid())
    log = feeding(w, 6)
    got = S.search([(1.0, w)], budget=100)
    assert got.asked == len(log.asked) == 100 and got.stopped


@pytest.mark.parametrize("workers", [1, 6])
def test_it_ends_when_it_has_seen_enough(workers):
    """As sure as today's search when that finishes: every play against its heaviest
    replies; the best ones, and those the replies are weighed against, against all."""
    rows = grid(best=41)
    w = world(rows, strength=3.0)
    log = feeding(w, workers)
    got = S.search([(1.0, w)], NEVER, settles=True)
    assert got.pick == "j41" and not got.stopped
    seen = {j: n for j, _v, n in got.ranked}
    assert len(seen) == 60 and min(seen.values()) >= S.ENOUGH
    assert all(n == 8 for _j, _v, n in got.ranked[: S.BEST])
    assert all(seen[j] == 8 for j, _p in w.usual)
    assert len(log.asked) <= 60 * S.ENOUGH + (S.BEST + 3 + 8) * 8 < 60 * 8


def test_cut_by_the_clock_before_that_it_says_so():
    w = world(grid())
    feeding(w, 6, most=200)
    assert S.search([(1.0, w)], NEVER, settles=True).stopped


def test_plays_to_try_last_are_opened_last():
    w = world(grid(), chance=[0.9**i for i in range(60)], last=["j1", "j2"])
    got = S.search([(1.0, w)], budget=60)
    seen = {j for j, _v, n in got.ranked if n}
    assert not {"j1", "j2"} & seen and {"j3", "j4", "j5"} <= seen
    # the likeliest play is seen first, unless it is one of those
    w.last = ["j0"]
    assert S.search([(1.0, w)], budget=1).pick == "j1"


def _theirs(rows) -> Any:
    """The other side's chance, as `wpa.attribution` asks for it."""
    return lambda y, j: 1 - rows[int(j[1:])][int(y[1:])]


def test_a_reply_that_is_in_the_list_twice_counts_twice():
    """The unlikely replies are drawn, and the same one can be drawn more than once
    (`wpa.attribution.likely`): each draw stands for its share of the chance."""
    rows = [[0.9, 0.1], [0.6, 0.6]]
    w = world(rows)
    w.replies = [("y0", 0.5), ("y1", 0.25), ("y1", 0.25)]
    got = S.search([(1.0, w)], NEVER)
    assert got.pick == "j1" and got.asked == 4 and not got.stopped
    assert dict((j, v) for j, v, _n in got.ranked)["j0"] == pytest.approx(0.5)
    w.replies = [("y0", 0.4), ("y1", 0.3), ("y1", 0.3)]
    w.strength = 3.0
    theirs = S.weighed(w, {"j0": {"y0": 0.9, "y1": 0.1}, "j1": {"y0": 0.6, "y1": 0.6}})
    mine: Any = [*w.replies]
    exact = A.strengthened(_theirs(rows), mine, [*w.usual], 3.0)
    assert theirs["y1"] == pytest.approx(sum(q for y, q in exact if y == "y1"))


# -- the engine's table, on one core and on several ----------------------------


def table(tv, n=5, m=3):
    full = {
        "p1": [(_j(f"play{i}"), 0.5**i) for i in range(n)],
        "p2": [(_j(f"reply{k}"), 1 / m) for k in range(m)],
    }
    return tv, full


@pytest.fixture(scope="module")
def two():
    cores = K.Cores(2, make=stand_in_tools, build=stand_in_turn)
    assert cores.warm() == 2
    yield cores
    cores.close()


def _several(two, slow):
    return two.turn_values(None, {"p1": [], "p2": []}, None, _board_wp, slow)


class Clock:
    """A stop as the bot's: called between pairs, `hard` inside one."""

    def __init__(self, seconds: float) -> None:
        self.end = time.monotonic() + seconds

    def __call__(self) -> bool:
        return self.hard()

    def hard(self) -> bool:
        return time.monotonic() > self.end


@pytest.mark.parametrize("role", ["p1", "p2"])
def test_one_core_and_two_give_the_same_answer(two, role):
    out = []
    for tv in (stand_in_turn(None, {}).tv, _several(two, {})):
        tv, full = table(tv)
        out.append(S.for_the_bot(tv, full, full, role, 2.0, Clock(60)))
    (one, theirs, weighed), (many, theirs2, weighed2) = out
    assert one.ranked == pytest.approx(many.ranked) or [
        (j, round(v, 9), p) for j, v, p in one.ranked
    ] == [(j, round(v, 9), p) for j, v, p in many.ranked]
    assert dict(theirs) == pytest.approx(dict(theirs2)) and weighed == weighed2
    n = len(full[role])
    assert (one.compared, one.full, one.screened, one.stopped) == (n, n, 0, False)
    assert (many.full, many.screened, many.stopped) == (n, 0, False)


def test_it_picks_what_todays_search_picks_when_everything_is_seen():
    tv, full = table(stand_in_turn(None, {}).tv)
    got, theirs, _w = S.for_the_bot(tv, full, full, "p1", 2.0, Clock(60))
    replies, used = AD.strong_within(tv, full, 2.0, "p1", Clock(60))
    today = AD.rank_within(
        tv, full["p1"], replies, lambda ps: tv.prepare(ps), Clock(60), known=used or ()
    )
    assert dict(theirs) == pytest.approx(dict(replies))
    assert [j for j, _v, _p in got.ranked] == [j for j, _v, _p in today.ranked]
    assert [v for _j, v, _p in got.ranked] == pytest.approx(
        [v for _j, v, _p in today.ranked]
    )


def test_what_was_seen_is_counted_right_when_a_reply_is_there_twice():
    tv, full = table(stand_in_turn(None, {}).tv)
    twice = {**full, "p2": [*full["p2"][:2], (full["p2"][1][0], 1 / 3)]}
    got, theirs, weighed = S.for_the_bot(tv, full, twice, "p1", 2.0, Clock(60))
    assert (got.full, got.screened, got.stopped, weighed) == (5, 0, False, 5)
    assert len(theirs) == 2 and sum(q for _y, q in theirs) == pytest.approx(1.0)


def test_the_clock_is_kept_inside_a_slow_pair(two):
    """One pair would take 20 seconds: the search still ends on time, on one core and
    on two, and keeps what it has."""
    slow = {"play0 reply2": 20.0}
    for tv in (stand_in_turn(None, slow).tv, _several(two, slow)):
        tv, full = table(tv)
        began = time.monotonic()
        got, _theirs, _w = S.for_the_bot(tv, full, full, "p1", 0.0, Clock(1.0))
        assert time.monotonic() - began < 1.0 + K.GRACE + 0.7
        assert got.stopped and len(got.ranked) == 5
        assert got.full + got.screened >= 1


def test_a_free_core_goes_on_while_another_is_busy(two):
    """A pair that takes a second doesn't hold up the others."""
    slow = {"play0 reply0": 1.0}
    slow |= {f"play{i} reply{k}": 0.02 for i in range(1, 5) for k in range(3)}
    tv, full = table(_several(two, slow))
    began, seen = time.monotonic(), []

    def took(p1, p2, _v):
        seen.append((p1[0].move, p2[0].move, time.monotonic() - began))

    cells = [(j, y) for j, _p in full["p1"] for y, _q in full["p2"]]
    assert tv.stream(lambda n: [cells.pop(0) for _ in range(min(n, len(cells)))], took)
    assert len(seen) == 15 and seen[-1][:2] == ("play0", "reply0")
    assert seen[13][2] < 0.95


def test_a_fault_in_a_worker_is_told(two):
    tv, full = table(_several(two, {"play0 reply0": "not a time"}))
    with pytest.raises(TypeError):
        S.for_the_bot(tv, full, full, "p1", 0.0, Clock(30))
    # and the workers are there for the next turn
    tv, full = table(_several(two, {}))
    assert not S.for_the_bot(tv, full, full, "p1", 0.0, Clock(30))[0].stopped


# -- the twin games ------------------------------------------------------------


def test_the_twin_games_can_test_it_as_the_ladder_bot_plays():
    """On for one side, with rare boards left out on both."""
    for run in T.runs(["adaptive"]):
        argv = T.argv(run, 20, Path("out"), Path("logs"), both=["skip-rare"])
        a = M.parser().parse_args(argv)
        b = M.twin_of(a)
        assert a.skip_rare and b.skip_rare
        assert (a.adaptive, b.adaptive) in ((True, False), (False, True))
        assert a.adaptive == ("adaptive" in run.ours)
    assert "adaptive" not in T.SWITCHES  # the runs of four things stay as they were


def test_the_twin_report_names_it(tmp_path):
    run = T.runs(["adaptive"])[0]
    argv = T.argv(run, 4, tmp_path, tmp_path / "logs", both=["skip-rare"])
    folder = tmp_path / M.run_name(M.parser().parse_args(argv))
    folder.mkdir(parents=True)
    turn = {"kind": "turn", "seconds": 30.0, "stopped": True, "why": ""}
    won = "adaptive" in run.ours
    rows = [{"k": k, "vs": "x", "won": won, "decisions": [turn]} for k in range(4)]
    text = "\n".join(json.dumps(r) for r in rows)
    (folder / "part-0.jsonl").write_text(text, encoding="utf-8")
    text = T.report(tmp_path, switches=["adaptive"], both=["skip-rare"])
    assert T.NAMES["adaptive"] in text and "4 of 4" in text


# -- the advice ----------------------------------------------------------------


def advised(monkeypatch, tools, stop, **more):
    """`advise` on a stand-in turn: five plays, three replies."""
    tv, full = table(stand_in_turn(None, {}).tv)
    pt = SimpleNamespace(
        rv=None, sides={"p1": [], "p2": []}, fld=None, wp=0.5, hidden=False, brought={}
    )
    monkeypatch.setattr(AD, "_own", lambda tools, _fmt, _log: tools)
    monkeypatch.setattr(
        AD, "_turn_mixes", lambda *_a, **_k: (pt, tv, 3, full, full, 1.0)
    )
    monkeypatch.setattr(AD, "knockouts_first", lambda *_a, **_k: [])
    monkeypatch.setattr(AD, "disruptors_first", lambda *_a, **_k: [])
    monkeypatch.setattr(AD, "_duel", lambda *_a, **_k: None)
    monkeypatch.setattr("wpa.duel.one_each", lambda *_a: False)
    return AD.advise("t", "", "regmd", tools, "p1", stop=stop, **more)


def engine(**more) -> SimpleNamespace:
    base = dict(strength=2.0, alternatives=None, cores=None, ranker=None)
    return SimpleNamespace(**{**base, **more})


def test_the_advice_uses_it_when_asked(monkeypatch):
    calls: list[Sequence] = []
    real = S.for_the_bot
    monkeypatch.setattr(
        S, "for_the_bot", lambda *a, **k: calls.append(a) or real(*a, **k)
    )
    off = advised(monkeypatch, engine(), Clock(60))
    assert not calls
    on = advised(monkeypatch, engine(adaptive=True), Clock(60))
    assert len(calls) == 1
    # with time for everything, the same advice
    assert [j for j, *_ in on.choices] == [j for j, *_ in off.choices]
    assert (on.compared, on.valued, on.stopped) == (5, 5, False)
    assert "adaptive" in on.eligible and "adaptive" in off.eligible
    # a review has no clock and looks at everything, as before
    review = advised(monkeypatch, engine(adaptive=True), None)
    assert len(calls) == 1 and review.choices


def test_plays_seen_in_part_are_told_apart_in_the_record(monkeypatch):
    left = [7]

    def stop():
        left[0] -= 1
        return left[0] < 0

    adv = advised(monkeypatch, engine(adaptive=True), stop)
    assert adv.stopped and adv.compared == 5
    assert 1 <= adv.valued < adv.valued + adv.screened <= 5


def test_the_stand_in_gives_boards():  # what the tests above rest on
    assert len(StandIn({}).resolve(None, None, {"p1": _j("a"), "p2": _j("b")})) == 2
