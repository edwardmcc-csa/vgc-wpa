"""Issue 103: a team at preview that somebody else was seen with before.

Teams get published and copied, often with the same sets. The guess at a hidden
set (`wpa.set_inference`) takes each Pokemon by itself. Here the six together are
looked up among the teams of the training games: when another player brought the
same six, the sets they had become more likely, for the same Pokemon.

A match is no proof. How often it is a copy (`Keep.copied`, by how many players
had the six), and how often a copy keeps a set (`exact`) or only its item
(`item`), is learned from the training games, each player's team against those of
the others. During a game a teammate that differs speaks against a copy, and one
that fits speaks for it. A set that the game contradicts is dropped, and a share
is always kept for a set nobody was seen with, both as without this.

On for the ladder bot in Reg M-D (`--no-known-teams` leaves it out), and with
`--known-teams` for the local runs; it needs the whole sets. The file is built on
this computer and holds teams and how many players had them, no names:

    python -m wpa.known_teams build
    python -m wpa.known_teams check
"""

from __future__ import annotations

import argparse
import json
import math
from collections import Counter, defaultdict
from collections.abc import Collection, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from wpa.set_inference import FullSet, SetBook, Shown, ratio
from wpa.team_sheets import Dex

DEFAULT = Path("reports/teams_regmd.json")
FROM = (1, 2, 3, 6)  # a match by this many players or more: its own chance
CHANGED = 0.02  # at least this share of a copy's sets is another one
MOST = 300  # versions of one team looked at, the commonest first

Six = tuple[str, ...]
Sheet = tuple[FullSet, ...]  # one set for each of the six, in their order
Row = tuple[str, Six, Sheet]  # a player, the six (sorted) and what they held


@dataclass(frozen=True)
class Keep:
    """What a match is worth."""

    exact: float  # a copied team: this Pokemon has the very same set
    item: float  # another set, with the same item
    copied: tuple[float, ...]  # it is a copy, by how many players had the six


@dataclass(frozen=True)
class Known:
    players: int
    sheets: tuple[tuple[Sheet, int], ...]  # each version, by how many players


@dataclass
class TeamBook:
    teams: dict[Six, Known]
    keep: Keep
    games: int = 0

    def find(self, species: Sequence[str]) -> tuple[Known, list[int]] | None:
        """The team of these six, and where each of them is in its sheets."""
        order = sorted(range(len(species)), key=lambda i: species[i])
        known = self.teams.get(tuple(species[i] for i in order))
        if known is None:
            return None
        place = [0] * len(order)
        for k, i in enumerate(order):
            place[i] = k
        return known, place


def _bucket(players: int) -> int:
    return max(k for k, n in enumerate(FROM) if players >= n)


def _fits(s: FullSet, shown: Shown) -> bool:
    return (
        set(shown.moves) <= set(s.moves)
        and shown.item in ("", s.item)
        and shown.ability in ("", s.ability)
    )


def _for_a_copy(
    counts: Mapping[FullSet, float], shown: Shown, sets: Sequence[FullSet], keep: Keep
) -> np.ndarray:
    """How much more likely `shown` is from a copy of each of `sets` than from
    anybody's Pokemon of this species."""
    other = 1 - keep.exact - keep.item
    if shown == Shown(choices=shown.choices):
        return np.ones(len(sets))
    of_item: dict[str, float] = defaultdict(float)
    fit_item: dict[str, float] = defaultdict(float)
    for s, n in counts.items():
        of_item[s.item] += n
        if _fits(s, shown):
            fit_item[s.item] += n
    share = math.fsum(fit_item.values()) / math.fsum(of_item.values())
    if share <= 0:  # nobody was seen with it: no copy has this set
        return np.full(len(sets), other)
    return np.array(
        [
            other
            + keep.exact * _fits(s, shown) / share
            + keep.item * fit_item[s.item] / (of_item[s.item] or 1.0) / share
            for s in sets
        ]
    )


