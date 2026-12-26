"""The bot against its twin: does a change make it win more? (issue 56, criterion 6)

Four things are under test: the new models, whole hidden sets (issue 81), the last
two counted to the end (issue 82) and rare boards left out (issue 90). In every game
both sides are the same bot, and each of the four is on for exactly one of them. So
every game says something about all four, and a win rate of 50% means "no difference".
The two sides swap teams for a second game, so neither gets the better ones.

    python -m wpa.twins play --hours 10     plays, goes on where the last night stopped
    python -m wpa.twins report              what is known so far

A round is eight runs in which each thing is on for the bot as often as for its twin,
and any two are together as often as apart. The next round holds the other eight."""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import statistics
import subprocess
import sys
import time
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import product
from pathlib import Path

SWITCHES = {
    "models": "The new models",
    "whole-sets": "Whole hidden sets",
    "duels": "Last two counted to the end",
    "skip-rare": "Rare boards left out",
}
MODELS = "models_md2"
OUT, LOGS = Path("reports/twins"), Path("battle_logs_bot/twins")
POOL = Path("reports/bot/pool_regmd.json")
CORES = 2  # for each side: two games at a time fill eight cores
SEED = 100  # each run draws other pairs of teams


@dataclass(frozen=True)
class Run:
    """One run of games: what the bot has on, and its twin the rest."""

    number: int
    ours: tuple[str, ...]
    theirs: tuple[str, ...]


def runs(switches: Sequence[str] = tuple(SWITCHES)) -> list[Run]:
    """All sixteen ways to share the four things out, the first eight a fair round
    of their own (an even number of things on), and the last eight another."""
    ways = [
        tuple(s for s, on in zip(switches, way) if on)
        for way in product((True, False), repeat=len(switches))
    ]
    ways.sort(key=lambda ours: len(ours) % 2)
    every = tuple(switches)
    return [
        Run(i, ours, tuple(s for s in every if s not in ours))
        for i, ours in enumerate(ways)
    ]


