"""How well the engine foresees the opponent's play (issues 81 and 84).

For every turn of held-out games, with the opponent's sheet hidden: could the
play they made be made at all as the engine sees it, how likely did the engine
call it, and was it on the short list of replies that the search looks at. It
values no positions, so it takes seconds a game:

    python -m wpa.reply_check --logs FOLDER --splits SPLITS.json --games 100
    python -m wpa.reply_check ... --whole-sets reports\\sets_regmd.json
    python -m wpa.reply_check ... --open-sheets   (their sheet known: the ceiling)

The test split stays closed: only validation games are read."""

from __future__ import annotations

import argparse
import json
import math
import random
import time
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Any

from wpa.choices import Action

FLOOR = 1e-3  # a play called less likely than this counts as this likely
DRAWS = 2000  # resamples of the games for a range


@dataclass(frozen=True)
class Seen:
    """What the engine made of the play they chose."""

    possible: bool  # the same moves or switches are among the plays it allows
    chance: float  # of exactly that play, targets and Mega Evolution included
    listed: bool  # exactly that play is on the search's short list


@dataclass(frozen=True)
class Row:
    tag: str
    turn: int
    role: str  # the player advised: the other one's play was guessed
    seen: Seen
    seconds: float


def matches(joint: Iterable[Any], taken: Mapping[int, Any]) -> int:
    """2 when `joint` is the play they made, 1 when only a target, the Mega
    Evolution or who came in is different, 0 when it is another play. What a
    Pokemon was told that nobody saw (it fainted first) can have been anything."""
    exact = True
    for a in joint:
        t = taken.get(a.user)
        if not isinstance(t, Action):
            continue
        if (a.kind, a.move) != (t.kind, t.move):
            return 0
        if a.kind == "switch" and a.switch_to != t.switch_to:
            return 0
        exact &= a.mega == t.mega and a.target == t.target
        exact &= t.switch_to is None or a.switch_to == t.switch_to
    return 2 if exact else 1


def look(
    full: Sequence[tuple[Any, float]],
    listed: Sequence[tuple[Any, float]],
    taken: Mapping[int, Any],
) -> Seen:
    """The play they made among all the plays allowed for (`full`) and the ones
    the search looks at (`listed`)."""
    how = [(matches(j, taken), p) for j, p in full]
    return Seen(
        any(m for m, _p in how),
        math.fsum(p for m, p in how if m == 2),
        any(matches(j, taken) == 2 for j, _p in listed),
    )


def log_chance(row: Row) -> float:
    return math.log(max(row.seen.chance, FLOOR))


def table(rows: Sequence[Row]) -> dict[str, float]:
    n = len(rows)
    secs = sorted(r.seconds for r in rows)
    return {
        "games": len({r.tag for r in rows}),
        "turns": n,
        "impossible": sum(not r.seen.possible for r in rows) / n,
        "at least 5%": sum(r.seen.chance >= 0.05 for r in rows) / n,
        "on the list": sum(r.seen.listed for r in rows) / n,
        "log chance": math.fsum(map(log_chance, rows)) / n,
        "seconds": math.fsum(secs) / n,
    }


def gain(a: Sequence[Row], b: Sequence[Row], value=log_chance) -> tuple:
    """How much higher `value` is a turn in `b` than in `a`, with its 95% range
    (whole games resampled)."""
    old = {(r.tag, r.turn, r.role): value(r) for r in a}
    by: dict[str, list[float]] = {}
    for r in b:
        key = (r.tag, r.turn, r.role)
        if key in old:
            by.setdefault(r.tag, []).append(value(r) - old[key])
    games = [(math.fsum(d), len(d)) for d in by.values()]
    rng = random.Random(0)
    means = []
    for _ in range(DRAWS):
        pick = rng.choices(games, k=len(games))
        means.append(math.fsum(s for s, _n in pick) / sum(n for _s, n in pick))
    means.sort()
    whole = math.fsum(s for s, _n in games) / sum(n for _s, n in games)
    return whole, means[int(0.025 * DRAWS)], means[int(0.975 * DRAWS)]


def as_ladder(tag: str) -> str:
    """A best-of-three game's tag as a ladder game's: its sheet is taken as
    hidden, so the ladder's statistics are the ones to guess from (the Bo3
    format's own file is not on every computer)."""
    fmt, _, rest = tag.partition("-")
    return f"{fmt.removesuffix('bo3')}-{rest}"


