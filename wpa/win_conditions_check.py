"""Issue 11: does the reading of a board (`wpa.win_conditions`) say who wins?

    python -m wpa.win_conditions_check --train FOLDER --test OTHER_FOLDER

At each turn's start of real games with open sheets, three numbers seen from p1:
Pokemon left, hit points left, and the matchup edge (the share of our side that
theirs doesn't beat, less the share of theirs that ours doesn't beat). A small
logistic model of the winner is fitted on the first folder with and without the
edge, and both are scored on the second. The gain is the mean log loss without
it less that with it, so above zero means that it helps; its 95% interval draws
whole best-of-three sets.

And when one of a player's Pokemon falls, was it one that the reading said to
keep, and did they then win less than their Pokemon and hit points left say?
"""

from __future__ import annotations

import argparse
import math
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from wpa.team_sheets import Dex, sheets_from_log


@dataclass(frozen=True)
class Look:
    cluster: str
    turn: int
    men: float
    hp: float
    edge: float
    won: bool
    pairing: tuple = ()  # both teams, to tell matchups met before


@dataclass
class Result:
    without: float
    with_edge: float
    gain: tuple[float, float, float]
    weights: list[float]
    n: int
    clusters: int


def fit(X: np.ndarray, y: np.ndarray, ridge: float = 1.0) -> np.ndarray:
    """Logistic regression without a constant: the board seen from the other
    side must give the other chance."""
    w = np.zeros(X.shape[1])
    for _ in range(50):
        p = 1 / (1 + np.exp(-np.clip(X @ w, -30, 30)))
        grad = X.T @ (p - y) + ridge * w
        hess = (X * (p * (1 - p))[:, None]).T @ X + ridge * np.eye(len(w))
        step = np.linalg.solve(hess, grad)
        w -= step
        if np.abs(step).max() < 1e-9:
            break
    return w


def _inputs(looks: Sequence[Look], edge: bool) -> np.ndarray:
    """The three numbers, and each again by how far the game has come."""
    rows = []
    for x in looks:
        late = min(x.turn, 10) / 10
        row = [x.men, x.men * late, x.hp, x.hp * late]
        rows.append(row + [x.edge, x.edge * late] if edge else row)
    return np.array(rows, float)


def _losses(X: np.ndarray, y: np.ndarray, w: np.ndarray) -> np.ndarray:
    p = np.clip(1 / (1 + np.exp(-np.clip(X @ w, -30, 30))), 1e-6, 1 - 1e-6)
    return -(y * np.log(p) + (1 - y) * np.log(1 - p))


def _interval(
    values: Sequence[float], clusters: Sequence[str], draws: int = 2000, seed: int = 11
) -> tuple[float, float, float]:
    total: dict[str, list[float]] = defaultdict(lambda: [0.0, 0.0])
    for v, c in zip(values, clusters):
        total[c][0] += v
        total[c][1] += 1
    a = np.array(list(total.values()))
    pick = np.random.default_rng(seed).integers(0, len(a), (draws, len(a)))
    sums = a[pick].sum(axis=1)
    got = np.sort(sums[:, 0] / sums[:, 1])
    lo, hi = got[int(0.025 * draws)], got[int(0.975 * draws) - 1]
    return float(a[:, 0].sum() / a[:, 1].sum()), float(lo), float(hi)


def compare(train: Sequence[Look], test: Sequence[Look]) -> Result:
    y, z = (np.array([x.won for x in xs], float) for xs in (train, test))
    loss, last = {}, np.zeros(0)
    for edge in (False, True):
        last = fit(_inputs(train, edge), y)
        loss[edge] = _losses(_inputs(test, edge), z, last)
    names = [x.cluster for x in test]
    return Result(
        float(loss[False].mean()),
        float(loss[True].mean()),
        _interval(loss[False] - loss[True], names),
        [round(float(v), 3) for v in last],
        len(test),
        len(set(names)),
    )


def lost_pairs(
    falls: Iterable[tuple[str, bool, float, float]],
) -> dict[str, tuple[float, float, int, tuple[float, float]]]:
    """Of (set, was one to keep, expected win chance after it, won): for each
    kind, wins less expected, the expected chance, how many, and the interval."""
    kinds: dict[str, list] = {"keep": [], "other": []}
    for cluster, keep, expected, won in falls:
        kinds["keep" if keep else "other"].append((cluster, won - expected, expected))
    out = {}
    for k, rows in kinds.items():
        if rows:
            m, lo, hi = _interval([r[1] for r in rows], [r[0] for r in rows])
            mean = math.fsum(r[2] for r in rows) / len(rows)
            out[k] = (m, mean, len(rows), (lo, hi))
    return out


@dataclass
class Seen:
    looks: list[Look] = field(default_factory=list)
    # one of p1's or p2's Pokemon fell: (its side, was one to keep, the look
    # from p1 after it)
    falls: list[tuple[str, bool, Look]] = field(default_factory=list)


