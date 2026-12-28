"""Issue 12: a turn's search that spends its time where it matters, over several ideas
of the opponent's hidden sheet at once. The bot uses it with `--adaptive` (issue 123,
`for_the_bot`); without it, today's search.

A turn is a table: each of the player's plays (often 100 to 250) against each likely
reply (about 12), in each idea of the other side's sheet (a "world"). One cell takes the
engine up to a second, so in a turn's time the bot sees some 40 to 300 of a few
thousand. Today's search (`wpa.advise.strong_within`, then `rank_within`) takes one
world. It first values the 12 likeliest plays against every reply, then every play
against three replies, then the best twelve against all. When the clock stops it on the
way, it picks among those that were seen in full, so mostly among the likeliest few.

Here:

- **Sampled answers.** The worlds are sheets drawn from what is believed
  (`draw_sheet`, issue 10), each with its share. A play is worth its mean over them.
- **Progressive widening.** Only the likeliest play is valued against everything. The
  others are opened as time allows, the likeliest first, each with its heaviest cell.
- **Where to look next.** An open play is worth what was seen, and for the cells not
  seen yet what the first play had there, shifted by how it did so far. The less was
  seen, the more it is drawn to what such a play is usually worth, and the wider its
  margin. The plays with the highest hopes get the next cells, `BATCH` at once.
- **Several cores.** Whenever one comes free it gets the next cell, chosen by all that
  is known by then (`World.feed`), so none waits for the slowest of a batch.
- **A second turn where it can matter.** `second_turn_plays`: only for plays that may
  still be the best.

`scripts/compare_search.py` sets it against today's search on the same tables at the
same number of cells, `scripts/clock_search.py` in the engine with the same seconds.
What that found is in docs/ADAPTIVE-SEARCH.md."""

from __future__ import annotations

import math
import random
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

Cell = tuple[Any, int, Any]  # a play, the world, a reply
Pair = tuple[Any, Any]  # a play and a reply

LOOK = 1  # plays valued against everything first: how each reply shifts them all
BATCH = 6  # cells valued at once, each of another play
GREED = 1.0  # how many margins of hope a play gets
CAUTION = 1.0  # how many are taken off again when it comes to the pick
SPREAD = 0.08  # a cell's own surprise, before anything was seen (win chance)
APART = 0.1  # how far apart plays are, before anything was seen (win chance)
LIKELY = 0.33  # of that, for each time a play is 2.7 times as likely as another
CLOSE = 0.02  # plays this near the best are worth a second turn (win chance)
NO_LIMIT = 10**9  # cells: the clock alone ends the bot's search
# When the bot's search has seen enough (issue 123), as today's search does: every play
# against its heaviest replies, and the best ones against all
ENOUGH, BEST = 3, 12


@dataclass
class World:
    """One idea of the turn: what they hold, so what they may do and what it does."""

    plays: Sequence[tuple[Any, float]]  # the player's, with how often people make them
    usual: Sequence[tuple[Any, float]]  # those that their replies are weighed against
    replies: Sequence[tuple[Any, float]]
    strength: float  # how strongly they pick their better replies (DEFINITIONS 7)
    # the player's win chance after a play and a reply; None when the clock cut it short
    value: Callable[[Any, Any], float | None]
    firsts: Sequence[Any] = ()  # plays to try first (`wpa.advise.knockouts_first`)
    # several at once: much quicker in the engine
    many: Callable[[Sequence[tuple[Any, Any]]], Sequence[float | None]] | None = None
    # one after another as the engine's cores come free (`TurnValues.stream`): it asks
    # `more(n)` for up to n further pairs and tells `took(play, reply, value)` each
    # answer; False when the clock cut it short
    feed: (
        Callable[[Callable[[int], list[Pair]], Callable[[Any, Any, float], None]], bool]
        | None
    ) = None
    last: Collection[Any] = ()  # plays to try last (`wpa.shortcuts`)


