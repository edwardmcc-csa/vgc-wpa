"""Issue 10: what an opponent's Pokemon probably carries, as whole sets.

The engine's own guess (`wpa.hidden`) takes the likeliest moves, item and
ability one by one, and is one guess with no doubt in it. Here a Pokemon is a
list of complete sets that people really brought (moves, item, ability and
nature together), each with its chance, and every sign moves whole sets:

- a move, item or ability the game showed keeps the sets that have it;
- the moves it chose so far: one that people nearly always use at once, and that
  has not come, is probably not there, and a second move without leaving the
  field rules out a Choice item;
- the same item is never on two teammates;
- damage and turn order, given as a likelihood of each set (`battle_evidence`).

A share is always kept for a set nobody was seen with. It is built from public
games with open team sheets:

    python -m wpa.set_inference build --logs FOLDER --splits SPLITS.json
    python -m wpa.set_inference show GAME.json --player NAME --turn 4
    python -m wpa.set_inference check --logs OTHER_FOLDER

How it was measured is in docs/SET-INFERENCE.md. The engine doesn't use it yet.
"""

from __future__ import annotations

import argparse
import json
import math
import random
import re
from collections import defaultdict
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from wpa.team_sheets import Dex, SheetMon, sheets_from_log, to_id

ROLES = ("p1", "p2")
RARE = 1e-3  # the chance of something the species was never seen with
SLIP = 0.02  # evidence is never taken as quite certain (as in `wpa.spreads`)
# Stat points are a guess, so all hits of one kind may be off together by `OFF` of the
# damage (one standard deviation) and each by `SLACK` more. Read as if they were known,
# a bulkier Pokemon passes for an Assault Vest. `OFF` was chosen on validation games,
# where neither side's points are known (issue 131, docs/SET-INFERENCE.md). With the
# viewer's own known, as the bot's are, half of that doubt is gone: `OFF_ONE`. A turn
# order says less than it seems for the same reason (`SLIP_ORDER`).
OFF = 0.15
OFF_ONE = round(OFF / math.sqrt(2), 3)
SLACK = 0.03
SLIP_ORDER = 0.15
CHOICE_ITEMS = {"choiceband", "choicespecs", "choicescarf"}
FIRST_ONLY = {"fakeout", "firstimpression", "matblock"}  # only on its first turn
DEFAULT = Path("reports/sets_regmd.json")


@dataclass(frozen=True)
class FullSet:
    moves: tuple[str, ...]  # in alphabetical order, so equal sets are equal
    item: str
    ability: str
    nature: str = ""


@dataclass(frozen=True)
class Choice:
    """A move it chose, the move it used before that since it came in (""), and
    whether this was its first turn on the field."""

    move: str
    before: str = ""
    first: bool = False


@dataclass(frozen=True)
class Shown:
    moves: tuple[str, ...] = ()
    item: str = ""
    ability: str = ""
    choices: tuple[Choice, ...] = ()


@dataclass
class SetBook:
    """For each species, how many players brought each complete set, and how
    readily each of its moves is chosen ("move|first" or "move|later")."""

    counts: dict[str, dict[FullSet, float]]
    pull: dict[str, dict[str, float]] = field(default_factory=dict)
    games: int = 0


@dataclass
class Belief:
    species: str
    sets: dict[FullSet, float]
    unknown: float  # the chance of a set nobody was seen with
    other_moves: dict[str, float]  # what such a set would hold
    other_items: dict[str, float]
    shown: Shown = Shown()

    def moves(self) -> dict[str, float]:
        out: dict[str, float] = defaultdict(float)
        for s, w in self.sets.items():
            for m in s.moves:
                out[m] += w
        for m, p in self.other_moves.items():
            out[m] += self.unknown * p
        return {m: p for m, p in out.items() if p > 0}

    def items(self) -> dict[str, float]:
        out: dict[str, float] = defaultdict(float)
        for s, w in self.sets.items():
            out[s.item] += w
        for i, p in self.other_items.items():
            out[i] += self.unknown * p
        return {i: p for i, p in out.items() if p > 0}

    def move(self, move: str) -> float:
        return self.moves().get(move, 0.0)

    def item(self, item: str) -> float:
        return self.items().get(item, 0.0)


# how likely something seen is with a set; None: nobody can say for that set
Evidence = Callable[[FullSet], "float | None"]


def _marginals(counts: Mapping[FullSet, float]) -> tuple[dict, dict, dict]:
    total = math.fsum(counts.values())
    moves: dict[str, float] = defaultdict(float)
    items: dict[str, float] = defaultdict(float)
    abilities: dict[str, float] = defaultdict(float)
    for s, n in counts.items():
        for m in s.moves:
            moves[m] += n / total
        items[s.item] += n / total
        abilities[s.ability] += n / total
    return dict(moves), dict(items), dict(abilities)


def _fill(marginal: Mapping[str, float], shown: Collection[str]) -> dict[str, float]:
    """The chance of each move when four are held, `shown` among them, and the
    rest go by how common they are. No chance passes 1."""
    out = {m: 1.0 for m in shown}
    left = {m: p for m, p in marginal.items() if m not in out and p > 0}
    room = float(max(0, 4 - len(out)))
    while left and room > 0:
        total = math.fsum(left.values())
        full = [m for m, p in left.items() if p * room / total >= 1]
        if not full:
            out.update({m: p * room / total for m, p in left.items()})
            break
        for m in full:
            out[m] = 1.0
            del left[m]
            room -= 1
    return out


def _pull(pulls: Mapping[str, float], move: str, first: bool) -> float:
    if move in FIRST_ONLY and not first:
        return 0.0
    return pulls.get(f"{move}|{'first' if first else 'later'}", 1.0)


