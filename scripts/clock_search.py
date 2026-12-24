"""Issue 12: today's search and the adaptive one in the real engine, with the same
seconds for each.

    python scripts/clock_search.py --logs battle_logs --seconds 40 --turns 20

For turns drawn from validation games, one a game: the turn is searched as the bot
does it (`wpa.advise`, one core) and by `wpa.adaptive_search`, each on a fresh board
with the clock started at the same point. Where the picks differ, both are valued
against every likely reply with the other side's true sheet. Written down: how long each
took, how many plays it looked at, and the difference between the picks. One line of
JSON a turn; a stopped run carries on. No names are written."""

from __future__ import annotations

import argparse
import json
import math
import random
import sys
import time
from dataclasses import replace
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from search_tables import FMT, LADDER, engine, turns  # noqa: E402

NEVER = 10**9
WEIGHED_BY = 4


def one(tag: str, cut: str, tools: Any, role: str, seconds: float, way: str) -> dict:
    """One search of the turn, with what the bot does before it: how strongly they
    pick, the plays to try first."""
    from wpa import adaptive_search as S
    from wpa.advise import (
        Budget,
        _own,
        _turn_mixes,
        disruptors_first,
        knockouts_first,
        rank_within,
        strong_within,
    )

    tools = _own(tools, FMT, cut)
    other = "p2" if role == "p1" else "p1"
    limit = Budget(seconds)
    t0 = time.monotonic()
    _pt, tv, _turn, full, plain, _kept = _turn_mixes(tag, cut, FMT, tools, role, None)
    stop = limit.stop()
    firsts = knockouts_first(tv, role, full[role], full[other], stop, scores={})
    more = disruptors_first(tv, role, full[role], full[other], stop)
    firsts += [j for j in more if j not in firsts]
    strength = getattr(tools, "main_strength", tools.strength)
    if way == "adaptive":
        world = S.from_engine(tv, full, plain, role, strength, firsts, stop)
        found = S.search([(1.0, world)], NEVER, stop)
        pick, stopped = found.pick, found.stopped
        again = len(S.second_turn_plays(found))
    else:
        chance = dict(full[role])
        replies, used = strong_within(
            tv, plain, strength, role, stop, firsts=firsts, chance=chance
        )

        def prepare(pairs) -> bool:
            turned = [(j, y) if role == "p1" else (y, j) for j, y in pairs]
            return tv.prepare(turned, stop)

        got = rank_within(
            tv.for_role(role),
            full[role],
            replies,
            prepare,
            stop,
            known=used or (),
            firsts=firsts,
        )
        pick, stopped, again = got.ranked[0][0], got.stopped, 3
    took = time.monotonic() - t0
    k = 0 if role == "p1" else 1
    seen = {pair[k] for pair in tv._value}
    return {
        "pick": pick,
        "seconds": round(took, 2),
        "cells": len(tv._value),
        "looked at": len(seen),
        "of": len(full[role]),
        "stopped": stopped,
        "second turn": again,
    }


def judged(tag: str, cut: str, tools: Any, role: str, picks: list[Any]) -> list[float]:
    """What each pick is worth when their sheet is known: against every likely reply,
    the better ones for them weighed more, as the engine does (by the picks and the
    `WEIGHED_BY` likeliest plays, to save time)."""
    from wpa import adaptive_search as S
    from wpa.advise import _own, _turn_mixes

    tools = _own(tools, FMT, cut)
    _pt, tv, _turn, full, plain, _kept = _turn_mixes(tag, cut, FMT, tools, role, None)
    strength = getattr(tools, "main_strength", tools.strength)
    world = S.from_engine(tv, full, plain, role, strength)
    usual = sorted(world.usual, key=lambda x: -x[1])[:WEIGHED_BY]
    rows = {
        j: {y: float(world.value(j, y) or 0.0) for y, _q in world.replies}
        for j in dict.fromkeys([*(j for j, _p in usual), *picks])
    }
    q = S.weighed(world, rows)
    return [math.fsum(q[y] * v for y, v in rows[j].items()) for j in picks]


def main() -> None:
    p = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    p.add_argument("--logs", type=Path, required=True)
    p.add_argument("--splits", type=Path, default=Path("splits.json"))
    p.add_argument("--out", type=Path, default=Path("reports/clock_search.jsonl"))
    p.add_argument("--seconds", type=float, default=40)
    p.add_argument("--turns", type=int, default=20)
    p.add_argument("--seed", type=int, default=112)
    p.add_argument("--shard", default="0/1", help="this one of so many at once")
    a = p.parse_args()
    from wpa import hidden as H
    from wpa.advise import up_to_turn
    from wpa.team_sheets import sheets_from_log

    tools = engine()
    guess = H.belief_sheet
    a.out.parent.mkdir(parents=True, exist_ok=True)
    have = set()
    if a.out.exists():
        lines = a.out.read_text(encoding="utf-8").splitlines()
        have = {json.loads(x)["game"] for x in lines}
    for n, (tag, log, role, turn) in enumerate(
        turns(a.logs, a.splits, a.turns, a.seed, a.shard)
    ):
        if tag in have:
            continue
        cut = up_to_turn(log, turn)
        name = LADDER + tag.split("-")[-1]
        other = "p2" if role == "p1" else "p1"
        sheet = tuple(replace(m, nature="") for m in sheets_from_log(log)[other])
        ways = ["today", "adaptive"]
        random.Random(n).shuffle(ways)  # neither always goes first
        try:
            got = {w: one(name, cut, tools, role, a.seconds, w) for w in ways}
            H.belief_sheet = lambda *_a, s=sheet: s  # type: ignore[assignment]
            picks = [got["today"]["pick"], got["adaptive"]["pick"]]
            same = picks[0] == picks[1]
            worth = [0.0, 0.0] if same else judged(name, cut, tools, role, picks)
        except Exception as e:  # said, and left out
            print(f"{tag} turn {turn}: left out ({type(e).__name__}: {e})", flush=True)
            continue
        finally:
            H.belief_sheet = guess
        row = {"game": tag, "turn": turn, "same": same}
        row["gain"] = round(worth[1] - worth[0], 5)
        for w, v in zip(("today", "adaptive"), worth):
            row[w] = {**got[w], "pick": repr(got[w]["pick"]), "worth": round(v, 5)}
        with a.out.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row) + "\n")
        said = [
            f"{w} {row[w]['looked at']} of {row[w]['of']} plays, {row[w]['cells']} "
            f"cells, {row[w]['seconds']:.1f} s"
            for w in ("today", "adaptive")
        ]
        gain = "same pick" if same else f"{100 * row['gain']:+.1f} points"
        print(f"{tag} turn {turn}: {gain}; {'; '.join(said)}", flush=True)


if __name__ == "__main__":
    main()
