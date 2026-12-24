"""Issue 14: team preview inside a best of three.

After game 1 both players know more than the sheets say: who led, who came, and
who won. This module learns from real sets how people change their four after a
win and after a loss, says what this opponent will probably lead and bring next,
and ranks your own ninety ways to bring four and lead two against that.

    python -m wpa.set_adapt build --logs FOLDER --splits SPLITS.json
    python -m wpa.set_adapt next GAME1.json [GAME2.json] --player NAME
    python -m wpa.set_adapt check --logs OTHER_FOLDER

What a four is worth against another comes from the duels between them
(`wpa.duels`), weighed by how much those decided real games. How good both parts
are is in docs/SET-ADAPT.md. The bot doesn't use this yet.
"""

from __future__ import annotations

import argparse
import json
import math
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from itertools import combinations
from pathlib import Path

import numpy as np

from wpa.team_sheets import Dex, SheetMon, sheets_from_log, to_id

Plan = tuple[tuple[int, int], tuple[int, int]]  # the leads, the two behind
PLANS: list[Plan] = [
    ((a, b), (c, d))
    for a, b in combinations(range(6), 2)
    for c, d in combinations([i for i in range(6) if i not in (a, b)], 2)
]
LEAD = np.array([[float(i in p[0]) for i in range(6)] for p in PLANS])
FOUR = np.array([[float(i in (*p[0], *p[1])) for i in range(6)] for p in PLANS])
SMOOTH = 20.0  # made-up sheets that hold a rare species' rates to the usual ones
# which four come, and then which two of those lead
OF_FOUR = (
    "came_rate",
    "place_1",
    "place_2",
    "place_3",
    "four_edge",
    "came_again_won",
    "came_again_lost",
    "against_their_four",
)
OF_LEAD = (
    "lead_rate",
    "lead_came_rate",
    "first_two",
    "lead_edge",
    "same_lead_won",
    "same_lead_lost",
    "led_again_won",
    "led_again_lost",
    "against_their_leads",
)
FEATURES = (*OF_FOUR, *OF_LEAD)
_FOURS = sorted({tuple(sorted((*lead, *back))) for lead, back in PLANS})
# each plan's four, and which plans share it
GROUP = np.array([_FOURS.index(tuple(sorted((*x, *y)))) for x, y in PLANS])
SAME = (GROUP[:, None] == np.arange(len(_FOURS))[None, :]).astype(float)
VALUE = ("lead_edge", "four_edge")
DEFAULT = Path("reports/set_adapt_regmd.json")


@dataclass(frozen=True)
class Before:
    """The set's game before, from this player's side."""

    leads: frozenset[int]
    four: frozenset[int]  # those that came out: four at most
    won: bool
    foe_leads: frozenset[int]
    foe_four: frozenset[int]


@dataclass(frozen=True)
class Example:
    """One player's team preview in one game, and what they did."""

    cluster: str
    game: int
    role: str
    six: tuple[SheetMon, ...]
    foes: tuple[SheetMon, ...]
    leads: frozenset[int]
    seen: frozenset[int]
    before: Before | None
    # edge[i][j]: how our Pokemon i does against their j alone, 0 to 1
    edge: np.ndarray = field(compare=False)
    won: bool | None = None
    foe_leads: frozenset[int] = frozenset()
    foe_seen: frozenset[int] = frozenset()
    names: tuple[str, str] = field(default=("", ""), compare=False, repr=False)


@dataclass
class Model:
    lead_rates: dict[str, float]
    bring_rates: dict[str, float]
    weights: dict[str, float]
    value: dict[str, float]
    sides: int = 0


def _logit(p: float) -> float:
    p = min(max(p, 1e-3), 1 - 1e-3)
    return math.log(p / (1 - p))


def _mask(xs: Iterable[int]) -> np.ndarray:
    return np.array([float(i in set(xs)) for i in range(6)])


