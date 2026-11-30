"""Week 19, Task 9 (the PO, 26 Nov: "Concur"): a turn's pairs worked out on
several of the computer's cores at once.

The bot thought on one of the PC's 8 cores (a Ryzen 7 5700U). A turn's search
asks for pairs of plays (ours against a reply), and each pair is resolved
(every board the turn can end on) and its boards valued by the win model on
its own: about two thirds of a turn's time resolving, a third valuing (game
51, turn 2). `Cores` keeps worker processes, each with the models, the
calculator and the data loaded once; a turn's pairs are spread over them,
each worker building the turn as the bot did (`build_turn`: the same log, the
same player and the hidden sets the bot believed), and the values and boards
come back to the search as one core would have made them.

The clock is kept as before: between pairs, the search's `stop` (once a pair
is in, the pairs not begun are left), and inside one, `stop.hard` (the pairs
being worked out are stopped). A batch cut short is not counted (False)."""

from __future__ import annotations

import multiprocessing as mp
import threading
from collections import OrderedDict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any

from wpa.attribution import Joint, TurnValues

WORKERS = 6  # the brief: 6 or 7 of the 8 cores, one kept for the rest
KEPT = 4  # turns each worker keeps built (team preview builds one a pairing)
POLL = 0.02  # seconds between looks at the clock while the workers work


@dataclass(frozen=True)
class Turn:
    """What a worker needs to build a turn's values as the bot did: the game's
    log up to the turn, the player, and the hidden sets the bot believed (None
    when the bot sees the sheets): the opponent book changes between games,
    so the sets go with the turn."""

    tag: str
    log: str
    fmt: str
    role: str
    sets: Mapping | None = None
    at: str = "turn"


class _Fixed:
    """A hidden-set store giving the sets the bot believed, whatever the game."""

    def __init__(self, sets: Mapping) -> None:
        self.sets = sets

    def for_game(self, tag: str, log: str) -> Mapping:
        return self.sets


def default_tools():  # pragma: no cover - loads the models
    """Each worker's tools: the engine's, as the runs and the ladder load them."""
    from wpa import matches as M

    return M._tools()


def build_turn(tools, turn: Turn) -> TurnValues:
    """A turn's values in a worker, built as the bot's own (`advise._point`)."""
    from wpa import advise as AD

    own = AD._own(tools, turn.fmt, turn.log)
    own = replace(own, hidden=None if turn.sets is None else _Fixed(turn.sets))
    pt = AD._point(turn.tag, turn.log, turn.fmt, own, turn.role, turn.at)
    return TurnValues(pt.rv, pt.sides, pt.fld, pt.bw)


# -- in each worker ----------------------------------------------------------

_W: dict[str, Any] = {}


def _start(make, build, skip, halt) -> None:
    _W.update(tools=make(), build=build, skip=skip, halt=halt, turns=OrderedDict())


class _Called:
    """A worker's stop for one batch: the batch's pairs not begun are skipped
    once `skip` reaches it; one being worked out is stopped once `halt` does."""

    def __init__(self, batch: int) -> None:
        self.batch = batch

    def __call__(self) -> bool:
        return _W["skip"].value >= self.batch

    def hard(self) -> bool:
        return _W["halt"].value >= self.batch


def _work(task) -> tuple[list, float] | None:
    key, turn, pair, batch = task
    stop = _Called(batch)
    if stop():
        return None
    turns = _W["turns"]
    tv = turns.get(key)
    if tv is None:
        tv = turns[key] = _W["build"](_W["tools"], turn)
        while len(turns) > KEPT:
            turns.popitem(last=False)
    if tv.prepare([pair], stop) is False:
        return None
    return tv.outcomes[pair], tv(*pair)


def _ping(seconds: float) -> int:
    import os
    import time

    time.sleep(seconds)
    return os.getpid()


# -- in the bot ----------------------------------------------------------------


