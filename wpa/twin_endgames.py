"""Endings played out from real positions: does counting them win more? (issue 107)

With `--duels` the bot counts a one-against-one to the end (issue 82). Only one whole
game in eight gets there, so whole games hardly test it. Here every game starts there:

    python -m wpa.twin_endgames play --positions 200
    python -m wpa.twin_endgames report

A position is the first turn of a real ladder game with one Pokemon left on each side.
Only games that no model learned from are used (`--splits`, "validation"). From each
position the ending is played twice, once with the count on for either side, with the
same dice. The other side takes the win model's number for the boards after a turn, as
the bot does without the switch. A side that wins with the count in either seat has
gained from it; if the same side wins both times, the count made no difference.

What it leaves out: the engine's own turn rules play the turns (they agree with
Showdown on 98% of turns), both sheets are open, and only the first turn has the choice
model's habits: later turns weigh the plays by their worth alone."""

from __future__ import annotations

import argparse
import json
import math
import random
import time
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from pathlib import Path
from types import SimpleNamespace
from typing import Any

FMT = "regmd"
LOGS, SPLITS = Path("data_md2/logs"), Path("data_md2/splits.json")
OUT = Path("reports/twin_endgames.jsonl")
SEATS = ("p1", "p2")
TURNS = 30  # an ending longer than this has no result


def ending_turn(log: str) -> int | None:
    """First turn start with three distinct faints on each side."""
    gone: dict[str, set[str]] = {"p1": set(), "p2": set()}
    for line in log.splitlines():
        parts = line.split("|")
        if len(parts) < 3:
            continue
        if parts[1] == "faint" and parts[2][:2] in gone:
            gone[parts[2][:2]].add(parts[2][4:])
        if parts[1] == "turn" and all(len(x) == 3 for x in gone.values()):
            return int(parts[2])
    return None


def discover(
    games: Iterable[tuple[str, str]], splits: Mapping[str, str]
) -> Iterator[tuple[str, str, int]]:
    """The endings among `games`: the game's name, its log up to the turn, the turn.
    Only unseen games with both sheets shown."""
    from wpa import advise as AD
    from wpa import replay as RP

    for tag, log in games:
        if splits.get(tag) != "validation":
            continue
        turn = ending_turn(log)
        if turn is None or RP.format_for(tag, log) != FMT:
            continue
        if RP.has_sheets(log) and not RP.species_only(log):
            yield tag, AD.up_to_turn(log, turn), turn


def play(
    pt,
    four: Mapping[str, set[int] | None],
    plays: Callable[[Mapping, str], Sequence],
    strength: float,
    enabled: str,
    seed: int,
    first: Mapping[str, list] | None = None,
    most: int = 1500,
    seconds: float | None = None,
) -> tuple[str | None, int]:
    """One ending with the count on for `enabled`: who won (None: nobody within
    `TURNS`) and after how many turns. `first`: each side's plays on the first turn
    with how likely the choice model finds them."""
    from wpa import advise as AD
    from wpa import attribution as A
    from wpa import duel as D
    from wpa.ahead import ended, left

    rng = random.Random(seed)
    sides, field = pt.sides, pt.fld
    for n in range(TURNS):
        mixes: Mapping[str, list] = first if n == 0 and first else {}
        if not mixes:
            every = {r: plays(sides, r) for r in SEATS}
            if not all(every.values()):
                return None, n
            mixes = {r: [(a, 1 / len(js)) for a in js] for r, js in every.items()}
        now = SimpleNamespace(rv=pt.rv, sides=sides, fld=field, bw=pt.bw)
        chosen = {}
        for r in SEATS:
            tv = A.TurnValues(pt.rv, sides, field, pt.bw)
            if r == enabled:
                end = None if seconds is None else time.monotonic() + seconds
                stop = None if end is None else (lambda end=end: time.monotonic() > end)
                duel = D.counted(now, plays, four, mixes, most, stop)
                if duel is not None:
                    tv = D.turn_values(now, duel)
            other = "p2" if r == "p1" else "p1"
            replies = A.strong_mixes(tv, mixes, strength)[other]
            chosen[r] = AD.rank(tv.for_role(r), mixes[r], replies)[0][0]
        outcomes = pt.rv.resolve(sides, field, chosen)
        if not outcomes:
            return None, n
        got = rng.choices(outcomes, weights=[o.prob for o in outcomes])[0]
        sides, field = got.sides, got.field
        if got.winner is not None:
            return got.winner, n + 1
        if all(left(sides[r], four.get(r)) == 0 for r in SEATS):
            return None, n + 1
        final = ended(sides, four)
        if final is not None:
            return ("p1" if final else "p2"), n + 1
    return None, TURNS