def _four_edges(edge: np.ndarray, ours: np.ndarray, theirs: np.ndarray) -> np.ndarray:
    """For each of our groups and each of theirs (rows of 0 and 1): how well
    ours answers theirs, less how well theirs answers ours. For each Pokemon
    the best one against it counts."""
    best = np.array([np.where(o[:, None] > 0, edge, 0).max(axis=0) for o in ours])
    worst = np.array(
        [np.where(t[None, :] > 0, 1 - edge, 0).max(axis=1) for t in theirs]
    )
    a = best @ theirs.T / np.maximum(1, theirs.sum(axis=1))
    b = (worst @ ours.T / np.maximum(1, ours.sum(axis=1))).T
    return a - b


def _lead_edges(edge: np.ndarray, ours: np.ndarray, theirs: np.ndarray) -> np.ndarray:
    n = np.maximum(1, ours.sum(axis=1))[:, None] * np.maximum(1, theirs.sum(axis=1))
    return ours @ (edge - 0.5) @ theirs.T / n


def _features(m: Model, x: Example) -> np.ndarray:
    lead = np.array([_logit(m.lead_rates.get(s.species, 1 / 3)) for s in x.six])
    came = np.array([_logit(m.bring_rates.get(s.species, 2 / 3)) for s in x.six])
    everyone = np.ones((1, 6))
    out: dict[str, np.ndarray] = {k: np.zeros(len(PLANS)) for k in FEATURES}
    out["lead_rate"] = LEAD @ lead
    out["lead_came_rate"] = LEAD @ came
    out["came_rate"] = FOUR @ came
    for k in range(3):  # people put their usual ones first on the sheet
        out[f"place_{k + 1}"] = FOUR[:, k]
    out["first_two"] = LEAD[:, :2].sum(axis=1)
    out["lead_edge"] = _lead_edges(x.edge, LEAD, everyone)[:, 0]
    out["four_edge"] = _four_edges(x.edge, FOUR, everyone)[:, 0]
    b = x.before
    if b is not None:
        how = "won" if b.won else "lost"
        again = LEAD @ _mask(b.leads)
        out[f"same_lead_{how}"] = (again == 2).astype(float)
        out[f"led_again_{how}"] = again
        out[f"came_again_{how}"] = FOUR @ _mask(b.four)
        out["against_their_leads"] = _lead_edges(
            x.edge, LEAD, _mask(b.foe_leads)[None]
        )[:, 0]
        out["against_their_four"] = _four_edges(x.edge, FOUR, _mask(b.foe_four)[None])[
            :, 0
        ]
    return np.stack([out[k] for k in FEATURES], axis=1)


def _fits(x: Example) -> np.ndarray:
    """Which of the ninety plans the game allows: those leads, and a four that
    holds everyone who came out."""
    lead = LEAD @ _mask(x.leads) == 2
    return lead & (FOUR @ _mask(x.seen) == len(x.seen))