def _chose(
    c: Choice, moves: Mapping[str, float], locked: float, pulls: Mapping[str, float]
) -> float:
    """The chance of this choice from these moves (each with its chance of being
    there), `locked` the chance that it holds a Choice item."""
    total = math.fsum(p * _pull(pulls, m, c.first) for m, p in moves.items())
    free = _pull(pulls, c.move, c.first) / total if total > 0 else 1.0
    free = min(1.0, free) or RARE
    if not c.before:
        return free
    return locked * (1.0 if c.move == c.before else SLIP) + (1 - locked) * free


def _left(taken: Collection[str] | Mapping[str, float], item: str) -> float:
    """The chance that no teammate holds this item already."""
    if not item or item not in taken:
        return 1.0
    return max(0.0, 1.0 - taken[item]) if isinstance(taken, Mapping) else 0.0


def believe(
    book: SetBook,
    species: str,
    shown: Shown = Shown(),
    *,
    taken: Collection[str] | Mapping[str, float] = (),
    evidence: Sequence[Evidence] = (),
) -> Belief:
    """Every set of the species that fits what was shown, with its chance.
    `taken`: items teammates hold, or the chance that one does. `evidence`:
    likelihoods of a whole set, each allowed to be wrong `SLIP` of the time."""
    counts = book.counts.get(species) or {}
    if not counts:
        return Belief(
            species,
            {},
            1.0,
            {m: 1.0 for m in shown.moves},
            {shown.item: 1.0} if shown.item else {},
            shown,
        )
    pulls = book.pull.get(species, {})
    moves, items, abilities = _marginals(counts)
    raw = {}
    for s, c in counts.items():
        if not set(shown.moves) <= set(s.moves):
            continue
        if (shown.item and s.item != shown.item) or (
            shown.ability and s.ability != shown.ability
        ):
            continue
        w = c * (1.0 if shown.item else _left(taken, s.item))
        held = {m: 1.0 for m in s.moves}
        for ch in shown.choices:
            w *= _chose(ch, held, float(s.item in CHOICE_ITEMS), pulls)
        raw[s] = w
    # a set nobody was seen with: as likely as new sets still turn up (as many
    # as there are kinds, Witten and Bell), its parts taken one by one
    rest = float(len(counts))
    for m in shown.moves:
        rest *= max(moves.get(m, 0.0), RARE)
    if shown.item:
        rest *= max(items.get(shown.item, 0.0), RARE)
        other_items = {shown.item: 1.0}
    else:
        got = {i: p * _left(taken, i) for i, p in items.items()}
        total = math.fsum(got.values())
        other_items = {i: p / total for i, p in got.items()} if total else {}
    if shown.ability:
        rest *= max(abilities.get(shown.ability, 0.0), RARE)
    other_moves = _fill(moves, shown.moves)
    locked = math.fsum(p for i, p in other_items.items() if i in CHOICE_ITEMS)
    for ch in shown.choices:
        rest *= _chose(ch, {**other_moves, ch.move: 1.0}, locked, pulls)
    # an exact hit is rare with any set, so what counts is each set against the
    # average one; a set nobody was seen with explains it as well as that
    for likelihood in evidence:
        got = {s: likelihood(s) for s in raw}
        # a set that nobody can say anything about counts as the average one
        said = {s: x for s, x in got.items() if x is not None}
        mass = math.fsum(raw[s] for s in said)
        mean = math.fsum(raw[s] * x for s, x in said.items()) / mass if mass else 0.0
        if mean > 0:
            raw = {
                s: w * ((1 - SLIP) * said.get(s, mean) / mean + SLIP)
                for s, w in raw.items()
            }
    total = math.fsum(raw.values()) + rest
    return Belief(
        species,
        {s: w / total for s, w in raw.items() if w > 0},
        rest / total,
        other_moves,
        other_items,
        shown,
    )


# --------------------------------------------------------------------------
# What a game has shown
# --------------------------------------------------------------------------


def _shown_by_turn(log: str, dex: Dex) -> dict[str, dict[int, list[tuple]]]:
    """viewer -> turn -> each of the other side's six as (species, was on the
    field, `Shown`), all from the log before that turn's choices."""
    from wpa.choices import Action, turns

    every = turns(log, dex)
    trick = re.search(r"\[from\] move: (Trick|Switcheroo)", log)
    swapped = log.count("\n|turn|", 0, trick.start()) if trick else math.inf
    out: dict[str, dict[int, list[tuple]]] = {r: {} for r in ROLES}
    item: dict[tuple[str, int], str] = {}
    ability: dict[tuple[str, int], str] = {}
    seen: set[tuple[str, int]] = set()
    chosen: dict[tuple[str, int], list[Choice]] = defaultdict(list)
    by_turn: dict[int, dict[str, object]] = defaultdict(dict)
    for t in every:
        by_turn[t.turn][t.role] = t
    for n in sorted(by_turn):
        both = by_turn[n]
        for role, t in both.items():
            rows = []
            them = "p2" if role == "p1" else "p1"
            for i, m in enumerate(t.theirs):  # type: ignore[attr-defined]
                key = (them, i)
                if m["active"]:
                    seen.add(key)
                if key not in item:
                    # Mega Evolving shows the stone; an item that came by Trick
                    # is not the one it brought
                    if m.get("mega"):
                        # with a hidden sheet the board has only what was shown
                        item[key] = m["item"] or m.get("rev_item") or ""
                    elif m.get("rev_item") and n <= swapped:
                        item[key] = m["rev_item"]
                if key not in ability and m.get("rev_ability") and not m.get("mega"):
                    ability[key] = m["rev_ability"]
                moves = tuple(m.get("rev_moves") or ())
                rows.append(
                    (
                        m["species"],
                        key in seen,
                        Shown(
                            moves if len(moves) <= 4 else (),
                            item.get(key, ""),
                            ability.get(key, ""),
                            tuple(chosen[key]),
                        ),
                    )
                )
            out[role][n] = rows
        for role, t in both.items():
            for i, act in t.taken.items():  # type: ignore[attr-defined]
                m = t.ours[i]  # type: ignore[attr-defined]
                if not isinstance(act, Action) or act.kind != "move":
                    continue
                if m.get("moves") or any(
                    m.get(k) for k in ("encore", "taunt", "disabled", "charging")
                ):
                    continue  # not a free choice among its own moves
                before = m.get("last_move") or ""
                chosen[(role, i)].append(Choice(act.move, before, not m["moved"]))
    return out