@dataclass
class Found:
    pick: Any
    ranked: list[tuple[Any, float, int]]  # play, its worth, how many cells were seen
    asked: int  # cells valued
    opened: int  # plays with at least one
    stopped: bool  # before everything was seen
    margin: Mapping[Any, float] = field(default_factory=dict)  # of the opened plays
    # each world's replies, weighed by their worth as far as that is known
    replies: list[dict[Any, float]] = field(default_factory=list)


def weighed(world: World, rows: Mapping[Any, Mapping[Any, float]]) -> dict[Any, float]:
    """Their replies' chances, the better ones for them weighed more, as the engine
    does (`wpa.attribution.strengthened`), from the usual plays whose row is whole."""
    plain: dict[Any, float] = {}
    for y, q in world.replies:  # drawn ones can be in it twice
        plain[y] = plain.get(y, 0.0) + q
    known = [(j, p) for j, p in world.usual if len(rows.get(j, ())) == len(plain)]
    if not world.strength or not known:
        total = math.fsum(plain.values())
        return {y: q / total for y, q in plain.items()}
    share = math.fsum(p for _j, p in known) or 1.0
    theirs = {y: 1 - math.fsum(p * rows[j][y] for j, p in known) / share for y in plain}
    top = max(theirs.values())
    out = {
        y: q * math.exp(world.strength * (theirs[y] - top)) for y, q in plain.items()
    }
    total = math.fsum(out.values())
    return {y: q / total for y, q in out.items()}


def _order(worlds: Sequence[tuple[float, World]]) -> tuple[list[Any], dict[Any, float]]:
    """Every play that all worlds have, in the order to open them: the likeliest, then
    those to try first in turns with the next likeliest, and those to try last."""
    every = set.intersection(*({j for j, _p in w.plays} for _s, w in worlds))
    chance: dict[Any, float] = {}
    firsts: dict[Any, None] = {}
    last = {j for _s, w in worlds for j in w.last if j in every}
    for share, w in worlds:
        for j, p in w.plays:
            if j in every:
                chance[j] = chance.get(j, 0.0) + share * p
        firsts.update(dict.fromkeys(w.firsts))
    ahead = [j for j in firsts if j in chance and j not in last]
    rest = sorted(
        (j for j in chance if j not in firsts and j not in last),
        key=lambda j: -chance[j],
    )
    top = max(chance, key=lambda j: (j not in last, chance[j]))
    ahead, rest = [j for j in ahead if j != top], [j for j in rest if j != top]
    out: list[Any] = [top]
    for k in range(max(len(ahead), len(rest))):
        out += [*ahead[k : k + 1], *rest[k : k + 1]]
    out += sorted((j for j in last if j != top), key=lambda j: -chance[j])
    return out, chance