def _two_steps(X: np.ndarray, w: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """For each preview (rows of 90 plans x features): each plan's chance, and
    its chance of these leads once the four are chosen."""
    n = len(OF_FOUR)
    lead = X[..., n:] @ w[n:]
    lead = np.exp(lead - lead.max(axis=-1, keepdims=True))
    within = lead / ((lead @ SAME)[..., GROUP])
    four = X[..., :n] @ w[:n]
    four = np.exp(four - four.max(axis=-1, keepdims=True))
    # the same number for all six plans of a four, so a sixth of the sum
    return 6 * four * within / four.sum(axis=-1, keepdims=True), within


def chances(m: Model, x: Example) -> np.ndarray:
    """The chance of each of `PLANS` for this player."""
    w = np.array([m.weights.get(k, 0.0) for k in FEATURES])
    return _two_steps(_features(m, x), w)[0]


def leads(p: np.ndarray) -> dict[frozenset[int], float]:
    out: dict[frozenset[int], float] = defaultdict(float)
    for (lead, _back), v in zip(PLANS, p):
        out[frozenset(lead)] += float(v)
    return dict(out)


def fours(p: np.ndarray) -> dict[frozenset[int], float]:
    out: dict[frozenset[int], float] = defaultdict(float)
    for (lead, back), v in zip(PLANS, p):
        out[frozenset((*lead, *back))] += float(v)
    return dict(out)


def _usable(x: Example) -> bool:
    return len(x.six) == 6 and len(x.leads) == 2 and x.leads <= x.seen <= set(range(6))


def fit(
    data: Sequence[Example], ridge: float = 1.0, use: Sequence[str] = FEATURES
) -> Model:
    """Species rates, then the weights that make what people did likeliest. When
    not all four came out, every four that fits counts (nothing is guessed)."""
    from scipy.optimize import minimize

    data = [x for x in data if _usable(x)]
    led: dict[str, list[float]] = defaultdict(lambda: [0.0, 0.0])
    came: dict[str, list[float]] = defaultdict(lambda: [0.0, 0.0])
    for x in data:
        for i, s in enumerate(x.six):
            led[s.species][0] += i in x.leads
            led[s.species][1] += 1
            if len(x.seen) == 4:
                came[s.species][0] += i in x.seen
                came[s.species][1] += 1
    m = Model(
        {s: (a + SMOOTH / 3) / (n + SMOOTH) for s, (a, n) in led.items()},
        {s: (a + SMOOTH * 2 / 3) / (n + SMOOTH) for s, (a, n) in came.items()},
        {},
        {},
        len(data),
    )
    X = np.stack([_features(m, x) for x in data])
    keep = np.array([float(k in use) for k in FEATURES])
    X = X * keep
    ok = np.stack([_fits(x) for x in data])

    n = len(OF_FOUR)

    def loss(w: np.ndarray) -> tuple[float, np.ndarray]:
        p, within = _two_steps(X, w)
        there = (p * ok).sum(axis=1) + 1e-300
        value = float(-np.log(there).sum() + ridge / 2 * w @ w)
        held = p * ok / there[:, None]  # each plan's chance given what was seen
        grad = np.empty(len(w))
        grad[:n] = np.einsum("np,npf->f", p - held, X[..., :n])
        # the leads against the usual ones of the same four
        mean = np.einsum("np,npf,pg->ngf", within, X[..., n:], SAME)[:, GROUP]
        grad[n:] = np.einsum("np,npf->f", held, mean - X[..., n:])
        return value, grad + ridge * w

    got = minimize(loss, np.zeros(len(FEATURES)), jac=True, method="L-BFGS-B")
    m.weights = {k: float(v) for k, v, u in zip(FEATURES, got.x, keep) if u}
    m.value = _fit_value(data)
    return m


def _played(x: Example) -> np.ndarray:
    """The edges between the two fours as they were played."""
    return np.array(
        [
            _lead_edges(x.edge, _mask(x.leads)[None], _mask(x.foe_leads)[None])[0, 0],
            _four_edges(x.edge, _mask(x.seen)[None], _mask(x.foe_seen)[None])[0, 0],
        ]
    )


def _fit_value(data: Sequence[Example], ridge: float = 1.0) -> dict[str, float]:
    """How much the edges between the fours decided the games: a logistic model
    with no constant, so that both sides' chances add up to one."""
    rows = [x for x in data if x.role == "p1" and x.won is not None and x.foe_leads]
    if not rows:
        return dict.fromkeys(VALUE, 0.0)
    X = np.stack([_played(x) for x in rows])
    y = np.array([float(bool(x.won)) for x in rows])
    w = np.zeros(len(VALUE))
    for _ in range(50):
        p = 1 / (1 + np.exp(-X @ w))
        h = (X * (p * (1 - p))[:, None]).T @ X + ridge * np.eye(len(w))
        w -= np.linalg.solve(h, X.T @ (p - y) + ridge * w)
    return {k: float(v) for k, v in zip(VALUE, w)}


@dataclass(frozen=True)
class Pick:
    lead: tuple[int, int]
    back: tuple[int, int]
    chance: float  # of winning, over what they may bring
    low: float  # the chance in the worse cases: one in ten is worse than this


def values(m: Model, edge: np.ndarray) -> np.ndarray:
    """Our win chance for each of our plans (rows) against each of theirs."""
    z = m.value.get("lead_edge", 0.0) * _lead_edges(edge, LEAD, LEAD)
    z = z + m.value.get("four_edge", 0.0) * _four_edges(edge, FOUR, FOUR)
    return 1 / (1 + np.exp(-z))


def best_plans(m: Model, edge: np.ndarray, theirs: np.ndarray) -> list[Pick]:
    """Our ninety plans, best first, against the chances of theirs."""
    v = values(m, edge)
    mean = v @ theirs
    out = []
    for k, (lead, back) in enumerate(PLANS):
        order = np.argsort(v[k])
        at = int(np.searchsorted(np.cumsum(theirs[order]), 0.1))
        out.append(
            Pick(
                lead, back, float(mean[k]), float(v[k][order[min(at, len(order) - 1)]])
            )
        )
    return sorted(out, key=lambda p: (-p.chance, -p.low, p.lead, p.back))


# --------------------------------------------------------------------------
# Games
# --------------------------------------------------------------------------

Edges = Callable[[str, str, Mapping[str, Sequence[SheetMon]], str], np.ndarray]


def examples(logs: Iterable[tuple[str, str]], edges: Edges) -> list[Example]:
    """Both previews of each game (tag, log), with the game before it in the same
    set when that one is there. Players are followed by name, which the examples
    keep only to tell opponents met before; nothing saved has them."""
    from wpa.bring import brought_from_log, leads_from_log, players
    from wpa.features import unit_of

    sets: dict[str, dict[int, tuple[str, str]]] = defaultdict(dict)
    for tag, log in logs:
        unit, n = unit_of(tag, log)
        sets[unit][n] = (tag, log)
    out = []
    for unit, games in sorted(sets.items()):
        last: dict[str, Before] = {}
        at = 0
        for n in sorted(games):
            tag, log = games[n]
            if n != at + 1:
                last = {}  # the game before is missing
            at = n
            sheets, names = sheets_from_log(log), players(log)
            led, came = leads_from_log(log), brought_from_log(log)
            if set(sheets) != {"p1", "p2"} or any(len(s) != 6 for s in sheets.values()):
                last = {}
                continue
            win = next(
                (x.split("|")[2] for x in log.split("\n") if x.startswith("|win|")), ""
            )
            now = {}
            for role, other in (("p1", "p2"), ("p2", "p1")):
                name = to_id(names.get(role, role))
                won = to_id(win) == name if win else None
                mine = frozenset(led.get(role, ())), frozenset(came.get(role, ()))
                foe = frozenset(led.get(other, ())), frozenset(came.get(other, ()))
                out.append(
                    Example(
                        unit,
                        n,
                        role,
                        tuple(sheets[role]),
                        tuple(sheets[other]),
                        *mine,
                        last.get(name),
                        edges(tag, log, sheets, role),
                        won,
                        *foe,
                        (name, to_id(names.get(other, other))),
                    )
                )
                if won is not None and len(mine[0]) == 2 and len(foe[0]) == 2:
                    now[name] = Before(*mine, won, *foe)
            last = now
    return out


def edges_from(dex: Dex, calc, usage_for) -> Edges:
    """Every duel between two full teams, as both sheets show them (`wpa.duels`)."""
    from wpa.duels import fighters, table

    fresh = {"hp_fraction": 1.0, "fainted": False, "active": False}
    kept: dict[tuple, np.ndarray] = {}

    def of(tag, log, sheets, role) -> np.ndarray:
        other = "p2" if role == "p1" else "p1"
        key = (tuple(sheets[role]), tuple(sheets[other]))
        if key not in kept:
            usage = usage_for(tag, log)
            a, b = (
                fighters([{**fresh, "item": m.item} for m in s], s, dex, usage)
                for s in key
            )
            duels = table(a, b, dex, calc)
            got = np.full((6, 6), 0.5)
            for (i, j), d in duels.items():
                got[i, j] = d.value
            kept[key], kept[key[::-1]] = got, 1 - got.T
        return kept[key]

    return of


def save(m: Model, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {
        "features": list(FEATURES),
        "lead_rates": m.lead_rates,
        "bring_rates": m.bring_rates,
        "weights": m.weights,
        "value": m.value,
        "sides": m.sides,
    }
    path.write_text(json.dumps(data), encoding="utf-8")


def load(path: Path) -> Model:
    d = json.loads(path.read_text(encoding="utf-8"))
    if d["features"] != list(FEATURES):
        raise ValueError("saved by another version: build it again")
    return Model(
        d["lead_rates"], d["bring_rates"], d["weights"], d["value"], d["sides"]
    )


# --------------------------------------------------------------------------
# How good it is
# --------------------------------------------------------------------------


def pooled(
    values: Sequence[float], clusters: Sequence[str], draws: int = 2000, seed: int = 14
) -> tuple[float, float, float]:
    """The mean with a 95% interval that draws whole best-of-three sets."""
    total: dict[str, list[float]] = defaultdict(lambda: [0.0, 0.0])
    for v, c in zip(values, clusters):
        total[c][0] += v
        total[c][1] += 1
    a = np.array(list(total.values()))
    pick = np.random.default_rng(seed).integers(0, len(a), (draws, len(a)))
    sums = a[pick].sum(axis=1)
    got = np.sort(sums[:, 0] / sums[:, 1])
    mean = float(a[:, 0].sum() / a[:, 1].sum())
    return mean, float(got[int(0.025 * draws)]), float(got[int(0.975 * draws) - 1])


def log_chance(p: np.ndarray, x: Example, what: str) -> float:
    """The log of the chance given to the leads (or, when all four came out, to
    the four) that this player chose."""
    if what == "leads":
        return math.log(max(leads(p)[x.leads], 1e-9))
    return math.log(max(fours(p)[x.seen], 1e-9))


def picks_score(m: Model, data: Sequence[Example]) -> list[tuple[str, float, bool]]:
    """For each preview played: (set, how much better than the average plan the
    one chosen was by this module, against what it expected of the other side,
    won). The other side's plan of that very game is never looked at."""
    by = {(x.cluster, x.game, x.role): x for x in data}
    out = []
    for x in data:
        foe = by.get((x.cluster, x.game, "p2" if x.role == "p1" else "p1"))
        if foe is None or x.won is None or not _usable(x):
            continue
        mean = values(m, x.edge) @ chances(m, foe)
        ok = _fits(x)
        out.append((x.cluster, float(mean[ok].mean() - mean.mean()), bool(x.won)))
    return out


def main(argv: Sequence[str] | None = None) -> None:  # pragma: no cover
    from wpa import replay as R
    from wpa.damage import Calc, for_format
    from wpa.durations import FORMAT_MODS, showdown_for
    from wpa.spreads import UsageStore
    from wpa.team_sheets import load_dex

    p = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    p.add_argument("what", choices=("build", "next", "check"))
    p.add_argument("games", nargs="*", help="next: the set's games so far, saved")
    p.add_argument("--player", default="", help="next: your Showdown name (or p1, p2)")
    p.add_argument("--logs", type=Path)
    p.add_argument("--splits", type=Path, help="learn from its training games only")
    p.add_argument("--model", type=Path, default=DEFAULT)
    p.add_argument("--format", default="regmd")
    p.add_argument("--usage", type=Path, default=Path("usage_stats"))
    p.add_argument("--showdown", type=Path, default=Path("pokemon-showdown"))
    a = p.parse_args(argv)
    dex = load_dex(showdown_for(a.format, a.showdown), FORMAT_MODS[a.format])
    store = UsageStore(a.usage)
    edges = edges_from(dex, for_format(Calc(), a.format), store.for_game)
    if a.what == "next":
        if not a.games or not a.player:
            p.error("next needs the set's saved games and --player")
        if not a.model.exists():
            raise SystemExit(f"no model at {a.model}: build it first")
        try:
            logs = [R.load(g) for g in a.games]
            print(next_game(load(a.model), logs, a.player, edges, dex))
        except (R.ReplayError, ValueError) as e:
            raise SystemExit(str(e)) from e
        return
    if a.logs is None or not a.logs.is_dir():
        p.error(f"{a.what} needs --logs with a folder of games")
    data = examples(read(a.logs, a.splits), edges)
    if a.what == "build":
        m = fit(data)
        save(m, a.model)
        print(f"{a.model}: learned from {m.sides} team previews")
        return
    print(report(load(a.model), data))


def read(folder: Path, splits: Path | None = None) -> list[tuple[str, str]]:
    """The games (tag, log) in a folder's `logs_*.jsonl` and `logs_*.json`. With
    `splits` (the split file) only its training games: the test split stays
    closed."""
    from collections import Counter

    from wpa.new_games import _records

    out = {r["id"]: r["log"] for r in _records(folder, Counter())}
    for path in sorted(folder.glob("logs_*.json")):
        for tag, (_when, log) in json.loads(path.read_text("utf-8")).items():
            out[tag] = log
    if splits is not None:
        where = json.loads(splits.read_text(encoding="utf-8"))["games"]
        out = {t: log for t, log in out.items() if where.get(t) == "train"}
    return sorted(out.items())


def _points(chance: float) -> str:
    """How far from even, in points."""
    return f"{round(100 * (chance - 0.5)):+d}"


def next_game(
    m: Model, logs: Sequence[tuple[str, str]], player: str, edges: Edges, dex: Dex
) -> str:
    """What the other player will probably bring next, and your best plans."""
    data = examples(logs, edges)
    last = max(x.game for x in data)
    me = to_id(player)
    now = [x for x in data if x.game == last]
    mine = next((x for x in now if me in (x.names[0], x.role)), None)
    foe = next((x for x in now if x is not mine), None)
    if mine is None or foe is None or mine.won is None:
        raise ValueError(f"{player} didn't finish a game in these files")

    def ahead(x: Example, other: Example) -> Example:
        b = Before(x.leads, x.seen, bool(x.won), other.leads, other.seen)
        return Example(
            x.cluster,
            x.game + 1,
            x.role,
            x.six,
            x.foes,
            frozenset(),
            frozenset(),
            b,
            x.edge,
        )

    theirs = chances(m, ahead(foe, mine))

    def names(six, xs) -> str:
        return " + ".join(
            dex.species.get(six[i].species, {}).get("name", six[i].species)
            for i in sorted(xs)
        )

    out = [f"Before game {last + 1}. They {'won' if foe.won else 'lost'} the last one."]
    out.append("\nThey will probably lead:")
    for lead, v in sorted(leads(theirs).items(), key=lambda kv: -kv[1])[:3]:
        out.append(f"  {v:4.0%}  {names(foe.six, lead)}")
    out.append("They will probably bring:")
    for i in sorted(range(6), key=lambda i: -float(theirs @ FOUR[:, i])):
        out.append(f"  {float(theirs @ FOUR[:, i]):4.0%}  {names(foe.six, [i])}")
    out.append("\nYour plans with the best matchups against that:")
    for pick in best_plans(m, mine.edge, theirs)[:3]:
        out.append(
            f"  lead {names(mine.six, pick.lead)}, "
            f"behind {names(mine.six, pick.back)} "
            f"(edge {_points(pick.chance)}, in the worse cases {_points(pick.low)})"
        )
    return "\n".join(out)


def report(m: Model, data: Sequence[Example]) -> str:
    out = []
    data = [x for x in data if _usable(x)]
    for name, some in (
        ("game 1", [x for x in data if x.before is None and x.game == 1]),
        ("after a win", [x for x in data if x.before and x.before.won]),
        ("after a loss", [x for x in data if x.before and not x.before.won]),
    ):
        if not some:
            continue
        ps = [chances(m, x) for x in some]
        for what, even in (("leads", 15), ("four", 15)):
            rows = [
                (log_chance(p, x, what), x.cluster)
                for p, x in zip(ps, some)
                if what == "leads" or len(x.seen) == 4
            ]
            if rows:
                v, lo, hi = pooled([r[0] for r in rows], [r[1] for r in rows])
                out.append(
                    f"{name}, {what}: {math.exp(v):.1%} ({math.exp(lo):.1%} to "
                    f"{math.exp(hi):.1%}) on what was chosen, {1 / even:.1%} by "
                    f"guessing, {len(rows)} previews"
                )
    return "\n".join(out)


if __name__ == "__main__":  # pragma: no cover
    main()
