"""Issue 12: ways of searching a turn, on the same positions at the same cost.

    python scripts/compare_search.py reports/search_tables.jsonl

Reads the tables of `scripts/search_tables.py` and plays each search over them, with a
budget of cells (one play against one reply on one board idea) in place of a clock. A
search sees only what it paid for. Its pick is then valued with everything known: their
true sheet, every reply. What it gives up against the best play there is its regret.

- `today`: the bot's own functions (`wpa.advise.strong_within`, `rank_within`);
- `adaptive`: `wpa.adaptive_search`, with one world or several.

A third of the games (those whose number divides by three) was used to choose the
search's few settings; the numbers to quote are those of the rest."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from wpa import adaptive_search as S  # noqa: E402

BUDGETS = (100, 200, 400, 800)


def common(worlds: Mapping[str, Any]) -> dict[str, S.World]:
    """The worlds of a turn with the plays that every one of them lists (each table
    keeps the likeliest, and that differs a little with what the others hold)."""
    every = set.intersection(*({j for j, _p in t["plays"]} for t in worlds.values()))
    return {name: world(t, every) for name, t in worlds.items()}


def world(table: Mapping[str, Any], every: set[str]) -> S.World:
    at = {j: k for k, (j, _p) in enumerate(table["plays"]) if j in every}
    to = {y: k for k, (y, _q) in enumerate(table["replies"])}
    rows = table["values"]
    replies: dict[str, float] = {}
    for y, q in table["replies"]:  # a reply drawn twice is one with both shares
        replies[y] = replies.get(y, 0.0) + q
    return S.World(
        plays=[(j, p) for j, p in table["plays"] if j in at],
        usual=[(j, p) for j, p in table["usual"] if j in at],
        replies=list(replies.items()),
        strength=table["strength"],
        value=lambda j, y: rows[at[j]][to[y]],
        firsts=[j for j in table["firsts"] if j in at],
    )


class _Counted:
    """The engine's table of values, paid for by the cell (`attribution.TurnValues`)."""

    def __init__(self, w: S.World, budget: int) -> None:
        self.w, self.budget = w, budget
        self.paid: set[tuple[Any, Any]] = set()

    def stop(self) -> bool:
        return len(self.paid) >= self.budget

    def prepare(self, pairs: Sequence, stop: Callable[[], bool] | None = None) -> bool:
        for n, pair in enumerate(k for k in dict.fromkeys(pairs) if k not in self.paid):
            if n and stop is not None and stop():
                return False
            self.paid.add(pair)
        return True

    def for_role(self, role: str) -> Callable[[Any, Any], float]:
        if role == "p1":  # the player
            return lambda j, y: self.read(j, y)
        return lambda y, j: 1 - self.read(j, y)

    def read(self, j: Any, y: Any) -> float:
        assert (j, y) in self.paid, "a value that was not paid for"
        return float(self.w.value(j, y) or 0.0)


def today(w: S.World, budget: int, first_look: bool = False) -> S.Found:
    """The bot's own search. When the time runs out before every play had its first
    look, it takes the best of the few likely plays that were seen in full; with
    `first_look`, the best of all the plays that have any value."""
    from wpa.advise import rank_within, strong_within

    tv = _Counted(w, budget)
    plain = {"p1": list(w.usual), "p2": list(w.replies)}
    full = sorted(w.plays, key=lambda x: -x[1])
    replies, used = strong_within(
        tv,
        plain,
        {"p1": 0.0, "p2": w.strength},
        "p1",
        tv.stop,
        firsts=w.firsts,
        chance=dict(full),
    )
    got = rank_within(
        tv.for_role("p1"),
        full,
        replies,
        lambda pairs: tv.prepare(pairs, tv.stop),
        tv.stop,
        known=used or (),
        firsts=w.firsts,
    )
    seen = {j for j, _y in tv.paid}
    pick = got.ranked[0][0]
    if first_look and got.stopped:
        some = [x for x in got.ranked if x[1] == x[1]]
        pick = max(some, key=lambda x: x[1], default=got.ranked[0])[0]
    return S.Found(pick, [], len(tv.paid), len(seen), got.stopped)


def ways(draws: int, sets: bool) -> dict[str, Callable[[Mapping, int], S.Found]]:
    def one(name: str) -> Callable[[Mapping, int], S.Found]:
        return lambda t, b: S.search([(1.0, t[name])], b)

    def several(t: Mapping, b: int) -> S.Found:
        some = [n for n in t if n.startswith("draw ")][:draws]
        names = ["likeliest", *some]
        return S.search([(1.0, t[n]) for n in names], b)

    got = {
        "today, today's guess": lambda t, b: today(t["present"], b),
        "today, first look counts": lambda t, b: today(t["present"], b, True),
        "today, likeliest set": lambda t, b: today(t["likeliest"], b),
        "today, true sheet": lambda t, b: today(t["true"], b),
        "adaptive, today's guess": one("present"),
        "adaptive, likeliest set": one("likeliest"),
        "adaptive, several sets": several,
        "adaptive, true sheet": one("true"),
    }
    if not sets:  # tables without the sets of issue 10
        got = {
            n: f for n, f in got.items() if "guess" in n or "true" in n or "look" in n
        }
    return got


def run(rows: Sequence[Mapping], budgets: Sequence[int], draws: int) -> dict:
    out: dict = {}
    turns = [common(r["worlds"]) for r in rows]
    truth = [S.worths(t["true"]) for t in turns]
    for name, search in ways(draws, all("likeliest" in t for t in turns)).items():
        for b in budgets:
            got = [search(t, b) for t in turns]
            out[name, b] = {
                "regret": [S.regret(w, g.pick) for w, g in zip(truth, got)],
                "opened": [g.opened / len(w) for w, g in zip(truth, got)],
                "asked": [g.asked for g in got],
            }
    return out


def show(got: Mapping, budgets: Sequence[int]) -> str:
    base = "today, today's guess"
    lines = []
    for b in budgets:
        lines += [
            "",
            f"{b} cells",
            f"  {'':26} gives up (points)       less than today          plays seen",
        ]
        for (name, at), r in got.items():
            if at != b:
                continue
            m, lo, hi = (100 * v for v in S.interval(r["regret"]))
            less = [x - y for x, y in zip(got[base, b]["regret"], r["regret"])]
            d, dl, dh = (100 * v for v in S.interval(less))
            gain = "" if name == base else f"{d:+.2f} ({dl:+.2f} to {dh:+.2f})"
            share = 100 * sum(r["opened"]) / len(r["opened"])
            give = f"{m:5.2f} ({lo:4.2f} to {hi:5.2f})"
            lines.append(f"  {name:26} {give}   {gain:24} {share:3.0f}%")
    return "\n".join(lines)


def main() -> None:
    p = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    p.add_argument("tables", type=Path, nargs="+")
    p.add_argument("--part", choices=("settings", "rest", "all"), default="rest")
    p.add_argument("--draws", type=int, default=2)
    p.add_argument("--budgets", type=int, nargs="+", default=BUDGETS)
    a = p.parse_args()
    rows = [
        json.loads(x)
        for f in a.tables
        for x in f.read_text(encoding="utf-8").splitlines()
    ]
    rows.sort(key=lambda r: r["game"])
    third = [r for r in rows if int(r["game"].split("-")[-1]) % 3 == 0]
    rest = [r for r in rows if int(r["game"].split("-")[-1]) % 3]
    rows = {"settings": third, "rest": rest, "all": rows}[a.part]
    print(f"{len(rows)} turns, one a game")
    print(show(run(rows, a.budgets, a.draws), a.budgets))


if __name__ == "__main__":
    main()
