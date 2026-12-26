"""Week 20, Task 5 (carried from Week 19's Task 10; the PO, 30 Nov: "Do 2, 3,
then task 10"): a ranker that puts the plays that come out best first.

When the clock stops the bot's search, the plays it has not reached are never
valued, and on Task 10's first 797 positions the search's order had the play
valued best among its first 12 only 68% of the time. The ranker learns, from
those positions (`wpa.rankdata`), which play comes out best: what each play
is (`play_features`), against which was best with no clock (`fit`). It is
measured on games it did not learn from (`cross`: each game in turn left
out), by where it puts the best play (`within`) and what valuing only its
first few would lose (`lost`), against the search's own order. It is used in
the search only if it clearly beats that order.

    python -m wpa.ranker features      (what each play is, for every position)
    python -m wpa.ranker measure       (trained, then measured on the others)
    python -m wpa.ranker fit           (trained on every position, for the bot)
"""

from __future__ import annotations

import json
import math
import random
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

DATA = Path("reports/rank_data/plays.jsonl")
FEATURES_OUT = Path("reports/rank_data/features.jsonl")
MODEL = Path("models_v4/regmc/ranker.pkl")  # the bot's (`--ranker`)
KS = (1, 3, 5, 12, 22)
FEATURES = (
    "log_chance",  # the choice model's chance of the play, as a log
    "chance_rank",  # its place among the position's plays by that chance, 0-1
    "ko",  # the chance it knocks a foe out before the foe moves (Task 7)
    "dmg",  # the foes' hit points it takes on average, as shares
    "protects",  # Protect and the like in it
    "switches",
    "mega",
    "status",  # status moves other than Protect
    "spread",  # moves that hit both foes
    "ally",  # moves aimed at our own side
    "ours",  # our Pokemon on the field
    "foes",  # theirs
    "turn",
    "guarded",  # the foes' likely damage to the Pokemon it Protects
    "left",  # the foes' likely damage to the Pokemon it switches out
    "threat",  # the most the foes likely take from one of ours this turn
    "faster",  # its attackers' share of the foes they outspeed
    "order_i",  # its place in the search's order (up to 40)
    "order_rank",  # that place, 0 first to 1 last
    "n",  # how many plays the position has
)
FOLDS = 5


def within(
    rows: Sequence[dict], order: Callable[[dict], Sequence[int]], ks: Sequence[int] = KS
) -> dict[int, float]:
    """The share of positions whose best play (`row["best"]`, valued against
    every reply) is among the first k of `order` (the plays' indexes)."""
    hit = {k: 0 for k in ks}
    for r in rows:
        place = list(order(r)).index(r["best"])
        for k in ks:
            hit[k] += place < k
    n = max(1, len(rows))
    return {k: hit[k] / n for k in ks}


def lost(
    rows: Sequence[dict], order: Callable[[dict], Sequence[int]], ks: Sequence[int] = KS
) -> dict[int, float]:
    """What valuing only the first k of `order` would lose on average: the
    best play's value less the best among those (as `rankdata.measure`)."""
    from wpa.rankdata import _value as val

    out = {k: 0.0 for k in ks}
    for r in rows:
        o = list(order(r))
        top = val(r["plays"][r["best"]])
        for k in ks:
            out[k] += top - max(val(r["plays"][i]) for i in o[:k])
    n = max(1, len(rows))
    return {k: out[k] / n for k in ks}


def _joint(play: list[dict]):
    from wpa.choices import Action

    def tup(x: Any) -> Any:
        return tuple(x) if isinstance(x, list) else x

    return tuple(Action(**{k: tup(v) for k, v in a.items()}) for a in play)


def _dealt(rv, w, q: str, a) -> dict[tuple, float]:
    """The shares of each target's full hit points an action takes, on
    average, no more than it has left."""
    from wpa.resolver import RETURNS

    if a.kind != "move" or not a.move or a.move in RETURNS:
        return {}
    m = rv.move(a.move)
    if m.get("category") in (None, "Status"):
        return {}
    out: dict[tuple, float] = {}
    tgts = rv._targets_all(w, q, a, m)
    for t in tgts:
        if t[0] == q:
            continue
        rolls = rv._rolls(w, q, a, m, t, len(tgts) > 1)
        full = rv.max_hp(*t) or 1
        have = w.sides[t[0]][t[1]]["hp_fraction"]
        mean = sum(p * d for p, d in rolls) / full
        out[t] = rv._accuracy(w, q, a, m, t) * min(have, mean)
    return out


def _threats(rv, w, other: str, theirs) -> dict[tuple, float]:
    """The share of each of our Pokemon's hit points the foes' plays take on
    average, by their chances (`theirs`, plays with chances), at most what
    it has left, as a share of what it has left."""
    got: dict[tuple, float] = {}
    seen: dict[tuple, dict] = {}
    tot = sum(p for _j, p in theirs) or 1.0
    for j, p in theirs:
        for a in j:
            key = (a.user, a.move, a.target, a.kind)
            if key not in seen:
                seen[key] = _dealt(rv, w, other, a)
            for t, d in seen[key].items():
                got[t] = got.get(t, 0.0) + p / tot * d
    out = {}
    for t, d in got.items():
        have = w.sides[t[0]][t[1]]["hp_fraction"] or 1.0
        out[t] = min(1.0, d / have)
    return out


