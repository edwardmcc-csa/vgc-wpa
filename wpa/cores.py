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
import time
from collections import OrderedDict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any

from wpa.attribution import Joint, TurnValues

WORKERS = 6  # the brief: 6 or 7 of the 8 cores, one kept for the rest
KEPT = 4  # turns each worker keeps built (team preview builds one a pairing)
POLL = 0.02  # seconds between looks at the clock while the workers work
# Week 20 (13 Dec): once the workers are told to stop inside their pairs, the
# seconds the search waits for them before it goes on without them (a step
# that does not look at the stop ran on for 6 s on a busy computer)
GRACE = 0.5
# issue 123: pairs kept in line for the next free worker, one for so many workers
IN_LINE = 3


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
    beliefs: Sequence | None = None  # their whole sets (issue 81)
    rare: float = 0.0  # boards less likely than this left out (issue 90)


class _Fixed:
    """A hidden-set store giving the sets the bot believed, whatever the game."""

    def __init__(self, sets: Mapping) -> None:
        self.sets = sets

    def for_game(self, tag: str, log: str) -> Mapping:
        return self.sets


def default_tools(models=None):
    """Each worker's tools: the engine's, as the runs and the ladder load them
    (`models`: from this folder)."""
    from wpa import matches as M

    return M._tools(models)


@dataclass
class Built:
    """A turn as a worker built it: its values, and the decision point and
    tools they came from (for the second turn), when it has them."""

    tv: TurnValues
    pt: Any = None
    tools: Any = None


def build_turn(tools, turn: Turn) -> Built:
    """A turn's values in a worker, built as the bot's own (`advise._point`)."""
    from wpa import advise as AD

    own = AD._own(tools, turn.fmt, turn.log)
    hidden = None if turn.sets is None else _Fixed(turn.sets)
    own = replace(own, hidden=hidden, rare=turn.rare)
    if turn.beliefs is not None:
        from wpa.whole_sets import FixedSets

        own = replace(own, whole_sets=FixedSets(turn.beliefs))
    pt = AD._point(turn.tag, turn.log, turn.fmt, own, turn.role, turn.at)
    return Built(TurnValues(pt.rv, pt.sides, pt.fld, pt.bw), pt, own)


# -- in each worker ----------------------------------------------------------

_W: dict[str, Any] = {}


def _exit_with_the_bot() -> None:
    """Week 21 (14 Dec): the worker ends as soon as the bot that started it
    is gone, even in the middle of a pair. Two workers of a bot whose window
    was closed ran on for hours, keeping the session's log open."""
    import os

    parent = mp.parent_process()
    if parent is None:
        return

    def watch() -> None:
        parent.join()
        os._exit(0)

    threading.Thread(target=watch, name="wpa-bot-watch", daemon=True).start()


def _start(make, build, skip, halt, ready) -> None:
    _exit_with_the_bot()
    _W.update(tools=make(), build=build, skip=skip, halt=halt, turns=OrderedDict())
    with ready.get_lock():
        ready.value += 1


class _Called:
    """A worker's stop for one batch: the batch's pairs not begun are skipped
    once `skip` reaches it; one being worked out is stopped once `halt` does."""

    def __init__(self, batch: int) -> None:
        self.batch = batch

    def __call__(self) -> bool:
        return _W["skip"].value >= self.batch

    def hard(self) -> bool:
        return _W["halt"].value >= self.batch


def _built(key: int, path: str) -> Built:
    """The turn `key`, built once in this worker from what the bot wrote."""
    import pickle

    turns = _W["turns"]
    got = turns.get(key)
    if got is None:
        with open(path, "rb") as f:
            turn = pickle.load(f)
        got = turns[key] = _W["build"](_W["tools"], turn)
        while len(turns) > KEPT:
            turns.popitem(last=False)
    return got


def _work(task) -> dict:
    """Pairs resolved and their boards valued, as one core does them in a
    batch: {pair: (the boards, the value)} for the ones done in time."""
    key, path, pairs, batch = task
    stop = _Called(batch)
    if stop():
        return {}
    tv = _built(key, path).tv
    tv.prepare(pairs, stop)
    return {k: (tv.outcomes[k], tv(*k)) for k in pairs if k in tv.outcomes}