class _Search:
    def __init__(
        self,
        worlds: Sequence[tuple[float, World]],
        budget: int,
        stop: Callable[[], bool] | None,
        greed: float,
    ) -> None:
        total = math.fsum(share for share, _w in worlds)
        self.worlds = [(share / total, w) for share, w in worlds]
        self.budget, self.stop, self.greed = budget, stop, greed
        self.order, self.chance = _order(self.worlds)
        self.log = {j: math.log(max(p, 1e-6)) for j, p in self.chance.items()}
        self.rows: list[dict[Any, dict[Any, float]]] = [{} for _ in worlds]
        self.asked = 0
        self.over = False
        self.opened: list[Any] = []
        self.cells: list[tuple[int, Any, float]] = []
        self.first: dict[tuple[int, Any], float] = {}
        self.busy: set[Cell] = set()  # asked for and not back yet
        self.shifts: dict[Any, tuple[float, float, float]] = {}  # `shift`, kept
        self.settles = False  # ends when it has seen enough (`needed`)
        self.settled = False
        self.weigh()

    def weigh(self) -> None:
        """The cells of a play and their weights, the heaviest first."""
        self.replies = [
            weighed(w, self.rows[i]) for i, (_s, w) in enumerate(self.worlds)
        ]
        self.cells = [
            (i, y, share * q)
            for i, (share, _w) in enumerate(self.worlds)
            for y, q in self.replies[i].items()
        ]
        self.cells.sort(key=lambda c: -c[2])
        self.shifts = {}

    def seen(self, j: Any) -> int:
        return sum(len(rows.get(j, ())) for rows in self.rows)

    def ask(self, cells: Sequence[tuple[Any, int, Any]]) -> None:
        """Values some cells (play, world, reply), all at once where that can be."""
        left = self.budget - self.asked
        if left <= 0 or (self.stop is not None and self.stop()):
            self.over = True
            return
        for i, (_share, w) in enumerate(self.worlds):
            pairs = [(j, y) for j, k, y in cells[:left] if k == i]
            if not pairs:
                continue
            got = w.many(pairs) if w.many else self.singly(w, pairs)
            for (j, y), v in zip(pairs, got):
                if v is None:
                    self.over = True
                    continue
                self.keep(i, j, y, v)

    def keep(self, i: int, j: Any, y: Any, v: float) -> None:
        if not any(j in rows for rows in self.rows):
            self.opened.append(j)
        self.rows[i].setdefault(j, {})[y] = float(v)
        self.shifts.pop(j, None)
        self.asked += 1

    def singly(self, w: World, pairs: Sequence[tuple[Any, Any]]) -> list[float | None]:
        out: list[float | None] = []
        for j, y in pairs:
            late = out and self.stop is not None and self.stop()
            out.append(None if late or (out and out[-1] is None) else w.value(j, y))
        return out

    def unseen(self, j: Any) -> list[Cell]:
        """The cells of a play that aren't valued yet, the heaviest first."""
        return [
            (j, i, y) for i, y, _w in self.cells if y not in self.rows[i].get(j, ())
        ]

    def free(self, j: Any) -> list[Cell]:
        """Those of them that nobody is working on."""
        return [c for c in self.unseen(j) if c not in self.busy]

    def shift(self, j: Any) -> tuple[float, float, float]:
        """How a play did against the first ones, cell by cell: the mean, how much of
        the weight that is from, and the spread around it (as a sum of squares)."""
        got = [
            (w, self.rows[i][j][y] - self.first[i, y])
            for i, y, w in self.cells
            if y in self.rows[i].get(j, ())
        ]
        share = math.fsum(w for w, _d in got)
        if not share:
            return 0.0, 0.0, 0.0
        mean = math.fsum(w * d for w, d in got) / share
        return mean, share, math.fsum((d - mean) ** 2 for _w, d in got)

    def run(self) -> None:
        for j in self.order[:LOOK]:
            while not self.over and self.unseen(j):
                self.ask(self.unseen(j)[:BATCH])
        whole = self.start()
        if self.over or not whole:
            return
        self.weigh()
        while not self.over:
            cells = self.promising(BATCH)
            if not cells:
                break
            self.ask(cells)

    def start(self) -> bool:
        """What each reply is worth to begin with: from the plays that were seen
        against all of them, or else what there is. Was any?"""
        whole = [j for j in self.opened if self.seen(j) == len(self.cells)]
        base = whole or [j for j in self.order[:LOOK] if j in self.opened]
        for i, y, _w in self.cells:
            for among in (base, self.opened):
                rows = [self.rows[i][j] for j in among if y in self.rows[i].get(j, ())]
                if rows:
                    self.first[i, y] = math.fsum(r[y] for r in rows) / len(rows)
                    break
        self.shifts = {}
        return bool(whole)

    def promising(self, n: int) -> list[Cell]:
        """The next cells, at most `n`, each of another play: the plays with the
        highest hopes, those that nobody is working on before the others."""
        now = self.judge()
        need = self.needed(now) if self.settles else set(self.opened)
        hope = {j: now[j][0] + self.greed * now[j][1] for j in need if self.free(j)}
        # the next in line to be opened, in their order: each no more hoped for than
        # the one before it
        working = {j for j, _i, _y in self.busy}
        waiting = [j for j in self.order if j not in now and j not in working]
        least = math.inf
        for j in waiting[:n]:
            least = hope[j] = min(least, self.new(j))
        chosen = sorted(hope, key=lambda j: (j in working, -hope[j]))[:n]
        return [self.free(j)[0] for j in chosen]

    def needed(self, now: Mapping[Any, tuple[float, float]]) -> set[Any]:
        """The open plays that aren't seen well enough yet: those the replies are
        weighed against and the `BEST` best ones need every reply, the others the
        `ENOUGH` heaviest."""
        best = sorted(now, key=lambda j: -now[j][0])[:BEST]
        whole = {*best, *(j for w in self.worlds for j, _p in w[1].usual)}
        return {
            j for j in now if self.seen(j) < (len(self.cells) if j in whole else ENOUGH)
        }

    def run_on(self, feed: Callable[..., bool]) -> None:
        """The same with cores that come free one by one (`World.feed`; one world):
        each gets the next cell by all that is known by then."""
        ready = False  # the first play was seen against every reply

        def more(n: int) -> list[Pair]:
            nonlocal ready
            n = min(n, self.budget - self.asked - len(self.busy))
            if n <= 0:
                return []
            if not ready:
                ready = not any(self.unseen(j) for j in self.order[:LOOK])
                if ready:
                    self.start()
                    self.weigh()
            if ready:
                cells = self.promising(n)
            else:
                cells = [c for j in self.order[:LOOK] for c in self.free(j)][:n]
                # with cores to spare meanwhile, the next plays in line
                working = {j for j, _i, _y in self.busy}
                for j in self.order[LOOK:]:
                    if len(cells) >= n:
                        break
                    if j not in working and not self.seen(j):
                        cells += self.free(j)[:1]
            self.busy.update(cells)
            return [(j, y) for j, _i, y in cells]

        def took(j: Any, y: Any, v: float) -> None:
            self.busy.discard((j, 0, y))
            self.keep(0, j, y, v)

        self.settled = feed(more, took) and self.settles
        if not ready:
            self.start()

    def judge(self) -> dict[Any, tuple[float, float]]:
        """Each open play's worth and its margin."""
        for j in self.opened:
            if j not in self.shifts:
                self.shifts[j] = self.shift(j)
        got = {j: self.shifts[j] for j in self.opened}
        level = math.fsum(
            w * self.first[i, y] for i, y, w in self.cells if (i, y) in self.first
        )
        free = sum(max(0, self.seen(j) - 1) for j in self.opened)
        noise = math.sqrt(
            (math.fsum(s for _m, _w, s in got.values()) + 10 * SPREAD**2) / (free + 10)
        )
        self.typical = math.fsum(m for m, _w, _s in got.values()) / max(1, len(got))
        self.middle = math.fsum(self.log[j] for j in got) / max(1, len(got))
        apart = math.fsum((m - self.typical) ** 2 for m, _w, _s in got.values())
        self.apart = math.sqrt((apart + 3 * APART**2) / (len(got) + 3))
        self.level = level
        out = {}
        for j, (mean, share, _s) in got.items():
            n = max(1, self.seen(j))
            pull = self.apart**2 / (self.apart**2 + noise**2 / n)
            guess = pull * mean + (1 - pull) * self.before(j)
            worth = level + share * mean + (1 - share) * guess
            unsure = (1 - share) * math.sqrt(self.apart**2 * (1 - pull) + noise**2 / n)
            out[j] = (worth, unsure)
        return out

    def before(self, j: Any) -> float:
        """What to expect of a play before it is seen, as a shift: people play the
        better ones more often."""
        return self.typical + LIKELY * self.apart * (self.log[j] - self.middle)

    def new(self, j: Any) -> float:
        """What a play that isn't open yet may be worth, with its margin."""
        return self.level + self.before(j) + self.greed * self.apart


