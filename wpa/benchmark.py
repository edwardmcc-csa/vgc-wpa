"""Issue 4: the human games the engine is measured on, fixed before anybody measures.

    python -m wpa.benchmark --held data_md2\\held_out --trained data_md2\\battle_logs
        --out benchmark\\regmd
    python -m wpa.benchmark --held ... --trained ... --out benchmark\\regmd --check

From the games held back from training (`wpa.new_games`) it picks two groups:

- `bo3`: whole best-of-three sets, both team sheets open;
- `closed`: single games, to be read with the opponent's sheet hidden.

A game counts only if no model learnt from its pairing of teams (DEFINITIONS section
13). No player and no team is in both groups. `strict` marks the games in which neither
player and neither team is in a single training game: the cleanest, and fewer.

It writes, once, under `--out` (kept local: `benchmark/` is not in git):

- `plan.json`: the games by replay id, with a digest of their exact contents;
- `counts.json`: how many of each, by rating and play style, the rating shares and the
  digest. No player, team or replay id, so this one can be shown;
- `teams_raw.json`: for each play style, teams of these games that are in no training
  game and not in the bot's pool, for games against teams it has never met.

`--check` says whether a frozen game changed or has since been trained on."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
from collections import Counter
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from wpa.team_pool import sides
from wpa.team_sheets import to_id

_SET = re.compile(r'<strong>Game (\d+)</strong> of <a href="/game-bestof3-([^"]+)"')
BANDS = ((1500, "1500+"), (1300, "1300-1499"), (0, "under 1300"))
GROUPS = ("closed", "bo3")  # the scarcer first: it keeps its players and teams


@dataclass(frozen=True)
class Game:
    tag: str
    when: int
    unit: str  # the set, or the game itself
    number: int  # its place in the set
    group: str
    ladder: str  # whose ratings these are; some sets are played off the set ladder
    sha: str
    players: tuple[str, ...]
    teams: tuple[tuple[str, ...], ...]
    ratings: tuple[int | None, ...]
    winner: int | None  # 0 or 1, into players
    packed: tuple[str, ...]

    @property
    def pairing(self) -> tuple:
        return tuple(sorted(self.teams))


def read_games(logs: Mapping[str, Sequence]) -> list[Game]:
    """The games of a `logs_*.json` file, those with both team sheets."""
    out = []
    for tag, (when, log) in logs.items():
        two = sides(log)
        if len(two) != 2:
            continue
        found = _SET.search(log)
        names = [
            to_id(re.search(rf"^\|player\|{s['role']}\|([^|]+)", log, re.M)[1])  # type: ignore[index]
            for s in two
        ]
        won = [i for i, s in enumerate(two) if s["won"]]
        out.append(
            Game(
                tag=tag,
                when=int(when),
                unit=found[2] if found else tag,
                number=int(found[1]) if found else 1,
                group="bo3" if found else "closed",
                ladder="sets" if "bo3" in tag.split("-")[0] else "single games",
                sha=hashlib.sha256(log.encode()).hexdigest(),
                players=tuple(names),
                teams=tuple(s["species"] for s in two),
                ratings=tuple(s["rating"] for s in two),
                winner=won[0] if len(won) == 1 else None,
                packed=tuple(s["packed"] for s in two),
            )
        )
    return out


def read_folder(folder: Path) -> list[Game]:
    out: list[Game] = []
    for path in sorted(folder.glob("logs_*.json")):
        out += read_games(json.loads(path.read_text(encoding="utf-8")))
    return out


def _complete(games: Sequence[Game]) -> bool:
    """A set from its first game to somebody's second win."""
    if games[0].group == "closed":
        return True
    wins: Counter = Counter()
    for n, g in enumerate(games, 1):
        if g.number != n or max(wins.values(), default=0) == 2 or g.winner is None:
            return False
        wins[g.players[g.winner]] += 1
    return max(wins.values()) == 2


def band(ratings: Iterable[int | None]) -> str:
    """By the lower of the two ratings: both players are at least this good."""
    known = [r for r in ratings if r is not None]
    if len(known) < 2:
        return "no rating shown"
    return next(name for low, name in BANDS if min(known) >= low)