def _value_alone(task) -> dict:
    """As `_work`, without the boards: only the value goes back, which is quick."""
    key, path, pairs, batch = task
    stop = _Called(batch)
    if stop():
        return {}
    tv = _built(key, path).tv
    tv.prepare(pairs, stop)
    return {k: tv(*k) for k in pairs if k in tv.outcomes}


def _second(task) -> dict:
    """Our play against their reply valued over two turns (`second_look`)."""
    from wpa import advise as AD

    key, path, asks, batch, how = task
    stop = _Called(batch)
    out = {}
    for ask in asks:
        if stop():
            break
        b = _built(key, path)
        fmt, role, own_four, strength = how
        look = AD.second_look(
            b.tv, b.pt, b.tools, fmt, role, own_four, strength, stop.hard
        )
        v = look(*ask)
        if v == v:
            out[ask] = v
    return out


# -- in the bot ----------------------------------------------------------------


class Cores:
    """`n` worker processes, each with its own tools (`make()`, loaded once),
    that work out a turn's pairs (`turn_values`). `build(tools, turn)` makes
    a turn's values in a worker (`build_turn`). Each turn is written once to
    a file the workers read (its hidden sets are half a megabyte)."""

    def __init__(
        self,
        n: int = WORKERS,
        make: Callable[[], Any] | None = None,
        build: Callable[[Any, Any], Built] | None = None,
    ) -> None:
        import tempfile

        ctx = mp.get_context("spawn")  # as on Windows, everywhere
        self.n = n
        self.skip = ctx.Value("q", 0, lock=False)
        self.halt = ctx.Value("q", 0, lock=False)
        self.ready = ctx.Value("i", 0)
        self.folder = tempfile.mkdtemp(prefix="wpa-cores-")
        self.pool = ctx.Pool(
            n,
            initializer=_start,
            initargs=(
                make or default_tools,
                build or build_turn,
                self.skip,
                self.halt,
                self.ready,
            ),
        )
        self._lock = threading.Lock()
        self._batch = 0
        self._turn = 0
        self._closed = False
        import atexit

        atexit.register(self.close)  # closed as the bot stops (30 Nov, Windows)

    def warm(self, most: float = 600.0) -> int:
        """Waits (up to `most` seconds) until every worker has loaded its
        tools; how many have."""
        import time

        end = time.monotonic() + most
        while self.ready.value < self.n and time.monotonic() < end:
            time.sleep(0.1)
        return self.ready.value

    def turn_values(self, resolver, sides, fld, board_wp, turn) -> PoolTurnValues:
        """A turn's values whose pairs are worked out by the workers; `turn`
        (a `Turn`) is how each worker builds the turn for itself."""
        import os
        import pickle

        with self._lock:
            self._turn += 1
            key = self._turn
        path = os.path.join(self.folder, f"turn-{key}.pkl")
        with open(path, "wb") as f:
            pickle.dump(turn, f, protocol=pickle.HIGHEST_PROTOCOL)
        old = os.path.join(self.folder, f"turn-{key - 4 * KEPT}.pkl")
        if os.path.exists(old):
            os.remove(old)
        return PoolTurnValues(self, key, path, resolver, sides, fld, board_wp)

    def _next(self) -> int:
        with self._lock:
            self._batch += 1
            return self._batch

    def close(self) -> None:
        import shutil

        if self._closed:
            return
        self._closed = True
        self.pool.terminate()
        self.pool.join()
        shutil.rmtree(self.folder, ignore_errors=True)

    def __enter__(self) -> Cores:
        return self

    def __exit__(self, *exc) -> None:
        self.close()