def search(
    worlds: Sequence[tuple[float, World]],
    budget: int,
    stop: Callable[[], bool] | None = None,
    greed: float = GREED,
    settles: bool = False,
) -> Found:
    """The best play for the mean of the worlds, each with its share, after at most
    `budget` cells or until `stop()` says so (looked at before every cell). `settles`
    (with a feed): it also ends when it has seen enough (`_Search.needed`)."""
    s = _Search(worlds, budget, stop, greed)
    s.settles = settles
    feed = worlds[0][1].feed if len(worlds) == 1 else None
    if feed is None:
        s.run()
    else:
        s.run_on(feed)
    if not s.asked:
        order = sorted(s.chance, key=lambda j: (j != s.order[0], -s.chance[j]))
        nothing = [(j, math.nan, 0) for j in order]
        return Found(order[0], nothing, 0, 0, True, replies=s.replies)
    s.weigh()  # with every whole row that is there by now
    now = s.judge()
    # what is safe to say: a part of the margin off, so little seen is not rewarded
    best = sorted(now, key=lambda j: -(now[j][0] - CAUTION * now[j][1]))
    rest = [j for j in s.order if j not in now]
    ranked = [(j, now[j][0], s.seen(j)) for j in best]
    ranked += [(j, math.nan, 0) for j in rest]
    left = any(s.unseen(j) for j in s.chance) and not s.settled
    margin = {j: m for j, (_v, m) in now.items()}
    return Found(best[0], ranked, s.asked, len(s.opened), left, margin, s.replies)


