"""Issue 12: every play against every likely reply, written down once, so that ways of
searching can be compared on the same positions at the same cost.

    python scripts/search_tables.py --logs battle_logs --splits splits.json

For turns drawn from validation games, one a game, the engine values each of the
player's plays against each likely reply in several worlds, a world being one idea of
the other side's hidden sheet:

- `true`: the sheet as it was, from the open team sheet. Only used to judge a pick.
- `present`: the engine's one guess today (`wpa.hidden`).
- with `--sets` (the book of `wpa.set_inference`, issue 10, pull request 73):
  `likeliest`, the likeliest whole sets, and `draw 1` to `draw N`, sheets drawn from
  those beliefs with their chances.

`scripts/compare_search.py` then plays searches over the tables. Each turn is one line
of JSON; a stopped run carries on. No names are written."""

from __future__ import annotations

import argparse
import json
import random
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

FMT = "regmd"
LADDER = "gen9championsvgc2026regmd-"  # whose statistics the bot uses


def games(logs: Path, splits: Path) -> list[tuple[str, str]]:
    """The validation games with both team sheets. The test split is never read."""
    where = json.loads(splits.read_text(encoding="utf-8"))["games"]
    out = []
    for f in sorted(logs.glob("logs_gen9championsvgc2026regmd*.json")):
        for tag, (_when, log) in json.loads(f.read_text(encoding="utf-8")).items():
            if where.get(tag) == "validation" and log.count("|showteam|") == 2:
                out.append((tag, log))
    return out


def turns(
    logs: Path, splits: Path, most: int, seed: int, shard: str = "0/1"
) -> list[tuple[str, str, str, int]]:
    """Game, log, side and turn, drawn at random; the same ones for the same seed."""
    rng = random.Random(seed)
    rows = games(logs, splits)
    rng.shuffle(rows)
    out = []
    for tag, log in rows[:most]:
        last = sum(x.startswith("|turn|") for x in log.split("\n"))
        out.append((tag, log, rng.choice(("p1", "p2")), rng.randint(1, last or 1)))
    k, n = (int(x) for x in shard.split("/"))
    return out[k::n]


def engine() -> Any:
    """The bot's engine, with its own settings (6 likely and 6 drawn plays a side)."""
    from wpa import attribution as A
    from wpa import replay as RP

    A._init(
        RP._options(
            argparse.Namespace(
                models=None,
                dex_tables=None,
                moves_dir=None,
                hidden=True,
                public_models=Path("models_v4_preview"),
            )
        )
    )
    return A._W["tools"]


def table(tag: str, cut: str, tools: Any, role: str, most: int) -> dict[str, Any]:
    """One world: every play against every likely reply, and what orders them."""
    from wpa import attribution as A
    from wpa.advise import _own, _turn_mixes, disruptors_first, knockouts_first

    t0 = time.time()
    tools = _own(tools, FMT, cut)
    other = "p2" if role == "p1" else "p1"
    _pt, tv, _turn, full, plain, _kept = _turn_mixes(tag, cut, FMT, tools, role, None)
    never = lambda: False  # noqa: E731
    firsts = knockouts_first(tv, role, full[role], full[other], never, scores={})
    firsts += [
        j
        for j in disruptors_first(tv, role, full[role], full[other], never)
        if j not in firsts
    ]
    strength = getattr(tools, "main_strength", tools.strength)
    ready = time.time()
    plays = sorted(full[role], key=lambda x: -x[1])
    plays = [x for k, x in enumerate(plays) if k < most or x[0] in firsts]
    replies = plain[other]
    pairs = [(j, y) for j, _p in plays for y, _q in replies]
    tv.prepare([(j, y) if role == "p1" else (y, j) for j, y in pairs])
    value = tv.for_role(role)
    return {
        "plays": [[repr(j), p] for j, p in plays],
        "usual": [[repr(j), p] for j, p in plain[role]],
        "firsts": [repr(j) for j in firsts],
        "replies": [[repr(y), q] for y, q in replies],
        "strength": 0.0 if A._none(strength) else A._side(strength, other),
        "values": [[round(value(j, y), 5) for y, _q in replies] for j, _p in plays],
        "seconds": [round(ready - t0, 2), round(time.time() - ready, 2)],
    }