def choose(held: Iterable[Game], trained: Iterable[Game]) -> dict[str, Any]:
    """The plan: every set or game that may be measured on, and why the rest not."""
    pairings, teams, players, units_seen = set(), set(), set(), set()
    for g in trained:
        pairings.add(g.pairing)
        teams |= set(g.teams)
        players |= set(g.players)
        units_seen.add(g.unit)
    units: dict[str, list[Game]] = {}
    for g in held:
        units.setdefault(g.unit, []).append(g)
    left_out: Counter = Counter()
    taken: dict[str, set] = {"players": set(), "teams": set()}
    chosen: dict[str, dict] = {}
    for group in GROUPS:
        mine: dict[str, set] = {"players": set(), "teams": set()}
        for unit, games in sorted(units.items()):
            games.sort(key=lambda g: (g.number, g.tag))
            if games[0].group != group:
                continue
            who = {p for g in games for p in g.players}
            what = {t for g in games for t in g.teams}
            if unit in units_seen or any(g.pairing in pairings for g in games):
                left_out["a team pairing the models learnt from"] += 1
            elif any(g.winner is None for g in games):
                left_out["a game without a result"] += 1
            elif not _complete(games):
                left_out["a set not complete"] += 1
            elif who & taken["players"] or what & taken["teams"]:
                left_out["a player or team of the closed-sheet games"] += 1
            else:
                mine["players"] |= who
                mine["teams"] |= what
                chosen[unit] = {
                    "group": group,
                    "strict": not (who & players or what & teams),
                    "band": band(games[0].ratings),
                    "games": {g.tag: g.sha for g in games},
                }
        for kind, found in mine.items():
            taken[kind] |= found
    chosen = dict(sorted(chosen.items()))
    text = json.dumps(chosen, sort_keys=True, separators=(",", ":"))
    return {
        "schema": 1,
        "digest": hashlib.sha256(text.encode()).hexdigest(),
        "units": chosen,
        "left_out": dict(sorted(left_out.items())),
    }


def check(
    plan: Mapping[str, Any], held: Iterable[Game], trained: Iterable[Game]
) -> list[str]:
    """What is no longer as it was frozen, one line each."""
    now = {g.tag: g for g in held}
    pairings, units = set(), set()
    for g in trained:
        pairings.add(g.pairing)
        units.add(g.unit)
    problems = []
    for unit, row in plan["units"].items():
        for tag, sha in row["games"].items():
            g = now.get(tag)
            if g is None:
                problems.append(f"{tag} is missing")
            elif g.sha != sha:
                problems.append(f"{tag} has changed")
            elif unit in units or g.pairing in pairings:
                problems.append(f"{tag} or its pairing of teams was trained on")
    return problems


# --------------------------------------------------------------------------
# What stands in for a place among all players
# --------------------------------------------------------------------------


def rating_shares(
    games: Iterable[Game], lines: Sequence[int] = (1300, 1400, 1500, 1600, 1700)
) -> dict[str, Any]:
    """For each ladder, the share of its players rated at least so much, each player
    once, at their latest rating shown. These are players with a public replay in these
    days, not everybody on the ladder: a stand-in for a percentile, no more."""
    latest: dict[str, dict[str, tuple[int, int]]] = {}
    for g in games:
        for player, rating in zip(g.players, g.ratings):
            if rating is not None:
                seen = latest.setdefault(g.ladder, {})
                seen[player] = max(seen.get(player, (0, 0)), (g.when, rating))
    out = {}
    for ladder, seen in sorted(latest.items()):
        n = len(seen)
        out[ladder] = {
            "players": n,
            "from": min(w for w, _ in seen.values()),
            "to": max(w for w, _ in seen.values()),
            "share_at_least": {
                str(line): round(sum(r >= line for _, r in seen.values()) / n, 4)
                for line in lines
            },
        }
    return out


# --------------------------------------------------------------------------
# Teams nothing has met
# --------------------------------------------------------------------------


def teams_to_play(
    plan: Mapping[str, Any],
    held: Iterable[Game],
    trained: Iterable[Game],
    pool: Iterable[Mapping],
    tags_of: Callable[[str], Collection[str]],
    each: int = 3,
) -> list[dict[str, Any]]:
    """For each play style, `each` teams of the plan's games that are in no training
    game and not in the pool, those of the highest rated players first. A team can
    stand for one style only. The shape is what `wpa.matches --make-pool` reads."""
    known = {t for g in trained for t in g.teams}
    known |= {tuple(sorted(t["species"])) for t in pool}
    tags = {tag for row in plan["units"].values() for tag in row["games"]}
    best: dict[tuple, tuple[int, str]] = {}
    for g in held:
        if g.tag not in tags:
            continue
        for team, rating, packed in zip(g.teams, g.ratings, g.packed):
            if team not in known:
                mine = (rating or 0, packed)
                best[team] = max(best.get(team, (-1, "")), mine)
    order = sorted(best.items(), key=lambda x: (-x[1][0], x[0]))
    styles: dict[str, list] = {}
    for team, (rating, packed) in order:
        free = [s for s in sorted(tags_of(packed)) if len(styles.get(s, ())) < each]
        if free:  # the style with the fewest teams so far
            style = min(free, key=lambda s: len(styles.get(s, ())))
            styles.setdefault(style, []).append(
                {
                    "archetype": style,
                    "species": list(team),
                    "rating": rating,
                    "packed": packed,
                }
            )
    return [t for style in sorted(styles) for t in styles[style]]


# --------------------------------------------------------------------------
# How many sets against people
# --------------------------------------------------------------------------