def play_features(row: dict, log: str, tools, fmt: str = "regmc") -> list[dict] | None:
    """What each play of a position of Task 10's data is, in the row's order;
    None when the position cannot be rebuilt."""
    from wpa import advise as AD
    from wpa.rankdata import _tag, as_seen

    role = row["role"]
    other = "p2" if role == "p1" else "p1"
    cut = as_seen(AD.up_to_turn(log, row["turn"]), role)
    own = AD._own(tools, fmt, cut)
    pt, tv, _t, full, _p, _k = AD._turn_mixes(
        _tag(row["source"], fmt), cut, fmt, own, role, set(row["four"])
    )
    if not full.get(role):
        return None
    ko: dict = {}
    AD.knockouts_first(tv, role, full[role], full[other], lambda: False, scores=ko)
    joints = [_joint(p["play"]) for p in row["plays"]]
    return describe(pt, tv, full, role, joints, ko, row["turn"])


def describe(pt, tv, full, role: str, joints, ko, turn: int) -> list[dict]:
    """What each of `joints` is (in their order, the search's), on the turn
    the bot is advising (`advise._turn_mixes`'s), with each play's knock-out
    chance (`knockouts_first(scores=...)`)."""
    from wpa import advise as AD
    from wpa.decisions import PROTECT_MOVES

    other = "p2" if role == "p1" else "p1"
    rv = pt.rv
    worth = AD._damage_worth(rv) if hasattr(rv, "_rolls") else None
    w = AD._world(tv.sides, tv.fld)
    chance = dict(full[role])
    ranked = sorted(chance, key=lambda j: -chance[j])
    place = {j: i / max(1, len(ranked) - 1) for i, j in enumerate(ranked)}
    ours = sum(1 for x in w.sides[role] if x["active"] and not x["fainted"])
    foes = sum(1 for x in w.sides[other] if x["active"] and not x["fainted"])
    threat = _threats(rv, w, other, full[other]) if worth else {}
    them = [i for i, x in enumerate(w.sides[other]) if x["active"] and not x["fainted"]]
    room = bool(w.fld.trickroom)

    def faster(i: int) -> float:
        if not them or not hasattr(rv, "_speed"):
            return 0.0
        mine = rv._speed(w, role, i)
        quick = sum((rv._speed(w, other, k) < mine) != room for k in them)
        return quick / len(them)

    pace: dict = {}
    out = []
    last = max(1, len(joints) - 1)
    for i, j in enumerate(joints):
        moves = [rv.move(a.move) if a.kind == "move" and a.move else {} for a in j]
        out.append(
            {
                "log_chance": math.log(max(chance.get(j, 0.0), 1e-9)),
                "chance_rank": place.get(j, 1.0),
                "ko": ko.get(j, 0.0),
                "dmg": sum(worth(w, role, a) for a in j) if worth else 0.0,
                "protects": sum(a.move in PROTECT_MOVES for a in j),
                "switches": sum(a.kind == "switch" for a in j),
                "mega": float(any(a.mega for a in j)),
                "status": sum(
                    m.get("category") == "Status" and a.move not in PROTECT_MOVES
                    for a, m in zip(j, moves)
                ),
                "spread": sum(
                    m.get("target") in ("allAdjacentFoes", "allAdjacent") for m in moves
                ),
                "ally": sum(
                    isinstance(a.target, tuple) and a.target[0] == "ally" for a in j
                ),
                "ours": ours,
                "foes": foes,
                "turn": turn,
                "guarded": sum(
                    threat.get((role, a.user), 0.0)
                    for a in j
                    if a.move in PROTECT_MOVES
                ),
                "left": sum(
                    threat.get((role, a.user), 0.0) for a in j if a.kind == "switch"
                ),
                "threat": max(threat.values(), default=0.0),
                "faster": sum(
                    pace.setdefault(a.user, faster(a.user))
                    for a, m in zip(j, moves)
                    if m.get("category") in ("Physical", "Special")
                ),
                "order_i": min(i, 40),
                "order_rank": i / last,
                "n": len(joints),
            }
        )
    return out


def _matrix(rows: Sequence[dict]):
    import numpy as np

    return np.asarray(
        [[f[k] for k in FEATURES] for r in rows for f in r["features"]], dtype=float
    )