class Cores:
    """`n` worker processes, each with its own tools (`make()`, loaded once),
    that work out a turn's pairs (`turn_values`). `build(tools, turn)` makes
    a turn's values in a worker (`build_turn`)."""

    def __init__(
        self,
        n: int = WORKERS,
        make: Callable[[], Any] | None = None,
        build: Callable[[Any, Any], TurnValues] | None = None,
    ) -> None:
        ctx = mp.get_context("spawn")  # as on Windows, everywhere
        self.n = n
        self.skip = ctx.Value("q", 0, lock=False)
        self.halt = ctx.Value("q", 0, lock=False)
        self.pool = ctx.Pool(
            n,
            initializer=_start,
            initargs=(make or default_tools, build or build_turn, self.skip, self.halt),
        )
        self._lock = threading.Lock()
        self._batch = 0
        self._turn = 0

    def warm(self) -> int:
        """Waits until the workers have loaded their tools; how many answered."""
        return len(set(self.pool.map(_ping, [0.3] * self.n, chunksize=1)))

    def turn_values(self, resolver, sides, fld, board_wp, turn) -> PoolTurnValues:
        """A turn's values whose pairs are worked out by the workers; `turn`
        (a `Turn`) is how each worker builds the turn for itself."""
        with self._lock:
            self._turn += 1
            key = self._turn
        return PoolTurnValues(self, key, turn, resolver, sides, fld, board_wp)

    def _next(self) -> int:
        with self._lock:
            self._batch += 1
            return self._batch

    def close(self) -> None:
        self.pool.terminate()
        self.pool.join()

    def __enter__(self) -> Cores:
        return self

    def __exit__(self, *exc) -> None:
        self.close()


class PoolTurnValues(TurnValues):
    """`TurnValues` whose `prepare` sends the pairs to the workers. The values,
    the boards (`outcomes`) and what `prepare` says are one core's; `stats`
    counts the pairs worked out."""

    def __init__(self, cores: Cores, key: int, turn, resolver, sides, fld, board_wp):
        super().__init__(resolver, sides, fld, board_wp)
        self.cores, self.key, self.turn = cores, key, turn
        self.stats = {"pairs": 0}

    def prepare(
        self,
        pairs: Sequence[tuple[Joint, Joint]],
        stop: Callable[[], bool] | None = None,
    ) -> bool:
        todo = [k for k in dict.fromkeys(pairs) if k not in self._value]
        if not todo:
            return True
        c = self.cores
        batch = c._next()
        waiting = {
            k: c.pool.apply_async(_work, ((self.key, self.turn, k, batch),))
            for k in todo
        }
        hard = getattr(stop, "hard", None)
        got: dict = {}
        left = halted = False
        try:
            while waiting:
                done = [k for k, r in waiting.items() if r.ready()]
                for k in done:
                    r = waiting.pop(k).get()  # a worker's error is raised here
                    if r is not None:
                        got[k] = r
                if waiting and stop is not None and not halted:
                    if hard is not None and hard():  # inside a pair: stop them
                        c.halt.value = c.skip.value = batch
                        left = halted = True
                    elif not left and got and done and stop():
                        c.skip.value = batch  # between pairs: leave the rest
                        left = True
                if waiting and not done:
                    next(iter(waiting.values())).wait(POLL)
        except BaseException:
            c.halt.value = c.skip.value = batch
            raise
        for k in todo:  # kept in the batch's order, as one core keeps them
            if k in got:
                self.outcomes[k], self._value[k] = got[k]
        self.stats["pairs"] += len(got)
        return not left and len(got) == len(todo)


# -- the measurement (the brief: plays valued in the time, against one core) --

MEASURE_TURNS = (1, 3)  # each game's turns replayed: the start, and a turn in


