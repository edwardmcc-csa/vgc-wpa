"""Issue 17: what a change to your team gains, and what it gives up.

    python -m wpa.team_change build --logs FOLDER --splits SPLITS.json
    python -m wpa.team_change compare my_team.txt new_team.txt
    python -m wpa.team_change points my_team.txt --mon Sneasler

`compare` sets both versions against the same few hundred teams that people
really bring: for each Pokemon you changed, which of theirs it now beats one on
one and which it no longer does, and the change over whole teams with a 95%
interval that draws whole opposing teams. `points` looks for better stat points
on half of those teams and judges what it finds on the other half, so a find
that only fits the teams it was tuned on shows.

Your files are only read. Every version you compare is also kept, by date and
content, in `reports\\team_versions`, and no kept file is ever written over.

A duel leaves out partners, Protect and switching (`wpa.duels`), so this says
where a change helps. It doesn't say how many more games you'd win; the bot's
own games do (`wpa.matches`). See docs/TEAM-CHANGE.md.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import subprocess
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Sequence
from dataclasses import astuple, dataclass, field, replace
from datetime import date
from pathlib import Path

import numpy as np

from wpa.duels import Duel
from wpa.team_check import MAX_STAT, MAX_TOTAL, SHORT, STATS
from wpa.team_sheets import SheetMon, sheets_from_log, to_id

FIELD = Path("reports/field_regmd.json")
VERSIONS = Path("reports/team_versions")
NONE = (0,) * 6
TRADE = 0.05  # Speed given up against this share of the field is worth a warning

# our Pokemon against each of these, one on one
Judge = Callable[[SheetMon, Sequence[SheetMon]], Sequence[Duel]]


@dataclass(frozen=True)
class FieldTeam:
    mons: tuple[SheetMon, ...]
    kinds: tuple[str, ...] = ()  # its play styles (docs/PLAYSTYLES.md)


Interval = tuple[float, float, float]


@dataclass
class MonChange:
    before: float  # the share of their Pokemon it beats one on one
    after: float
    change: Interval
    first_before: float  # the share of their Pokemon it moves before
    first_after: float
    gained: Counter = field(
        default_factory=Counter
    )  # their sets, and on how many teams
    lost: Counter = field(default_factory=Counter)


@dataclass
class Comparison:
    mons: dict[int, MonChange]
    # the share of their six that somebody of ours beats, after less before
    team: Interval
    kinds: dict[str, tuple[float, float, float, int]]  # the same by play style
    teams: int


def read_team(text: str) -> list[SheetMon]:
    """A team paste as sheet entries, with its stat points."""
    from wpa.replay import parse_team

    return [
        SheetMon(
            i,
            to_id(m["species"]),
            to_id(m["item"]),
            to_id(m["ability"]),
            tuple(to_id(x) for x in m["moves"]),
            to_id(m["nature"]),
            tuple(int(m["evs"].get(k, 0)) for k in STATS),
        )
        for i, m in enumerate(parse_team(text), start=1)
    ]


def changes(old: Sequence[SheetMon], new: Sequence[SheetMon]) -> dict[int, list[str]]:
    """What differs, by position (from 0), in words."""
    if len(old) != len(new):
        raise ValueError(f"the teams have {len(old)} and {len(new)} Pokemon")
    out: dict[int, list[str]] = {}
    for i, (a, b) in enumerate(zip(old, new)):
        said = []
        if a.species != b.species:
            said.append(f"{a.species} -> {b.species}")
        for what in ("item", "ability", "nature"):
            x, y = getattr(a, what), getattr(b, what)
            if x != y:
                said.append(f"{what} {x or 'none'} -> {y or 'none'}")
        gone = [m for m in a.moves if m not in b.moves]
        come = [m for m in b.moves if m not in a.moves]
        if gone or come:
            said.append(f"{', '.join(gone) or 'none'} -> {', '.join(come) or 'none'}")
        moved = [
            f"{SHORT[k]} {x} -> {y}"
            for k, x, y in zip(STATS, a.sps or NONE, b.sps or NONE)
            if x != y
        ]
        if moved:
            said.append("points " + ", ".join(moved))
        if said:
            out[i] = said
    return out


# what these do isn't in a duel (`wpa.duels`): healing, and things that work once
NOT_IN_A_DUEL = {
    "sitrusberry",
    "leftovers",
    "lumberry",
    "whiteherb",
    "mentalherb",
    "blacksludge",
    "rockyhelmet",
    "safetygoggles",
    "covertcloak",
    "clearamulet",
    "ejectbutton",
    "ejectpack",
    "redcard",
    "shedshell",
    "powerherb",
    "throatspray",
    "weaknesspolicy",
    "electricseed",
    "grassyseed",
    "mistyseed",
    "psychicseed",
}


def unseen(
    old: Sequence[SheetMon],
    new: Sequence[SheetMon],
    category: Callable[[str], str],
    names: Callable[[str], str] = str,
) -> list[str]:
    """What changes that a duel can't see: support moves (Protect among them) and
    items that heal or work once."""
    out = []
    for i in changes(old, new):
        a, b = old[i], new[i]
        for word, x, y in (("gives up", a, b), ("gains", b, a)):
            out += [
                f"{names(b.species)} {word} {m}"
                for m in x.moves
                if m not in y.moves and category(m) == "Status"
            ]
            if x.item != y.item and x.item in NOT_IN_A_DUEL:
                out.append(f"{names(b.species)} {word} {x.item}")
    return out


def interval(values: Sequence[float], draws: int = 2000, seed: int = 17) -> Interval:
    """The mean, and a 95% interval that draws whole opposing teams."""
    a = np.asarray(values, float)
    pick = np.random.default_rng(seed).integers(0, len(a), (draws, len(a)))
    got = np.sort(a[pick].mean(axis=1))
    return (
        float(a.mean()),
        float(got[int(0.025 * draws)]),
        float(got[int(0.975 * draws) - 1]),
    )


def _sets(teams: Sequence[FieldTeam]) -> list[SheetMon]:
    """Every different set in the field, once."""
    return list(dict.fromkeys(_bare(m) for t in teams for m in t.mons))


def _bare(m: SheetMon) -> SheetMon:
    return replace(m, position=0, moves=tuple(sorted(m.moves)))


def _duels(mon: SheetMon, sets: Sequence[SheetMon], judge: Judge) -> dict:
    return dict(zip(sets, judge(mon, sets)))


def compare(
    old: Sequence[SheetMon],
    new: Sequence[SheetMon],
    teams: Sequence[FieldTeam],
    judge: Judge,
) -> Comparison:
    """Both versions against the same teams."""
    if len(teams) < 2:
        raise ValueError("the field needs two teams at least")
    sets, moved = _sets(teams), changes(old, new)
    was = [_duels(m, sets, judge) for m in old]
    now = [_duels(m, sets, judge) if i in moved else was[i] for i, m in enumerate(new)]
    a, b = ([{f: d.value for f, d in one.items()} for one in x] for x in (was, now))

    def first(duels: dict) -> float:
        return float(np.mean([[duels[_bare(m)].first for m in t.mons] for t in teams]))

    mons = {}
    for i in moved:
        x = [float(np.mean([a[i][_bare(m)] for m in t.mons])) for t in teams]
        y = [float(np.mean([b[i][_bare(m)] for m in t.mons])) for t in teams]
        row = MonChange(
            float(np.mean(x)),
            float(np.mean(y)),
            interval([q - p for p, q in zip(x, y)]),
            first(was[i]),
            first(now[i]),
        )
        for t in teams:
            for m in {_bare(m) for m in t.mons}:
                if a[i][m] <= 0.5 < b[i][m]:
                    row.gained[m] += 1
                elif b[i][m] <= 0.5 < a[i][m]:
                    row.lost[m] += 1
        mons[i] = row

    def covered(wins, t: FieldTeam) -> float:
        return float(np.mean([max(w[_bare(m)] for w in wins) for m in t.mons]))

    diff = [covered(b, t) - covered(a, t) for t in teams]
    by: dict[str, list[float]] = defaultdict(list)
    for t, d in zip(teams, diff):
        for k in t.kinds:
            by[k].append(d)
    return Comparison(
        mons,
        interval(diff),
        {k: (*interval(v), len(v)) for k, v in sorted(by.items())},
        len(teams),
    )


# --------------------------------------------------------------------------
# Stat points
# --------------------------------------------------------------------------


@dataclass
class Found:
    mon: SheetMon
    before: float  # the share of their Pokemon beaten, on the teams held back
    after: float
    change: Interval
    searched: int
    judged: int


def best_points(
    mon: SheetMon,
    teams: Sequence[FieldTeam],
    judge: Judge,
    seed: int = 17,
    speed: bool = False,
) -> Found:
    """Stat points that win more duels, moved a few at a time from where they
    are. Speed stays as it is unless `speed`: moving first is worth more in
    doubles than a duel can show. Searched on half of the teams and judged on the
    other half; the points it had stay unless the found ones are better on both."""
    order = list(teams)
    random.Random(seed).shuffle(order)
    half = len(order) // 2
    look, held = order[:half], order[half:]
    if not look or not held:
        raise ValueError("the field needs two teams at least")
    weight = Counter(_bare(m) for t in look for m in t.mons)
    sets = list(weight)
    seen: dict[tuple[int, ...], float] = {}

    def worth(points: tuple[int, ...]) -> float:
        if points not in seen:
            total = 0.0
            for f, d in zip(sets, judge(replace(mon, sps=points), sets)):
                # a race that isn't won yet still counts a little when it is
                # closer: attacks they need, less those that we need
                close = (min(d.theirs, 6) - min(d.ours, 6)) / 6
                total += weight[f] * (d.value + 0.05 * close)
            seen[points] = total / sum(weight.values())
        return seen[points]

    start = tuple(mon.sps or NONE)
    here = start
    open_ = range(6 if speed else 5)  # Speed is the last of the six
    for step in (16, 8, 4, 2, 1):
        while True:
            near = []
            free = MAX_TOTAL - sum(here)
            for j in open_:
                if free >= step and here[j] + step <= MAX_STAT:
                    near.append(_moved(here, None, j, step))
                near += [
                    _moved(here, i, j, step)
                    for i in open_
                    if i != j and here[i] >= step and here[j] + step <= MAX_STAT
                ]
            best = max(near, key=worth, default=here)
            if worth(best) <= worth(here) + 1e-9:
                break
            here = best

    def on_held(points: tuple[int, ...]) -> list[float]:
        w = _duels(replace(mon, sps=points), _sets(held), judge)
        return [float(np.mean([w[_bare(m)].value for m in t.mons])) for t in held]

    x, y = on_held(start), on_held(here)
    if np.mean(y) <= np.mean(x):
        here, y = start, x
    return Found(
        mon if here == start else replace(mon, sps=here),
        float(np.mean(x)),
        float(np.mean(y)),
        interval([q - p for p, q in zip(x, y)]),
        len(look),
        len(held),
    )


def _moved(points, i: int | None, j: int, n: int) -> tuple[int, ...]:
    out = list(points)
    if i is not None:
        out[i] -= n
    out[j] += n
    return tuple(out)


# --------------------------------------------------------------------------
# The field, the versions, the rules
# --------------------------------------------------------------------------


def teams_from(
    logs: Iterable[tuple[str, str]], kinds: Callable[[Sequence[SheetMon]], Iterable]
) -> list[FieldTeam]:
    """The teams in these games (tag, log), each player's once. Names are used
    for that and not kept."""
    from wpa.bring import players

    out: dict[tuple, FieldTeam] = {}
    for _tag, log in logs:
        names = players(log)
        for role, mons in sheets_from_log(log).items():
            if len(mons) == 6:
                key = (to_id(names.get(role, "")), frozenset(_bare(m) for m in mons))
                if key not in out:
                    out[key] = FieldTeam(tuple(mons), tuple(sorted(kinds(mons))))
    return list(out.values())


def read_logs(folder: Path, splits: Path | None = None) -> list[tuple[str, str]]:
    """The games (tag, log) in a folder's `logs_*.jsonl` and `logs_*.json`. With
    `splits` (the split file) only its training games: the test split stays
    closed."""
    from wpa.new_games import _records

    out = {r["id"]: r["log"] for r in _records(folder, Counter())}
    for path in sorted(folder.glob("logs_*.json")):
        for tag, (_when, log) in json.loads(path.read_text("utf-8")).items():
            out[tag] = log
    if splits is not None:
        where = json.loads(splits.read_text(encoding="utf-8"))["games"]
        out = {t: log for t, log in out.items() if where.get(t) == "train"}
    return sorted(out.items())


def save_field(teams: Sequence[FieldTeam], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = [{"kinds": t.kinds, "mons": [astuple(m) for m in t.mons]} for t in teams]
    path.write_text(json.dumps(data), encoding="utf-8")


def read_field(path: Path) -> list[FieldTeam]:
    return [
        FieldTeam(
            tuple(
                SheetMon(n, sp, it, ab, tuple(mv), nat, tuple(pts) if pts else None)
                for n, sp, it, ab, mv, nat, pts in t["mons"]
            ),
            tuple(t["kinds"]),
        )
        for t in json.loads(path.read_text(encoding="utf-8"))
    ]


def keep_version(text: str, folder: Path, name: str, today: str = "") -> Path:
    """The team, kept once by its content; never over another file."""
    mark = hashlib.sha256(text.encode("utf-8")).hexdigest()[:10]
    folder.mkdir(parents=True, exist_ok=True)
    had = sorted(folder.glob(f"*-{mark}.txt"))
    if had:
        return had[0]
    path = folder / f"{today or date.today().isoformat()}-{name}-{mark}.txt"
    with path.open("x", encoding="utf-8") as f:
        f.write(text)
    return path


def not_allowed(text: str, fmt: str, showdown: Path) -> list[str]:
    """What Showdown's own team check says against it, one line each: a move it
    can't learn, an item twice, too many points."""
    from wpa.durations import showdown_for
    from wpa.replay import _packed, parse_team

    packed = "]".join(_packed(m) for m in parse_team(text))
    got = subprocess.run(
        [
            "node",
            str(showdown_for(fmt, showdown) / "pokemon-showdown"),
            "validate-team",
            f"gen9championsvgc2026{fmt}bo3",
        ],
        input=packed,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    if got.returncode == 0:
        return []
    return [x for x in got.stderr.split("\n") if x.strip()] or ["not allowed"]


def judge_from(dex, calc, usage) -> Judge:  # pragma: no cover - the calculator
    """Duels at full hit points, nothing on the field, each opposing set with the
    stat points people most often run."""
    from wpa.duels import fighters, table

    def side(mons: Sequence[SheetMon]):
        fresh = {"hp_fraction": 1.0, "fainted": False}
        return fighters([{**fresh, "item": m.item} for m in mons], mons, dex, usage)

    def of(mon: SheetMon, foes: Sequence[SheetMon]) -> list[Duel]:
        got = table(side([mon]), side(foes), dex, calc)
        return [got.get((0, j), Duel(99, 99, 0.5)) for j in range(len(foes))]

    return of


# --------------------------------------------------------------------------
# The command line
# --------------------------------------------------------------------------


def _points(sps: Sequence[int] | None) -> str:
    return " / ".join(f"{n} {SHORT[k]}" for k, n in zip(STATS, sps or NONE) if n)


def say(
    got: Comparison,
    old,
    new,
    names: Callable[[str], str],
    not_counted: Sequence[str] = (),
) -> str:
    def few(c: Counter) -> list[str]:
        same: Counter = Counter()
        for m, n in c.items():
            same[names(m.species) + (f" @ {m.item}" if m.item else "")] += n
        return [
            f"    {who} (on {n} of {got.teams} teams)" for who, n in same.most_common(8)
        ]

    out = []
    for i, said in changes(old, new).items():
        row = got.mons[i]
        d, lo, hi = row.change
        out.append(f"{names(new[i].species)}: {'; '.join(said)}")
        out.append(
            f"  beats {row.after:.1%} of their Pokemon one on one, before "
            f"{row.before:.1%} ({d:+.1%}, 95% interval {lo:+.1%} to {hi:+.1%})"
        )
        out.append(
            f"  moves first against {row.first_after:.0%} of them, before "
            f"{row.first_before:.0%}"
        )
        for title, c in (("now beats", row.gained), ("no longer beats", row.lost)):
            if c:
                out += [f"  {title}:", *few(c)]
    d, lo, hi = got.team
    verdict = (
        "more good matchups"
        if lo > 0
        else "fewer good matchups"
        if hi < 0
        else "no clear difference"
    )
    for row in got.mons.values():
        quicker = row.first_after - row.first_before
        if abs(quicker) >= TRADE and quicker * d < 0:
            verdict = (
                "a trade between Speed and duels. Moving first is worth more in "
                "doubles than a duel shows, so only games can settle it"
            )
    out.append(
        f"\nThe whole team has a good matchup for {d:+.1%} of their six "
        f"({lo:+.1%} to {hi:+.1%}): {verdict}"
    )
    out += [
        f"  against {k}: {m:+.1%} ({a:+.1%} to {b:+.1%}), {n} teams"
        for k, (m, a, b, n) in got.kinds.items()
        if n >= 20
    ]
    if not_counted:
        out.append(
            "\nNot counted, because a duel can't see it, so weigh it yourself: "
            + "; ".join(not_counted)
        )
    return "\n".join(out)


def main(argv: Sequence[str] | None = None) -> None:  # pragma: no cover
    from wpa.damage import Calc, for_format
    from wpa.durations import FORMAT_MODS, showdown_for
    from wpa.playstyles import team_tags
    from wpa.spreads import UsageStore
    from wpa.team_sheets import load_dex

    p = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    p.add_argument("what", choices=("build", "compare", "points"))
    p.add_argument("teams", nargs="*", help="team pastes: the old one, the new one")
    p.add_argument("--mon", default="", help="points: which Pokemon")
    p.add_argument("--speed", action="store_true", help="points: move Speed too")
    p.add_argument("--logs", type=Path, help="build: a folder of games")
    p.add_argument("--splits", type=Path, help="build: from its training games only")
    p.add_argument("--field", type=Path, default=FIELD)
    p.add_argument("--most", type=int, default=300, help="opposing teams at most")
    p.add_argument("--format", default="regmd")
    p.add_argument("--usage", type=Path, default=Path("usage_stats"))
    p.add_argument("--showdown", type=Path, default=Path("pokemon-showdown"))
    p.add_argument("--versions", type=Path, default=VERSIONS)
    a = p.parse_args(argv)
    dex = load_dex(showdown_for(a.format, a.showdown), FORMAT_MODS[a.format])

    def names(sp: str) -> str:
        return dex.species.get(sp, {}).get("name", sp)

    if a.what == "build":
        if a.logs is None or not a.logs.is_dir():
            p.error("build needs --logs with a folder of games")

        teams = teams_from(read_logs(a.logs, a.splits), lambda t: team_tags(t, dex))
        save_field(teams, a.field)
        print(f"{a.field}: {len(teams)} teams")
        return
    if not a.field.exists():
        raise SystemExit(f"no field at {a.field}: build it first")
    if len(a.teams) != (2 if a.what == "compare" else 1):
        p.error("compare needs two team files, points one")
    texts = [Path(t).read_text(encoding="utf-8") for t in a.teams]
    for path, text in zip(a.teams, texts):
        bad = not_allowed(text, a.format, a.showdown)
        if bad:
            raise SystemExit(f"{path} isn't allowed:\n  " + "\n  ".join(bad))
        keep_version(text, a.versions, Path(path).stem)
    teams = read_field(a.field)
    if len(teams) > a.most:
        teams = random.Random(17).sample(teams, a.most)
    fmt = f"gen9championsvgc2026{a.format}bo3-0"
    usage = UsageStore(a.usage).for_game(fmt, f"|t:|{int(_now())}\n")
    judge = judge_from(dex, for_format(Calc(), a.format), usage)
    old = read_team(texts[0])
    if a.what == "compare":
        new = read_team(texts[1])
        if not changes(old, new):
            raise SystemExit("the two teams are the same")
        blind = unseen(
            old, new, lambda m: dex.moves.get(m, {}).get("category", ""), names
        )
        print(say(compare(old, new, teams, judge), old, new, names, blind))
        return
    mon = next((m for m in old if m.species == to_id(a.mon)), None)
    if mon is None:
        raise SystemExit(f"{a.mon or 'no Pokemon'} is not on this team: use --mon")
    got = best_points(mon, teams, judge, speed=a.speed)
    print(f"{names(mon.species)}, {mon.nature}: {_points(mon.sps)}")
    if got.mon == mon:
        print("Nothing better was found that also held on the teams kept aside.")
        return
    d, lo, hi = got.change
    print(f"  try {_points(got.mon.sps)}")
    print(
        f"  beats {got.after:.1%} of their Pokemon one on one, before "
        f"{got.before:.1%} ({d:+.1%}, 95% interval {lo:+.1%} to {hi:+.1%}), on "
        f"{got.judged} teams that weren't used to find it"
    )


def _now() -> float:  # pragma: no cover
    import time

    return time.time()


if __name__ == "__main__":  # pragma: no cover
    main()