def report(rows: Sequence[Mapping]) -> str:
    """How often the side with the count won. The pairs in which the same side won
    from both seats say "no difference"; each position counts once."""
    pairs: dict[tuple, dict[str, Any]] = {}
    for r in rows:
        pairs.setdefault((r["tag"], r["repeat"]), {})[r["enabled"]] = r["winner"]
    scores: dict[str, list[float]] = {}
    gained = lost = same = open_ = 0
    for (tag, _n), won in pairs.items():
        if set(won) != set(SEATS):
            continue
        if None in won.values():
            open_ += 1
            continue
        s = sum(won[r] == r for r in SEATS) / 2
        scores.setdefault(tag, []).append(s)
        gained, lost, same = gained + (s == 1), lost + (s == 0), same + (s == 0.5)
    if not scores:
        return "No endings played yet."
    means = [sum(x) / len(x) for x in scores.values()]
    n, mean = len(means), sum(means) / len(means)
    sd = math.sqrt(sum((m - mean) ** 2 for m in means) / max(1, n - 1))
    half = 1.96 * sd / math.sqrt(n)
    lo, hi = max(0.0, mean - half), min(1.0, mean + half)
    says = "wins more" if lo > 0.5 else "wins less" if hi < 0.5 else "not told apart"
    return "\n".join(
        [
            f"ENDINGS WITH AND WITHOUT THE COUNT: {n} real positions, "
            f"{2 * (gained + lost + same)} endings",
            f"The side that counted won {mean:.1%} (could be {lo:.1%} to {hi:.1%}): "
            f"{says}. 50% means that it makes no difference.",
            f"  won from both seats with the count: {gained}",
            f"  lost from both seats with the count: {lost}",
            f"  the same side won either way: {same}",
            f"  no result within {TURNS} turns (left out): {open_}",
        ]
    )


def _rows(path: Path) -> list[dict]:
    if not Path(path).exists():
        return []
    lines = Path(path).read_text(encoding="utf-8").splitlines()
    return [json.loads(x) for x in lines if x.strip()]


def run(a: argparse.Namespace) -> None:  # pragma: no cover - loads the models
    from dataclasses import replace

    from wpa import advise as AD
    from wpa import attribution as A
    from wpa import choices as C
    from wpa import matches as M
    from wpa.duel import one_each
    from wpa.team_pool import read_logs

    if a.models:
        M.check_models(a.models)
    splits = json.loads(a.splits.read_text(encoding="utf-8"))["games"]
    starts = list(discover(read_logs(a.logs), splits))
    random.Random(107).shuffle(starts)
    print(f"{len(starts)} endings in the games no model learned from.")
    tools = replace(M._tools(a.models), hidden=None).for_format(FMT)
    done = {(r["tag"], r["repeat"], r["enabled"]) for r in _rows(a.out)}
    a.out.parent.mkdir(parents=True, exist_ok=True)
    began = time.monotonic()
    for k, (tag, log, turn) in enumerate(starts[: a.positions]):
        if a.part and k % a.part[1] != a.part[0]:
            continue
        if a.hours and time.monotonic() - began > 3600 * a.hours:
            print(f"{a.hours:g} hours are over. Start it again to go on.")
            break
        todo = [
            (n, seat)
            for n in range(a.repeats)
            for seat in SEATS
            if (tag, n, seat) not in done
        ]
        if not todo:
            continue
        pt, _tv, _t, _full, plain, _k = AD._turn_mixes(tag, log, FMT, tools, "p1", None)
        four = A.brought_four({r: pt.brought.get(r, set()) for r in SEATS})
        if not one_each(pt.sides, four):
            continue

        def plays(sides, role, pt=pt, four=four):
            o = "p2" if role == "p1" else "p1"
            dex = tools.dexes[FMT]
            opts = C.options(
                sides[role], sides[o], pt.view[role], dex, four[role], pt.view[o]
            )
            return C.joint(opts)

        for n, seat in todo:
            winner, turns = play(
                pt,
                four,
                plays,
                tools.strength,
                seat,
                1000 * k + n,
                plain,
                seconds=a.seconds,
            )
            row = dict(tag=tag, turn=turn, repeat=n, enabled=seat, winner=winner)
            with a.out.open("a", encoding="utf-8") as f:
                f.write(json.dumps({**row, "turns": turns}) + "\n")
        print(f"{k + 1} of {min(a.positions, len(starts))} positions", flush=True)
    print(report(_rows(a.out)))


def main() -> None:  # pragma: no cover
    p = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    p.add_argument("what", choices=("play", "report"))
    p.add_argument("--logs", type=Path, default=LOGS, help="log shards (part-*.gz)")
    p.add_argument("--splits", type=Path, default=SPLITS)
    p.add_argument("--positions", type=int, default=200)
    p.add_argument("--repeats", type=int, default=2, help="with other dice")
    p.add_argument("--seconds", type=float, default=10.0, help="for one count")
    p.add_argument("--hours", type=float, default=0, help="stop after these")
    p.add_argument("--models", default=None, help="another folder of models")
    p.add_argument("--part", type=int, nargs=2, default=None, metavar=("I", "N"))
    p.add_argument("--out", type=Path, default=OUT)
    a = p.parse_args()
    if a.what == "report":
        print(report(_rows(a.out)))
    else:
        run(a)


if __name__ == "__main__":  # pragma: no cover
    main()
