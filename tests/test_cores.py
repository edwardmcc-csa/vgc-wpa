"""Week 19, Task 9 (the PO, 26 Nov: "Concur"): more plays valued in the time,
on several of the computer's cores at once.

The bot thinks on one of the PC's 8 cores. Each pair of plays (ours against a
reply) is resolved and its boards valued on its own, so the pairs of a batch
can be spread over worker processes, each with the models and the resolver
loaded once. The values must be the ones one core gives, and the clock is
kept as before: when the time is up, pairs not begun are left and one being
resolved is stopped inside, as the search's `stop` and `stop.hard` say."""

from __future__ import annotations

import time
from pathlib import Path

import pytest

from wpa import attribution as A
from wpa import cores as K
from wpa.choices import Action
from wpa.resolver import Field, Outcome, Stopped

ROOT = Path(__file__).resolve().parent.parent


def _j(name: str):
    return (Action(0, "move", move=name),)


class StandIn:
    """A resolver whose pairs take the seconds `slow` gives them (else none),
    looking at `stop` as they go, with boards that depend on the pair alone."""

    def __init__(self, slow: dict) -> None:
        self.slow = slow

    def resolve(self, sides, fld, actions, stop=None):
        a, b = actions["p1"][0].move, actions["p2"][0].move
        end = time.monotonic() + self.slow.get(f"{a} {b}", 0.0)
        while time.monotonic() < end:
            if stop is not None and stop():
                raise Stopped
            time.sleep(0.01)
        n = len(a) * 7 + len(b) * 3 + sum(map(ord, a + b))
        return [
            Outcome(0.25, {"p1": [{"hp": n % 97}], "p2": [{"hp": n % 89}]}, Field()),
            Outcome(0.75, {"p1": [{"hp": n % 13}], "p2": []}, Field(), winner="p1"),
        ]


def stand_in_tools():  # each worker's tools, loaded once (here, none)
    return None


def stand_in_turn(tools, setup) -> K.Built:  # a turn's values in a worker
    return K.Built(A.TurnValues(StandIn(setup), {"p1": [], "p2": []}, None, _board_wp))


def _board_wp(outs):
    return [o.sides["p1"][0]["hp"] / 100 for o in outs]


@pytest.fixture(scope="module")
def two():
    cores = K.Cores(2, make=stand_in_tools, build=stand_in_turn)
    assert cores.warm() == 2
    yield cores
    cores.close()


PAIRS = [(_j(a), _j(b)) for a in ("fakeout", "rockslide", "protect") for b in "xyz"]


def test_the_pairs_spread_over_the_workers_get_the_values_one_core_gives(two):
    one = stand_in_turn(None, {}).tv
    many = two.turn_values(None, {"p1": [], "p2": []}, None, _board_wp, {})
    assert one.prepare(PAIRS) is True
    assert many.prepare(PAIRS) is True
    for k in PAIRS:
        assert many(*k) == one(*k)
        assert many.outcomes[k] == one.outcomes[k]
    assert many.stats["pairs"] == len(PAIRS)


def test_the_pairs_of_a_batch_are_worked_out_at_once(two):
    slow = {f"{a} {b}": 0.6 for a in ("fakeout", "rockslide") for b in "xy"}
    many = two.turn_values(None, {"p1": [], "p2": []}, None, _board_wp, slow)
    pairs = [(_j(a), _j(b)) for a in ("fakeout", "rockslide") for b in "xy"]
    start = time.monotonic()
    assert many.prepare(pairs) is True
    took = time.monotonic() - start
    assert took < 4 * 0.6 * 0.8  # four pairs of 0.6 s on two workers, not 2.4 s


class _Clock:
    """The search's stop: the time is up after `seconds`; `hard`, inside a pair."""

    def __init__(self, seconds: float) -> None:
        self.end = time.monotonic() + seconds

    def __call__(self) -> bool:
        return time.monotonic() > self.end

    def hard(self) -> bool:
        return time.monotonic() > self.end


def test_when_the_time_is_up_a_pair_being_worked_out_is_stopped_and_the_rest_left(two):
    """Between pairs as one core does it (`stop`), and inside one (`stop.hard`):
    a batch cut short is not counted (False), and only the pairs finished have
    values; the next batch of the same turn goes on with the rest."""
    slow = {"rockslide x": 5.0, "rockslide y": 5.0}
    many = two.turn_values(None, {"p1": [], "p2": []}, None, _board_wp, slow)
    pairs = [(_j(a), _j(b)) for a in ("fakeout", "rockslide") for b in "xy"]
    start = time.monotonic()
    assert many.prepare(pairs, _Clock(1.0)) is False
    assert time.monotonic() - start < 2.5  # not the 5 s of the slow pairs
    assert set(many.outcomes) == set(pairs[:2])
    assert many.prepare(pairs[:2], _Clock(1.0)) is True  # already valued


class Deaf(StandIn):
    """A resolver whose slow pairs do not look at `stop` (a step of the
    resolver or the model that runs on without it)."""

    def resolve(self, sides, fld, actions, stop=None):
        return super().resolve(sides, fld, actions, None)


