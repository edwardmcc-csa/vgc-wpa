"""#45: what a rating stands for, inside its own ladder only.

    python -m wpa.rating_standing --demo
    python -m wpa.rating_standing --population ladders.json --games games.jsonl
        --band 90 98 --margin 1

A ladder is a platform, season, regulation (`format`) and match format together. A
number on one says nothing about another: 1700 can be the top half of a percent on one
and the middle of the next. So:

- raw ratings are never converted, averaged or compared across ladders
  (`wpa.capture_context.histories` keeps them apart);
- `standing` turns a rating into a share of players below it only with a population that
  is documented for that very ladder: who is in it, where it comes from and when it was
  taken. Without one there is no percentile, and the answer says why;
- a rank is no percentile either: it needs the number of players ranked (`from_rank`);
- `compare` puts two ladders side by side by percentile, never by the number: players in
  the same band of their own ladder, with how many players, games and different
  opponents there are, what their decisions cost (regret), and verified tournament
  results. Too little of any and there is no comparison.

Populations and games are local files. Players and opponents are read under whatever
name the file has and never written out."""

from __future__ import annotations

import argparse
import json
import math
import random
import sys
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from wpa.capture_context import histories

LADDER = ("platform", "season", "format", "match_format")
MAX_DAYS = 14  # a ladder moves: a population stands for the days around it
MIN_POPULATION = 100
# a cohort smaller than this is not compared
MIN_PLAYERS, MIN_GAMES, MIN_OPPONENTS = 10, 50, 20
COVERS = ("everybody", "a sample")


class StandingError(ValueError):
    """Something given that cannot be used, in words."""


def _day(value: Any, what: str) -> datetime:
    try:
        at = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        raise StandingError(f"{what} is not a date: {value!r}") from None
    return at if at.tzinfo else at.replace(tzinfo=timezone.utc)


def ladder(row: Mapping[str, Any]) -> tuple[str, ...]:
    key = tuple(row.get(k) for k in LADDER)
    if key[0] not in ("champions", "showdown") or not all(
        isinstance(v, str) and v.strip() for v in key
    ):
        raise StandingError("needs a platform, season, regulation and match format")
    return tuple(str(v) for v in key)


def _number(value: Any) -> float:
    if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
        raise StandingError(f"not a rating: {value!r}")
    return float(value)


def population(doc: Mapping[str, Any]) -> dict[str, Any]:
    """A documented population, checked: everybody's ratings, or the share of its
    players at or above some of them (`share_at_least`)."""
    key = ladder(doc)
    for part in ("taken", "source", "covers"):
        if not isinstance(doc.get(part), str) or not doc[part].strip():
            raise StandingError(f"a population needs {part!r}: it says what it is")
    out: dict[str, Any] = {
        "ladder": key,
        "taken": doc["taken"],
        "at": _day(doc["taken"], "taken"),
        "source": doc["source"].strip(),
        "covers": doc["covers"].strip(),
    }
    if doc.get("ratings") is not None:
        ratings = sorted(_number(r) for r in doc["ratings"])
        return {**out, "players": len(ratings), "ratings": ratings}
    n, table = doc.get("players"), doc.get("share_at_least")
    if type(n) is not int or n < 1 or not isinstance(table, Mapping) or not table:
        raise StandingError("a population needs its ratings, or players and shares")
    shares = sorted((_number(float(k)), float(v)) for k, v in table.items())
    values = [v for _k, v in shares]
    if any(not 0 <= v <= 1 for v in values) or values != sorted(values, reverse=True):
        raise StandingError("the share at or above a rating falls as the rating rises")
    return {**out, "players": n, "shares": shares}


def _share_below(p: Mapping[str, Any], rating: float) -> tuple[float, float]:
    """The share of players below, and at or below: a range when only some ratings
    are published."""
    if "ratings" in p:
        n = p["players"]
        below = sum(r < rating for r in p["ratings"])
        same = sum(r == rating for r in p["ratings"])
        return below / n, (below + same) / n
    low = max((1 - v for r, v in p["shares"] if r <= rating), default=0.0)
    high = min((1 - v for r, v in p["shares"] if r > rating), default=1.0)
    return low, high


def _wilson(k: float, n: int, z: float = 1.96) -> tuple[float, float]:
    mid = (k + z * z / 2) / (n + z * z)
    half = z * math.sqrt(k * (n - k) / n + z * z / 4) / (n + z * z)
    return max(0.0, mid - half), min(1.0, mid + half)