def leaning(
    teams: TeamBook, book: SetBook, rows: Sequence[tuple[str, bool, Shown]]
) -> list[SetBook] | None:
    """For each of the six its own book of sets, leaning to the known team as far
    as the teammates let it; None when the six are not known. What the Pokemon
    itself has shown is left to `set_inference.believe`."""
    found = teams.find([sp for sp, _seen, _sh in rows])
    if found is None or any(not book.counts.get(sp) for sp, _seen, _sh in rows):
        return None
    known, place = found
    keep = teams.keep
    copied = keep.copied[_bucket(known.players)]
    weight = np.array([n for _s, n in known.sheets], float)
    weight /= weight.sum()
    theirs = [[sheet[k] for sheet, _n in known.sheets] for k in place]
    says = np.array(
        [
            _for_a_copy(book.counts[sp], sh, sets, keep)
            for (sp, _seen, sh), sets in zip(rows, theirs)
        ]
    )
    other = 1 - keep.exact - keep.item
    out = []
    for i, (sp, _seen, _sh) in enumerate(rows):
        by_mates = np.delete(says, i, axis=0).prod(axis=0)
        each = copied * weight * by_mates
        each /= each.sum() + (1 - copied)
        counts = book.counts[sp]
        exact: dict[FullSet, float] = defaultdict(float)
        item: dict[str, float] = defaultdict(float)
        for s, w in zip(theirs[i], each):
            exact[s] += keep.exact * w
            item[s.item] += keep.item * w
        of_item: dict[str, float] = defaultdict(float)
        for s, n in counts.items():
            of_item[s.item] += n
        # `believe` gives a set nobody was seen with as many parts as there are
        # kinds of sets, so the sets of the match are put in on that scale
        whole = math.fsum(counts.values()) + len(counts)
        scale = whole / (1 - float(each.sum()) * (1 - other))
        more = {
            s: n + scale * item[s.item] * n / of_item[s.item] for s, n in counts.items()
        }
        for s, w in exact.items():
            more[s] = more.get(s, 0.0) + scale * w
        out.append(SetBook({sp: more}, book.pull, book.games))
    return out


# --------------------------------------------------------------------------
# What is learned
# --------------------------------------------------------------------------


def fit(rows: Iterable[Row], book: SetBook, steps: int = 30) -> Keep:
    """`Keep` from these players' teams, each against the same six of the others
    (expectation maximization). Everybody's own team is left out of what it is
    compared with."""
    by_six: dict[Six, list[tuple[str, Sheet]]] = defaultdict(list)
    for who, six, sheet in dict.fromkeys(rows):
        by_six[six].append((who, sheet))
    items: dict[str, dict[str, float]] = {}  # each item's players
    totals = {}
    for sp, counts in book.counts.items():
        items[sp] = defaultdict(float)
        for s, n in counts.items():
            items[sp][s.item] += n
        totals[sp] = math.fsum(counts.values())
    cases = []  # (bucket, weights, same set over its share, same item over its)
    for six, had in by_six.items():
        if len({who for who, _s in had}) < 2 or any(sp not in totals for sp in six):
            continue
        for who, sheet in had:
            others = Counter(s for w, s in had if w != who)
            n = len({w for w, _s in had if w != who})
            if not others:
                continue
            versions = others.most_common(MOST)
            weight = np.array([k for _s, k in versions], float)
            same = np.zeros((len(versions), len(six)))
            item = np.zeros_like(same)
            for i, sp in enumerate(six):
                mine = sheet[i]
                total = max(1.0, totals[sp] - 1)
                share = max(1.0, book.counts[sp].get(mine, 0.0) - 1) / total
                of_item = max(1.0, items[sp][mine.item] - 1) / total
                for j, (theirs, _k) in enumerate(versions):
                    same[j, i] = (theirs[i] == mine) / share
                    item[j, i] = (theirs[i].item == mine.item) / of_item
            cases.append((_bucket(n), weight / weight.sum(), same, item))
    exact, by_item, copied = 0.5, 0.2, np.full(len(FROM), 0.5)
    for _ in range(steps if cases else 0):
        kept, of_copies = np.zeros(2), 0.0
        copies, seen = np.zeros(len(FROM)), np.zeros(len(FROM))
        for b, weight, same, item in cases:
            parts = exact * same + by_item * item + (1 - exact - by_item)
            each = copied[b] * weight * parts.prod(axis=1)
            each /= each.sum() + (1 - copied[b])
            copies[b] += each.sum()
            seen[b] += 1
            kept += [
                float(each @ (exact * same / parts).sum(axis=1)),
                float(each @ (by_item * item / parts).sum(axis=1)),
            ]
            of_copies += float(each.sum()) * same.shape[1]
        kept /= max(of_copies, 1e-9)
        # a changed set stays possible, however few were seen
        kept *= min(1.0, (1 - CHANGED) / max(float(kept.sum()), 1e-9))
        exact, by_item = (float(x) for x in kept)
        # two teams' worth of doubt, so that few cases never look certain
        copied = (copies + 1) / (seen + 2)
    return Keep(round(exact, 4), round(by_item, 4), tuple(np.round(copied, 4).tolist()))