def second_turn_plays(found: Found, most: int = 3, close: float = CLOSE) -> list[Any]:
    """The plays for which the next turn is worth playing out too
    (`wpa.advise.second_turn`, which always takes the best three): those that may still
    be the best, with their margins. None when one play is clear, so that its time can
    go to the search."""
    worth = {j: v for j, v, n in found.ranked if n}
    if found.pick not in worth:
        return []
    need = worth[found.pick] - found.margin[found.pick] - close
    near = [j for j in worth if worth[j] + found.margin[j] >= need]
    near.sort(key=lambda j: (j != found.pick, -worth[j]))
    return near[:most] if len(near) > 1 else []


def from_engine(
    tv: Any,
    full: Mapping[str, Sequence],
    plain: Mapping[str, Sequence],
    role: str,
    strength: Any,
    firsts: Sequence[Any] = (),
    stop: Callable[[], bool] | None = None,
) -> World:
    """The engine's own table as a world: what `wpa.advise._turn_mixes` gives for one
    idea of their sheet. A cell is resolved and valued when it is asked for; `stop`
    (`wpa.advise.Budget.stop`) can cut even one short."""
    from wpa.attribution import _none, _side

    other = "p2" if role == "p1" else "p1"
    worth = tv.for_role(role)

    def many(pairs: Sequence[tuple[Any, Any]]) -> list[float | None]:
        turned = [(j, y) if role == "p1" else (y, j) for j, y in pairs]
        tv.prepare(turned, stop)
        return [
            worth(j, y) if pair in tv.outcomes else None
            for pair, (j, y) in zip(turned, pairs)
        ]

    return World(
        plays=full[role],
        usual=plain[role],
        replies=plain[other],
        strength=0.0 if _none(strength) else _side(strength, other),
        value=lambda j, y: many([(j, y)])[0],
        firsts=firsts,
        many=many,
    )