def _stood(p: Mapping[str, Any], below: float, upto: float) -> dict[str, Any]:
    interval = [below, upto]
    if p["covers"] != "everybody":  # a sample: the ladder's own share is a guess
        n = p["players"]
        interval = [_wilson(below * n, n)[0], _wilson(upto * n, n)[1]]
    return {
        "below": round(below, 6),
        "at_or_below": round(upto, 6),
        "interval": [round(x, 6) for x in interval],
        "of": p["covers"],
        "players": p["players"],
        "taken": p["taken"],
        "source": p["source"],
    }


def standing(
    row: Mapping[str, Any],
    populations: Iterable[Mapping[str, Any]],
    max_days: int = MAX_DAYS,
) -> dict[str, Any]:
    """The share of `row`'s own ladder below its rating, or `why_not`."""
    key = ladder(row)
    rating = row.get("rating")
    out: dict[str, Any] = {"ladder": list(key), "rating": rating}
    if rating is None:
        return {**out, "why_not": "no rating was shown"}
    value = _number(rating)
    if row.get("when") is None:
        return {**out, "why_not": "no date for the rating"}
    when = _day(row["when"], "when")
    mine = [p for p in map(population, populations) if p["ladder"] == key]
    if not mine:
        return {**out, "why_not": "no population is documented for this ladder"}
    p = min(mine, key=lambda p: abs(p["at"] - when))
    days = round(abs((p["at"] - when).total_seconds()) / 86400)
    if days > max_days:
        why = f"the nearest population is {days} days away (at most {max_days})"
        return {**out, "why_not": why}
    if p["covers"] not in COVERS:
        why = f"only the best players are in it ({p['covers']}), not how many there are"
        return {**out, "why_not": why}
    if p["players"] < MIN_POPULATION:
        return {**out, "why_not": f"only {p['players']} players are in the population"}
    return {**out, **_stood(p, *_share_below(p, value))}


def from_rank(
    row: Mapping[str, Any], everybody: Mapping[str, Any] | None
) -> dict[str, Any]:
    """A rank as a share, which it is only among a known number of players: the
    documented population of everybody ranked on that ladder."""
    if everybody is None:
        raise StandingError(
            "a rank is no percentile without how many players there are"
        )
    p = population(everybody)
    if p["ladder"] != ladder(row):
        raise StandingError("that population is of another ladder")
    if p["covers"] != "everybody":
        raise StandingError("a rank needs everybody ranked, not " + p["covers"])
    days = abs((p["at"] - _day(row.get("when"), "when")).total_seconds()) / 86400
    if days > MAX_DAYS:
        raise StandingError(f"that population is {round(days)} days away")
    rank = row.get("rank")
    if type(rank) is not int or not 1 <= rank <= p["players"]:
        raise StandingError(f"not a rank among {p['players']} players: {rank!r}")
    below = (p["players"] - rank) / p["players"]
    upto = (p["players"] - rank + 1) / p["players"]
    return {"ladder": list(p["ladder"]), "rank": rank, **_stood(p, below, upto)}


def from_benchmark(
    shares: Mapping[str, Mapping[str, Any]], season: str, fmt: str
) -> list[dict[str, Any]]:
    """`wpa.benchmark.rating_shares` as populations: players with a public replay in
    those days, which is a sample and not the ladder."""
    said = {"sets": "bo3", "single games": "bo1"}
    out = []
    for name, x in shares.items():
        middle = datetime.fromtimestamp((x["from"] + x["to"]) / 2, timezone.utc)
        out.append(
            {
                "platform": "showdown",
                "season": season,
                "format": fmt,
                "match_format": said[name],
                "taken": middle.isoformat(),
                "source": "players with a public replay in the days around it, each at "
                "their latest rating",
                "covers": "a sample",
                "players": x["players"],
                "share_at_least": dict(x["share_at_least"]),
            }
        )
    return out


# --------------------------------------------------------------------------
# Two ladders side by side
# --------------------------------------------------------------------------


def _mean(rows: Iterable[Mapping[str, Any]]) -> float | None:
    values = [float(r["regret"]) for r in rows if r.get("regret") is not None]
    return math.fsum(values) / len(values) if values else None


def _drawn(players: Sequence[float], rng: random.Random, draws: int) -> list[float]:
    """The mean over players, for players drawn again: one player's games are one
    piece of evidence, however many."""
    k = len(players)
    return [math.fsum(rng.choices(players, k=k)) / k for _ in range(draws)]


def _middle(values: Sequence[float]) -> list[float]:
    ordered = sorted(values)
    n = len(ordered)
    return [round(ordered[int(n * q)], 5) for q in (0.025, 0.975)]