def deaf_turn(tools, setup) -> K.Built:
    return K.Built(A.TurnValues(Deaf(setup), {"p1": [], "p2": []}, None, _board_wp))


def test_once_the_time_is_up_the_search_does_not_wait_for_a_pair_that_runs_on():
    """Week 20 (13 Dec): in the scripted Perish test the search ran past the
    50 s hard limit on 50 turns. After the time was up and the workers were
    told to stop, the search waited for every pair being worked out to come
    back, and a step that does not look at the stop ran on for seconds (6 s on
    a busy computer). Now it waits a moment (`GRACE`) and goes on without
    them: the batch is not counted, and the pairs finished keep their values."""
    cores = K.Cores(2, make=stand_in_tools, build=deaf_turn)
    try:
        assert cores.warm() == 2
        slow = {"rockslide x": 5.0, "rockslide y": 5.0}
        many = cores.turn_values(None, {"p1": [], "p2": []}, None, _board_wp, slow)
        pairs = [(_j(a), _j(b)) for a in ("fakeout", "rockslide") for b in "xy"]
        start = time.monotonic()
        assert many.prepare(pairs, _Clock(1.0)) is False
        assert time.monotonic() - start < 1.0 + K.GRACE + 1.0  # not the 5 s
        assert set(many.outcomes) <= set(pairs[:2])
    finally:
        cores.close()


def test_a_batch_without_a_hard_stop_leaves_the_pairs_not_begun():
    """Without `stop.hard` (the tests, the lead pairings' own board), a pair
    begun is finished; once the time is up the ones not begun are left. A
    worker may begin its next pair in the moment before the search looks at
    the clock, so one more can be in: not them all."""
    cores = K.Cores(1, make=stand_in_tools, build=stand_in_turn)
    try:
        cores.warm()
        pairs = [(_j("fakeout"), _j(b)) for b in "wxyz"]
        slow = {f"fakeout {b}": 0.3 for b in "wxyz"}
        many = cores.turn_values(None, {"p1": [], "p2": []}, None, _board_wp, slow)
        assert many.prepare(pairs, lambda: True) is False
        assert pairs[0] in many.outcomes and len(many.outcomes) < len(pairs)
    finally:
        cores.close()


def test_the_runs_and_the_ladder_have_a_cores_switch():
    import argparse

    from wpa import ladder as L
    from wpa import matches as M

    for parser in (M.parser(), L.parser()):
        assert isinstance(parser, argparse.ArgumentParser)
        assert parser.parse_args(["--cores", "6"]).cores == 6
        assert parser.parse_args([]).cores == 0


needs_models = pytest.mark.skipif(
    not (ROOT / "models_v4" / "regmc" / "policy.json").exists()
    or not (ROOT / "pokemon-showdown-mc" / "dist").exists(),
    reason="needs the engine's Reg M-C models and the pinned Showdown builds",
)


@needs_models
def test_a_pilot_turn_on_two_cores_has_the_values_of_one():
    """Game 51, turn 2 (the PO's ladder game against Bowish44832): the likely
    plays against their likely replies, worked out on two workers, each with
    its own models, resolver and calculator; every pair's value and boards the
    same as on one core, to the last digit."""
    pytest.importorskip("sklearn")
    from wpa import advise as AD
    from wpa import matches as M

    log = (ROOT / "tests" / "fixtures" / "pilot_games" / "51.log").read_text(
        encoding="utf-8"
    )
    log = AD.up_to_turn(log.replace("\r", ""), 2)
    tag = "gen9championsvgc2026regmc-2720145487"
    tools = AD._own(M._tools(), "regmc", log)
    pt, one, _turn, full, plain, _kept = AD._turn_mixes(
        tag, log, "regmc", tools, "p2", None
    )
    pairs = [(y, j) for j, _p in plain["p2"][:4] for y, _q in plain["p1"][:3]]
    assert one.prepare(pairs) is True
    with K.Cores(2) as cores:
        sets = tools.hidden.for_game(tag, log) if tools.hidden is not None else None
        many = cores.turn_values(
            pt.rv, pt.sides, pt.fld, pt.bw, K.Turn(tag, log, "regmc", "p2", sets)
        )
        assert many.prepare(pairs) is True
    for k in pairs:
        assert many(*k) == one(*k)
        assert [o.prob for o in many.outcomes[k]] == [o.prob for o in one.outcomes[k]]


def test_with_workers_the_search_asks_for_more_pairs_at_a_time():
    """A batch waits for its slowest pair: 12 pairs a batch kept six workers
    two pairs each. With workers, about four pairs a worker a batch."""
    from types import SimpleNamespace

    from wpa import advise as AD

    assert AD.batch_pairs(SimpleNamespace(cores=None)) == 12
    assert AD.batch_pairs(SimpleNamespace(cores=SimpleNamespace(n=2))) == 12
    assert AD.batch_pairs(SimpleNamespace(cores=SimpleNamespace(n=6))) == 24