def bot_turns(folder, turns: Sequence[int] = MEASURE_TURNS, name: str = "chasemunk"):
    """The turns to replay from the pilot's games in `folder` (their logs): for
    each game, (tag, log up to the turn, the bot's side, its four)."""
    from pathlib import Path

    from wpa import advise as AD

    out = []
    for f in sorted(Path(folder).glob("*.log"), key=lambda p: p.stem):
        log = f.read_text(encoding="utf-8").replace("\r", "")
        lines = log.split("\n")
        role = next(
            (
                x.split("|")[2]
                for x in lines
                if x.startswith("|player|") and x.split("|")[3] == name
            ),
            None,
        )
        if role is None:
            continue
        sheet = next(x for x in lines if x.startswith(f"|showteam|{role}|"))
        six = [e.split("|")[0] for e in sheet[len(f"|showteam|{role}|") :].split("]")]
        came = {
            x.split("|")[3].split(",")[0]
            for x in lines
            if x.startswith((f"|switch|{role}", f"|drag|{role}"))
        }
        four = {i for i, n in enumerate(six) if n in came}
        last = sum(1 for x in lines if x.startswith("|turn|"))
        for t in turns:
            if t <= last:
                tag = f"gen9championsvgc2026regmc-{f.stem}"
                out.append(
                    (f"{f.stem} turn {t}", tag, AD.up_to_turn(log, t), role, four)
                )
    return out


def measure(
    tools, cores: Cores | None, turns, seconds: float = 45.0, fmt: str = "regmc"
) -> list[dict]:
    """Each turn searched within `seconds`, as the bot does (the shortcuts on),
    on `cores` (None: one core): how many plays were valued against every
    reply, against the likeliest only, and how many there were."""
    import time

    from wpa import advise as AD
    from wpa.bot import Deadline, _Stop

    use = tools if cores is None else replace(tools, cores=cores)
    rows = []
    for name, tag, log, role, four in turns:
        start = time.monotonic()
        stop = _Stop(Deadline(seconds), lambda: True)
        adv = AD.advise(tag, log, fmt, use, role, four, stop=stop, shortcuts=True)
        rows.append(
            {
                "turn": name,
                "valued": adv.valued,
                "screened": adv.screened,
                "plays": adv.compared,
                "stopped": adv.stopped,
                "seconds": round(time.monotonic() - start, 1),
                "best": adv.choices[0][1] if adv.choices else float("nan"),
            }
        )
        print(
            f"  {name}: {adv.valued} valued against every reply, "
            f"{adv.screened} against the likeliest, of {adv.compared} "
            f"({rows[-1]['seconds']} s)",
            flush=True,
        )
    return rows


def main(argv: Sequence[str] | None = None) -> None:  # pragma: no cover
    """python -m wpa.cores --workers 6: the pilot's turns searched in 45 s each,
    on one core and then on the workers, and the plays valued compared."""
    import argparse
    import json
    from pathlib import Path

    p = argparse.ArgumentParser(description="Plays valued in the time, 1 core vs N.")
    p.add_argument("--workers", type=int, default=WORKERS)
    p.add_argument("--seconds", type=float, default=45.0)
    p.add_argument("--logs", type=Path, default=Path("tests/fixtures/pilot_games"))
    p.add_argument("--out", type=Path, default=Path("reports/cores_measure.json"))
    a = p.parse_args(argv)
    turns = bot_turns(a.logs)
    print(f"Loading the engine; {len(turns)} turns, {a.seconds:.0f} s each ...")
    tools = default_tools()
    print("On one core:")
    one = measure(tools, None, turns, a.seconds)
    with Cores(a.workers) as cores:
        print(f"On {cores.warm()} workers:")
        many = measure(tools, cores, turns, a.seconds)
    a.out.write_text(json.dumps({"one": one, "many": many}, indent=1), encoding="utf-8")
    v1 = sum(r["valued"] for r in one)
    vn = sum(r["valued"] for r in many)
    s1 = sum(r["valued"] + r["screened"] for r in one)
    sn = sum(r["valued"] + r["screened"] for r in many)
    print(
        f"Plays valued against every reply: {v1} on one core, {vn} on "
        f"{a.workers} workers ({vn / max(v1, 1):.1f} times)\n"
        f"Plays valued at all: {s1} and {sn} ({sn / max(s1, 1):.1f} times)\n"
        f"Written to {a.out}"
    )


if __name__ == "__main__":  # pragma: no cover
    main()