def _cohort(
    key: tuple[str, ...], rows: list[Mapping[str, Any]], draws: int
) -> tuple[dict[str, Any], list[float], list[float]]:
    by_player: dict[str, list[Mapping[str, Any]]] = {}
    for r in rows:
        by_player.setdefault(str(r["player"]), []).append(r)
    met = Counter(str(r["opponent"]) for r in rows if r.get("opponent") is not None)
    n = sum(met.values())
    regret = [m for games in by_player.values() if (m := _mean(games)) is not None]
    drawn = _drawn(regret, random.Random(0), draws) if len(regret) > 1 else []
    # one result a player: the best one somebody checked
    checked = [
        any(r["tournament"].get("day2") for r in games if _verified(r))
        for games in by_player.values()
        if any(_verified(r) for r in games)
    ]
    out = {
        "ladder": list(key),
        "players": len(by_player),
        "games": len(rows),
        "opponents": len(met),
        # as many equally common opponents would be as mixed (inverse Simpson)
        "opponent_diversity": round(n * n / sum(c * c for c in met.values()), 1)
        if n
        else 0.0,
        "regret": round(math.fsum(regret) / len(regret), 5) if regret else None,
        "regret_interval": _middle(drawn) if drawn else None,
        "verified_tournaments": len(checked),
        "day2": sum(checked),
        "day2_interval": [round(x, 4) for x in _wilson(sum(checked), len(checked))]
        if checked
        else None,
    }
    return out, regret, drawn


def _verified(r: Mapping[str, Any]) -> bool:
    t = r.get("tournament")
    return isinstance(t, Mapping) and t.get("verified") is True


def _short(c: Mapping[str, Any]) -> str | None:
    for what, low in (
        ("players", MIN_PLAYERS),
        ("games", MIN_GAMES),
        ("opponents", MIN_OPPONENTS),
    ):
        if c[what] < low:
            return f"{c[what]} {what}, at least {low} needed"
    if c["regret"] is None:
        return "no decisions were scored"
    return None


def compare(
    games: Iterable[Mapping[str, Any]],
    populations: Sequence[Mapping[str, Any]],
    band: tuple[float, float],
    margin: float,
    draws: int = 2000,
) -> dict[str, Any]:
    """Players in the same percentile band of their own ladder. `margin`: the
    difference in regret that would matter, set before looking. A player's standing
    comes from their latest rating shown."""
    low, high = band
    if not 0 <= low < high <= 1 or not margin > 0:
        raise StandingError("needs a band from low to high, and a margin above 0")
    by: dict[tuple[str, ...], dict[str, list[Mapping[str, Any]]]] = {}
    for r in games:
        if not r.get("player"):
            raise StandingError("a game without a player")
        by.setdefault(ladder(r), {}).setdefault(str(r["player"]), []).append(r)
    without: Counter[str] = Counter()
    cohorts, spread, left_out = [], {}, []
    for key, players in sorted(
        by.items(), key=lambda kv: (kv[0][0] != "showdown", kv[0])
    ):
        rows: list[Mapping[str, Any]] = []
        for mine in players.values():
            rated = [r for r in mine if r.get("rating") is not None and r.get("when")]
            last = max(rated, key=lambda r: _day(r["when"], "when"), default=mine[-1])
            s = standing(last, populations)
            if "why_not" in s:
                without[s["why_not"]] += 1
            elif low <= s["interval"][0] and s["interval"][1] <= high:
                rows += mine
        c, regret, drawn = _cohort(key, rows, draws)
        cohorts.append(c)
        short = _short(c)
        if short:
            left_out.append(f"{', '.join(key)}: {short}")
        else:
            spread[key] = (c["regret"], drawn)
    differences = []
    keys = list(spread)
    for i, a in enumerate(keys):
        for b in keys[i + 1 :]:
            if a[2:] != b[2:]:
                continue  # another regulation or match format is another game
            gap = spread[b][0] - spread[a][0]
            # the two are drawn apart, so their draws are paired in another order
            other = random.Random(1).sample(spread[b][1], len(spread[b][1]))
            interval = _middle([y - x for x, y in zip(spread[a][1], other)])
            differences.append(
                {
                    "first": list(a),
                    "second": list(b),
                    "regret": round(gap, 5),
                    "interval": interval,
                    "says": _verdict(interval, margin),
                }
            )
    return {
        "band": [low, high],
        "margin": margin,
        "cohorts": cohorts,
        "without_a_percentile": dict(without),
        "left_out": left_out,
        "differences": differences,
    }


def _verdict(interval: Sequence[float], margin: float) -> str:
    low, high = interval
    if low > 0 or high < 0:
        more = "second" if low > 0 else "first"
        return f"different: the {more} one's choices cost more"
    if -margin < low and high < margin:
        return "alike within the margin, on what their choices cost"
    return "not told apart: too few players to say they are alike or not"


# --------------------------------------------------------------------------
# In words
# --------------------------------------------------------------------------