class PoolTurnValues(TurnValues):
    """`TurnValues` whose `prepare` sends the pairs to the workers. The values,
    the boards (`outcomes`) and what `prepare` says are one core's; `stats`
    counts the pairs worked out."""

    def __init__(self, cores: Cores, key: int, path, resolver, sides, fld, board_wp):
        super().__init__(resolver, sides, fld, board_wp)
        self.cores, self.key, self.path = cores, key, path
        self.stats = {"pairs": 0}

    def prepare(
        self,
        pairs: Sequence[tuple[Joint, Joint]],
        stop: Callable[[], bool] | None = None,
    ) -> bool:
        todo = [k for k in dict.fromkeys(pairs) if k not in self._value]
        if not todo:
            return True
        size = max(1, -(-len(todo) // (2 * self.cores.n)))  # two parts a worker
        got, whole = self._spread(_work, todo, size, (), stop)
        for k in todo:  # kept in the batch's order, as one core keeps them
            if k in got:
                self.outcomes[k], self._value[k] = got[k]
        self.stats["pairs"] += len(got)
        return whole

    def stream(
        self,
        more: Callable[[int], Sequence[tuple[Joint, Joint]]],
        took: Callable[[Joint, Joint, float], None],
        stop: Callable[[], bool] | None = None,
    ) -> bool:
        """`TurnValues.stream` on the workers (issue 123): each gets one pair at a
        time, and as soon as one is back `more` is asked for the next, so no worker
        waits for the slowest pair of a batch. A few pairs are kept in line. The
        clock is looked at inside the pairs alone (`stop.hard`): it costs only those
        under way. The boards stay with the workers."""
        c = self.cores
        batch = c._next()
        news = threading.Event()
        hard = getattr(stop, "hard", stop)
        room = c.n + max(1, c.n // IN_LINE)
        waiting: list = []
        whole, halted_at = True, 0.0

        def told(_r) -> None:
            news.set()

        try:
            while True:
                done = [r for r in waiting if r.ready()]
                for r in done:
                    waiting.remove(r)
                    for pair, v in r.get().items():  # a worker's error is raised here
                        self._value[pair] = v
                        self.stats["pairs"] += 1
                        took(pair[0], pair[1], v)
                if whole and hard is not None and hard():
                    c.halt.value = c.skip.value = batch
                    whole, halted_at = False, time.monotonic()
                while whole and len(waiting) < room:
                    asks = more(room - len(waiting))
                    if not asks:
                        break
                    for pair in asks:
                        if pair in self._value:
                            took(pair[0], pair[1], self._value[pair])
                            continue
                        task = (self.key, self.path, [pair], batch)
                        got = c.pool.apply_async(
                            _value_alone, (task,), callback=told, error_callback=told
                        )
                        waiting.append(got)
                if not waiting:
                    return whole
                if not whole and time.monotonic() - halted_at > GRACE:
                    return False  # on without the pairs still running
                if not done:
                    news.wait(POLL)
                    news.clear()
        except BaseException:
            c.halt.value = c.skip.value = batch
            raise

    def second(
        self,
        asks: Sequence[tuple[Joint, Joint]],
        fmt: str,
        role: str,
        own_four,
        strength,
        stop: Callable[[], bool] | None = None,
    ) -> dict[tuple[Joint, Joint], float]:
        """Each (our play, their reply) valued over two turns (`second_look`),
        all at once: the values of the ones done before `stop`."""
        how = (fmt, role, own_four, strength)
        items = list(dict.fromkeys(asks))
        got, _whole = self._spread(_second, items, 1, (how,), stop)
        return got

    def _spread(self, fn, items: list, size: int, more: tuple, stop):
        """`fn` on the items in the workers, `size` at a time; what came back,
        and whether all were done before `stop` said the time was up."""
        c = self.cores
        batch = c._next()
        news = threading.Event()

        def told(_r) -> None:
            news.set()

        waiting = [
            c.pool.apply_async(
                fn,
                ((self.key, self.path, items[i : i + size], batch, *more),),
                callback=told,
                error_callback=told,
            )
            for i in range(0, len(items), size)
        ]
        hard = getattr(stop, "hard", None)
        got: dict = {}
        left = halted = False
        halted_at = 0.0
        try:
            while waiting:
                done = [r for r in waiting if r.ready()]
                for r in done:
                    waiting.remove(r)
                    got.update(r.get())  # a worker's error is raised here
                if waiting and stop is not None and not halted:
                    if hard is not None and hard():  # inside a pair: stop them
                        c.halt.value = c.skip.value = batch
                        left = halted = True
                        halted_at = time.monotonic()
                    elif not left and got and done and stop():
                        c.skip.value = batch  # between pairs: leave the rest
                        left = True
                if waiting and halted and time.monotonic() - halted_at > GRACE:
                    break  # Week 20: on without the pairs still running
                if waiting and not done:
                    news.wait(POLL)
                    news.clear()
        except BaseException:
            c.halt.value = c.skip.value = batch
            raise
        return got, not left and len(got) == len(items)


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