def collect(rows: Iterable[Row], keep: Keep, games: int = 0) -> TeamBook:
    """The teams with how many players had each version; the names end here."""
    by_six: dict[Six, set[tuple[str, Sheet]]] = defaultdict(set)
    for who, six, sheet in rows:
        by_six[six].add((who, sheet))
    teams = {}
    for six, had in sorted(by_six.items()):
        versions = Counter(s for _who, s in had)
        ranked = sorted(versions.items(), key=lambda kv: (-kv[1], str(kv[0])))
        teams[six] = Known(len({who for who, _s in had}), tuple(ranked[:MOST]))
    return TeamBook(teams, keep, games)


def rows_of(games: Iterable[tuple[str, str]]) -> Iterator[Row]:
    """Each side's player, six and sets, from games with open team sheets."""
    from wpa.bring import players
    from wpa.set_inference import _set_of
    from wpa.team_sheets import sheets_from_log, to_id

    for _tag, log in games:
        names = players(log)
        for role, mons in sheets_from_log(log).items():
            if len(mons) != 6 or any(len(m.moves) != 4 for m in mons):
                continue
            order = sorted(mons, key=lambda m: m.species)
            yield (
                to_id(names.get(role, "")),
                tuple(m.species for m in order),
                tuple(_set_of(m) for m in order),
            )


