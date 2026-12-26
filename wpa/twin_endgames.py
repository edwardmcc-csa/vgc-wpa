"""Offline resolver-based paired endgames from real open-sheet logs (#107).

This isolates counted endings from the full bot's preview, hidden sets, and clock.
Both seats use the same uniform move prior and fitted strength; only the enabled
seat substitutes counted board values for the learned model. The board model is
anchored at the original point. It is not a live Showdown match.
"""

from __future__ import annotations

import argparse
import json
import random
from collections.abc import Sequence
from pathlib import Path

from wpa import advise as AD
from wpa import replay as RP


def ending_turn(log: str) -> int | None:
    """First turn start with three distinct faints on each side."""
    gone = {"p1": set(), "p2": set()}
    for line in log.splitlines():
        parts = line.split("|")
        if len(parts) < 3:
            continue
        if parts[1] == "faint":
            ident = parts[2]
            if ident[:2] in gone:
                gone[ident[:2]].add(ident[4:])
        if parts[1] == "turn" and all(len(x) == 3 for x in gone.values()):
            return int(parts[2])
    return None


def discover(paths: Sequence[Path]):
    for path in paths:
        try:
            tag, log = RP.load(str(path))
            if RP.format_for(tag, log) != "regmd":
                continue
            if not RP.has_sheets(log) or RP.species_only(log):
                continue
            turn = ending_turn(log)
            if turn is not None:
                yield path, tag, AD.up_to_turn(log, turn), turn
        except (RP.ReplayError, KeyError, TypeError, ValueError):
            continue


def play(pt, four, plays, strength, enabled, seed, most=300, limit=50):
    """Run a pair of choice policies on one resolver; unresolved games stay so."""
    from wpa import attribution as A
    from wpa import duel as D
    from wpa.ahead import ended, left

    rng = random.Random(seed)
    sides, field = pt.sides, pt.fld
    for n in range(limit):
        full = {r: plays(sides, r) for r in ("p1", "p2")}
        if not all(full.values()):
            return None, n
        plain = {r: [(a, 1 / len(js)) for a in js] for r, js in full.items()}
        selected = {}
        for r, other in (("p1", "p2"), ("p2", "p1")):
            value = pt.bw
            if r == enabled:
                value = D.Duel(pt.rv, plays, pt.bw, four, most=most).values
            tv = A.TurnValues(pt.rv, sides, field, value)
            replies = A.strong_mixes(tv, plain, strength)[other]
            selected[r] = AD.rank(tv.for_role(r), plain[r], replies)[0][0]
        outcomes = pt.rv.resolve(sides, field, selected)
        if not outcomes:
            return None, n
        outcome = rng.choices(outcomes, weights=[o.prob for o in outcomes])[0]
        sides, field = outcome.sides, outcome.field
        if outcome.winner is not None:
            return outcome.winner, n + 1
        if all(left(sides[r], four.get(r)) == 0 for r in ("p1", "p2")):
            return None, n + 1
        final = ended(sides, four)
        if final is not None:
            return ("p1" if final else "p2"), n + 1
    return None, limit


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("--list", action="store_true", help="discover positions only")
    p.add_argument("--limit", type=int, default=100)
    p.add_argument("--repeats", type=int, default=2)
    p.add_argument("--out", type=Path, default=Path("reports/twin_endgames.jsonl"))
    a = p.parse_args()
    paths = sorted([*a.folder.rglob("*.log"), *a.folder.rglob("*.json")])
    positions = list(discover(paths))[: a.limit]
    print(f"{len(positions)} eligible real open-sheet endgame starts")
    if a.list:
        for path, _, _, turn in positions:
            print(f"{path}: turn {turn}")
        return
    if not positions:
        p.error("No suitable positions found.")
    from wpa import attribution as A
    from wpa import choices as C
    from wpa import matches as M
    from wpa.duel import one_each

    opts = M.engine_options()
    opts.hidden_sets = False
    tools = A._tools(opts).for_format("regmd")
    a.out.parent.mkdir(parents=True, exist_ok=True)
    wins = resolved = total = 0
    with a.out.open("x", encoding="utf-8") as out:
        for k, (path, tag, log, turn) in enumerate(positions):
            pt = AD._point(tag, log, "regmd", tools, "p1", "turn")
            four = A.brought_four({r: pt.brought.get(r, set()) for r in ("p1", "p2")})
            if not all(four.values()) or not one_each(pt.sides, four):
                continue

            def plays(sides, role):
                other = "p2" if role == "p1" else "p1"
                return C.joint(
                    C.options(
                        sides[role],
                        sides[other],
                        pt.view[role],
                        tools.dexes["regmd"],
                        four[role],
                        pt.view[other],
                    )
                )

            for n in range(a.repeats):
                for enabled in ("p1", "p2"):
                    winner, turns = play(
                        pt, four, plays, tools.strength, enabled, k * a.repeats + n
                    )
                    row = dict(
                        path=str(path),
                        turn=turn,
                        repeat=n,
                        enabled=enabled,
                        winner=winner,
                        turns=turns,
                    )
                    print(json.dumps(row), file=out, flush=True)
                    print(row, flush=True)
                    total += 1
                    resolved += winner is not None
                    wins += winner == enabled
    print(
        f"Counted endings: {wins} wins of {resolved} resolved; "
        f"{total - resolved} unresolved."
    )


if __name__ == "__main__":
    main()