def plan(
    rounds: int, games: int, switches: Sequence[str] = tuple(SWITCHES)
) -> list[tuple[Run, int]]:
    """The runs of the first `rounds` rounds and how many games each has to reach."""
    every = runs(switches)
    if len(switches) < 3:
        return [(run, games * (r + 1)) for r in range(rounds) for run in every]
    half = len(every) // 2
    return [
        (run, games * (r // 2 + 1))
        for r in range(rounds)
        for run in every[half * (r % 2) : half * (r % 2 + 1)]
    ]


def _on(things: Sequence[str], models: str) -> list[str]:
    out: list[str] = []
    for s in things:
        out += ["--models", models] if s == "models" else [f"--{s}"]
    return out


def argv(
    run: Run,
    games: int,
    out: Path,
    logs: Path,
    models: str = MODELS,
    workers: int = 2,
    cores: int = CORES,
    pool: Path = POOL,
) -> list[str]:
    """What `wpa.matches` is asked for one run."""
    return [
        *("--vs", "twin", "--format", "regmd", "--pool", str(pool)),
        *("--games", str(games), "--seed", str(SEED + run.number)),
        *("--workers", str(workers), "--cores", str(cores)),
        *("--mega-four", "--lead-turns", "--out", str(out), "--logs", str(logs)),
        *_on(run.ours, models),
        "--theirs=" + " ".join(_on(run.theirs, models)),
    ]


@dataclass
class Count:
    """How the side that had a thing on did."""

    wins: int = 0
    games: int = 0


def _folders(
    out: Path,
    cores: int = CORES,
    switches: Sequence[str] = tuple(SWITCHES),
    models: str = MODELS,
) -> list[tuple[Run, Path]]:
    from wpa.matches import parser, run_name

    got = []
    for run in runs(switches):
        a = parser().parse_args(argv(run, 0, out, LOGS, cores=cores, models=models))
        got.append((run, Path(out) / run_name(a)))
    return got


def count(
    out: Path,
    cores: int = CORES,
    switches: Sequence[str] = tuple(SWITCHES),
    models: str = MODELS,
) -> dict[str, Count]:
    """For each thing, the games won by the side that had it on. A side that runs
    out of time has lost; a game without a result isn't counted."""
    from wpa.matches import rows_of

    got = {s: Count() for s in switches}
    for run, folder in _folders(out, cores, switches, models):
        for row in rows_of(folder):
            if row.get("crashed") or row.get("won") is None:
                continue
            for s, c in got.items():
                c.games += 1
                c.wins += bool(row["won"]) == (s in run.ours)
    return got


def _says(lo: float, hi: float) -> str:
    if lo > 0.5:
        return "wins more"
    return "wins less" if hi < 0.5 else "not told apart"


@dataclass
class Side:
    """What one side had on, and its choices in a run's games."""

    on: tuple[str, ...]
    choices: list[dict]


def _sides(folder: Path, run: Run) -> list[Side]:
    """The bot's choices, and its twin's (`wpa.matches` keeps them apart)."""
    out = []
    for name, on in (("part-*.jsonl", run.ours), ("opp-part-*.jsonl", run.theirs)):
        got: list[dict] = []
        for path in sorted(Path(folder).glob(name)):
            for x in path.read_text(encoding="utf-8").splitlines():
                got += json.loads(x)["decisions"] if x.strip() else []
        out.append(Side(on, got))
    return out


def ladder_pool(games, limit: int = 200, seed: int = SEED) -> list[dict]:
    """Keep distinct observed sheets, not just common species combinations."""
    from wpa.team_pool import sides

    unique: dict[str, dict] = {}
    counts: Counter[str] = Counter()
    for _tag, log in games:
        for side in sides(log):
            unique.setdefault(side["packed"], side)
            counts[side["packed"]] += 1
    if len(unique) <= limit:
        return list(unique.values())
    # Include popular and uncommon sheets, avoiding quadratic pairings over
    # a full corpus of tens of thousands of distinct sets.
    rng = random.Random(seed)
    by_freq = sorted(unique, key=lambda p: (-counts[p], p))
    common = by_freq[: limit // 2]
    rare = rng.sample(by_freq[limit // 2 :], limit - len(common))
    return [dict(unique[p], count=counts[p]) for p in [*common, *rare]]


def seat_counts(rows: Sequence[dict]) -> dict[str, tuple[int, int]]:
    """Challenger wins and games by its actual seat."""
    counts = {"p1": (0, 0), "p2": (0, 0)}
    for row in rows:
        role = row.get("role")
        if role not in counts or row.get("crashed") or row.get("won") is None:
            continue
        wins, games = counts[role]
        counts[role] = wins + int(row["won"]), games + 1
    return counts


def eligible_game(row: dict, opponent: Sequence[dict], switch: str) -> bool | None:
    """True if either side recorded an eligible turn; unknown when incomplete."""
    own = [d for d in row.get("decisions", []) if "eligible" in d]
    other = [d for d in opponent if "eligible" in d]
    if any(switch in d["eligible"] for d in [*own, *other]):
        return True
    return False if own and other else None


def eligible_results(folders, switches):
    from wpa.matches import rows_of

    out = {s: Count() for s in switches}
    for run, folder in folders:
        opponent = {}
        for path in sorted(folder.glob("opp-part-*.jsonl")):
            for line in path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    row = json.loads(line)
                    opponent[row["k"]] = row["decisions"]
        for row in rows_of(folder):
            if row.get("crashed") or row.get("won") is None:
                continue
            for s, result in out.items():
                if eligible_game(row, opponent.get(row["k"], []), s) is True:
                    result.games += 1
                    result.wins += bool(row["won"]) == (s in run.ours)
    return out


def report(
    out: Path,
    cores: int = CORES,
    switches: Sequence[str] = tuple(SWITCHES),
    models: str = MODELS,
) -> str:
    """The table for the PO, and what went wrong on the way."""
    from wpa.matches import rows_of, wilson

    got = count(out, cores, switches, models)
    folders = _folders(out, cores, switches, models)
    rows = [row for _run, folder in folders for row in rows_of(folder)]
    if not rows:
        return "No games played yet."
    sides = [side for run, folder in folders for side in _sides(folder, run)]
    games = max(c.games for c in got.values())
    lines = [
        f"THE BOT AGAINST ITS TWIN: {games} game{'' if games == 1 else 's'}",
        "Each thing was on for exactly one side of every game. 50% means that it",
        "makes no difference.",
        "",
        f"{'':29}{'won with it on':>16}{'':8}{'could be':>12}",
    ]
    for s, c in got.items():
        lo, hi = wilson(c.wins, c.games)
        rate = c.wins / c.games if c.games else 0.0
        span = f"{100 * lo:.0f}% to {100 * hi:.0f}%"
        lines.append(
            f"{SWITCHES[s]:29}{f'{c.wins} of {c.games}':>16}{rate:>7.0%} {span:>12}"
            f"   {_says(lo, hi)}"
        )
    lines += ["", "Eligible games (recorded opportunity, not proof of changed choice):"]
    for s, c in eligible_results(folders, switches).items():
        lines.append(
            f"  Eligible — {SWITCHES[s]}: {c.wins} wins in {c.games} eligible games"
        )
    seats = seat_counts(rows)
    wins, total = (sum(v[i] for v in seats.values()) for i in (0, 1))
    lines += ["", f"Challenger: {wins} wins of {total} games"]
    for role, (w, n) in seats.items():
        lines.append(f"  Challenger as {role}: {w} wins of {n}")
    p1 = seats["p1"][0] + seats["p2"][1] - seats["p2"][0]
    lines.append(f"  Protocol seat wins: p1 {p1}, p2 {total - p1}")
    lines.append(f"  Results without seat data: {games - total}")
    lo, hi = wilson(wins, total)
    if total >= 600 and (lo > 0.5 or hi < 0.5):
        lines.append(
            "Seat imbalance persists; investigate before interpreting results."
        )
    lines += ["", *_clock(sides, switches), ""]
    lost = sum(1 for row in rows if row.get("crashed"))
    if lost:
        lines.append(f"{lost} games with no result (left out).")
    late = sum(1 for row in rows if row.get("inactive"))
    if late:
        lines.append(f"{late} games lost on time (counted as lost).")
    choices = [d for side in sides for d in side.choices]
    swapped = sum(1 for d in choices if d.get("why"))
    if swapped:
        lines.append(f"{swapped} of {len(choices)} choices weren't the engine's own.")
    return "\n".join(lines).rstrip()


def _clock(
    sides: Sequence[Side], switches: Sequence[str] = tuple(SWITCHES)
) -> list[str]:
    """What each thing does to the thinking time."""
    out = [
        f"{'Seconds a turn (middle value), and':38}{'with it':>10}{'without':>11}",
        "how many turns the clock cut short:",
    ]
    for s in switches:
        name = SWITCHES[s]
        cells = []
        for on in (True, False):
            turns = [
                d
                for side in sides
                if (s in side.on) == on
                for d in side.choices
                if d["kind"] == "turn"
            ]
            if not turns:
                cells.append("-")
                continue
            mid = statistics.median(d["seconds"] for d in turns)
            cut = sum(1 for d in turns if d.get("stopped")) / len(turns)
            cells.append(f"{mid:.0f}, {cut:.0%}")
        out.append(f"  {name:36}{cells[0]:>10}{cells[1]:>11}")
    return out


def play(a: argparse.Namespace) -> None:  # pragma: no cover - plays on a server
    from wpa.matches import done_games, parser, run_name

    end = time.monotonic() + 3600 * a.hours
    a.out.mkdir(parents=True, exist_ok=True)
    for run, games in plan(a.rounds, a.games, a.switches):
        args = argv(run, games, a.out, a.logs, a.models, a.workers, a.cores, a.pool)
        folder = a.out / run_name(parser().parse_args(args))
        if len(done_games(folder)) >= games:
            continue
        if time.monotonic() > end:
            print(f"{a.hours:g} hours are over. Click again to go on.")
            break
        ours, theirs = (", ".join(x) or "nothing" for x in (run.ours, run.theirs))
        now = time.strftime("%H:%M")
        print(f"\n=== {now} on for the bot: {ours}. For its twin: {theirs}.")
        done = subprocess.run([sys.executable, "-m", "wpa.matches", *args])
        if done.returncode:
            raise SystemExit("This run stopped with an error (see above).")
        if len(done_games(folder)) < games:
            raise SystemExit("This run ended before its games were played (see above).")
        text = report(a.out, a.cores, a.switches, a.models)
        (a.out / "summary.txt").write_text(text + "\n", encoding="utf-8")
        print("\n" + text)
    else:
        print("All rounds are played.")


def main(argv_: Sequence[str] | None = None) -> None:  # pragma: no cover
    p = argparse.ArgumentParser(description="The bot against its twin.")
    p.add_argument("what", choices=("play", "report", "ladder-pool"))
    p.add_argument("--rounds", type=int, default=8, help="8 runs each (default 8)")
    p.add_argument("--games", type=int, default=20, help="games a run, each round")
    p.add_argument("--hours", type=float, default=10, help="no new run after these")
    p.add_argument("--workers", type=int, default=2, help="games at the same time")
    p.add_argument("--cores", type=int, default=CORES, help="cores for each side")
    p.add_argument("--models", default=MODELS, help="the folder of the new models")
    p.add_argument("--pool", type=Path, default=POOL)
    p.add_argument("--out", type=Path, default=OUT)
    p.add_argument("--logs", type=Path, default=LOGS)
    p.add_argument(
        "--switches", nargs="+", choices=tuple(SWITCHES), default=list(SWITCHES)
    )
    p.add_argument("--pool-limit", type=int, default=200)
    p.add_argument("--ladder-logs", type=Path, default=Path("logs_md"))
    a = p.parse_args(argv_)
    if a.what == "ladder-pool":
        from wpa.team_pool import read_logs

        if a.pool == POOL or a.pool.exists():
            p.error("Use an unused --pool path for the raw ladder sheets.")
        if not 2 <= a.pool_limit <= 500:
            p.error("--pool-limit must be 2 to 500.")
        raw = ladder_pool(read_logs(a.ladder_logs), a.pool_limit)
        if not raw:
            p.error("No observed ladder sheets found.")
        a.pool.parent.mkdir(parents=True, exist_ok=True)
        a.pool.write_text(json.dumps(raw, indent=2), encoding="utf-8")
        print(
            f"Wrote {len(raw)} distinct observed sheets; "
            "prepare with matches --make-pool."
        )
        return
    if len(set(a.switches)) != len(a.switches):
        p.error("Switches must be unique.")
    if tuple(a.switches) != tuple(SWITCHES) and a.out == OUT:
        p.error("Use a new --out folder for a focused run.")
    if a.what == "play":
        if a.out != OUT and a.logs == LOGS:
            a.logs = a.out / "logs"
        if a.pool != POOL and a.out == OUT:
            p.error("Use a new --out directory for a different pool.")
        if not a.pool.is_file():
            p.error(f"Pool not found: {a.pool}")
        config = {
            "pool_sha256": hashlib.sha256(a.pool.read_bytes()).hexdigest(),
            "switches": a.switches,
            "models": a.models,
            "cores": a.cores,
        }
        stamp = a.out / "experiment.json"
        if stamp.exists() and json.loads(stamp.read_text(encoding="utf-8")) != config:
            p.error("Experiment settings have changed; use a new --out folder.")
        a.out.mkdir(parents=True, exist_ok=True)
        stamp.write_text(json.dumps(config, indent=2), encoding="utf-8")
    if a.what == "report":
        print(report(a.out, a.cores, a.switches, a.models))
    else:
        play(a)


if __name__ == "__main__":  # pragma: no cover
    main()