def save(book: TeamBook, path: Path) -> None:
    """Every set is written once for its species and then named by number."""
    sets: dict[str, dict[FullSet, int]] = defaultdict(dict)
    teams = []
    for six, known in book.teams.items():
        sheets = [
            [n, [sets[sp].setdefault(s, len(sets[sp])) for sp, s in zip(six, sheet)]]
            for sheet, n in known.sheets
        ]
        teams.append([list(six), known.players, sheets])
    data = {
        "games": book.games,
        "keep": {
            "exact": book.keep.exact,
            "item": book.keep.item,
            "copied": list(book.keep.copied),
        },
        "sets": {
            sp: [[list(s.moves), s.item, s.ability, s.nature] for s in had]
            for sp, had in sorted(sets.items())
        },
        "teams": teams,
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


def load(path: Path) -> TeamBook:
    data = json.loads(path.read_text(encoding="utf-8"))
    sets = {
        sp: [FullSet(tuple(m), i, a, nature) for m, i, a, nature in had]
        for sp, had in data["sets"].items()
    }
    teams = {
        tuple(six): Known(
            players,
            tuple(
                (tuple(sets[sp][k] for sp, k in zip(six, picks)), n)
                for n, picks in sheets
            ),
        )
        for six, players, sheets in data["teams"]
    }
    keep = data["keep"]
    return TeamBook(
        teams, Keep(keep["exact"], keep["item"], tuple(keep["copied"])), data["games"]
    )


# --------------------------------------------------------------------------
# How good it is
# --------------------------------------------------------------------------


@dataclass
class Tally:
    """For each best-of-three set (its games are not independent): the squared
    error, how many Pokemon were asked about, and of what was hidden how much was
    among as many of the likeliest."""

    error: dict[str, tuple[float, int]] = field(default_factory=dict)
    right: dict[str, tuple[float, int]] = field(default_factory=dict)

    def add(self, cluster: str, given: Mapping[str, float], truth: set[str]) -> None:
        chance = {x: min(1.0, given.get(x, 0.0)) for x in sorted(truth | set(given))}
        err = math.fsum((p - (x in truth)) ** 2 for x, p in chance.items())
        a, n = self.error.get(cluster, (0.0, 0))
        self.error[cluster] = (a + err, n + 1)
        top = sorted(chance, key=lambda x: -chance[x])[: len(truth)]
        a, n = self.right.get(cluster, (0.0, 0))
        good = sum(x in truth and chance[x] > 0 for x in top)
        self.right[cluster] = (a + good, n + len(truth))


@dataclass
class Check:
    """Held-out questions about what was hidden, before and with the teams."""

    sides: int = 0
    matched: int = 0
    tallies: dict[tuple[str, str, str], Tally] = field(default_factory=dict)

    def of(self, when: str, way: str, what: str) -> Tally:
        return self.tallies.setdefault((when, way, what), Tally())


def check(
    games: Iterable[tuple[str, str]],
    teams: TeamBook,
    book: SetBook,
    dex: Dex,
    strangers: Collection[str] | None = None,
) -> Check:
    """Both sides of these games with open sheets, their sheet hidden: at team
    preview and at every turn's start, each Pokemon's hidden moves and item, in
    the games where the six are known. With `strangers` only sides whose player
    is one of them: a player's own earlier team is then no help."""
    from wpa.bring import players
    from wpa.features import unit_of
    from wpa.set_inference import _shown_by_turn, _team
    from wpa.team_sheets import sheets_from_log, to_id

    out = Check()
    for tag, log in games:
        sheets = sheets_from_log(log)
        if set(sheets) != {"p1", "p2"}:
            continue
        names, cluster = players(log), unit_of(tag, log)[0]
        for viewer, by_turn in _shown_by_turn(log, dex).items():
            them = "p2" if viewer == "p1" else "p1"
            if strangers is not None and to_id(names.get(them, "")) not in strangers:
                continue
            species = [m.species for m in sheets[them]]
            out.sides += 1
            if teams.find(species) is None:
                continue
            out.matched += 1
            at = {0: [(sp, False, Shown()) for sp in species], **by_turn}
            for turn, rows in at.items():
                when = "preview" if turn == 0 else "turns"
                for way, known in (("before", None), ("with", teams)):
                    beliefs = _team(book, rows, teams=known)
                    for b, truth in zip(beliefs, sheets[them]):
                        shown = set(b.shown.moves)
                        hidden = set(truth.moves) - shown
                        if hidden:
                            moves = {
                                m: p for m, p in b.moves().items() if m not in shown
                            }
                            out.of(when, way, "move").add(cluster, moves, hidden)
                        if not b.shown.item:
                            out.of(when, way, "item").add(
                                cluster, b.items(), {truth.item}
                            )
    return out


def report(found: Check) -> str:
    share = 100 * found.matched / max(1, found.sides)
    lines = [f"{found.sides} teams, {found.matched} with a known six ({share:.0f}%)"]
    for when in ("preview", "turns"):
        for what in ("item", "move"):
            a, b = (found.of(when, w, what) for w in ("before", "with"))
            if not a.error:
                continue
            old, new = ratio(a.right)[0], ratio(b.right)[0]
            more, lo, hi = ratio(b.right, a.right)
            gap, gl, gh = ratio(b.error, a.error)
            lines.append(
                f"{when:8s} {what}s right {100 * old:.1f}% -> {100 * new:.1f}% "
                f"({100 * more:+.1f}, {100 * lo:+.1f} to {100 * hi:+.1f}); squared "
                f"error {gap:+.3f} ({gl:+.3f} to {gh:+.3f})"
            )
    return "\n".join(lines)


def _games(logs: Path, splits: Path, split: str) -> Iterator[tuple[str, str]]:
    from wpa.policy_data import _iter_logs

    if split == "test":
        raise ValueError("the test split is never read here")
    where = json.loads(splits.read_text(encoding="utf-8"))["games"]
    return ((tag, log) for tag, log in _iter_logs(logs) if where.get(tag) == split)


def main(argv: Sequence[str] | None = None) -> None:  # pragma: no cover
    from wpa import set_inference as SI

    p = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    p.add_argument("what", choices=("build", "check"))
    p.add_argument("--logs", type=Path, default=Path("data_md2/logs"))
    p.add_argument("--splits", type=Path, default=Path("data_md2/splits.json"))
    p.add_argument("--sets", type=Path, default=SI.DEFAULT, help="the book of sets")
    p.add_argument("--file", type=Path, default=DEFAULT)
    p.add_argument("--showdown", type=Path, default=Path("pokemon-showdown"))
    p.add_argument("--format", default="regmd")
    a = p.parse_args(argv)
    if not a.sets.exists():
        p.error(f"no book of sets at {a.sets}: `python -m wpa.set_inference build`")
    book = SI.load(a.sets)
    rows = list(rows_of(_games(a.logs, a.splits, "train")))
    if a.what == "build":
        found = collect(rows, fit(rows, book), len(rows) // 2)
        save(found, a.file)
        twice = sum(t.players > 1 for t in found.teams.values())
        print(
            f"{a.file}: {found.games} games, {len(found.teams)} different teams, "
            f"{twice} of them with more than one player\n"
            f"A copy keeps the whole set of a Pokemon {100 * found.keep.exact:.0f}% "
            f"of the time and only its item {100 * found.keep.item:.0f}%; a match is "
            f"a copy {', '.join(f'{100 * c:.0f}%' for c in found.keep.copied)} of the "
            f"time with {', '.join(map(str, FROM))} or more players"
        )
        return
    teams, dex = load(a.file), SI._dex(a)
    known = {who for who, _six, _sheet in rows}
    held = list(_games(a.logs, a.splits, "validation"))
    new = {who for who, _six, _sheet in rows_of(held)} - known
    print("All held-out teams:\n" + report(check(held, teams, book, dex)))
    print("Of players not in the training games:")
    print(report(check(held, teams, book, dex, new)))


if __name__ == "__main__":  # pragma: no cover
    main()
