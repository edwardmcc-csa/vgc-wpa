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


def stand_in_turn(tools, setup) -> A.TurnValues:  # a turn's values in a worker
    return A.TurnValues(StandIn(setup), {"p1": [], "p2": []}, None, _board_wp)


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
    one = stand_in_turn(None, {})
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


def test_a_batch_without_a_hard_stop_leaves_the_pairs_not_begun():
    """Without `stop.hard` (the tests, the lead pairings' own board), a pair
    begun is finished; once the time is up the ones not begun are left. A
    worker may begin its next pair in the moment before the search looks at
    the clock, so one more can be in: not the rest."""
    cores = K.Cores(1, make=stand_in_tools, build=stand_in_turn)
    try:
        cores.warm()
        pairs = [(_j("fakeout"), _j(b)) for b in "wxyz"]
        slow = {f"fakeout {b}": 0.3 for b in "wxyz"}
        many = cores.turn_values(None, {"p1": [], "p2": []}, None, _board_wp, slow)
        start = time.monotonic()
        assert many.prepare(pairs, lambda: True) is False
        assert time.monotonic() - start < 0.3 * 3
        assert pairs[0] in many.outcomes and 1 <= len(many.outcomes) <= 2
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