def for_the_bot(
    tv: Any,
    full: Mapping[str, Sequence],
    plain: Mapping[str, Sequence],
    role: str,
    strength: Any,
    stop: Callable[[], bool],
    firsts: Sequence[Any] = (),
    lasts: Collection[Any] = (),
) -> tuple[Any, list[tuple[Any, float]], int]:
    """A turn searched for `wpa.advise.advise` within a time, on the cores the engine
    has: what `rank_within` gives for today's search (`wpa.advise.Search`; `full` counts
    the plays seen against every reply, `screened` those seen against some), the other
    side's replies as they were weighed, and against how many of the player's likely
    plays. With time for everything, it is today's answer when that sees everything."""
    from wpa.advise import Search

    w = from_engine(tv, full, plain, role, strength, firsts, stop)
    w.last = lasts

    def feed(more: Callable[[int], list[Pair]], took: Callable[..., None]) -> bool:
        def pairs(n: int) -> list[Pair]:  # the engine takes (p1's, p2's)
            return [(j, y) if role == "p1" else (y, j) for j, y in more(n)]

        def told(p1: Any, p2: Any, v: float) -> None:
            if role == "p1":
                took(p1, p2, v)
            else:
                took(p2, p1, 1.0 - v)

        return tv.stream(pairs, told, stop)

    w.feed = feed
    found = search([(1.0, w)], NO_LIMIT, settles=True)
    chance, cells = dict(full[role]), len(found.replies[0])
    whole = {j for j, _v, n in found.ranked if n == cells}
    got = Search(
        [(j, v, chance[j]) for j, v, _n in found.ranked],
        compared=len(chance),
        full=len(whole),
        screened=found.opened - len(whole),
        stopped=found.stopped,
    )
    weighed_by = sum(1 for j, _p in w.usual if j in whole)
    return got, list(found.replies[0].items()), weighed_by


# --------------------------------------------------------------------------
# How much a pick gives up
# --------------------------------------------------------------------------


def worths(truth: World) -> dict[Any, float]:
    """Every play's worth when everything is known and valued."""
    rows = {
        j: {y: float(truth.value(j, y) or 0.0) for y, _q in truth.replies}
        for j, _p in truth.plays
    }
    q = weighed(truth, rows)
    return {j: math.fsum(q[y] * v for y, v in row.items()) for j, row in rows.items()}


def regret(worth: Mapping[Any, float], pick: Any) -> float:
    """What the pick gives up against the best play, in win chance."""
    return max(worth.values()) - worth.get(pick, min(worth.values()))


def interval(
    values: Sequence[float], draws: int = 4000, seed: int = 0
) -> tuple[float, float, float]:
    """The mean, and a 95% interval by drawing the turns again."""
    rng = random.Random(seed)
    n = len(values)
    means = sorted(math.fsum(rng.choices(values, k=n)) / n for _ in range(draws))
    return math.fsum(values) / n, means[int(0.025 * draws)], means[int(0.975 * draws)]


# --------------------------------------------------------------------------
# An idea of their sheet, drawn from what is believed
# --------------------------------------------------------------------------


def draw_sheet(beliefs: Sequence[Any], rng: random.Random, tries: int = 50) -> tuple:
    """One whole sheet drawn from the beliefs (`wpa.set_inference.Belief`), each set
    with its chance, no item held twice. A set nobody was seen with is put together from
    what such a set would hold."""
    from wpa.team_sheets import SheetMon

    held: set[str] = {b.shown.item for b in beliefs if b.shown.item}
    out = []
    for i, b in enumerate(beliefs, start=1):
        sets = [s for s, w in b.sets.items() if w > 0]
        weights = [b.sets[s] for s in sets]
        known = sum(weights)
        got = None
        for _ in range(tries):
            if sets and rng.random() * (known + b.unknown) < known:
                s = rng.choices(sets, weights)[0]
                got = SheetMon(i, b.species, s.item, s.ability, s.moves, s.nature)
            else:
                moves = list(b.shown.moves)
                rest = {m: p for m, p in b.other_moves.items() if m not in moves}
                while rest and len(moves) < 4:
                    m = rng.choices(list(rest), list(rest.values()))[0]
                    moves.append(m)
                    del rest[m]
                items = list(b.other_items) or [b.shown.item]
                item = (
                    b.shown.item
                    or rng.choices(items, [b.other_items.get(x, 1.0) for x in items])[0]
                )
                got = SheetMon(i, b.species, item, b.shown.ability, tuple(moves), "")
            if b.shown.item or not got.item or got.item not in held:
                break
        assert got is not None
        held.add(got.item)
        out.append(got)
    return tuple(out)