def _team(
    book: SetBook, rows, evidence=None, choices: bool = True, teams=None
) -> list[Belief]:
    """The six together: each first alone, then with the items its teammates
    hold or probably hold taken out. `teams`: the teams seen before
    (`wpa.known_teams.TeamBook`, issue 103)."""
    books = [book] * len(rows)
    if teams is not None:
        from wpa.known_teams import leaning

        books = leaning(teams, book, rows) or books

    def of(shown: Shown) -> Shown:
        return shown if choices else Shown(shown.moves, shown.item, shown.ability)

    extra = evidence or {}
    first = [
        believe(books[i], sp, of(sh), evidence=extra.get(i, ()))
        for i, (sp, _seen, sh) in enumerate(rows)
    ]
    held = [b.items() for b in first]
    out = []
    for i, (sp, _seen, sh) in enumerate(rows):
        taken: dict[str, float] = {}
        for j, items in enumerate(held):
            if j != i:
                for it, p in items.items():
                    taken[it] = 1 - (1 - taken.get(it, 0.0)) * (1 - min(1.0, p))
        out.append(
            believe(books[i], sp, of(sh), taken=taken, evidence=extra.get(i, ()))
        )
    return out


def side_beliefs(
    log: str, viewer: str, turn: int, book: SetBook, dex: Dex, evidence=None, teams=None
) -> list[Belief]:
    """What `viewer` can believe of the other six at the start of `turn`.
    `evidence`: sheet position (from 0) -> likelihoods of a whole set. `teams`:
    the teams seen before (issue 103)."""
    rows = _shown_by_turn(log, dex)[viewer].get(turn)
    if rows is None:
        raise ValueError(f"the log has no turn {turn}")
    return _team(book, rows, evidence, teams=teams)


def sheet_guess(beliefs: Sequence[Belief]) -> tuple[SheetMon, ...]:
    """The likeliest whole set of each, in the shape the engine's own guess has
    (`wpa.hidden.belief_sheet`), so one can stand in for the other."""
    out = []
    for i, b in enumerate(beliefs, start=1):
        best = max(b.sets, key=lambda s: b.sets[s], default=None)
        if best is not None and b.sets[best] > 0:
            out.append(
                SheetMon(i, b.species, best.item, best.ability, best.moves, best.nature)
            )
            continue
        moves = sorted(b.other_moves, key=lambda m: -b.other_moves[m])[:4]
        item = max(b.other_items, key=lambda x: b.other_items[x], default="")
        out.append(SheetMon(i, b.species, item, b.shown.ability, tuple(moves), ""))
    return tuple(out)


# --------------------------------------------------------------------------
# The book, from games with open team sheets
# --------------------------------------------------------------------------


def _set_of(m: SheetMon) -> FullSet:
    return FullSet(tuple(sorted(m.moves)), m.item, m.ability, to_id(m.nature))


def learn(games: Iterable[tuple[str, str]], dex: Dex, steps: int = 12) -> SetBook:
    """The book of these games (tag, log). One player's set counts once, however
    many games they play with it. Names are used for that and not kept."""
    from wpa.bring import players

    counts: dict[str, dict[FullSet, float]] = defaultdict(lambda: defaultdict(float))
    had: set[tuple] = set()
    events: list[tuple[str, bool, str, tuple[str, ...]]] = []
    n = 0
    for _tag, log in games:
        sheets = sheets_from_log(log)
        if set(sheets) != set(ROLES):
            continue
        n += 1
        names = players(log)
        for role, mons in sheets.items():
            for m in mons:
                key = (to_id(names.get(role, "")), m.species, _set_of(m))
                if len(m.moves) == 4 and key not in had:
                    had.add(key)
                    counts[m.species][key[2]] += 1
        shown = _shown_by_turn(log, dex)
        for viewer, by_turn in shown.items():
            if not by_turn:
                continue
            them = "p2" if viewer == "p1" else "p1"
            for i, (sp, _seen, sh) in enumerate(by_turn[max(by_turn)]):
                if i >= len(sheets[them]):
                    continue
                mon = sheets[them][i]
                for c in sh.choices:
                    if c.move not in mon.moves or (
                        c.before and mon.item in CHOICE_ITEMS
                    ):
                        continue
                    there = tuple(
                        x for x in mon.moves if c.first or x not in FIRST_ONLY
                    )
                    events.append((sp, c.first, c.move, there))
    return SetBook({sp: dict(c) for sp, c in counts.items()}, _pulls(events, steps), n)