def said(s: Mapping[str, Any]) -> str:
    platform, season, fmt, match = s["ladder"]
    head = f"{s['rating']} on {platform} ({season}, {fmt}, {match}): "
    if "why_not" in s:
        return head + f"no percentile, because {s['why_not']}."
    low, high = (100 * x for x in s["interval"])
    return head + (
        f"above {100 * s['below']:.1f}% of {s['of']} ({s['players']} players, taken "
        f"{s['taken'][:10]}; {low:.1f}% to {high:.1f}%)."
    )


def in_words(r: Mapping[str, Any]) -> str:
    low, high = (100 * x for x in r["band"])
    lines = [f"Players above {low:g}% to {high:g}% of their own ladder:"]
    for c in r["cohorts"]:
        cost = "not scored"
        if c["regret"] is not None:
            cost = f"{100 * c['regret']:.1f} points a decision"
            if c["regret_interval"]:
                a, b = (100 * x for x in c["regret_interval"])
                cost += f" ({a:.1f} to {b:.1f})"
        lines.append(
            f"  {', '.join(c['ladder'])}: {c['players']} players, {c['games']} games, "
            f"{c['opponents']} opponents (as mixed as {c['opponent_diversity']:g}); "
            f"their choices cost {cost}; Day 2 reached by {c['day2']} of "
            f"{c['verified_tournaments']} with a verified result."
        )
    for why, n in r["without_a_percentile"].items():
        lines.append(f"  {n} players without a percentile: {why}.")
    for why in r["left_out"]:
        lines.append(f"  Not compared, {why}.")
    for d in r["differences"]:
        a, b = (100 * x for x in d["interval"])
        lines.append(
            f"{d['first'][0]} and {d['second'][0]}: {100 * d['regret']:+.1f} points a "
            f"decision ({a:+.1f} to {b:+.1f}). {d['says'].capitalize()}."
        )
    if not r["differences"]:
        lines.append("Nothing to compare.")
    return "\n".join(lines)


def _demo() -> str:
    """Two made-up ladders on which the same number means different things."""
    where = {"season": "S1", "format": "regmd", "match_format": "bo3"}
    here, there = {"platform": "showdown", **where}, {"platform": "champions", **where}
    doc = {"taken": "2026-12-20T00:00:00Z", "source": "made up", "covers": "everybody"}
    pops = [
        {**here, **doc, "ratings": list(range(1000, 2000))},
        {**there, **doc, "ratings": list(range(1600, 2600))},
    ]
    row = {"rating": 1900, "when": "2026-12-21T00:00:00Z"}
    old = {**here, "season": "S0", **row}
    rows = [
        {
            **w,
            "player": f"{w['platform']}{i}",
            "opponent": f"{(7 * i + g) % 40}",
            "rating": base + 4 * i,
            "when": row["when"],
            "regret": cost + 0.002 * (i % 5) + 0.01 * (g % 3),
            "tournament": {"verified": True, "day2": i % 4 == 0} if i < 12 else None,
        }
        for w, base, cost in ((here, 1900, 0.02), (there, 2500, 0.05))
        for i in range(20)
        for g in range(6)
    ]
    return "\n".join(
        [
            "Made-up numbers, to show what the tool says.",
            "",
            "The same number on two ladders:",
            *("  " + said(standing({**w, **row}, pops)) for w in (here, there)),
            "And on one nobody documented:",
            "  " + said(standing(old, pops)),
            "",
            in_words(compare(rows, pops, (0.88, 0.985), 0.01)),
        ]
    )


def main(argv: Sequence[str] | None = None) -> None:
    p = argparse.ArgumentParser(description="What a rating stands for on its ladder")
    p.add_argument("--demo", action="store_true", help="made-up numbers, no files")
    p.add_argument("--population", type=Path, help="documented populations (.json)")
    p.add_argument("--games", type=Path, help="rated games, one a line (.jsonl)")
    p.add_argument("--band", nargs=2, type=float, metavar=("LOW", "HIGH"))
    p.add_argument("--margin", type=float, help="points a decision that would matter")
    a = p.parse_args(argv)
    if a.demo:
        print(_demo())
        return
    if not (a.population and a.games and a.band and a.margin):
        p.error("give --demo, or --population, --games, --band and --margin")
    try:
        docs = json.loads(a.population.read_text(encoding="utf-8"))
        rows = [
            json.loads(line)
            for line in a.games.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        histories(rows)  # each ladder by itself, or it says what is missing
        low, high = (x / 100 for x in a.band)
        got = compare(
            rows,
            [docs] if isinstance(docs, dict) else docs,
            (low, high),
            a.margin / 100,
        )
    except (OSError, ValueError, KeyError, TypeError) as e:
        sys.exit(f"Not compared: {e}")
    print(in_words(got))


if __name__ == "__main__":
    main()