def believed(
    book: Path, log: str, role: str, turn: int, dex: Any, tag: str, draws: int
) -> list[tuple[str, tuple]]:
    """Their sheet as issue 10 believes it: the likeliest, and some drawn."""
    from importlib import import_module

    from wpa.adaptive_search import draw_sheet

    S: Any = import_module("wpa.set_inference")  # pull request 73

    beliefs = S.side_beliefs(log, role, turn, S.load(book), dex)
    rng = random.Random(f"{tag} {turn}")
    drawn = [(f"draw {i + 1}", draw_sheet(beliefs, rng)) for i in range(draws)]
    return [("likeliest", S.sheet_guess(beliefs)), *drawn]


def main() -> None:
    p = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    p.add_argument("--logs", type=Path, required=True)
    p.add_argument("--splits", type=Path, default=Path("splits.json"))
    p.add_argument("--sets", type=Path)
    p.add_argument("--out", type=Path, default=Path("reports/search_tables.jsonl"))
    p.add_argument("--turns", type=int, default=40)
    p.add_argument("--draws", type=int, default=2)
    p.add_argument("--plays", type=int, default=120, help="the likeliest so many")
    p.add_argument(
        "--replies",
        type=int,
        nargs=2,
        default=(6, 6),
        help="their likeliest so many, and so many drawn from the rest (the bot: 6 6)",
    )
    p.add_argument(
        "--coarse",
        type=int,
        help="keep only so many boards after a pair, with average damage: some ten "
        "times quicker, and the same for every way of searching",
    )
    p.add_argument("--seed", type=int, default=12)
    p.add_argument("--shard", default="0/1", help="this one of so many at once")
    a = p.parse_args()
    from dataclasses import replace

    from wpa import hidden as H
    from wpa.advise import up_to_turn
    from wpa.team_sheets import sheets_from_log

    tools = engine()
    tools.top, tools.draws = a.replies
    if a.coarse:
        tools.cap, tools.spread_hits, tools.spread_damage = a.coarse, False, False
    dex = tools.dexes[FMT]
    present = H.belief_sheet
    a.out.parent.mkdir(parents=True, exist_ok=True)
    have = set()
    if a.out.exists():
        lines = a.out.read_text(encoding="utf-8").splitlines()
        have = {json.loads(x)["game"] for x in lines}
    for tag, log, role, turn in turns(a.logs, a.splits, a.turns, a.seed, a.shard):
        if tag in have:
            continue
        other = "p2" if role == "p1" else "p1"
        cut = up_to_turn(log, turn)
        sheet = tuple(replace(m, nature="") for m in sheets_from_log(log)[other])
        worlds = {"true": lambda *_a, s=sheet: s, "present": present}
        if a.sets:
            for name, s in believed(a.sets, log, role, turn, dex, tag, a.draws):
                worlds[name] = lambda *_a, s=s: s
        row: dict[str, Any] = {"game": tag, "turn": turn, "worlds": {}}
        try:
            for name, sheet_of in worlds.items():
                H.belief_sheet = sheet_of  # type: ignore[assignment]
                num = tag.split("-")[-1]
                row["worlds"][name] = table(LADDER + num, cut, tools, role, a.plays)
        except Exception as e:  # said, and left out
            print(f"{tag} turn {turn}: left out ({type(e).__name__}: {e})", flush=True)
            continue
        finally:
            H.belief_sheet = present
        with a.out.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row) + "\n")
        took = [round(sum(w["seconds"])) for w in row["worlds"].values()]
        print(
            f"{tag} turn {turn}: {len(row['worlds']['true']['plays'])} plays, {took} s",
            flush=True,
        )


if __name__ == "__main__":
    main()