def _pulls(events, steps: int, hold: float = 5.0) -> dict[str, dict[str, float]]:
    """How readily each move is chosen among the four there (Luce's choice
    model, fitted by its usual iteration), each species' own figure held toward
    that move's over all species by `hold` choices."""

    def fit(rows, center):
        r: dict = defaultdict(lambda: 1.0)
        won: dict = defaultdict(float)
        for key, move, there in rows:
            won[(key, move)] += 1
        for _ in range(steps):
            faced: dict = defaultdict(float)
            for key, _move, there in rows:
                total = math.fsum(r[(key, m)] for m in there)
                for m in there:
                    faced[(key, m)] += 1 / total
            for k, e in faced.items():
                c = center(k)
                r[k] = (won[k] + hold * c) / (e + hold)
        return dict(r)

    every = fit([(f, m, t) for _s, f, m, t in events], lambda k: 1.0)
    own = fit(
        [((s, f), m, t) for s, f, m, t in events],
        lambda k: every.get((k[0][1], k[1]), 1.0),
    )
    out: dict[str, dict[str, float]] = defaultdict(dict)
    for ((sp, first), move), v in own.items():
        out[sp][f"{move}|{'first' if first else 'later'}"] = round(v, 4)
    return dict(out)


def save(book: SetBook, path: Path) -> None:
    data = {
        "games": book.games,
        "species": {
            sp: [[list(s.moves), s.item, s.ability, s.nature, n] for s, n in c.items()]
            for sp, c in sorted(book.counts.items())
        },
        "pull": book.pull,
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


def load(path: Path) -> SetBook:
    data = json.loads(path.read_text(encoding="utf-8"))
    return SetBook(
        {
            sp: {FullSet(tuple(m), i, a, nat): n for m, i, a, nat, n in rows}
            for sp, rows in data["species"].items()
        },
        data["pull"],
        data["games"],
    )


# --------------------------------------------------------------------------
# Damage and turn order
# --------------------------------------------------------------------------


def hit_likelihood(
    before: int,
    after: int,
    fainted: bool,
    rolls: Callable[[FullSet], Sequence[tuple[float, Sequence[int], int]]],
) -> Evidence:
    """How likely a hit's percentages are with each set. `rolls` gives, for a
    set, (weight, the 16 rolls, the target's hit points) for each spread it may
    have; nothing when the calculator can't say."""
    from wpa.spreads import observed_chance

    def of(s: FullSet) -> float | None:
        got = rolls(s)
        total = math.fsum(w for w, _r, _h in got)
        if not total:
            return None
        return (
            math.fsum(
                w * observed_chance(r, hp, before, after, fainted) for w, r, hp in got
            )
            / total
        )

    return of


@dataclass(frozen=True)
class SeenHit:
    """What the log showed of one hit, and its rolls with a set (`hit_likelihood`)."""

    before: int
    after: int
    fainted: bool
    rolls: Callable[[FullSet], Sequence[tuple[float, Sequence[int], int]]]


def hits_together(hits: Sequence[SeenHit], off: float = OFF) -> Evidence:
    """How likely these hits are with each set when the stat points are a guess: all
    of them may be stronger or weaker than the calculator's by one same factor (`off`).
    Give hits that the same stats decide (one direction, physical or special)."""
    steps = np.linspace(-2, 2, 9)
    weights = np.exp(-(steps**2) / 2)
    weights /= weights.sum()
    factors = np.exp(off * steps)

    def of(s: FullSet) -> float | None:
        at, said = weights.copy(), False
        for hit in hits:
            got = hit.rolls(s)
            total = math.fsum(w for w, _r, _h in got)
            if not total:
                continue
            said = True
            seen = np.zeros(len(factors))
            for w, rolls, hp in got:
                took = 100 * np.outer(factors, np.asarray(rolls, dtype=float)) / hp
                # a bell curve around each roll, at least a whole percent wide
                wide = np.maximum(SLACK * took, 1.0)
                if hit.fainted:
                    far = (hit.before - took) / wide / math.sqrt(2)
                    p = 0.5 * np.vectorize(math.erfc)(far)
                else:
                    far = (hit.before - hit.after - took) / wide
                    p = np.exp(-(far**2) / 2) / wide / math.sqrt(2 * math.pi)
                seen += w * p.mean(axis=1)
            at = at * (seen / total + 1e-6)
        return float(at.sum()) if said else None

    return of


def battle_evidence(
    tag: str,
    log: str,
    dex: Dex,
    calc,
    store,
    spreads: int = 4,
    ours_known=None,
    guessed: bool = False,
):
    """What every hit and turn order in the log says about each set of the other
    side: a function of (viewer, turn, rows) for `side_beliefs` and
    `score_games`. Only what came before the turn is used. Stat points are never
    shown, so each side's likeliest `spreads` are averaged; `ours_known` may give
    the viewer's own (sheet position -> `wpa.spreads.Spread`). `guessed`: allow for
    stat points that are not what people usually have (`OFF`)."""
    from functools import lru_cache

    from wpa.spreads import (
        Hit,
        Spread,
        damage_request,
        events_from_log,
        prior,
        speed_request,
        turn_lines,
    )

    sheets = sheets_from_log(log)
    usage = store.for_game(tag, log)
    hits, orders = events_from_log(log, dex)
    starts = turn_lines(log)

    @lru_cache(maxsize=None)
    def points(mon: SheetMon, ours: int | None) -> tuple:
        if ours is not None and ours_known and ours in ours_known:
            return ((1.0, ours_known[ours]),)
        got = sorted(prior(usage, mon, dex), key=lambda c: -c.weight)[:spreads]
        return tuple((c.weight, c) for c in got)

    def as_mon(i: int, species: str, s: FullSet) -> SheetMon:
        return SheetMon(i + 1, species, s.item, s.ability, s.moves, s.nature)

    def state(st: Mapping, mon: SheetMon) -> dict:
        # the believed item, unless the one it brought was seen to go: then what
        # the board has. (A hidden sheet leaves the board without any item.)
        return st if st.get("gone") else {**st, "item": mon.item}  # type: ignore

    def hit_rolls(ev: Hit, them_attack: bool, i: int, species: str):
        role, j = ev.defender if them_attack else ev.attacker
        our = sheets[role][j]

        @lru_cache(maxsize=None)
        def ask(item: str, ability: str, nature: str):
            s = FullSet((ev.move,), item, ability, nature)
            mon = as_mon(i, species, s)
            pairs: list[tuple[float, Spread, Spread]] = [
                (w * v, a, b) for w, a in points(mon, None) for v, b in points(our, j)
            ]
            asks = []
            for _w, a, b in pairs:
                one = (mon, state(ev.att_state if them_attack else ev.def_state, mon))
                two = (our, ev.def_state if them_attack else ev.att_state)
                (am, as_), (dm, ds) = (one, two) if them_attack else (two, one)
                sa, sd = (a, b) if them_attack else (b, a)
                asks.append(
                    damage_request(
                        am,
                        as_,
                        sa,
                        dm,
                        ds,
                        sd,
                        ev.move,
                        dex,
                        spread=ev.spread,
                        crit=ev.crit,
                        field=ev.field,
                    )
                )
            answers = calc.run(asks)
            if any("error" in x or x.get("unknown") for x in answers):
                return ()
            return tuple(
                (w, x["rolls"], x["max_hp"]) for (w, _a, _b), x in zip(pairs, answers)
            )

        return lambda s: ask(s.item, s.ability, s.nature)

    def order_likelihood(ev, them_first: bool, i: int, species: str) -> Evidence:
        role, j = ev.second if them_first else ev.first
        our = sheets[role][j]
        mine = ev.second_state if them_first else ev.first_state
        theirs = ev.first_state if them_first else ev.second_state
        them = "p2" if role == "p1" else "p1"

        @lru_cache(maxsize=None)
        def ask(item: str, ability: str, nature: str) -> float | None:
            mon = as_mon(i, species, FullSet((), item, ability, nature))
            a, b = points(mon, None), points(our, j)
            got = calc.run(
                [
                    speed_request(
                        mon, state(theirs, mon), c, dex, ev.field, ev.tailwind[them]
                    )
                    for _w, c in a
                ]
                + [
                    speed_request(our, mine, c, dex, ev.field, ev.tailwind[role])
                    for _w, c in b
                ]
            )
            if any("speed" not in x for x in got):
                return None
            sign = (1 if them_first else -1) * (-1 if ev.trickroom else 1)
            ok = total = 0.0
            for (w, _c), x in zip(a, got[: len(a)]):
                for (v, _d), y in zip(b, got[len(a) :]):
                    gap = sign * (x["speed"] - y["speed"])
                    ok += w * v * (1.0 if gap > 0 else 0.5 if gap == 0 else 0.0)
                    total += w * v
            return ok / total if total else None

        return lambda s: ask(s.item, s.ability, s.nature)

    made: dict[tuple, Any] = {}
    kinds = dex.moves if dex is not None else {}

    def read(ev, them_first: bool, i: int, species: str) -> Any:
        """One event: an `Evidence`, or a `SeenHit` when hits are read together."""
        if isinstance(ev, Hit):
            rolls = hit_rolls(ev, them_first, i, species)
            if guessed:
                return SeenHit(ev.before, ev.after, ev.fainted, rolls)
            return hit_likelihood(ev.before, ev.after, ev.fainted, rolls)
        likely = order_likelihood(ev, them_first, i, species)
        if not guessed:
            return likely

        def softer(s: FullSet) -> float | None:
            x = likely(s)
            return None if x is None else (1 - SLIP_ORDER) * x + SLIP_ORDER / 2

        return softer

    def evidence(viewer: str, turn: int, rows) -> dict[int, list[Evidence]]:
        them = "p2" if viewer == "p1" else "p1"
        out: dict[int, list[Evidence]] = defaultdict(list)
        together: dict[tuple, list[SeenHit]] = defaultdict(list)
        for ev in [*hits, *orders]:
            if ev.seq >= starts.get(turn, 0):
                continue
            is_hit = isinstance(ev, Hit)
            one, two = (ev.attacker, ev.defender) if is_hit else (ev.first, ev.second)
            if (one[0] == them) == (two[0] == them):
                continue
            theirs = one[0] == them
            i = one[1] if theirs else two[1]
            key = (viewer, ev.seq, is_hit, one, two)
            if key not in made:
                made[key] = read(ev, theirs, i, rows[i][0])
            if isinstance(made[key], SeenHit):
                kind = (kinds.get(ev.move) or {}).get("category")
                role, j = two if theirs else one
                known = bool(getattr(sheets[role][j], "sps", None))
                together[(i, theirs, kind, known)].append(made[key])
            else:
                out[i].append(made[key])
        for (i, _theirs, _kind, known), seen in together.items():
            out[i].append(hits_together(seen, OFF_ONE if known else OFF))
        return out

    return evidence


# --------------------------------------------------------------------------
# How good it is
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Row:
    """One question about something still hidden: is this move (or item) there?"""

    cluster: str  # the best-of-three set: its games are not independent
    who: tuple  # game, turn, side and Pokemon
    turn: int
    move: str
    item: str
    p: float
    hit: bool


@dataclass
class Score:
    rows: list[Row] = field(default_factory=list)

    def by_cluster(self, what: str) -> dict[str, tuple[float, int]]:
        """Each set's summed squared error and its questions, per Pokemon."""
        out: dict[str, list] = defaultdict(lambda: [0.0, set()])
        for r in self.rows:
            if bool(r.move) == (what == "move"):
                out[r.cluster][0] += (r.p - r.hit) ** 2
                out[r.cluster][1].add(r.who)
        return {k: (a, len(b)) for k, (a, b) in out.items()}

    def right(self, what: str) -> dict[str, tuple[int, int]]:
        """Each set's hidden moves (or items) guessed right, taking as many of
        the likeliest as are still hidden."""
        asked: dict[tuple, list[Row]] = defaultdict(list)
        for r in self.rows:
            if bool(r.move) == (what == "move"):
                asked[(r.cluster, r.who)].append(r)
        out: dict[str, list[int]] = defaultdict(lambda: [0, 0])
        for (cluster, _who), rows in asked.items():
            k = sum(r.hit for r in rows)
            top = sorted(rows, key=lambda r: (-r.p, r.move, r.item))[:k]
            out[cluster][0] += sum(r.hit and r.p > 0 for r in top)
            out[cluster][1] += k
        return {c: (a, b) for c, (a, b) in out.items()}

    def calibration(self, what: str, bins: int = 10) -> list[tuple[float, float, int]]:
        """(mean chance given, how often it was so, questions) in each tenth."""
        got: dict[int, list] = defaultdict(lambda: [0.0, 0, 0])
        for r in self.rows:
            if bool(r.move) == (what == "move") and r.p > 0:
                b = got[min(bins - 1, int(r.p * bins))]
                b[0] += r.p
                b[1] += r.hit
                b[2] += 1
        return [(a / n, h / n, n) for _k, (a, h, n) in sorted(got.items())]


def _separate(book: SetBook, sp: str, sh: Shown) -> Belief:
    """The same games' moves and items, each by itself: what a list of usage
    percentages can say."""
    counts = book.counts.get(sp)
    if not counts:
        return believe(book, sp, sh)
    moves, items, _ = _marginals(counts)
    held = {sh.item: 1.0} if sh.item else items
    return Belief(sp, {}, 1.0, _fill(moves, sh.moves), held, sh)


def usage_of(book: SetBook):
    """The book as usage statistics, for the engine's own guess
    (`wpa.hidden.belief_sheet`) from the same games."""
    from wpa.hidden import SetUsage

    out = {}
    for sp, counts in book.counts.items():
        moves, items, abilities = _marginals(counts)
        out[sp] = SetUsage(math.fsum(counts.values()), moves, items, abilities)
    return out


def score_games(
    games: Iterable[tuple[str, str]], book: SetBook, dex: Dex, evidence_for=None
) -> dict[str, Score]:
    """Every turn's start of these games, both sides as the viewer, for each of
    the other side's Pokemon that has been on the field: what was still hidden,
    against the open sheet. Four ways:

    - "joint": this module; "reveals": the same without the choices made;
    - "separate": each move and item by its own usage;
    - "engine": the engine's one guess today, from the same games;
    - "battle": "joint" and `evidence_for(log)`, when given: a function of
      (viewer, turn, rows) giving `side_beliefs`' evidence."""
    from wpa.features import unit_of
    from wpa.hidden import belief_sheet

    usage = usage_of(book)
    out = {k: Score() for k in ("joint", "reveals", "separate", "engine")}
    if evidence_for is not None:
        out["battle"] = Score()
    for tag, log in games:
        sheets = sheets_from_log(log)
        if set(sheets) != set(ROLES):
            continue
        cluster = unit_of(tag, log)[0]
        ask = evidence_for(log) if evidence_for is not None else None
        for viewer, by_turn in _shown_by_turn(log, dex).items():
            them = "p2" if viewer == "p1" else "p1"
            for turn, rows in by_turn.items():
                joint = _team(book, rows)
                ways: dict[str, list[tuple[Mapping, Mapping]]] = {
                    "joint": [(b.moves(), b.items()) for b in joint],
                    "reveals": [
                        (b.moves(), b.items()) for b in _team(book, rows, choices=False)
                    ],
                    "separate": [
                        (b.moves(), b.items())
                        for b in (_separate(book, sp, sh) for sp, _s, sh in rows)
                    ],
                }
                public = [
                    SheetMon(i, sp, sh.item, sh.ability, sh.moves, "")
                    for i, (sp, _s, sh) in enumerate(rows, start=1)
                ]
                ways["engine"] = [
                    ({m: 1.0 for m in g.moves}, {g.item: 1.0})
                    for g in belief_sheet(public, usage, dex)
                ]
                if ask is not None:
                    ways["battle"] = [
                        (b.moves(), b.items())
                        for b in _team(book, rows, ask(viewer, turn, rows))
                    ]
                for i, (sp, seen, sh) in enumerate(rows):
                    if not seen or i >= len(sheets[them]):
                        continue
                    truth = sheets[them][i]
                    who = (tag, turn, them, i)
                    hidden = set(truth.moves) - set(sh.moves)
                    asked = set(hidden).union(*(set(w[i][0]) for w in ways.values()))
                    asked -= set(sh.moves)
                    held = {truth.item}.union(*(set(w[i][1]) for w in ways.values()))
                    for way, got in ways.items():
                        moves, items = got[i]
                        for m in sorted(asked) if hidden else ():
                            p = min(1.0, moves.get(m, 0.0))
                            hit = m in hidden
                            out[way].rows.append(Row(cluster, who, turn, m, "", p, hit))
                        for it in sorted(held) if not sh.item else ():
                            p = min(1.0, items.get(it, 0.0))
                            hit = it == truth.item
                            out[way].rows.append(
                                Row(cluster, who, turn, "", it, p, hit)
                            )
    return out


def ratio(
    a: Mapping[str, tuple[float, int]],
    b: Mapping[str, tuple[float, int]] | None = None,
    draws: int = 1000,
    seed: int = 10,
) -> tuple[float, float, float]:
    """The pooled figure of `a` (less that of `b`), with a 95% interval that
    draws whole best-of-three sets."""
    keys = sorted(a)

    def value(pick: Sequence[str]) -> float:
        def pooled(x):
            n = sum(x.get(k, (0, 0))[1] for k in pick)
            return sum(x.get(k, (0, 0))[0] for k in pick) / n if n else 0.0

        return pooled(a) - (pooled(b) if b is not None else 0.0)

    rng = random.Random(seed)
    got = sorted(value(rng.choices(keys, k=len(keys))) for _ in range(draws))
    return value(keys), got[int(0.025 * draws)], got[int(0.975 * draws) - 1]


# --------------------------------------------------------------------------
# The question a player asks: can it knock mine out now?
# --------------------------------------------------------------------------


def knockout_chance(b: Belief, chance: Callable[[FullSet, str], float]) -> float:
    """The chance that this Pokemon has a move that knocks the target out, over
    its sets. `chance(set, move)`: how often that move does, from that set."""
    p = math.fsum(
        w * max((chance(s, m) for m in s.moves), default=0.0) for s, w in b.sets.items()
    )
    if b.unknown > 0:
        item = max(b.other_items, key=lambda i: b.other_items[i], default="")
        s = FullSet(tuple(sorted(b.other_moves)), item, b.shown.ability)
        none = 1.0
        for m, q in b.other_moves.items():
            none *= 1 - min(1.0, q) * chance(s, m)
        p += b.unknown * (1 - none)
    return min(1.0, p)


def knockout_questions(
    games: Iterable[tuple[str, str]], book: SetBook, dex: Dex, calc, store
) -> dict[str, dict[str, tuple[float, int]]]:
    """At every turn's start, for each of their active Pokemon and each of ours:
    can it knock ours out with one hit? What each way of guessing its set says,
    against the open sheet, as squared error by best-of-three set. Everything
    but the set is the same on both sides: likeliest stat points, the board's
    stages, status and hit points, no weather or screens."""
    from functools import lru_cache

    from wpa.choices import turns
    from wpa.features import _board_state, unit_of
    from wpa.hidden import belief_sheet
    from wpa.spreads import damage_request, prior

    usage = usage_of(book)
    out: dict[str, dict[str, list]] = {
        k: defaultdict(lambda: [0.0, 0]) for k in ("joint", "separate", "engine")
    }
    for tag, log in games:
        sheets = sheets_from_log(log)
        if set(sheets) != set(ROLES):
            continue
        cluster = unit_of(tag, log)[0]
        points = store.for_game(tag, log)

        @lru_cache(maxsize=None)
        def spread(mon: SheetMon):
            return max(prior(points, mon, dex), key=lambda c: c.weight)

        shown = _shown_by_turn(log, dex)
        for t in turns(log, dex):
            them = "p2" if t.role == "p1" else "p1"
            rows = shown[t.role][t.turn]
            joint = _team(book, rows)
            public = [
                SheetMon(i, sp, sh.item, sh.ability, sh.moves, "")
                for i, (sp, _s, sh) in enumerate(rows, start=1)
            ]
            engine = belief_sheet(public, usage, dex)
            for i, a in enumerate(t.theirs):
                if not a["active"] or a["fainted"] or i >= len(sheets[them]):
                    continue
                for j, d in enumerate(t.ours):
                    if not d["active"] or d["fainted"] or j >= len(sheets[t.role]):
                        continue
                    target = sheets[t.role][j]

                    @lru_cache(maxsize=None)
                    def hit(item: str, ability: str, nature: str, move: str) -> float:
                        if (dex.moves.get(move) or {}).get("category") == "Status":
                            return 0.0
                        mon = SheetMon(i + 1, rows[i][0], item, ability, (), nature)
                        st = _board_state(a)
                        st["item"] = item if st["item"] else ""
                        (got,) = calc.run(
                            [
                                damage_request(
                                    mon,
                                    st,
                                    spread(mon),
                                    target,
                                    _board_state(d),
                                    spread(target),
                                    move,
                                    dex,
                                )
                            ]
                        )
                        rolls = got.get("rolls") or []
                        need = d["hp_fraction"] * (got.get("max_hp") or 0)
                        return (
                            sum(r >= need for r in rolls) / len(rolls) if rolls else 0.0
                        )

                    def chance(s: FullSet, m: str) -> float:
                        return hit(s.item, s.ability, s.nature, m)

                    truth = sheets[them][i]
                    real = max(chance(_set_of(truth), m) for m in truth.moves)
                    g = engine[i]
                    said = {
                        "joint": knockout_chance(joint[i], chance),
                        "separate": knockout_chance(
                            _separate(book, rows[i][0], rows[i][2]), chance
                        ),
                        "engine": max(
                            (chance(_set_of(g), m) for m in g.moves), default=0.0
                        ),
                    }
                    for way, p in said.items():
                        out[way][cluster][0] += (p - real) ** 2
                        out[way][cluster][1] += 1
    return {k: {c: (a, n) for c, (a, n) in v.items()} for k, v in out.items()}


# --------------------------------------------------------------------------
# The command line
# --------------------------------------------------------------------------


def read_logs(
    folders: Sequence[Path],
    since: str = "",
    until: str = "",
    splits: Path | None = None,
) -> list:
    """The games (tag, log) in these folders' `logs_*.json` and `logs_*.jsonl`,
    uploaded from `since` on and before `until` (days, UTC). With `splits` (the
    split file) only its training games: the test split stays closed."""
    from collections import Counter

    from wpa.fetch_replays import _date
    from wpa.new_games import _records

    lo = _date(since) if since else 0
    hi = _date(until) if until else math.inf
    out: dict[str, str] = {}
    for d in folders:
        if not d.is_dir():
            raise SystemExit(f"no folder {d}")
        for r in _records(d, Counter()):
            if lo <= int(r["uploadtime"]) < hi:
                out[r["id"]] = r["log"]
        for path in sorted(d.glob("logs_*.json")):
            for tag, (when, log) in json.loads(path.read_text("utf-8")).items():
                if lo <= int(when) < hi:
                    out[tag] = log
    if splits is not None:
        where = json.loads(splits.read_text(encoding="utf-8"))["games"]
        out = {t: log for t, log in out.items() if where.get(t) == "train"}
    return sorted(out.items())


def _dex(a) -> Dex:  # pragma: no cover - needs a built Showdown
    from wpa.durations import FORMAT_MODS, showdown_for
    from wpa.team_sheets import load_dex

    return load_dex(showdown_for(a.format, a.showdown), FORMAT_MODS[a.format])


def _pct(p: float) -> str:
    """Never 100% for something that was not shown."""
    return f"{min(p, 0.99):.0%}"


def describe(beliefs: Sequence[Belief], names: Sequence[str]) -> str:
    out = []
    for b, name in zip(beliefs, names):
        moves = sorted(b.moves().items(), key=lambda x: (-x[1], x[0]))
        items = sorted(b.items().items(), key=lambda x: (-x[1], x[0]))[:3]
        out.append(name)
        out.append(
            "  moves  "
            + ", ".join(
                f"{m} (shown)" if m in b.shown.moves else f"{m} {_pct(p)}"
                for m, p in moves
                if p >= 0.05
            )
        )
        out.append(
            "  item   "
            + (
                f"{b.shown.item} (shown)"
                if b.shown.item
                else ", ".join(f"{i or 'none'} {_pct(p)}" for i, p in items)
                or "unknown"
            )
        )
        if not b.sets:
            out.append("  (nobody in the book brought a set like this)")
    return "\n".join(out)


def _show(a) -> None:
    from wpa import replay as R

    if not a.book.exists():
        raise SystemExit(f"no book at {a.book}: build it first (see the top of --help)")
    tag, log = R.load(a.game)
    if not R.has_sheets(log):
        team = Path(a.team) if a.team else None
        if team is None or not team.exists():
            raise SystemExit("this game shows no team sheets: give yours with --team")
        text = team.read_text(encoding="utf-8")
        log = R.with_sheets(log, R.side_of(log, a.player), text)
    try:
        role = a.player if a.player in ROLES else R.side_of(log, a.player)
    except R.ReplayError as e:
        raise SystemExit(f"{a.player} is not in this game") from e
    book, dex = load(a.book), _dex(a)
    evidence = None
    if not a.fast:  # pragma: no cover - needs the calculator
        from wpa.damage import Calc, for_format
        from wpa.spreads import UsageStore

        ask = battle_evidence(
            tag, log, dex, for_format(Calc(), a.format), UsageStore(a.usage)
        )
        rows = _shown_by_turn(log, dex)[role].get(a.turn)
        evidence = ask(role, a.turn, rows) if rows else None
    try:
        got = side_beliefs(log, role, a.turn, book, dex, evidence)
    except ValueError as e:
        raise SystemExit(str(e)) from e
    names = R.sheet_names(log)["p2" if role == "p1" else "p1"]
    print(f"What they probably carry, at the start of turn {a.turn}:\n")
    print(describe(got, names))


def _report(scores: Mapping[str, Score]) -> str:
    out = [f"{'':10}{'moves right':>14}{'items right':>14}{'error, moves':>24}"]
    out[0] += f"{'error, items':>24}"
    for way, s in scores.items():
        line = f"{way:10}"
        for what in ("move", "item"):
            line += f"{ratio(s.right(what))[0]:>14.1%}"
        for what in ("move", "item"):
            x, lo, hi = ratio(s.by_cluster(what))
            line += f"{x:>10.3f} ({lo:.3f}-{hi:.3f})"
        out.append(line)
    return "\n".join(out)


def main(argv: Sequence[str] | None = None) -> None:
    p = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    p.add_argument("what", choices=("build", "show", "check"))
    p.add_argument("game", nargs="?", help="show: a saved replay")
    p.add_argument("--player", default="", help="show: your Showdown name (or p1, p2)")
    p.add_argument("--turn", type=int, default=1)
    p.add_argument("--team", help="show: your team paste, for a closed-sheet game")
    p.add_argument("--logs", nargs="+", type=Path, default=[])
    p.add_argument("--splits", type=Path, help="learn from its training games only")
    p.add_argument("--since", default="", help="first day, e.g. 2026-12-06")
    p.add_argument("--until", default="", help="the day after the last")
    p.add_argument("--book", type=Path, default=DEFAULT)
    p.add_argument("--out", type=Path, default=DEFAULT)
    p.add_argument("--format", default="regmd")
    p.add_argument("--usage", type=Path, default=Path("usage_stats"))
    p.add_argument("--showdown", type=Path, default=Path("pokemon-showdown"))
    p.add_argument("--fast", action="store_true", help="leave damage and speed out")
    a = p.parse_args(argv)
    if a.what == "show":
        if not a.game or not a.player:
            p.error("show needs a saved replay and --player")
        return _show(a)
    if not a.logs:
        p.error(f"{a.what} needs --logs")
    games = read_logs(a.logs, a.since, a.until, a.splits)
    if a.what == "build":
        book = learn(games, _dex(a))
        save(book, a.out)
        kinds = sum(len(c) for c in book.counts.values())
        print(
            f"{a.out}: {book.games} game{'s' * (book.games != 1)}, "
            f"{len(book.counts)} Pokemon, {kinds} different sets"
        )
        return None
    print(_report(score_games(games, load(a.book), _dex(a))))
    return None


if __name__ == "__main__":  # pragma: no cover
    main()