def chance_to_pass(
    sets: int, true: float, floor: float, per_opponent: int = 1
) -> float:
    """How often a player who wins `true` of their sets gets the lower bound of
    `wpa.human_sets.report` above `floor`, with `sets` sets in all. That bound allows
    any dependence between the sets against one opponent, so `per_opponent` sets
    against each count as little as one."""
    margin = math.sqrt(math.log(20) * per_opponent / sets / 2)
    if per_opponent == 1:
        need = math.floor((floor + margin) * sets + 1e-9) + 1
        logs = [
            math.lgamma(sets + 1)
            - math.lgamma(k + 1)
            - math.lgamma(sets - k + 1)
            + k * math.log(true)
            + (sets - k) * math.log(1 - true)
            for k in range(need, sets + 1)
        ]
        return min(1.0, sum(map(math.exp, logs)))
    # the worst case: every set against one opponent ends the same way
    return chance_to_pass(max(1, sets // per_opponent), true, floor)


def sets_needed(chance: float, true: float, floor: float, per_opponent: int = 1) -> int:
    """The fewest sets from which on such a player passes at least that often."""
    n = 20_000
    while n > 1 and chance_to_pass(
        (n - 1) * per_opponent, true, floor, per_opponent
    ) >= (chance):
        step = max(1, n // 50)
        while (
            step > 1
            and chance_to_pass((n - step) * per_opponent, true, floor, per_opponent)
            < chance
        ):
            step //= 2
        n -= step
    return n * per_opponent


# --------------------------------------------------------------------------
# The files
# --------------------------------------------------------------------------


def counts(plan: Mapping[str, Any], held: Sequence[Game]) -> dict[str, Any]:
    by_tag = {g.tag: g for g in held}
    groups = {}
    for group in GROUPS:
        rows = [r for r in plan["units"].values() if r["group"] == group]
        games = [by_tag[t] for r in rows for t in r["games"]]
        strict = [r for r in rows if r["strict"]]
        groups[group] = {
            "sets": len(rows),
            "games": len(games),
            "players": len({p for g in games for p in g.players}),
            "teams": len({t for g in games for t in g.teams}),
            "by_rating": dict(sorted(Counter(r["band"] for r in rows).items())),
            "strict": {
                "sets": len(strict),
                "games": sum(len(r["games"]) for r in strict),
                "by_rating": dict(sorted(Counter(r["band"] for r in strict).items())),
            },
        }
    return {
        "schema": 1,
        "digest": plan["digest"],
        "groups": groups,
        "left_out": plan["left_out"],
    }


def _once(path: Path, value: Any) -> None:
    text = json.dumps(value, indent=1, ensure_ascii=False) + "\n"
    try:
        with path.open("x", encoding="utf-8") as f:
            f.write(text)
    except FileExistsError:
        raise SystemExit(
            f"{path} is there already. A freeze is never written over: use --check, "
            "or another --out for a new one."
        ) from None


def _tagger() -> Callable[[str], Collection[str]]:  # pragma: no cover - needs Showdown
    from wpa.playstyles import team_tags
    from wpa.team_sheets import load_dexes, sheets_from_log

    dex = load_dexes(Path("pokemon-showdown"))["regmd"]
    return lambda packed: team_tags(
        sheets_from_log("|showteam|p1|" + packed)["p1"], dex
    )


def main(argv: Sequence[str] | None = None) -> None:
    p = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    p.add_argument("--held", type=Path, required=True, help="the held-back games")
    p.add_argument("--trained", type=Path, required=True, help="the training games")
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--pool", type=Path, default=Path("reports/bot/pool_regmd.json"))
    p.add_argument("--no-archetypes", action="store_true", help="skip the play styles")
    p.add_argument("--check", action="store_true", help="compare with the freeze")
    a = p.parse_args(argv)
    held, trained = read_folder(a.held), read_folder(a.trained)
    if a.check:
        plan = json.loads((a.out / "plan.json").read_text(encoding="utf-8"))
        problems = check(plan, held, trained)
        if problems:
            more = f"\n  and {len(problems) - 20} more" if len(problems) > 20 else ""
            raise SystemExit("\n  ".join(["Not as frozen:", *problems[:20]]) + more)
        print(f"Nothing has changed: {len(plan['units']):,} sets and games.")
        return
    a.out.mkdir(parents=True, exist_ok=True)
    plan = choose(held, trained)
    said = counts(plan, held)
    said["ratings_of_players_with_a_replay"] = rating_shares(held)
    teams = None
    if not a.no_archetypes:  # pragma: no cover - needs Showdown
        tags_of = _tagger()
        pool = json.loads(a.pool.read_text(encoding="utf-8"))
        teams = teams_to_play(plan, held, trained, pool, tags_of)
        by_tag = {g.tag: g for g in held}
        for group in GROUPS:
            styles: Counter = Counter()
            for row in plan["units"].values():
                if row["group"] == group:
                    first = by_tag[next(iter(row["games"]))]
                    styles.update({t for x in first.packed for t in tags_of(x)})
            said["groups"][group]["by_play_style"] = dict(sorted(styles.items()))
        said["teams_to_play"] = {
            "digest": hashlib.sha256(
                json.dumps(teams, sort_keys=True).encode()
            ).hexdigest(),
            "by_play_style": dict(
                sorted(Counter(t["archetype"] for t in teams).items())
            ),
        }
    _once(a.out / "plan.json", plan)
    _once(a.out / "counts.json", said)
    if teams is not None:  # pragma: no cover
        _once(a.out / "teams_raw.json", teams)
    print(json.dumps(said, indent=1))


if __name__ == "__main__":
    main()