def test_on_several_cores_the_second_turn_values_as_many_plays_as_workers_at_once():
    """The PO, 30 Nov ("task 9 may allow us to garner the two turn actual
    performance"): the two-turn look took a third of the turn and valued our
    best three plays one pair after another. On six workers, our best six,
    each against their two likeliest replies, all at once."""
    from types import SimpleNamespace

    from wpa import advise as AD

    plays = [_j(f"m{i}") for i in range(8)]
    r1, r2, r3 = _j("r1"), _j("r2"), _j("r3")

    class OnCores:
        cores = SimpleNamespace(n=6)
        asked: list = []

        def second(self, asks, fmt, role, own_four, strength, stop):
            self.asked.append(list(asks))
            return {k: 0.9 if k[0] == plays[5] else 0.5 for k in asks}

    tv = OnCores()
    ranked = [(plays[i], 0.6 - i / 100, 0.1) for i in range(8)]
    replies = [(r1, 0.6), (r2, 0.3), (r3, 0.1)]
    got, twice = AD.second_turn(
        tv, None, None, "regmc", "p1", None, 0.0, ranked, replies, 10.0
    )
    assert tv.asked == [[(plays[i], y) for i in range(6) for y in (r1, r2)]]
    assert twice == 6 and got[0][0] == plays[5]
    assert [c[0] for c in got[6:]] == plays[6:]  # not reached: their place after


@needs_models
def test_a_pilot_turns_second_turn_on_two_cores_has_the_values_of_one():
    """Game 51, turn 2: our two likeliest plays against their likeliest reply,
    valued over two turns on two workers at once: the values of one core."""
    pytest.importorskip("sklearn")
    from wpa import advise as AD
    from wpa import matches as M

    log = (ROOT / "tests" / "fixtures" / "pilot_games" / "51.log").read_text(
        encoding="utf-8"
    )
    log = AD.up_to_turn(log.replace("\r", ""), 2)
    tag = "gen9championsvgc2026regmc-2720145487"
    tools = AD._own(M._tools(), "regmc", log)
    pt, one, _turn, _full, plain, _kept = AD._turn_mixes(
        tag, log, "regmc", tools, "p2", None
    )
    strength = getattr(tools, "main_strength", tools.strength)
    look = AD.second_look(one, pt, tools, "regmc", "p2", None, strength, lambda: False)
    asks = [(j, y) for j, _p in plain["p2"][:2] for y, _q in plain["p1"][:1]]
    want = {k: look(*k) for k in asks}
    assert all(v == v for v in want.values())
    with K.Cores(2) as cores:
        sets = tools.hidden.for_game(tag, log) if tools.hidden is not None else None
        many = cores.turn_values(
            pt.rv, pt.sides, pt.fld, pt.bw, K.Turn(tag, log, "regmc", "p2", sets)
        )
        got = many.second(asks, "regmc", "p2", None, strength)
    assert got == want


def test_the_workers_are_closed_when_the_bot_stops():
    """30 Nov: each bot process of the games test ended with Windows' "The
    handle is invalid" from the pool of workers left open at exit (here, an
    unclosed pool's warning). The workers are closed as the bot stops."""
    import subprocess
    import sys
    import textwrap

    script = textwrap.dedent(
        f"""
        import sys
        sys.path[:0] = [{str(ROOT)!r}, {str(ROOT / "tests")!r}]
        from wpa import cores as K
        import test_cores as T
        c = K.Cores(1, make=T.stand_in_tools, build=T.stand_in_turn)
        c.warm()
        print("done")
        """
    )
    out = subprocess.run(
        [sys.executable, "-W", "default", "-c", script],
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert out.returncode == 0 and "done" in out.stdout
    assert "unclosed" not in out.stderr and "Exception ignored" not in out.stderr


def beat(path: str, seconds: float) -> None:
    """A worker's long task: the time written to `path` five times a second."""
    import time

    end = time.time() + seconds
    while time.time() < end:
        Path(path).write_text(repr(time.time()))
        time.sleep(0.2)


def test_the_workers_stop_when_the_bot_is_gone(tmp_path):
    """Week 21 (14 Dec): the connection dropped, the bot's window was closed,
    and two of its workers ran on for hours with no window, keeping the
    session's log open, so the next session couldn't write to it. A worker
    now ends as soon as the bot is gone, even in the middle of a task."""
    import subprocess
    import sys
    import textwrap
    import time

    path = tmp_path / "beat.txt"
    script = textwrap.dedent(
        f"""
        import os, sys, time
        sys.path[:0] = [{str(ROOT)!r}, {str(ROOT / "tests")!r}]
        from wpa import cores as K
        import test_cores as T
        c = K.Cores(1, make=T.stand_in_tools, build=T.stand_in_turn)
        c.warm()
        c.pool.apply_async(T.beat, ({str(path)!r}, 60))
        time.sleep(1.5)
        os._exit(0)  # the bot gone without closing its workers
        """
    )
    out = subprocess.run([sys.executable, "-c", script], timeout=120)
    assert out.returncode == 0 and path.exists()
    last, still, end = path.read_text(), 0, time.time() + 20
    while time.time() < end and still < 3:
        time.sleep(1)
        now = path.read_text()
        still = still + 1 if now == last else 0
        last = now
    assert still >= 3, "the worker was still working after the bot had gone"