def held_out(logs: Path, splits: Path, fmt: str, most: int) -> list[tuple[str, str]]:
    """Validation games with open sheets (so both teams are known), the same
    ones each time for the same `most`."""
    split = json.loads(Path(splits).read_text(encoding="utf-8"))["games"]
    out = []
    paths = sorted(logs.glob("logs_*.json")) if logs.is_dir() else [logs]
    for path in paths:
        if fmt not in path.name:
            continue
        for tag, entry in json.loads(path.read_text(encoding="utf-8")).items():
            log = entry if isinstance(entry, str) else entry[-1]
            if split.get(tag) == "validation" and "|showteam|p2|" in log:
                out.append((as_ladder(tag), log))
    random.Random(81).shuffle(out)
    return out[:most]


def game_rows(tag: str, log: str, fmt: str, tools) -> list[Row]:  # pragma: no cover
    """Every turn of a game, from both players' sides."""
    from wpa import advise as AD
    from wpa import choices as C

    out = []
    own = AD._own(tools, fmt, log)
    plays = {(t.turn, t.role): t.taken for t in C.turns(log, own.dexes[fmt])}
    for turn in sorted({t for t, _r in plays}):
        cut = AD.up_to_turn(log, turn)
        for role, other in (("p1", "p2"), ("p2", "p1")):
            taken = plays.get((turn, other), {})
            if not any(isinstance(t, Action) for t in taken.values()):
                continue
            began = time.monotonic()
            _pt, _tv, _t, full, plain, _kept = AD._turn_mixes(
                tag, cut, fmt, own, role, None
            )
            seen = look(full[other], plain[other], taken)
            out.append(Row(tag, turn, role, seen, time.monotonic() - began))
    return out


def report(rows: Sequence[Row]) -> str:
    t = table(rows)
    return (
        f"{t['turns']} turns of {t['games']} games: impossible {t['impossible']:.1%}, "
        f"called at least 5% likely {t['at least 5%']:.1%}, on the list "
        f"{t['on the list']:.1%}, log chance {t['log chance']:.3f}, "
        f"{t['seconds']:.2f} s a turn"
    )


def load(path: Path) -> list[Row]:
    out = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        d = json.loads(line)
        out.append(Row(**{**d, "seen": Seen(**d["seen"])}))
    return out


def main(argv: Sequence[str] | None = None) -> None:  # pragma: no cover
    from wpa import matches as M
    from wpa.replay import ReplayError
    from wpa.set_inference import DEFAULT

    p = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    p.add_argument("--logs", type=Path, default=Path("battle_logs_md"))
    p.add_argument("--splits", type=Path, default=Path("splits.json"))
    p.add_argument("--format", default="regmd")
    p.add_argument("--games", type=int, default=100)
    p.add_argument("--out", type=Path, help="keep the rows, one a line")
    p.add_argument("--against", type=Path, help="rows kept earlier, to compare with")
    p.add_argument(
        "--whole-sets",
        nargs="?",
        type=Path,
        const=DEFAULT,
        default=None,
        metavar="FILE",
    )
    p.add_argument(
        "--open-sheets", action="store_true", help="their sheet known: the ceiling"
    )
    a = p.parse_args(argv)
    tools = M._tools()
    if a.open_sheets:
        tools = replace(tools, hidden=None)
    if a.whole_sets:
        from wpa.whole_sets import with_whole_sets

        tools = with_whole_sets(tools, a.whole_sets)
    rows: list[Row] = []
    for tag, log in held_out(a.logs, a.splits, a.format, a.games):
        try:
            rows += game_rows(tag, log, a.format, tools)
        except ReplayError as e:
            print(f"left out a game: {e}")
    print(report(rows))
    if a.out:
        a.out.write_text(
            "".join(json.dumps(asdict(r)) + "\n" for r in rows), encoding="utf-8"
        )
    if a.against:
        whole, lo, hi = gain(load(a.against), rows)
        print(f"log chance against {a.against}: {whole:+.3f} ({lo:+.3f} to {hi:+.3f})")


if __name__ == "__main__":  # pragma: no cover
    main()
