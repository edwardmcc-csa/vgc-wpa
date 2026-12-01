"""Week 19, Task 10 (the PO, 26 Nov: "Concur"; 30 Nov: "Do 2, 3, then task
10"): the data for a network that ranks the plays first.

In a game the bot values its plays in an order (`advise.rank_within`: those
that knock a foe out before it moves, then the likeliest), first against
their likeliest replies, then its finalists against every reply; when the
clock stops it, the plays not reached are never valued. A network is to put
the plays that come out best first. Its data: positions from the bot's own
games (the pilot's and the local runs'), each valued with no clock (`label`),
kept with where each play stood in the search's order. `measure` says how
often that order's first few hold the play valued best, the mark any network
has to beat before it is used.

    python -m wpa.rankdata gather --logs reports/pilot_regmc/logs --hours 8
    python -m wpa.rankdata measure
"""

from __future__ import annotations

import json
import random
import time
from collections.abc import Callable, Iterable, Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

PLAYERS = ("chasemunk", "wpabot")  # the bot's names: the ladder's, the runs'
OUT = Path("reports/rank_data/plays.jsonl")
MOST = 900.0  # seconds a position may take; one that takes longer is left out
KS = (1, 3, 5, 12, 22)


@dataclass(frozen=True)
class Position:
    """A turn of the player's to value: the game's log `source`, its turn,
    the player's side and the sheet positions of the four it brought."""

    source: str
    turn: int
    role: str
    four: frozenset = field(default_factory=frozenset)


def role_of(log: str, names: Sequence[str] = PLAYERS) -> str | None:
    """The side of the player whose name is (or begins with) one of `names`."""
    for x in log.split("\n"):
        if x.startswith("|player|p"):
            parts = x.split("|")
            if len(parts) > 3 and any(parts[3].startswith(n) for n in names):
                return parts[2]
    return None


def as_seen(log: str, role: str) -> str:
    """The log as the player saw it: the opponent's open sheet cut to what the
    bot sees on the ladder, species, gender and level (the local runs' logs
    keep both sheets whole)."""
    other = "p2" if role == "p1" else "p1"
    head = f"|showteam|{other}|"
    out = []
    for x in log.split("\n"):
        if x.startswith(head):
            mons = []
            for e in x[len(head) :].split("]"):
                f = e.split("|")
                if len(f) >= 11:
                    f = [f[0], *[""] * 6, f[7], "", "", f[10], *[""] * (len(f) - 11)]
                mons.append("|".join(f))
            x = head + "]".join(mons)
        out.append(x)
    return "\n".join(out)


def _four(log: str, role: str) -> frozenset:
    sheet = next(
        (x for x in log.split("\n") if x.startswith(f"|showteam|{role}|")), None
    )
    if sheet is None:
        return frozenset()
    six = [e.split("|")[0] for e in sheet[len(f"|showteam|{role}|") :].split("]")]
    came = {
        x.split("|")[3].split(",")[0].split("-Mega")[0]
        for x in log.split("\n")
        if x.startswith((f"|switch|{role}", f"|drag|{role}"))
    }
    return frozenset(i for i, n in enumerate(six) if n in came)


def positions(
    log: str, names: Sequence[str] = PLAYERS, source: str = ""
) -> list[Position]:
    """Each turn of the player's in a game (`|turn|` lines), with its four."""
    role = role_of(log, names)
    if role is None:
        return []
    four = _four(log, role)
    turns = sum(1 for x in log.split("\n") if x.startswith("|turn|"))
    return [Position(source, t, role, four) for t in range(1, turns + 1)]


def _play(j) -> list[dict]:
    return [asdict(a) for a in j]


def _tag(source: str, fmt: str) -> str:
    """The battle's tag, from the log's file name where it has one (the
    pilot's), else from the game's number (the local runs')."""
    import re

    name = Path(source).name
    m = re.search(r"(gen9[a-z0-9]+-\d+)", name)
    if m:
        return m.group(1)
    digits = re.sub(r"\D", "", Path(source).stem)
    return f"gen9championsvgc2026{fmt}-{int(digits or 0)}"


def label(
    pos: Position, log: str, tools, fmt: str = "regmc", most: float = MOST
) -> dict | None:
    """Every play of the position valued as the bot values them, with no
    clock but `most` seconds (None when it took longer): in the search's
    order, each with its chance among players' choices, its value against
    their likeliest replies (`screen`; None when every play went against
    every reply) and against every reply (`full`; the finalists'), and which
    is best."""
    from wpa import advise as AD
    from wpa.bot import Deadline, _Stop

    cut = as_seen(AD.up_to_turn(log, pos.turn), pos.role)
    tag = _tag(pos.source, fmt)
    start = time.monotonic()
    stop = _Stop(Deadline(most), lambda: True)
    adv = AD.advise(tag, cut, fmt, tools, pos.role, set(pos.four), stop=stop)
    s = adv.search
    if s is None or s.stopped or not s.order:
        return None
    chance = {j: p for j, _v, p in s.ranked}
    full = {j: v for j, v, _p in s.ranked[: s.full]}
    plays = [
        {
            "play": _play(j),
            "chance": chance.get(j, 0.0),
            "screen": s.first.get(j),
            "full": full.get(j),
        }
        for j in s.order
    ]
    best = s.order.index(s.ranked[0][0])
    return {"plays": plays, "best": best, "seconds": round(time.monotonic() - start, 1)}


