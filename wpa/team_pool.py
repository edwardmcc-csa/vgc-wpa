"""Week 20, Task 3: the team pool for a regulation, as Reg M-C's was made in
Week 15 (`build/w15/team_pool_raw.json`): the commonest teams in training
games of players rated at least a cutoff, each with its sheet as played (open
team sheets show everything but stat points; `wpa.matches --make-pool` gives
each Pokemon the stat points players most often run).

    python -m wpa.team_pool --logs logs_md --min-rating 1500
"""

from __future__ import annotations

import argparse
import gzip
import json
import re
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path

_PLAYER = re.compile(r"^\|player\|(p[12])\|([^|]*)\|[^|]*\|(\d*)", re.M)
_WIN = re.compile(r"^\|win\|(.+)$", re.M)
CUTOFFS = (1100, 1300, 1500)


def _species(packed: str) -> tuple[str, ...]:
    out = []
    for entry in packed.split("]"):
        f = entry.split("|")
        out.append(f[1] if len(f) > 1 and f[1] else f[0])
    return tuple(sorted(out))


def sides(log: str) -> list[dict]:
    """Each side of a game: its team (species, sorted), its sheet as played,
    the player's rating (None when none is shown) and whether it won."""
    names, ratings = {}, {}
    for role, name, rating in _PLAYER.findall(log):
        if name:
            names[role] = name
            ratings[role] = int(rating) if rating and int(rating) > 0 else None
    win = _WIN.search(log)
    out = []
    for role in ("p1", "p2"):
        head = f"|showteam|{role}|"
        sheet = next(
            (x[len(head) :] for x in log.split("\n") if x.startswith(head)), None
        )
        if sheet is None or role not in names:
            continue
        out.append(
            {
                "role": role,
                "species": _species(sheet),
                "packed": sheet,
                "rating": ratings.get(role),
                "won": bool(win) and win.group(1).strip() == names[role],
            }
        )
    return out


def _rated(games, splits, split: str, min_rating: int):
    for tag, log in games:
        if splits.get(tag) != split:
            continue
        for s in sides(log):
            if s["rating"] is not None and s["rating"] >= min_rating:
                yield s


def pool(
    games: Iterable[tuple[str, str]],
    splits: Mapping[str, str],
    min_rating: int = 1500,
    top: int = 40,
    split: str = "train",
) -> list[dict]:
    """The `top` commonest teams of players rated `min_rating` or more in the
    `split` games, commonest first (then most wins): species, how many times
    played and won, and the sheet played most often with it."""
    count: dict[tuple, int] = {}
    wins: dict[tuple, int] = {}
    sheets: dict[tuple, dict[str, int]] = {}
    for s in _rated(games, splits, split, min_rating):
        k = s["species"]
        count[k] = count.get(k, 0) + 1
        wins[k] = wins.get(k, 0) + s["won"]
        sh = sheets.setdefault(k, {})
        sh[s["packed"]] = sh.get(s["packed"], 0) + 1
    order = sorted(count, key=lambda k: (-count[k], -wins[k], k))[:top]
    return [
        {
            "species": list(k),
            "count": count[k],
            "wins": wins[k],
            "packed": max(sheets[k], key=lambda p: (sheets[k][p], p)),
        }
        for k in order
    ]


def cutoffs(
    games: Iterable[tuple[str, str]],
    splits: Mapping[str, str],
    at: Sequence[int] = CUTOFFS,
    split: str = "train",
) -> dict[int, int]:
    """How many rated sides of the `split` games each rating cutoff keeps."""
    rs = [
        s["rating"]
        for tag, log in games
        if splits.get(tag) == split
        for s in sides(log)
        if s["rating"] is not None
    ]
    return {c: sum(r >= c for r in rs) for c in at}


def read_logs(folder: Path) -> list[tuple[str, str]]:
    """The games in a folder of log shards (`wpa.features --split-logs`)."""
    out = []
    for p in sorted(Path(folder).glob("part-*.jsonl.gz")):
        with gzip.open(p, "rt", encoding="utf-8") as f:
            for line in f:
                r = json.loads(line)
                out.append((r["tag"], r["log"]))
    return out


def main(argv: Sequence[str] | None = None) -> None:  # pragma: no cover
    p = argparse.ArgumentParser(description="A regulation's team pool.")
    p.add_argument("--logs", type=Path, default=Path("logs_md"))
    p.add_argument("--splits", type=Path, default=Path("splits.json"))
    p.add_argument("--min-rating", type=int, default=1500)
    p.add_argument("--top", type=int, default=40)
    p.add_argument("--out", type=Path, default=Path("build/w20/team_pool_raw_md.json"))
    a = p.parse_args(argv)
    games = read_logs(a.logs)
    splits = json.loads(a.splits.read_text(encoding="utf-8"))["games"]
    for c, n in cutoffs(games, splits).items():
        print(f"  training sides rated {c}+: {n}")
    got = pool(games, splits, a.min_rating, a.top)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(got, indent=1), encoding="utf-8")
    print(
        f"The {len(got)} commonest teams of players rated {a.min_rating}+, in {a.out}"
    )
    for i, t in enumerate(got[:10], 1):
        print(f"  {i}. {', '.join(t['species'])}: {t['count']} played, {t['wins']} won")


if __name__ == "__main__":  # pragma: no cover
    main()