def see(games: Iterable[tuple[str, str]], dex: Dex, durations, calc, usage_for) -> Seen:
    from wpa.decisions import build_game
    from wpa.features import unit_of
    from wpa.win_conditions import chances, from_state

    out = Seen()
    for tag, log in games:
        sheets = sheets_from_log(log)
        if set(sheets) != {"p1", "p2"}:
            continue
        game = build_game(log, durations)
        states, joined = game.states["p1"], game.joined["p1"]
        if not states or states[-1]["outcome"] is None:
            continue
        won = bool(states[-1]["outcome"] > 0.5)
        usage, cluster = usage_for(tag, log), unit_of(tag, log)[0]
        teams = tuple(
            sorted(tuple(sorted(m.species for m in sheets[r])) for r in ("p1", "p2"))
        )
        before = None
        for k, s in enumerate(states):
            if s["moment"] != "turn_start":
                continue
            got = from_state(s, joined[k], "p1", sheets, dex, calc, usage)
            if got is None:
                continue

            def left(side: Sequence[Mapping]) -> tuple[float, float]:
                w = chances(side)
                hp = sum(v * (side[i]["hp_fraction"] or 1.0) for i, v in w.items())
                return sum(w.values()), hp

            (n1, h1), (n2, h2) = left(s["our_pokemon"]), left(s["opp_pokemon"])
            look = Look(
                cluster,
                s["turn"],
                n1 - n2,
                h1 - h2,
                got.theirs.risk - got.board.risk,
                won,
                teams,
            )
            out.looks.append(look)
            down = [
                {i for i, p in enumerate(side) if p["fainted"]}
                for side in (s["our_pokemon"], s["opp_pokemon"])
            ]
            if before is not None:
                was, keeps = before
                new = [down[0] - was[0], down[1] - was[1]]
                if len(new[0]) + len(new[1]) == 1:
                    side = 0 if new[0] else 1
                    (who,) = new[side]
                    out.falls.append((f"p{side + 1}", who in keeps[side], look))
            before = (down, (set(got.board.keep), set(got.theirs.keep)))
    return out


def apart(train: Seen, test: Seen) -> Seen:
    """The test games without those of a set that was learned from."""
    known = {x.cluster for x in train.looks}
    return Seen(
        [x for x in test.looks if x.cluster not in known],
        [f for f in test.falls if f[2].cluster not in known],
    )


def after_falls(train: Sequence[Look], seen: Seen):
    """`lost_pairs` with the win chance that Pokemon and hit points left give."""
    w = fit(_inputs(train, False), np.array([x.won for x in train], float))
    rows = []
    for side, keep, x in seen.falls:
        z = float((_inputs([x], False) @ w)[0])
        p = 1 / (1 + math.exp(-z))
        won = float(x.won)
        rows.append(
            (x.cluster, keep, p, won)
            if side == "p1"
            else (x.cluster, keep, 1 - p, 1 - won)
        )
    return lost_pairs(rows)


def report(train: Seen, test: Seen) -> str:
    r = compare(train.looks, test.looks)
    g, lo, hi = r.gain
    out = [
        f"{r.n} turns of {r.clusters} sets, fitted on {len(train.looks)} others",
        f"  log loss, Pokemon and hit points left: {r.without:.4f}",
        f"  log loss, with the matchup edge:       {r.with_edge:.4f}",
        f"  gain: {g:.4f} (95% interval {lo:.4f} to {hi:.4f})",
    ]
    known = {x.pairing for x in train.looks}
    parts = {
        "turn 1": [x for x in test.looks if x.turn == 1],
        "turns 2 to 4": [x for x in test.looks if 2 <= x.turn <= 4],
        "turn 5 and later": [x for x in test.looks if x.turn >= 5],
        "matchups never met": [x for x in test.looks if x.pairing not in known],
        "with Perish Trap about": [
            x for x in test.looks if _has(x, "politoed", "gengar")
        ],
        "with Regidrago about": [x for x in test.looks if _has(x, "regidrago")],
    }
    for name, some in parts.items():
        if len({x.cluster for x in some}) >= 20:
            q = compare(train.looks, some)
            out.append(
                f"  {name}: gain {q.gain[0]:.4f} ({q.gain[1]:.4f} to {q.gain[2]:.4f}), "
                f"{q.n} turns of {q.clusters} sets"
            )
    out.append("After one Pokemon falls, wins less what Pokemon and hit points say:")
    for k, (m, mean, n, (a, b)) in after_falls(train.looks, test).items():
        name = "one to keep" if k == "keep" else "another one"
        out.append(
            f"  {name}: {m:+.1%} ({a:+.1%} to {b:+.1%}), {n} times, from {mean:.0%}"
        )
    return "\n".join(out)


def _has(x: Look, *species: str) -> bool:
    return any(all(s in team for s in species) for team in x.pairing)


def main(argv: Sequence[str] | None = None) -> None:  # pragma: no cover
    from collections import Counter

    from wpa.damage import Calc, for_format
    from wpa.durations import FORMAT_MODS, load_all, showdown_for
    from wpa.new_games import _records
    from wpa.spreads import UsageStore
    from wpa.team_sheets import load_dex

    p = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    p.add_argument("--train", type=Path, required=True)
    p.add_argument("--test", type=Path, required=True)
    p.add_argument("--most", type=int, default=0, help="games from each folder at most")
    p.add_argument("--format", default="regmd")
    p.add_argument("--showdown", type=Path, default=Path("pokemon-showdown"))
    p.add_argument("--usage", type=Path, default=Path("usage_stats"))
    a = p.parse_args(argv)
    dex = load_dex(showdown_for(a.format, a.showdown), FORMAT_MODS[a.format])
    durations = load_all(a.showdown)[a.format]
    calc, store = for_format(Calc(), a.format), UsageStore(a.usage)
    seen = []
    for folder in (a.train, a.test):
        games = [(r["id"], r["log"]) for r in _records(folder, Counter())]
        games = games[: a.most] if a.most else games
        seen.append(see(games, dex, durations, calc, store.for_game))
        print(f"{folder}: {len(games)} games read", flush=True)
    print(report(seen[0], apart(*seen)))


if __name__ == "__main__":  # pragma: no cover
    main()