def _done(out: Path) -> set[tuple[str, int, str]]:
    seen: set[tuple[str, int, str]] = set()
    if out.exists():
        for line in out.read_text(encoding="utf-8").splitlines():
            if line.strip():
                r = json.loads(line)
                seen.add((r["source"], r["turn"], r["role"]))
    return seen


def gather(
    folders: Iterable[Path],
    out: Path,
    labeller: Callable[[Position, str], dict | None],
    most: int | None = None,
    hours: float | None = None,
    seed: int = 19,
    names: Sequence[str] = PLAYERS,
) -> int:
    """Positions from every game log in `folders`, in a shuffled order (so a
    stopped gathering is still a spread of games and turns), each valued by
    `labeller` and added to `out` as one JSON line; positions already there
    are skipped, so running it again carries on. Stops after `most` valued or
    `hours`. How many were added. Positions the labeller gives up on (None)
    are tried again next time."""
    logs: dict[str, Path] = {}
    for folder in folders:
        for f in sorted(Path(folder).rglob("*.log")):
            logs[f.as_posix()] = f
    todo: list[Position] = []
    for src, f in logs.items():
        log = f.read_text(encoding="utf-8").replace("\r", "")
        todo += positions(log, names, source=src)
    random.Random(seed).shuffle(todo)
    seen = _done(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    end = None if hours is None else time.monotonic() + hours * 3600
    added = 0
    texts: dict[str, str] = {}
    for pos in todo:
        if (pos.source, pos.turn, pos.role) in seen:
            continue
        if most is not None and added >= most:
            break
        if end is not None and time.monotonic() > end:
            break
        if pos.source not in texts:
            texts = {pos.source: logs[pos.source].read_text(encoding="utf-8")}
        row = labeller(pos, texts[pos.source].replace("\r", ""))
        if row is None:
            continue
        row = {
            "source": pos.source,
            "turn": pos.turn,
            "role": pos.role,
            "four": sorted(pos.four),
            **row,
        }
        with out.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row) + "\n")
        seen.add((pos.source, pos.turn, pos.role))
        added += 1
        print(
            f"  {added}: {Path(pos.source).name} turn {pos.turn}, "
            f"{len(row['plays'])} plays, {row.get('seconds', 0)} s",
            flush=True,
        )
    return added


def _value(p: dict) -> float:
    v = p["full"] if p["full"] is not None else p["screen"]
    return float("-inf") if v is None else v


def measure(rows: Sequence[dict], ks: Sequence[int] = KS) -> dict[str, Any]:
    """Where the play valued best fell in the search's order: the share of
    positions whose first k plays hold it, and what valuing only those would
    lose on average (the best's value less the best among them)."""
    within = {k: 0 for k in ks}
    lost = {k: 0.0 for k in ks}
    for r in rows:
        plays, best = r["plays"], r["best"]
        top = _value(plays[best])
        for k in ks:
            if best < k:
                within[k] += 1
            else:
                lost[k] += top - max(_value(p) for p in plays[:k])
    n = max(1, len(rows))
    return {
        "positions": len(rows),
        "best within": {k: within[k] / n for k in ks},
        "lost if only these": {k: lost[k] / n for k in ks},
        "plays": sum(len(r["plays"]) for r in rows) / n,
    }


def main(argv: Sequence[str] | None = None) -> None:  # pragma: no cover
    import argparse

    p = argparse.ArgumentParser(description="Task 10's data: plays valued, no clock.")
    sub = p.add_subparsers(dest="what", required=True)
    g = sub.add_parser("gather", help="value positions from game logs")
    g.add_argument("--logs", type=Path, nargs="+", required=True)
    g.add_argument("--out", type=Path, default=OUT)
    g.add_argument("--hours", type=float, default=None)
    g.add_argument("--most", type=int, default=None)
    g.add_argument("--cores", type=int, default=0)
    g.add_argument("--seconds", type=float, default=MOST)
    g.add_argument("--format", default="regmc")
    m = sub.add_parser("measure", help="today's order against the data")
    m.add_argument("--data", type=Path, default=OUT)
    a = p.parse_args(argv)
    if a.what == "measure":
        rows = [
            json.loads(x) for x in a.data.read_text(encoding="utf-8").splitlines() if x
        ]
        got = measure(rows)
        print(f"{got['positions']} positions, {got['plays']:.0f} plays each on average")
        for k in KS:
            print(
                f"  the best play among the search's first {k}: "
                f"{got['best within'][k]:.0%} of positions; valuing only those "
                f"would lose {got['lost if only these'][k]:.3f} on average"
            )
        return
    from wpa import matches as M

    tools = M._tools()
    if a.cores:
        tools = M.with_cores(tools, a.cores)

    def labeller(pos: Position, log: str) -> dict | None:
        return label(pos, log, tools, a.format, a.seconds)

    print(f"Valuing positions into {a.out} ...", flush=True)
    n = gather(a.logs, a.out, labeller, most=a.most, hours=a.hours)
    print(f"Added {n} positions to {a.out}")


if __name__ == "__main__":  # pragma: no cover
    main()


__all__ = ["Position", "as_seen", "gather", "label", "measure", "positions"]