def fit(rows: Sequence[dict], seed: int = 20):
    """A gradient-boosted model of each play's chance of being the
    position's best, from its features. (Learning each play's value against
    the best instead did worse than the search's own order on Task 10's
    797 positions.)"""
    import numpy as np
    from sklearn.ensemble import HistGradientBoostingClassifier

    y = np.asarray([int(i == r["best"]) for r in rows for i in range(len(r["plays"]))])
    model = HistGradientBoostingClassifier(
        max_iter=200,
        learning_rate=0.05,
        max_leaf_nodes=15,
        min_samples_leaf=min(40, max(1, len(y) // 20)),
        random_state=seed,
    )
    return model.fit(_matrix(rows), y)


def ranked(model, row: dict) -> list[int]:
    """The row's plays (indexes), the ranker's best first; ties in the
    search's order."""
    score = model.predict_proba(_matrix([row]))[:, 1]
    return sorted(range(len(score)), key=lambda i: (-score[i], i))


def reorder(model, pt, tv, full, role: str, order, ko, turn: int) -> list:
    """The search's order of plays (`order`) put in the ranker's: what each
    play is (`describe`), its chance of being the best by `model`; ties in
    the search's order. Every play is kept."""
    feats = describe(pt, tv, full, role, list(order), ko, turn)
    got = ranked(model, {"features": feats})
    return [order[i] for i in got]


def save(model, path: Path) -> None:
    import pickle

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(pickle.dumps(model))


def load(path: Path):
    """The ranker saved at `path` (`fit`'s, on this computer), or None."""
    import pickle

    path = Path(path)
    return pickle.loads(path.read_bytes()) if path.exists() else None


def search_order(row: dict) -> list[int]:
    return list(range(len(row["plays"])))


def cross(
    rows: Sequence[dict], folds: int = FOLDS, ks: Sequence[int] = KS, seed: int = 5
) -> dict:
    """The ranker measured on games it did not learn from: the games in
    `folds` groups, each left out in turn and ranked by a ranker fitted on
    the others; with the search's order on the same positions."""
    games = sorted({r["source"] for r in rows})
    random.Random(seed).shuffle(games)
    place: dict[int, list[int]] = {}
    for f in range(folds):
        held = set(games[f::folds])
        model = fit([r for r in rows if r["source"] not in held])
        for r in rows:
            if r["source"] in held:
                place[id(r)] = ranked(model, r)

    def mine(r: dict) -> list[int]:
        return place[id(r)]

    return {
        "positions": len(rows),
        "games": len(games),
        "search": {
            "within": within(rows, search_order, ks),
            "lost": lost(rows, search_order, ks),
        },
        "ranker": {"within": within(rows, mine, ks), "lost": lost(rows, mine, ks)},
    }


def main(argv: Sequence[str] | None = None) -> None:  # pragma: no cover
    import argparse

    p = argparse.ArgumentParser(description="Task 5's ranker of plays.")
    sub = p.add_subparsers(dest="what", required=True)
    f = sub.add_parser("features", help="what each play is, for every position")
    f.add_argument("--data", type=Path, default=DATA)
    f.add_argument("--logs", type=Path, default=Path("."))
    f.add_argument("--out", type=Path, default=FEATURES_OUT)
    m = sub.add_parser("measure", help="trained, then measured on the others")
    m.add_argument("--features", type=Path, default=FEATURES_OUT)
    t = sub.add_parser("fit", help="trained on every position, for the bot")
    t.add_argument("--features", type=Path, default=FEATURES_OUT)
    t.add_argument("--out", type=Path, default=MODEL)
    a = p.parse_args(argv)
    if a.what == "features":
        from wpa import matches as M

        tools = M._tools()
        done = set()
        if a.out.exists():
            for line in a.out.read_text(encoding="utf-8").splitlines():
                r = json.loads(line)
                done.add((r["source"], r["turn"], r["role"]))
        with a.out.open("a", encoding="utf-8") as out:
            for n, line in enumerate(a.data.read_text(encoding="utf-8").splitlines()):
                r = json.loads(line)
                if (r["source"], r["turn"], r["role"]) in done:
                    continue
                log = (a.logs / r["source"]).read_text(encoding="utf-8")
                got = play_features(r, log.replace("\r", ""), tools)
                if got is None:
                    continue
                r["features"] = got
                out.write(json.dumps(r) + "\n")
                print(f"  {n + 1}: {r['source']} turn {r['turn']}", flush=True)
        return
    rows = [json.loads(x) for x in a.features.read_text(encoding="utf-8").splitlines()]
    if a.what == "fit":
        save(fit(rows), a.out)
        print(f"The ranker, from {len(rows)} positions, saved to {a.out}")
        return
    got = cross(rows)
    s, r = got["search"], got["ranker"]
    print(
        f"{got['positions']} positions from {got['games']} games, each game "
        f"measured by a ranker that did not learn from it"
    )
    for k in KS:
        print(
            f"  best play among the first {k}: the search's order "
            f"{s['within'][k]:.0%}, the ranker's {r['within'][k]:.0%}; valuing "
            f"only those loses {s['lost'][k]:.3f} and {r['lost'][k]:.3f}"
        )


if __name__ == "__main__":  # pragma: no cover
    main()
