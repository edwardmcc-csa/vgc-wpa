"""Live advice, the first step (worked ahead in Week 12, toward advice during a
match). At a turn's start: your likely choices, ranked by your win chance
against the opponent's likely replies, valued as the analysis values them
(DEFINITIONS §3, §4 and §7): the same resolver, opponent model and win
probability model as the replay report.

It reads a game so far: a log that ends at a turn's start, or a finished game
at a turn you name (`--turn`), as if that turn had not been played. With the
opponent's sheet hidden (a game that shows none, or `--hidden`), their sets are
believed from the usage statistics and what the game had shown (`wpa.hidden`).

    python -m wpa.advise LINK --player "your name" --turn 3

The best of your likely choices is the model's, against the replies it expects:
a coaching number, not a solver's answer (as in the replay report)."""

from __future__ import annotations

import argparse
import sys
from collections import Counter
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from functools import partial
from pathlib import Path
from typing import Any, NamedTuple

import numpy as np

from wpa.choices import Action
from wpa.replay import ReplayError

Joint = tuple[Action, ...]
Mix = list[tuple[Joint, float]]


def _own(tools, fmt: str, log: str | None = None):
    """The tools with `fmt`'s own models where it has them (Week 15), and each
    player's strength by the rating the log shows (revision 15); tools without
    formats of their own (a stand-in) as they are."""
    if hasattr(tools, "for_format"):
        tools = tools.for_format(fmt)
    if log is not None and hasattr(tools, "for_game"):
        tools = tools.for_game(log)
    return tools


def up_to_turn(log: str, turn: int | None) -> str:
    """The log up to the start of `turn` (its `|turn|` line), or of the last turn
    the log reaches when None; it then ends with an empty block, so the turn's
    start is a decision point (`decisions.build_game` takes one after it)."""
    lines = log.rstrip("\n").split("\n")
    while lines and lines[-1] == "|":
        lines.pop()
    starts = [i for i, x in enumerate(lines) if x.startswith("|turn|")]
    if turn is None:
        if any(x.startswith("|win|") or x.split("|")[1:2] == ["tie"] for x in lines):
            raise ReplayError(
                "this game is over: name the turn to advise on with --turn"
            )
        if not starts:
            raise ReplayError("the log has not reached turn 1 yet")
        i = starts[-1]
    else:
        i = next((k for k in starts if lines[k] == f"|turn|{turn}"), -1)
        if i < 0:
            raise ReplayError(f"this game never reached turn {turn}")
    return "\n".join(lines[: i + 1]) + "\n|\n"


def rank(
    value: Callable[[Joint, Joint], float], choices: Mix, replies: Mix
) -> list[tuple[Joint, float, float]]:
    """Each choice with its expected win chance against the replies (and how
    often players choose it), best first."""
    from wpa.attribution import expected

    got = [(j, expected(value, [(j, 1.0)], replies), p) for j, p in choices]
    return sorted(got, key=lambda x: -x[1])


PAIRS_A_WORKER = 4  # Week 19, Task 9: a batch waits for its slowest pair


def batch_pairs(tools) -> int:
    """The pairs the search asks for at a time: 12 on one core, about four a
    worker on several (`wpa.cores`), never fewer."""
    cores = getattr(tools, "cores", None)
    return 12 if cores is None else max(12, PAIRS_A_WORKER * cores.n)


def rank_all(
    value: Callable[[Joint, Joint], float],
    full: Mix,
    replies: Mix,
    prepare: Callable[[list], Any] | None = None,
    screen: int = 3,
    finalists: int = 12,
) -> tuple[list[tuple[Joint, float, float]], int]:
    """Every choice the rules allow (`full`, with how often players make each),
    ranked by win chance against the replies, best first (DEFINITIONS §4,
    revision 13). With more than the ones players usually make and `finalists`
    together, a first pass values each choice against the `screen` likeliest
    replies; its best `finalists`, with the ones players usually make, are then
    valued against every reply. The choice model only orders the search: no
    choice is dropped for being unusual. Choices valued in the first pass only
    follow the others, by that value. `prepare` is given each pass's pairs
    (yours, theirs) before it is valued. Returns the ranking (choice, win
    chance, how often players make it) and how many choices were compared."""
    from wpa.attribution import USUAL, expected

    def ask(pairs: list) -> None:
        if prepare is not None:
            prepare(pairs)

    order = sorted(full, key=lambda x: -x[1])
    chance = dict(order)
    if len(order) <= USUAL + finalists:
        ask([(j, y) for j, _ in order for y, _ in replies])
        got = [(j, expected(value, [(j, 1.0)], replies), p) for j, p in order]
        return sorted(got, key=lambda x: -x[1]), len(order)
    top = sorted(replies, key=lambda x: -x[1])[:screen]
    total = sum(q for _, q in top)
    top = [(y, q / total) for y, q in top]
    ask([(j, y) for j, _ in order for y, _ in top])
    first = {j: expected(value, [(j, 1.0)], top) for j, _ in order}
    best = sorted(first, key=lambda j: -first[j])[:finalists]
    final = list(dict.fromkeys([*(j for j, _ in order[:USUAL]), *best]))
    ask([(j, y) for j in final for y, _ in replies])
    got = sorted(
        ((j, expected(value, [(j, 1.0)], replies), chance[j]) for j in final),
        key=lambda x: -x[1],
    )
    done = set(final)
    rest = sorted((j for j, _ in order if j not in done), key=lambda j: -first[j])
    return got + [(j, first[j], chance[j]) for j in rest], len(order)


def take_turns(firsts: Sequence, rest: Sequence) -> list:
    """Week 20 (the PO, 10 Dec, the Charizard review): the plays that might
    knock a foe out first (`knockouts_first`) take turns with the others, the
    likeliest first, so the likeliest play is always among the first two
    valued: a knock-out try, the likeliest play, the next try, the next
    likeliest, and so on, then whichever list is longer."""
    out: list = []
    for k in range(max(len(firsts), len(rest))):
        out += [*firsts[k : k + 1], *rest[k : k + 1]]
    return out


@dataclass
class Search:
    """`rank_within`'s ranking and what it valued."""

    ranked: list[tuple[Joint, float, float]]  # best first, as `rank_all`
    compared: int  # every choice the rules allow
    full: int  # valued against every reply
    screened: int  # valued against the likeliest replies only
    stopped: bool  # the time ran out before the search was done
    # the order it went in, and the first pass's values (against their
    # likeliest replies; empty when every play went against every reply):
    # Week 19, Task 10's data
    order: list = field(default_factory=list)
    first: dict = field(default_factory=dict)


def rank_within(
    value: Callable[[Joint, Joint], float],
    full: Mix,
    replies: Mix,
    prepare: Callable[[list], Any],
    stop: Callable[[], bool],
    known: Sequence[Joint] = (),
    screen: int | None = None,
    finalists: int | None = None,
    pairs: int = 12,
    last: Collection[Joint] = (),
    firsts: Collection[Joint] = (),
    reorder: Callable[[list[Joint]], list[Joint]] | None = None,
) -> Search:
    """`rank_all` within a time (the bot, Week 16 Task 2): the same passes,
    each going the likeliest choices first (the second, the best of the first
    pass first) in batches of about `pairs` pairs, and stopping when `stop()`
    says the time is up (looked at before every batch, the first too, and by
    `prepare` between pairs: a batch it cuts short, saying False, is not
    counted). With nothing valued, the likeliest play comes first (Week 17).
    With time to spare, the ranking is `rank_all`'s. When the
    time runs out: the choices valued against every reply first (with `known`,
    choices already valued so: the replies' weighing values the likely ones),
    then those valued against the likeliest replies, then the rest, likeliest
    first, with no value (NaN). Nothing is dropped. `reorder` (Week 20, Task
    5's ranker, `wpa.ranker.reorder`): the plays in its order instead, given
    the search's own."""
    from wpa.attribution import FINALISTS, SCREEN, USUAL, expected

    screen = SCREEN if screen is None else screen
    finalists = FINALISTS if finalists is None else finalists
    # plays to value last (`wpa.shortcuts.value_last`, Week 17) go after the
    # rest, whatever their odds; plays that knock a foe out (`firsts`,
    # `knockouts_first`, Week 19 Task 7) before the rest
    ahead_ = set(firsts)
    by_chance = sorted(full, key=lambda x: -x[1])
    order = [
        *take_turns(
            [x for x in by_chance if x[0] in ahead_ and x[0] not in last],
            [x for x in by_chance if x[0] not in ahead_ and x[0] not in last],
        ),
        *(x for x in by_chance if x[0] in last),
    ]
    chance = dict(order)
    if reorder is not None:
        order = [(j, chance[j]) for j in reorder([j for j, _ in order])]
    stopped = False

    def batches(js: list[Joint], ys: Mix) -> list[Joint]:
        nonlocal stopped
        done: list[Joint] = []
        step = max(1, pairs // max(1, len(ys)))
        for k in range(0, len(js), step):
            if stop():  # nothing valued yet: the likeliest play (Week 17)
                stopped = True
                break
            part = js[k : k + step]
            if prepare([(j, y) for j in part for y, _ in ys]) is False:
                stopped = True  # cut short between pairs: not counted
                break
            done += part
        return done

    def full_value(j: Joint) -> float:
        return expected(value, [(j, 1.0)], replies)

    if len(order) <= USUAL + finalists:
        first: dict[Joint, float] = {}
        vals = {j: full_value(j) for j in batches([j for j, _ in order], replies)}
    else:
        top = sorted(replies, key=lambda x: -x[1])[:screen]
        total = sum(q for _, q in top)
        top = [(y, q / total) for y, q in top]
        done = batches([j for j, _ in order], top)
        first = {j: expected(value, [(j, 1.0)], top) for j in done}
        best = sorted(first, key=lambda j: -first[j])[:finalists]
        final = list(dict.fromkeys([*(j for j, _ in order[:USUAL]), *best]))
        final = [j for j in sorted(final, key=lambda j: -first.get(j, -1.0))]
        vals = {}
        if not stopped:
            vals = {j: full_value(j) for j in batches(final, replies)}
    if stopped:  # every play already valued against every reply counts
        vals.update({j: full_value(j) for j in known if j in chance and j not in vals})
    got = sorted(((j, vals[j], chance[j]) for j in vals), key=lambda x: -x[1])
    rest = sorted((j for j in first if j not in vals), key=lambda j: -first[j])
    got += [(j, first[j], chance[j]) for j in rest]
    seen = set(vals) | set(first)
    got += [
        (j, float("nan"), p)
        for j, p in sorted(full, key=lambda x: (x[0] in last, -x[1]))
        if j not in seen
    ]
    return Search(
        got,
        len(order),
        len(vals),
        len(rest),
        stopped,
        order=[j for j, _p in order],
        first=first,
    )


KO_SHARE = 0.5  # a foe down before it moves at this chance: valued first
KO_MOST = 8  # plays valued first at most


def ko_chance(
    hits: Sequence[Sequence[tuple[float, int]]], accs: Sequence[float], hp: int
) -> float:
    """The chance that the hits that land take at least `hp` hit points: each
    hit (chance, damage) over its rolls, landing at its accuracy."""
    dist = {0: 1.0}
    for rolls, acc in zip(hits, accs):
        nxt: dict[int, float] = {}
        for d, p in dist.items():
            if acc < 1:
                nxt[d] = nxt.get(d, 0.0) + p * (1 - acc)
            for q, dmg in rolls:
                e = min(hp, d + dmg)
                nxt[e] = nxt.get(e, 0.0) + p * acc * q
        dist = nxt
    return sum(p for d, p in dist.items() if d >= hp)


def _world(sides: Mapping, fld):
    """A board as the resolver works on it (as `Resolver.resolve` sets it up),
    for its damage rolls without resolving a turn."""
    import copy

    from wpa.resolver import _World

    w = _World(
        1.0,
        {
            r: [dict(m, boosts=dict(m.get("boosts") or {})) for m in sides[r]]
            for r in ("p1", "p2")
        },
        copy.deepcopy(fld),
        set(),
    )
    for r in ("p1", "p2"):
        for k, x in enumerate(w.sides[r]):
            x["_who"] = (r, k)
    return w


def _damage_worth(rv):
    """How much of the foes' hit points an action takes on a board (`_world`),
    on average: each attack's rolls at its accuracy, as shares of the foes'
    full hit points, no more than they have left. 0 for anything else."""
    from wpa.resolver import RETURNS

    dealt: dict[tuple, float] = {}

    def worth(w, q: str, a) -> float:
        if a.kind != "move" or not a.move or a.move in RETURNS:
            return 0.0
        m = rv.move(a.move)
        if m.get("category") in (None, "Status"):
            return 0.0
        key = (id(w), q, a.user, a.move, a.target)
        if key not in dealt:
            tgts = rv._targets_all(w, q, a, m)
            total = 0.0
            for t in tgts:
                if t[0] == q:
                    continue
                rolls = rv._rolls(w, q, a, m, t, len(tgts) > 1)
                full = rv.max_hp(*t) or 1
                have = w.sides[t[0]][t[1]]["hp_fraction"]
                mean = sum(p * d for p, d in rolls) / full
                total += rv._accuracy(w, q, a, m, t) * min(have, mean)
            dealt[key] = total
        return dealt[key]

    return worth


def strongest_attacks(rv, plays: Callable[[Mapping, str], Sequence[Joint]]):
    """Week 19, Task 6: for the look-ahead's race (`Ahead(strongest=...)`),
    each side's play that takes the most of the other side's hit points on
    average (`_damage_worth`), from the damage alone: nothing resolved (the
    look-ahead run of 27 Nov: resolving every pair of plays for it took 49 of
    a turn's 61 seconds). A play with no attack ranks last."""
    worth = _damage_worth(rv)

    def pick(sides: Mapping, fld) -> dict[str, Joint]:
        w = _world(sides, fld)
        out: dict[str, Joint] = {}
        for q in ("p1", "p2"):
            js = list(plays(sides, q))
            if js:
                out[q] = max(js, key=lambda j: sum(worth(w, q, a) for a in j))
        return out

    return pick


SECOND_SHARE = 1 / 3  # of a turn's time, kept for the second turn
SECOND_TOP, SECOND_REPLIES, SECOND_KEEP = 3, 2, 3  # our plays, their replies, plays


def pruned_plays(rv, plays: Callable[[Mapping, str], Sequence[Joint]], fld, keep: int):
    """For the second turn looked at: a side's `keep` strongest plays by the
    damage alone (`_damage_worth`, on the board with this turn's field), and
    its strongest play with a Protect in it."""
    from wpa.ahead import WAITS

    worth = _damage_worth(rv)

    def pick(sides: Mapping, q: str) -> list[Joint]:
        js = list(plays(sides, q))
        if len(js) <= keep:
            return js
        w = _world(sides, fld)
        ranked = sorted(js, key=lambda j: -sum(worth(w, q, a) for a in j))
        out = ranked[:keep]
        guard = next((j for j in ranked if any(a.move in WAITS for a in j)), None)
        if guard is not None and guard not in out:
            out.append(guard)
        return out

    return pick


def second_look(
    tv, pt, tools, fmt: str, role: str, own_four, strength, stop: Callable[[], bool]
) -> Callable[[Joint, Joint], float]:
    """Our play `j` against their reply `y` (each as the player sees them)
    valued over two turns (`second_turn`): from the likeliest boards after
    this turn, each side's few strongest plays (`pruned_plays`) resolved, our
    best against theirs weighed by their worth (`wpa.ahead.Ahead`, one turn
    deep, no race), the win model after; NaN when `stop` came first."""
    from wpa import ahead as H
    from wpa import attribution as A
    from wpa import choices as C

    four = A.brought_four({r: pt.brought.get(r, set()) for r in ("p1", "p2")})
    if own_four:
        four[role] = set(own_four)
    dex = tools.dexes[fmt]

    def plays(sides, q):
        o = "p2" if q == "p1" else "p1"
        opts = C.options(sides[q], sides[o], pt.view[q], dex, four[q], pt.view[o])
        return C.joint(opts)

    if hasattr(pt.rv, "_rolls"):
        plays = pruned_plays(pt.rv, plays, pt.fld, SECOND_KEEP)
    other = "p2" if role == "p1" else "p1"
    look = H.Ahead(
        pt.rv,
        plays,
        pt.bw,
        four,
        strength=A._side(strength, other) if strength else 0.0,
        depth=1,
        race=0,
        replace=H.forced_replacement(pt.rv, four),
        stop=stop,
        me=role,
    )

    def value_of(j, y) -> float:
        key = (j, y) if role == "p1" else (y, j)
        if key not in tv.outcomes and tv.prepare([key], stop) is False:
            return float("nan")
        outs = tv.outcomes.get(key)
        if not outs:
            return float("nan")
        v = sum(p * look.value(o, 1, pt.sides) for o, p in H.likeliest(outs, 0.9, 2))
        return v if role == "p1" else 1.0 - v

    return value_of


def _looked_up(got: Mapping, j, y) -> float:
    return got.get((j, y), float("nan"))


def _never() -> bool:
    return False


def _no_room(limit: Budget) -> bool:
    return not limit.room()


def second_turn(
    tv,
    pt,
    tools,
    fmt: str,
    role: str,
    own_four,
    strength,
    ranked: list,
    replies: Sequence[tuple[Joint, float]],
    seconds: float,
) -> tuple[list, int]:
    """Week 19, Task 6 (the PO, 29 Nov: "Or even just start with the first 2
    turns"): our best `SECOND_TOP` plays, each against their likeliest
    `SECOND_REPLIES` replies, valued again by playing the next turn out too
    (`second_look`). Ranked again by those values (`played_leads`), within
    `seconds` (`Budget`); the plays not reached keep their place after. On
    several cores (`wpa.cores`, Task 9, the PO, 30 Nov: "task 9 may allow us
    to garner the two turn actual performance"), every pair at once, as many
    of our plays as there are workers. Gives the choices and how many were
    valued over two turns."""
    limit = Budget(seconds)
    valued = [c for c in ranked if c[1] == c[1]]
    rest = [c for c in ranked if c[1] != c[1]]
    done: list = []
    cores = getattr(tv, "cores", None)
    if cores is not None and hasattr(tv, "second"):
        top = max(SECOND_TOP, cores.n)
        ys = [y for y, _q in likeliest_of(replies, SECOND_REPLIES, 0.9)]
        asks = [(j, y) for j, _v, _p in valued[:top] for y in ys]
        got_ = tv.second(asks, fmt, role, own_four, strength, limit.stop())

        value_of: Callable[[Joint, Joint], float] = partial(_looked_up, got_)
        stop: Callable[[], bool] = _never
    else:
        top = SECOND_TOP
        look = second_look(tv, pt, tools, fmt, role, own_four, strength, limit.over)
        value_of = limit.timed(look)
        stop = partial(_no_room, limit)

    got = played_leads(
        valued,
        replies,
        value_of,
        stop,
        top=top,
        against=SECOND_REPLIES,
        mass=0.9,
        done=done,
    )
    return got + rest, len(done)


def knockouts_first(
    tv,
    role: str,
    ours: Mix,
    theirs: Mix,
    stop: Callable[[], bool],
    share: float = KO_SHARE,
    most: int = KO_MOST,
    scores: dict | None = None,
) -> list[Joint]:
    """Week 19, Task 7: the plays that knock a foe out before it can move, so
    that the search values them first (`rank_within`'s and `strong_within`'s
    `firsts`). From the damage alone, nothing resolved: for each foe on the
    field, against each of the other side's replies (`theirs`, by the choice
    model's chances), our hits that land before its action (a higher priority,
    or the same and a faster user, slower under Trick Room; Sucker Punch only
    into an attack), and the chance that together they take its hit points
    (`ko_chance`, at their accuracy). A foe that protects or switches is not
    knocked out; Wide Guard stops our spread moves, Quick Guard our priority
    ones. A play is kept when that chance, over their replies, is at least
    `share` for one foe; at most `most`, the surest first, then the likeliest.
    The time is looked at before each play; those not reached are not kept.
    Not asked: a Focus Sash, a redirection, a Fake Out on our attacker; the
    search values those. `scores`, when given, gets every play's chance (Week
    20, Task 5: what the ranker learns from)."""
    rv = getattr(tv, "resolver", None)
    if not ours or not theirs or rv is None or not hasattr(rv, "_rolls"):
        return []
    from wpa.decisions import PROTECT_MOVES
    from wpa.resolver import RETURNS

    other = "p2" if role == "p1" else "p1"
    base = _world(tv.sides, tv.fld)
    foes = [
        i for i, x in enumerate(base.sides[other]) if x["active"] and not x["fainted"]
    ]
    weight = sum(q for _, q in theirs) or 1.0

    def attacking(a) -> bool:
        return (
            a.kind == "move"
            and bool(a.move)
            and rv.move(a.move).get("category") not in (None, "Status")
        )

    # each foe's action in their replies, as far as it decides whether our
    # hits land first: (priority or None when it does not act, an attack,
    # Wide Guard, Quick Guard) -> chance; protecting or switching: left out
    kinds: dict[int, dict[tuple, float]] = {i: {} for i in foes}
    for y, q in theirs:
        wide = any(b.kind == "move" and b.move == "wideguard" for b in y)
        guard = any(b.kind == "move" and b.move == "quickguard" for b in y)
        for i in foes:
            act = next((b for b in y if b.user == i), None)
            if act is not None and (act.kind != "move" or act.move in PROTECT_MOVES):
                continue
            pr = None if act is None else rv._priority(base, other, act)
            key = (pr, act is not None and attacking(act), wide, guard)
            kinds[i][key] = kinds[i].get(key, 0.0) + q / weight
    worlds: dict[tuple, object] = {}
    rolls: dict[tuple, tuple | None] = {}
    chances: dict[tuple, float] = {}

    def world(j: Joint):
        megas = tuple(a.user for a in j if a.kind == "move" and a.mega)
        if megas not in worlds:
            w = base.clone() if megas else base
            if megas:
                rv._megas(w, {role: j})
            worlds[megas] = w
        return worlds[megas]

    def hit(w, a, i):
        """Our action `a` on foe `i`: (rolls, accuracy, priority, faster,
        spread), or None when it does not reach it."""
        key = (id(w), a.user, a.move, a.target, i)
        if key not in rolls:
            rolls[key] = None
            if attacking(a) and a.move not in RETURNS:
                m = rv.move(a.move)
                tgts = rv._targets_all(w, role, a, m)
                if (other, i) in tgts:
                    tgt = (other, i)
                    us, them = rv._speed(w, role, a.user), rv._speed(w, other, i)
                    rolls[key] = (
                        rv._rolls(w, role, a, m, tgt, len(tgts) > 1),
                        rv._accuracy(w, role, a, m, tgt),
                        rv._priority(w, role, a),
                        us < them if w.fld.trickroom else us > them,
                        len(tgts) > 1,
                    )
        return rolls[key]

    def lands(h, a, kind) -> bool:
        pr, atk, wide, guard = kind
        _r, _acc, mine, faster, spread = h
        if (wide and spread) or (guard and mine > 0):
            return False
        if a.move in ("suckerpunch", "thunderclap") and not atk:
            return False
        return pr is None or mine > pr or (mine == pr and faster)

    hp = {
        i: round(base.sides[other][i]["hp_fraction"] * rv.max_hp(other, i))
        for i in foes
    }
    sure = []
    for n, (j, p) in enumerate(ours):
        if stop():
            break
        w = world(j)
        best = 0.0
        for i in foes:
            got = [(k, a, h) for k, a in enumerate(j) if (h := hit(w, a, i))]
            if not got:
                continue
            down = 0.0
            for kind, q in kinds[i].items():
                first = tuple(k for k, a, h in got if lands(h, a, kind))
                if not first:
                    continue
                ck = (
                    id(w),
                    i,
                    tuple((j[k].user, j[k].move, j[k].target) for k in first),
                )
                if ck not in chances:
                    hs = [h for k, _a, h in got if k in first]
                    chances[ck] = ko_chance(
                        [h[0] for h in hs], [h[1] for h in hs], hp[i]
                    )
                down += q * chances[ck]
            best = max(best, down)
        if scores is not None:
            scores[j] = best
        if best >= share:
            sure.append((best, p, n, j))
    sure.sort(key=lambda x: (-x[0], -x[1], x[2]))
    return [j for *_k, j in sure[:most]]


# Week 21 (the PO, 14 Dec: "identify fake out & priority moves as good
# candidates to help with choiced opponents. Even a resisted priority move can
# help with a hp-dependent move like dragon energy")
DISRUPT_SHARE = 0.3  # a threat stopped or cut by this much: valued first
DISRUPT_MOST = 4  # such plays valued first at most
HP_POWER = {"eruption", "waterspout", "dragonenergy"}  # power by the user's HP
CHOICE_ITEMS = {"choicescarf", "choiceband", "choicespecs"}


def disruptors_first(
    tv,
    role: str,
    ours: Mix,
    theirs: Mix,
    stop: Callable[[], bool],
    share: float = DISRUPT_SHARE,
    most: int = DISRUPT_MOST,
) -> list[Joint]:
    """The plays that stop or weaken a threat before it moves, so that the
    search values them early, after the knock-outs (`knockouts_first`). A
    threat is a foe whose reply (by the choice model's chances) is an attack
    while a Choice item (shown, or believed) locks it, or a move whose power
    falls with its hit points (Dragon Energy, Eruption, Water Spout). Our
    Fake Out on it stops it (not on a Ghost, an Inner Focus, a Covert Cloak);
    our hits that land before its move (a higher priority) cut such a move's
    power by the share of its hit points they take; neither counts where the
    field stops a priority move (Psychic Terrain, on a grounded foe). A play
    is kept when, for one foe, the threat's chance times what the play does to
    it is at least `share`; at most `most`, the strongest first. From the
    damage alone, nothing resolved; the time is looked at before each play."""
    rv = getattr(tv, "resolver", None)
    if not ours or not theirs or rv is None or not hasattr(rv, "_rolls"):
        return []
    from wpa.resolver import RETURNS

    other = "p2" if role == "p1" else "p1"
    base = _world(tv.sides, tv.fld)
    foes = [
        i for i, x in enumerate(base.sides[other]) if x["active"] and not x["fainted"]
    ]
    weight = sum(q for _, q in theirs) or 1.0

    def attacking(move: str) -> bool:
        return bool(move) and rv.move(move).get("category") not in (None, "Status")

    # each foe: (the chance it is a threat, the priority of its threat move,
    # whether its power falls with its hit points) over their replies
    threat: dict[int, list[float]] = {i: [0.0, 0.0] for i in foes}
    prio: dict[int, int] = {}
    for y, q in theirs:
        for i in foes:
            act = next((b for b in y if b.user == i), None)
            if act is None or act.kind != "move" or not attacking(act.move):
                continue
            st = base.sides[other][i]
            locked = st.get("item") in CHOICE_ITEMS and bool(st.get("last_move"))
            hp_move = act.move in HP_POWER
            if not (locked or hp_move):
                continue
            threat[i][0] += q / weight
            threat[i][1] += q / weight if hp_move else 0.0
            prio[i] = max(prio.get(i, -9), rv._priority(base, other, act))

    def flinch_proof(i: int) -> bool:
        st = base.sides[other][i]
        types = {t.lower() for t in st.get("types") or ()}
        ab = rv.ability(other, i, st) if hasattr(rv, "ability") else ""
        return "ghost" in types or ab == "innerfocus" or st.get("item") == "covertcloak"

    def stopped_by_the_field(a, i: int) -> bool:
        """Psychic Terrain (Indeedee-F's Psychic Surge) fails a priority move,
        Fake Out too, aimed at a grounded foe; Queen's Majesty and the guards
        fail it as well (Week 21: the resolver's own rule, `_blocked`)."""
        return bool(rv._blocked(base, role, a, rv.move(a.move), (other, i), False))

    scored = []
    for n, (j, p) in enumerate(ours):
        if stop():
            break
        best = 0.0
        for i in foes:
            chance, hp_share = threat[i]
            if chance <= 0:
                continue
            stopped, cut = False, 0.0
            for a in j:
                if (
                    a.kind != "move"
                    or a.move in RETURNS
                    or a.target not in (("foe", i), None)
                ):
                    continue
                if a.move == "fakeout":
                    stopped = stopped or (
                        a.target == ("foe", i)
                        and not flinch_proof(i)
                        and not stopped_by_the_field(a, i)
                    )
                    continue
                m = rv.move(a.move)
                if not attacking(a.move) or rv._priority(base, role, a) <= prio[i]:
                    continue
                if stopped_by_the_field(a, i):
                    continue
                tgts = rv._targets_all(base, role, a, m)
                if (other, i) not in tgts:
                    continue
                rolls = rv._rolls(base, role, a, m, (other, i), len(tgts) > 1)
                hp = base.sides[other][i]["hp_fraction"] * rv.max_hp(other, i)
                total = sum(c for c, _d in rolls)
                if not total or hp <= 0:
                    continue
                mean = sum(c * d for c, d in rolls) / total
                cut += rv._accuracy(base, role, a, m, (other, i)) * mean / hp
            best = max(best, chance if stopped else hp_share * min(1.0, cut))
        if best >= share:
            scored.append((best, p, n, j))
    scored.sort(key=lambda x: (-x[0], -x[1], x[2]))
    return [j for *_k, j in scored[:most]]


def strong_within(
    tv,
    plain: Mapping[str, Mix],
    strength,
    role: str,
    stop: Callable[[], bool],
    pairs: int = 12,
    firsts: Collection[Joint] = (),
    chance: Mapping[Joint, float] | None = None,
) -> tuple[Mix, list[Joint] | None]:
    """The other side's likely replies weighed by their worth (`strong_mixes`),
    within a time: against the player's likely choices, likeliest first, each
    against every one of their replies; when `stop()` says the time is up,
    against those valued so far. The time is looked at before each batch of
    about `pairs` pairs and between pairs (Week 17: one choice against every
    reply took up to 145 s); with none weighed, their replies are taken as
    they come. With time to spare, `strong_mixes`'s. Returns
    their weighed replies and the player's likely choices they were weighed
    against, each now valued against every one of them (None at strength 0:
    nothing to weigh). `chance` (Week 20): each play's own chance from the
    choice model, to go by: the likely plays' weights are their own chances
    only for the likeliest few, and a draw from the rest carries a share of
    what is left, above any real play's chance on a turn spread thin."""
    from wpa.attribution import _none, _side, strengthened

    other = "p2" if role == "p1" else "p1"
    theirs, ours = plain[other], plain[role]
    s = 0.0 if _none(strength) else _side(strength, other)
    if not s:
        return list(theirs), None
    used: list[int] = []
    ahead_ = set(firsts)  # plays that knock a foe out first (Week 19 Task 7)
    own = chance or {}
    by_chance = sorted(range(len(ours)), key=lambda k: -own.get(ours[k][0], ours[k][1]))
    for i in take_turns(  # taking turns with the likeliest (Week 20)
        [k for k in by_chance if ours[k][0] in ahead_],
        [k for k in by_chance if ours[k][0] not in ahead_],
    ):
        j = ours[i][0]
        asks = [(j, y) if role == "p1" else (y, j) for y, _ in theirs]
        whole = True
        for k in range(0, len(asks), pairs):
            if stop() or tv.prepare(asks[k : k + pairs], stop) is False:
                whole = False
                break
        if not whole:
            break
        used.append(i)
    if not used:  # nothing weighed in time: their replies as they come
        return list(theirs), []
    part = [x for i, x in enumerate(ours) if i in set(used)]
    return strengthened(tv.for_role(other), theirs, part, s), [ours[i][0] for i in used]


@dataclass
class Advice:
    tag: str
    turn: int
    role: str
    wp: float  # the player's win chance now
    # best first: the choice (a joint, or a `Pick` at "bring"), chance after,
    # how often players make it
    choices: list[tuple[Any, float, float]]
    replies: list[tuple[Joint, float]]  # their likeliest replies, with chances
    kept: float  # the share of their replies' chance taken exactly
    hidden: bool  # the opponent's sheet hidden
    # the player's chance after a typical choice (their likely choices, as §3's
    # typical choice): what playing the turn out gives, whatever they choose
    typical: float = float("nan")
    # "turn", "preview" (the leads), "bring" (team preview as the app asks it:
    # four to pick, the first two lead) or "replacement" (a forced switch)
    kind: str = "turn"
    note: str = ""  # a warning shown at the top (`team_check.rough_note`)
    # how many choices were compared: at a turn, every one the rules allow
    # (DEFINITIONS §4, revision 13); 0 when not counted
    compared: int = 0
    # within a time (the bot, Week 16): how many were valued against every
    # reply, how many against the likeliest replies only, whether the time ran
    # out, and how many of the player's likely choices their replies were
    # weighed against (all of them, unless the time ran out first)
    valued: int = 0
    screened: int = 0
    stopped: bool = False
    weighed: int = 0
    # Week 19, Task 6: the boards after this turn valued by looking further
    # (`wpa.ahead`; only from a turn that starts as an endgame)
    ahead: bool = False
    # Week 19, Task 6: how many of the best plays were valued over two turns
    # (`second_turn`)
    second: int = 0
    # what to keep with the choice in the game's record (team preview's lead
    # values, `lead_note`)
    note: str = ""
    # the shortcuts (Week 17): plays left out by rule, both sides; how many of
    # the player's plays were valued last
    removed: dict = field(default_factory=dict)
    last: int = 0
    # within a time: the search itself (its order and first pass, Task 10)
    search: Any = None
    eligible: list[str] = field(default_factory=list)
    # issue 100: private evidence that could not be used (`own_stats.notes`)
    own_stats_warnings: list[str] = field(default_factory=list)
    # VGC-101: board-start explanation, not part of choice values.
    plan_disruptors: str = ""


@dataclass
class _Point:
    """What a decision point gives the advice: the sheets as the player sees
    them (`view`), the board and its field, the resolver, the board values from
    the player's side as p1's chances (`bw`), and the player's chance now."""

    game: Any
    sheets: dict
    view: dict
    sides: dict
    theirs: list | None  # the other's side with believed items (sheet hidden)
    fld: object
    rv: object
    bw: Any
    wp: float
    pol_spreads: dict
    odds: Any
    brought: dict
    idx: int  # the player's own state for the board
    hidden: bool
    foes: Any = None  # the opponent's whole sets (issue 81, `wpa.whole_sets`)
    policy_view: dict | None = None
    reply_tv: Any = None
    own_stats_warnings: list[str] = field(default_factory=list)


def _point(tag: str, log: str, fmt: str, tools, role: str, at: str) -> _Point:
    """The decision point the log ends at, from `role`'s side: `at` "turn" (the
    last turn's start), "preview" (team preview; the log reaches turn 1's
    start, whose board is the template the leads are put on) or "replacement"
    (a forced switch after the last turn). The boards are valued from the
    player's own row, and given back as p1's chances."""
    from wpa import attribution as A
    from wpa import decisions as D
    from wpa import own_stats as O
    from wpa import resolver as R
    from wpa import whole_sets as WS
    from wpa.bring import brought_from_log
    from wpa.features import (
        DamageContext,
        _blank_contexts,
        blank_state,
        columns,
        damage_contexts,
        public_sheet,
        state_features,
    )
    from wpa.policy_data import game_tools
    from wpa.spreads import Belief, priors_for

    other = "p2" if role == "p1" else "p1"
    dex, table = tools.dexes[fmt], tools.tables[fmt]
    annotated = log
    log = O.strip(log)
    sheets, spreads, odds = game_tools(tag, log, fmt, tools.store, tools.bring, dex)
    if set(sheets) != {"p1", "p2"}:
        raise ReplayError("the log shows no team sheets")
    evidence = O.read(annotated)
    private = (
        evidence is not None
        and evidence["role"] == role
        and (evidence["exact"] or evidence["hp"])
    )
    policy_pt = _point(tag, log, fmt, tools, role, at) if private else None
    if private:
        sheets = O.sheets_for(annotated, role, sheets)
    game = (
        D.build_game(log, table, live_pivot=True)
        if at == "pivot"
        else D.build_game(log, table)
    )
    states, joined = game.states[role], game.joined[role]

    def last(moment: str) -> int:
        got = [i for i, s in enumerate(states) if s["moment"] == moment]
        if not got:
            what = {"after_turn": "a forced switch of yours"}.get(
                moment, "a turn's start"
            )
            raise ReplayError(f"the log has no {what} to advise on")
        return got[-1]

    moment = {
        "turn": "turn_start",
        "preview": "preview",
        "replacement": "after_turn",
        "pivot": "mid_turn",
    }
    kb = last(moment[at])
    kv = last("turn_start") if at == "preview" else kb  # the boards valued
    mine = states[kb]
    fld = R.field_from_timers(joined[kb], role)
    cols = columns(tools.groups)
    hidden = tools.hidden is not None
    theirs = foes = None
    warnings: list[str] = []
    if not hidden:
        # only a review with private evidence starts from other spreads
        own = {}
        if private:
            usage = tools.store.for_game(tag, log)
            real = O.real_from(tools.store, tag, log)
            own["starting_priors"], warnings = O.review_priors(
                annotated, role, sheets, usage, dex, tools.calc, real
            )
        ctx_all = damage_contexts(
            tag, log, game, sheets, dex, tools.calc, tools.store, tools.bring, **own
        )
        view = dict(sheets)
        sides = {
            role: [dict(m) for m in mine["our_pokemon"]],
            other: [dict(m) for m in mine["opp_pokemon"]],
        }
        ctx = ctx_all[role][kb]
        rv_spreads, rv_dists = ctx.spreads, ctx.dists
        pol_spreads = spreads
        predict = tools.predict[fmt]
        pub, ctx_v, rows = sheets, ctx_all[role][kv], states
    else:
        usage = tools.store.for_game(tag, log)
        sets = tools.hidden.for_game(tag, log)
        view, theirs = A.player_view(sheets, role, mine["opp_pokemon"], sets, dex)
        beliefs = None
        if at == "turn":
            beliefs = WS.beliefs_for(tools, log, role, mine["turn"], dex, tag)
        if beliefs is not None:
            from wpa.hidden import hidden_side

            foes, view[other] = WS.foes(beliefs, view[other])
            theirs = hidden_side(mine["opp_pokemon"], view[other])
        elif at == "preview":
            six = [m.species for m in view[other]]
            known = WS.preview_beliefs(tools, log, six)
            if known is not None:  # a team seen before (issue 103)
                from wpa.hidden import hidden_side

                _sets, view[other] = WS.foes(known, view[other])
                theirs = hidden_side(mine["opp_pokemon"], view[other])
        sides = {
            role: [dict(m) for m in mine["our_pokemon"]],
            other: [dict(m) for m in theirs],
        }
        real = O.real_from(tools.store, tag, log)
        if private:
            pri, warnings = O.review_priors(
                annotated, role, view, usage, dex, tools.calc, real
            )
        else:
            pri = priors_for(view, usage, dex)
        rv_spreads = {key: Belief(v).best() for key, v in pri.items() if v}
        rv_dists = {key: [(c, c.weight) for c in v] for key, v in pri.items() if v}
        pol_spreads = rv_spreads
        context_for = _blank_contexts(
            tag, log, "p1", sheets, dex, tools.calc, tools.store, tools.bring
        )
        pub = {
            role: sheets[role],
            other: public_sheet(sheets[other], mine["opp_pokemon"]),
        }
        predict = tools.predict_public[fmt]
        ctx, ctx_v = context_for(kb, pub), context_for(kv, pub)
        if private:
            pub_pri, _ = O.review_priors(
                annotated, role, pub, usage, dex, tools.calc, real
            )
            ctx = DamageContext(
                tools.calc, {k: Belief(v).best() for k, v in pub_pri.items()}, ctx.odds
            )
            ctx_v = ctx
        rows = [*states[:kb], blank_state(mine)]
    sides = {"p1": sides["p1"], "p2": sides["p2"]}
    bw = A.BoardWP(
        predict,
        states,
        kv,
        joined[kv],
        pub,
        dex,
        table,
        tools.groups,
        ctx_v,
        same_point=at in ("preview", "pivot"),
        budget=tools.budget,
        role=role,
        public=hidden,
    )
    f = state_features(rows, kb, role, joined[kb], pub, dex, table, tools.groups, ctx)
    wp = float(predict(np.array([[f[c] for c in cols]], np.float32))[0])
    brought = brought_from_log(log)
    if at != "preview":
        for r in ("p1", "p2"):
            for i in brought.get(r, ()):
                if i < len(sides[r]):
                    sides[r][i]["_brought"] = True
    rv = R.Resolver(
        dex,
        tools.moves[fmt],
        tools.calc,
        view,
        rv_spreads,
        resolution=tools.resolution,
        cap=tools.cap,
        prune=getattr(tools, "rare", 0.0),
        dists=rv_dists
        if tools.speed_beliefs or tools.spread_hits or tools.spread_damage
        else None,
        spread_hits=tools.spread_hits,
        spread_damage=tools.spread_damage,
        switch_in=A.pivot_chooser(
            tools,
            policy_pt.view if policy_pt else view,
            policy_pt.pol_spreads if policy_pt else rv_spreads,
            dex,
            odds,
        ),
        speed_beliefs=tools.speed_beliefs,
    )
    return _Point(
        game,
        sheets,
        view,
        sides,
        theirs,
        fld,
        rv,
        bw,
        wp,
        policy_pt.pol_spreads if policy_pt else pol_spreads,
        odds,
        brought,
        kb,
        hidden,
        foes,
        policy_view=policy_pt.view if policy_pt else None,
        reply_tv=A.TurnValues(
            policy_pt.rv, policy_pt.sides, policy_pt.fld, policy_pt.bw
        )
        if policy_pt
        else None,
        own_stats_warnings=warnings,
    )


def _turn_mixes(
    tag: str,
    log: str,
    fmt: str,
    tools,
    role: str,
    own_four,
    fired: Counter | None = None,
    lasts: set | None = None,
    last_kinds: Collection[str] = (),
):
    """A turn's start from `role`'s side: the decision point, its values (not
    yet resolved), the turn, each side's every choice with the choice model's
    chances (`full`), their likely ones (`plain`), and the share of the other
    side's chance taken exactly. `tools` already the format's own. With
    `fired` (the bot's shortcuts, Week 17): plays that cannot work are left
    out on both sides and counted in it by rule, and `role`'s plays to value
    last by the rules `last_kinds` (`wpa.shortcuts.LAST_RULES`) are put in
    `lasts`."""
    from wpa import attribution as A
    from wpa import choices as C
    from wpa import whole_sets as WS
    from wpa.policy_data import _timers_by_turn, turn_options

    other = "p2" if role == "p1" else "p1"
    dex = tools.dexes[fmt]
    pt = _point(tag, log, fmt, tools, role, "turn")
    game = pt.game
    turn = game.states[role][pt.idx]["turn"]
    turns = C.turns(log, dex)
    tt = {t.role: t for t in turns if t.turn == turn}
    if set(tt) != {"p1", "p2"}:
        raise ReplayError(f"turn {turn}: no choices to make")
    four = A.brought_four({r: pt.brought.get(r, set()) for r in ("p1", "p2")})
    if own_four:
        four[role] = set(own_four)
    timers = {r: _timers_by_turn(game, r) for r in ("p1", "p2")}
    rates = (
        tools.policy.rates.get(fmt, {}) if isinstance(tools.policy.rates, dict) else {}
    )
    cores = getattr(tools, "cores", None)
    if cores is not None:  # the pairs on several cores (Week 19, Task 9)
        from wpa.cores import Turn

        sets = tools.hidden.for_game(tag, log) if tools.hidden is not None else None
        beliefs = WS.beliefs_for(tools, log, role, turn, dex, tag)
        rare = getattr(tools, "rare", 0.0)
        turn_ = Turn(tag, log, fmt, role, sets, beliefs=beliefs, rare=rare)
        tv = cores.turn_values(pt.rv, pt.sides, pt.fld, pt.bw, turn_)
    else:
        tv = A.TurnValues(pt.rv, pt.sides, pt.fld, pt.bw)
    full = {}
    for q in ("p1", "p2"):
        t = tt[q]
        if pt.theirs is not None:  # the other's items as the player saw them
            t = (
                replace(t, ours=[dict(m) for m in pt.theirs])
                if q == other
                else replace(t, theirs=[dict(m) for m in pt.theirs])
            )
        view, foes = pt.policy_view or pt.view, pt.foes if q == other else None
        if foes is not None:  # issue 81: every play some set allows
            mons, listed = WS.offered(t.ours, view[other], foes)
            t, view = replace(t, ours=mons), {**view, other: listed}
        feats = turn_options(
            t,
            timers[q].get(turn),
            view,
            pt.pol_spreads,
            dex,
            tools.moves[fmt],
            rates,
            tools.calc,
            pt.odds,
            shortcuts=fired,
        )
        each = {
            i: (list(o), list(tools.policy.chances(X))) for i, (o, X) in feats.items()
        }
        sets = dict(enumerate(foes or ()))
        guards: dict[int, float] = {}
        if q == other and getattr(tools, "guards", None) is not None:  # issue 94
            from wpa.guards import adjusted, foreseen

            asked = (view, pt.pol_spreads, dex, tools.moves[fmt], tools.calc)
            can_do = {i: o for i, (o, _p) in each.items()}
            now = timers[q].get(turn)
            guards = foreseen(tools.guards, turns, t, now, *asked, can_do)
            for i, chance in guards.items():
                if sets.get(i) is None:
                    each[i] = (each[i][0], adjusted(*each[i], chance))
        for i, foe in sets.items():
            if foe is not None and i in each:
                stones = WS.stones_of(t.ours[i]["species"], dex)
                known = (foe, t.ours[i], dex.moves, stones, guards.get(i))
                each[i] = WS.shared_out(*each[i], *known)
        opts, chances = A.only_brought(
            *A.expand_pivots(
                {i: o for i, (o, _p) in each.items()},
                {i: p for i, (_o, p) in each.items()},
            ),
            four[q],
        )
        full[q] = A.mixture({i: list(zip(opts[i], chances[i])) for i in opts})
    if lasts is not None:
        from wpa.policy_data import side_and_weather
        from wpa.shortcuts import last_play

        theirs = tt[role].theirs
        side, weather = side_and_weather(timers[role].get(turn))
        foes_left = 4 - sum(1 for m in theirs if m.get("fainted"))
        lasts.update(
            j
            for j, _ in full[role]
            if last_play(
                j, theirs, tools.moves[fmt], side, weather, foes_left, last_kinds
            )
        )
    plain, kept = {}, 1.0
    for q in ("p1", "p2"):
        plain[q], k = A.likely(full[q], tools.top, tools.draws, f"{tag} {turn} {q}")
        if q == other:
            kept = k
    return pt, tv, turn, full, plain, kept


def typical_turn(
    tag: str, log: str, fmt: str, tools, role: str, own_four: set[int] | None = None
) -> Mix:
    """How players typically choose at the turn's start: the choice model's
    chances over every choice the rules allow, none valued (the bot's opponent
    "the choice model", Week 16 Task 3)."""
    tools = _own(tools, fmt, log)
    return _turn_mixes(tag, log, fmt, tools, role, own_four)[3][role]


def _ranker_order(tools, pt, tv, full, role, ko, turn):
    """Week 20, Task 5: with a ranker (`Tools.ranker`), the search's order
    put in the ranker's (`wpa.ranker.reorder`); None without one."""
    model = getattr(tools, "ranker", None)
    if model is None:
        return None
    from wpa import ranker as K

    def go(order: list) -> list:
        return K.reorder(model, pt, tv, full, role, order, ko, turn)

    return go


def advise(
    tag: str,
    log: str,
    fmt: str,
    tools,
    role: str,
    own_four: set[int] | None = None,
    stop: Callable[[], bool] | None = None,
    shortcuts: bool = False,
    value_last: bool = False,
    ahead: int = 0,
    second: float = 0.0,
) -> Advice:
    """The advice at the start of the last turn the log reaches (`up_to_turn`).
    `own_four`: the four the player brought, when known (the log shows only
    those that have come out). `stop`: within a time (the bot, Week 16), the
    search goes the likeliest plays first and ends when it says the time is up
    (`strong_within`, `rank_within`); the typical choice is not valued.
    `shortcuts` (the bot, Week 17): plays that cannot work left out on both
    sides (`wpa.shortcuts`), and Tailwind with one foe left valued last (the
    PO, 23 Nov); `value_last`: every play that rarely makes sense valued last
    (off since the head-to-head of 21 Nov, the PO's call). `ahead` (Week 19,
    the PO, 26 Nov): with two or fewer Pokemon left on each side, the boards
    after this turn are played out (`wpa.ahead`): 1, at once, each side
    playing its strongest attack until one is out; 2 and more, that many
    turns less one of every play first; 0: off (the win model at once).
    `second` (the PO, 29 Nov): seconds kept, after the search within `stop`,
    to value the best plays over two turns (`second_turn`); 0: off.
    `Tools.adaptive` (issue 123): within a time, the turn is searched by
    `wpa.adaptive_search`, except when the endgame is counted or played out."""
    tools = _own(tools, fmt, log)  # own models (Week 15); by rating (rev 15)
    from wpa import attribution as A

    other = "p2" if role == "p1" else "p1"
    fired: Counter | None = Counter() if shortcuts else None
    lasts: set | None = set() if shortcuts else None
    from wpa.shortcuts import DEFAULT_LAST, LAST_RULES

    pt, tv, turn, full, plain, kept = _turn_mixes(
        tag,
        log,
        fmt,
        tools,
        role,
        own_four,
        fired,
        lasts,
        LAST_RULES if value_last else DEFAULT_LAST,
    )
    from wpa.plan_disruptors import describe

    sentence = (
        describe(pt.sheets, pt.sides, pt.fld, tools.dexes[fmt], role, hidden=pt.hidden)
        if getattr(pt, "sheets", None) is not None
        else ""
    )
    reply_tv = getattr(pt, "reply_tv", None)
    strength = getattr(tools, "main_strength", tools.strength)
    from wpa.duel import one_each

    four = A.brought_four({r: pt.brought.get(r, set()) for r in ("p1", "p2")})
    if own_four:
        four[role] = set(own_four)
    eligible = ["models"]  # the switches that could act on this turn (issue 107)
    if stop is not None and len(full[role]) > 1:
        eligible.append("adaptive")
    if several_spread(pt.rv, full):
        eligible.append("skip-rare")
    if pt.hidden:
        eligible.append("whole-sets")
        from wpa.whole_sets import recognizes

        if recognizes(tools, [m.species for m in pt.view[other]]):
            eligible.append("known-teams")
    if one_each(pt.sides, four):
        eligible.append("duels")
    duel = (
        _duel(pt, tools, fmt, role, own_four, full, stop) if reply_tv is None else None
    )
    if duel is not None:  # one Pokemon left on each side: counted (issue 82)
        from wpa.duel import turn_values

        tv, ahead, second = turn_values(pt, duel), 0, 0.0
        stop = after_count(stop)
    look = None
    # The review's private points must not inform the opponent's simulated
    # future policy. Use the one-turn private evaluation/public reply model.
    if reply_tv is not None:
        ahead, second = 0, 0.0
    if ahead:
        look = _look_ahead(tv, pt, tools, fmt, role, own_four, strength, ahead, stop)
    if stop is not None:  # within a time (Week 16 Task 2)
        # plays that knock a foe out before it moves (Week 19 Task 7), from
        # the damage alone, before their replies are weighed
        ko: dict = {}
        firsts = knockouts_first(tv, role, full[role], full[other], stop, scores=ko)
        # then the plays that stop or cut a locked or HP-powered threat first
        # (Week 21: Fake Out, priority moves)
        firsts += [
            j
            for j in disruptors_first(tv, role, full[role], full[other], stop)
            if j not in firsts
        ]
        looked = 0  # the plays that `prefer_over_last` compares
        if (
            getattr(tools, "adaptive", False)
            and duel is None
            and look is None
            and reply_tv is None
        ):
            from wpa.adaptive_search import for_the_bot  # issue 123

            s, replies, weighed = for_the_bot(
                tv, full, plain, role, strength, stop, firsts, lasts or ()
            )
            looked = s.full + s.screened
        else:
            replies, used = strong_within(
                reply_tv or tv,
                plain,
                strength,
                role,
                stop,
                firsts=firsts if reply_tv is None else (),
                chance=dict(full[role]),
            )
            weighed = len(plain[role]) if used is None else len(used)

            def prepare(pairs) -> bool:  # the resolver takes (p1's, p2's)
                return tv.prepare(
                    [(j, y) if role == "p1" else (y, j) for j, y in pairs], stop
                )

            s = rank_within(
                tv.for_role(role),
                full[role],
                replies,
                prepare,
                stop,
                known=(used or ()) if reply_tv is None else (),
                last=lasts or (),
                firsts=firsts,
                pairs=batch_pairs(tools),
                reorder=_ranker_order(tools, pt, tv, full, role, ko, turn),
            )
            looked = s.full
        from wpa.shortcuts import prefer_over_last

        ranked = prefer_over_last(s.ranked, lasts or (), valued=looked)
        if look is not None and endgame_now(pt, look):
            from wpa.ahead import delay_last

            ranked = delay_last(ranked, valued=s.full)
        twice = 0
        if second > 0:  # the next turn played out too (Week 19, Task 6)
            ranked, twice = second_turn(
                tv, pt, tools, fmt, role, own_four, strength, ranked, replies, second
            )
        return Advice(
            tag,
            turn,
            role,
            pt.wp,
            ranked,
            sorted(replies, key=lambda x: -x[1]),
            kept,
            pt.hidden,
            compared=s.compared,
            valued=s.full,
            screened=s.screened,
            stopped=s.stopped or weighed < len(plain[role]),
            weighed=weighed,
            removed=dict(fired or {}),
            last=len(lasts or ()),
            ahead=look is not None,
            second=twice,
            search=s,
            eligible=eligible,
            own_stats_warnings=list(getattr(pt, "own_stats_warnings", ())),
            plan_disruptors=sentence,
        )
    strong = A.strong_mixes(reply_tv or tv, plain, strength)
    replies, mine = strong[other], strong[role]
    if tools.alternatives is None:  # every choice the rules allow (rev 13)
        adv = _advice(
            tag, turn, role, pt, tv, full[role], mine, replies, kept, every=True
        )
        if lasts:  # the shortcuts' near-tie rule (Week 17)
            from wpa.shortcuts import prefer_over_last

            adv = replace(
                adv, choices=prefer_over_last(adv.choices, lasts, valued=adv.valued)
            )
        if look is not None and endgame_now(pt, look):  # no credit for delay
            from wpa.ahead import delay_last

            every = adv.valued or None  # every play valued against every reply
            adv = replace(adv, choices=delay_last(adv.choices, valued=every))
        return replace(
            adv, ahead=look is not None, eligible=eligible, plan_disruptors=sentence
        )
    choices, _ = A.trim(full[role], 1.0, tools.alternatives)  # the old way
    return replace(
        _advice(tag, turn, role, pt, tv, choices, mine, replies, kept),
        eligible=eligible,
        plan_disruptors=sentence,
    )


def several_spread(rv, full: Mapping[str, Sequence]) -> bool:
    """Can both foes be hit by two or more moves of one turn? Then there are many
    boards after it, and leaving out the rare ones saves time (issue 90)."""
    if rv is None or not hasattr(rv, "move"):
        return False
    from wpa.policy import SPREAD

    def most(joints) -> int:
        return max(
            (
                sum(
                    1
                    for a in j
                    if a.kind == "move"
                    and a.move
                    and rv.move(a.move).get("target") in SPREAD
                    and rv.move(a.move).get("category") != "Status"
                )
                for j, _p in joints
            ),
            default=0,
        )

    return sum(most(full[r]) for r in ("p1", "p2")) >= 2


def after_count(stop: Callable[[], bool] | None) -> Callable[[], bool] | None:
    """The search's stop once the turn was counted (`wpa.duel`): every pair of
    plays has its value, so nothing is left that takes time."""
    return None if stop is None else _never


def _duel(pt, tools, fmt, role, own_four, full, stop):
    """Issue 82: with `Tools.duels` and one Pokemon left on each side, the boards
    after this turn counted to the end (`wpa.duel.Duel`); None otherwise."""
    most = getattr(tools, "duels", 0)
    if not most:
        return None
    from wpa import attribution as A
    from wpa import choices as C
    from wpa.duel import counted

    four = A.brought_four({r: pt.brought.get(r, set()) for r in ("p1", "p2")})
    if own_four:
        four[role] = set(own_four)
    dex = tools.dexes[fmt]

    def plays(sides, q):
        o = "p2" if q == "p1" else "p1"
        opts = C.options(sides[q], sides[o], pt.view[q], dex, four[q], pt.view[o])
        return C.joint(opts)

    return counted(pt, plays, four, full, most, stop)


def _look_ahead(tv, pt, tools, fmt, role, own_four, strength, depth, stop):
    """Week 19 (the PO, 26 Nov): `tv`'s boards with two or fewer Pokemon left
    on each side valued by looking `depth` turns further (`wpa.ahead`), when
    this turn starts with two or fewer on each side (the look-ahead run of 27
    Nov: from turn 3 on, boards after the turn that became endgames starved
    the search); None otherwise."""
    from wpa import ahead as H
    from wpa import attribution as A
    from wpa import choices as C

    four = A.brought_four({r: pt.brought.get(r, set()) for r in ("p1", "p2")})
    if own_four:
        four[role] = set(own_four)
    dex = tools.dexes[fmt]

    def plays(sides, q):
        o = "p2" if q == "p1" else "p1"
        opts = C.options(sides[q], sides[o], pt.view[q], dex, four[q], pt.view[o])
        return C.joint(opts)

    if not H.endgame(pt.sides, four):  # the look-ahead run of 27 Nov
        return None
    other = "p2" if role == "p1" else "p1"
    look = H.Ahead(
        pt.rv,
        plays,
        pt.bw,
        four,
        strength=A._side(strength, other) if strength else 0.0,
        depth=depth - 1,  # 1: the race at once; 2: a turn of every play first
        replace=H.forced_replacement(pt.rv, four),
        stop=getattr(stop, "hard", stop),
        me=role,
        strongest=strongest_attacks(pt.rv, plays) if hasattr(pt.rv, "_rolls") else None,
    )
    tv.board_wp = lambda outcomes: look.values(outcomes, pt.sides)
    tv.ahead = look
    return look


def endgame_now(pt, look) -> bool:
    """Two or fewer Pokemon left on each side at this turn's start."""
    from wpa.ahead import endgame

    return endgame(pt.sides, look.four)


def advise_preview(
    tag: str,
    log: str,
    fmt: str,
    tools,
    role: str,
    prev: Mapping[str, frozenset[str]] | None = None,
) -> Advice:
    """Team preview: each pair of leads, valued at turn 1's start after both
    sides' leads come in (`Resolver.lead`), against their likely leads (the
    lead model, Week 11). The log reaches turn 1's start (`preview_log`, or a
    game cut there). The back two are not valued. `prev`: each player's leads
    in the set's previous game (species)."""
    tools = _own(tools, fmt, log)  # own models (Week 15); by rating (rev 15)
    from wpa import attribution as A
    from wpa.lead_model import pairs

    if tools.leads is None:
        raise ReplayError(
            "lead advice needs the lead model (models_v4/leads.json, Runbook "
            "Section 20, step 1)"
        )
    other = "p2" if role == "p1" else "p1"
    pt = _point(tag, log, fmt, tools, role, "preview")
    if any(len(pt.view[q]) != 6 for q in ("p1", "p2")):
        raise ReplayError("team preview needs six Pokemon on each side")
    tv = A.TurnValues(A.Leads(pt.rv), pt.sides, pt.fld, pt.bw)
    opts = [A.lead_joint(p) for p in pairs(6)]
    mixes = {
        q: list(
            zip(
                opts,
                tools.leads.chances(
                    (pt.policy_view or pt.view)[q], fmt, (prev or {}).get(q)
                ),
            )
        )
        for q in ("p1", "p2")
    }
    mixes = {q: [(j, float(p)) for j, p in m] for q, m in mixes.items()}
    # a player in the opponent book (Week 19, Tasks 8 and 11): their own past
    # leads in the guess at theirs
    who = getattr(tools.hidden, "opponent", None)
    them: Any = who(log) if callable(who) else None
    if them is not None and them.leads:
        from wpa.book import book_leads

        six = [getattr(m, "species", m) for m in pt.view[other]]
        mixes[other] = book_leads(mixes[other], six, them.leads, them.games)
    return _advice(
        tag, 0, role, pt, tv, mixes[role], mixes[role], mixes[other], 1.0, "preview"
    )


_WEATHER_LINES = {
    "sunnyday": ("SunnyDay", "Drought"),
    "raindance": ("RainDance", "Drizzle"),
    "sandstorm": ("Sandstorm", "Sand Stream"),
    "snowscape": ("Snowscape", "Snow Warning"),
}
_TERRAIN_LINES = {
    "electricterrain": ("Electric Terrain", "Electric Surge"),
    "psychicterrain": ("Psychic Terrain", "Psychic Surge"),
    "grassyterrain": ("Grassy Terrain", "Grassy Surge"),
    "mistyterrain": ("Misty Terrain", "Misty Surge"),
}


def entry_lines(
    sides: Mapping[str, Sequence[Mapping]], fld, names: Mapping[str, Sequence[str]]
) -> list[str]:
    """What the leads' coming in did (the board `Resolver.lead` gives), as a
    log shows it: each stat stage changed on a Pokemon on the field, and the
    weather or terrain an ability set. `names`: each side's six as the log
    names them (`shown_names`)."""
    out = []
    for r in ("p1", "p2"):
        for i, m in enumerate(sides.get(r, ())):
            if not m.get("active"):
                continue
            ref = f"{r}{m.get('slot') or 'a'}: {names[r][i]}"
            for stat, n in sorted((m.get("boosts") or {}).items()):
                if n:
                    kind = "-boost" if n > 0 else "-unboost"
                    out.append(f"|{kind}|{ref}|{stat}|{abs(n)}")
    weather = _WEATHER_LINES.get(getattr(fld, "weather", ""))
    if weather:
        out.append(f"|-weather|{weather[0]}|[from] ability: {weather[1]}")
    terrain = _TERRAIN_LINES.get(getattr(fld, "terrain", ""))
    if terrain:
        out.append(f"|-fieldstart|move: {terrain[0]}|[from] ability: {terrain[1]}")
    return out


# our leads played out (all, the time allowing), against their likeliest
# leads: two at most, one when it alone holds LEAD_MASS of the guess (the PO,
# 29 Nov: SilverGale24 led Gengar and Incineroar in all 12 games)
LEAD_TOP, LEAD_AGAINST, LEAD_MASS = 15, 2, 0.85


class Budget:
    """A time limit that keeps the longest step timed so far (`timed`):
    `room()` is False once what is left would not fit another such step, so
    the last one does not run past the limit (the ladder, 28 Nov: team
    preview past its 45 seconds in 24 of 50 games)."""

    def __init__(
        self, seconds: float, clock: Callable[[], float] | None = None
    ) -> None:
        import time

        self.clock = clock or time.monotonic
        self.end = self.clock() + seconds
        self.longest = 0.0

    def over(self) -> bool:
        return self.clock() > self.end

    def room(self) -> bool:
        return self.end - self.clock() >= self.longest

    def stop(self) -> _Over:
        """`over` as a search's stop, looked at between pairs and, as `hard`,
        inside each pair as it is resolved (the ladder, 29 Nov: one lead
        pairing took eight times the ones before it, past the 45 seconds)."""
        return _Over(self)

    def timed(self, fn: Callable[..., Any]) -> Callable[..., Any]:
        def run(*a, **k):
            start = self.clock()
            try:
                return fn(*a, **k)
            finally:
                self.longest = max(self.longest, self.clock() - start)

        return run


class _Over:
    """A `Budget`'s time is up: between pairs (called) and inside one (`hard`)."""

    def __init__(self, budget: Budget) -> None:
        self.budget = budget

    def __call__(self) -> bool:
        return self.budget.over()

    def hard(self) -> bool:
        return self.budget.over()


def lead_note(
    choices: Sequence[tuple[Any, float, float]], names: Sequence[str], n: int = 4
) -> str:
    """The best few leads valued, with their values, for the game's record
    (the ladder, 29 Nov: the values behind a lead were not kept)."""
    out = []
    for c, v, _p in choices:
        if v == v and len(out) < n:
            out.append(" + ".join(str(names[i]) for i in c.leads) + f" {v:.3f}")
    return "; ".join(out)


def likeliest_of(
    theirs: Sequence[tuple[Any, float]], most: int, mass: float
) -> list[tuple[Any, float]]:
    """Their likeliest choices, until they hold `mass` of the guess, `most` at
    most (`played_leads`, `second_turn`)."""
    ys: list = []
    for y, q in sorted(theirs, key=lambda x: -x[1]):
        ys.append((y, q))
        if len(ys) >= most or sum(p for _y, p in ys) >= mass:
            break
    return ys


def played_leads(
    picks: Sequence[tuple[Any, float, float]],
    theirs: Sequence[tuple[Any, float]],
    value_of: Callable[[Any, Any], float],
    stop: Callable[[], bool],
    top: int = LEAD_TOP,
    against: int = LEAD_AGAINST,
    mass: float = LEAD_MASS,
    done: list | None = None,
) -> list[tuple[Any, float, float]]:
    """Week 19, Task 11 (the PO: "we need to play the first couple of turns
    out with the leads"): the `top` picks the preview ranks first, each
    against their `against` likeliest leads (chances made to add up), valued
    by `value_of` (turn 1 played out) and ranked again by those values; the
    picks not valued in full before `stop()` (looked at before each pairing)
    keep their order after the ones valued. Their leads are taken likeliest
    first until they hold `mass` of the guess, `against` at most. `done`, if
    given, gets the picks valued in full."""
    ys = likeliest_of(theirs, against, mass)
    z = sum(q for _y, q in ys) or 1.0
    valued: list[tuple[Any, float, float]] = []
    full = set()
    for k, (pick, _v, p) in enumerate(picks[:top]):
        got = 0.0
        for y, q in ys:
            if stop():
                break
            v = value_of(pick, y)
            if v != v:
                break
            got += q / z * v
        else:
            valued.append((pick, got, p))
            full.add(k)
            continue
        break
    valued.sort(key=lambda x: -x[1])
    if done is not None:
        done.extend(c[0] for c in valued)
    return valued + [c for k, c in enumerate(picks) if k not in full]


TURN1_OURS, TURN1_THEIRS = 3, 3  # turn 1 from a lead board: plays looked at


def turn1_value(
    tag: str,
    log: str,
    fmt: str,
    tools,
    four: Collection[int],
    stop: Callable[[], bool],
    ours_k: int = TURN1_OURS,
    theirs_k: int = TURN1_THEIRS,
) -> float:
    """Turn 1 from the board at its start (`log`, p1's side, `four` brought),
    quickly: our `ours_k` likeliest plays by the choice model (a play that
    knocks a foe out before it moves ahead of them, `knockouts_first`), each
    against their `theirs_k` likeliest replies (chances made to add up); the
    best play's value. NaN when the time ran out before every play was valued
    against them all (30 Nov: the best of the plays valued so far ranked a lead
    below the ones valued in full)."""
    own = _own(tools, fmt, log)
    _pt, tv, _turn, full, _plain, _kept = _turn_mixes(
        tag, log, fmt, own, "p1", {"p1": set(four), "p2": None}, None, None, ()
    )
    first = knockouts_first(tv, "p1", full["p1"], full["p2"], stop, most=1)
    likely = [j for j, _p in sorted(full["p1"], key=lambda x: -x[1])]
    ours = list(dict.fromkeys([*first, *likely]))[:ours_k]
    ys = sorted(full["p2"], key=lambda x: -x[1])[:theirs_k]
    z = sum(q for _y, q in ys) or 1.0
    best = float("nan")
    for j in ours:
        if stop() or tv.prepare([(j, y) for y, _q in ys], stop) is False:
            return float("nan")
        v = sum(q / z * tv(j, y) for y, q in ys)
        best = v if best != best else max(best, v)
    return best


def played_preview(
    team: str,
    theirs: Sequence[str],
    fmt: str,
    tools,
    budget: float,
    opponent: str = "Opponent",
    mega: bool = False,
    now: float | None = None,
) -> Advice:
    """Team preview with the leads valued by playing turn 1 (`played_leads`,
    `turn1_value`): for each pairing, the board after both leads come in
    (`Resolver.lead`, with Intimidate and the weather), turn 1 from it, within
    `budget` seconds for the whole preview: a pairing is started only when
    the longest so far would still fit (`Budget`)."""
    from wpa import attribution as A

    limit = Budget(budget)

    tag, log = preview_log(team, theirs, fmt, now=now, opponent=opponent)
    adv = advise_bring(tag, log, fmt, tools, "p1", mega=mega)
    own = _own(tools, fmt, log)
    pt = _point(tag, log, fmt, own, "p1", "preview")
    tv = A.TurnValues(A.Leads(pt.rv), pt.sides, pt.fld, pt.bw)
    names = shown_names(log)

    def value_of(pick, y) -> float:
        j = A.lead_joint(pick.leads)
        tv.prepare([(j, y)])
        out = max(tv.outcomes[(j, y)], key=lambda o: o.prob)
        lines = entry_lines(out.sides, out.field, names)
        pair = tuple(sorted(int(a.switch_to or 0) for a in y))
        _t, turn1 = preview_log(
            team,
            theirs,
            fmt,
            now=now,
            opponent=opponent,
            leads={"p1": pick.leads, "p2": pair},
            effects=lines,
        )
        return turn1_value(
            tag, turn1, fmt, tools, {*pick.leads, *pick.back}, limit.stop()
        )

    choices = played_leads(
        adv.choices, adv.replies, limit.timed(value_of), lambda: not limit.room()
    )
    return replace(adv, choices=choices, note=lead_note(choices, names["p1"]))


def shown_names(log: str) -> dict[str, list[str]]:
    """Each side's six as the player knows them, in sheet order: the nickname
    where there is one (End Game, Mia), else the species."""
    from wpa.sheets import parse_showteam_message

    out: dict[str, list[str]] = {}
    for line in log.split("\n"):
        if line.startswith("|showteam|"):
            role, mons = parse_showteam_message(line)
            out[role] = [m.name or m.species for m in mons]
    return out


class Pick(NamedTuple):
    """Team preview as the app asks it: four Pokemon (sheet positions) in the
    order you pick them; the first two lead."""

    leads: tuple[int, ...]
    back: tuple[int, ...]


MIX_WITHIN = 0.01  # leads within a point of the best are chosen between


def pick_near(
    choices: Sequence[tuple[Any, float, float]], rng, within: float = MIX_WITHIN
):
    """Week 19, Task 11 (the PO: "Concur on mixing"): one of the choices valued
    within `within` of the best, at random, so a player met again cannot count
    on one lead; the first when none is valued."""
    valued = [(c, v) for c, v, _p in choices if v == v]
    if not valued:
        return choices[0][0]
    best = max(v for _c, v in valued)
    near = [c for c, v in valued if v >= best - within]
    return near[rng.randrange(len(near))]


LOST_TWICE = 2  # losses with one lead against one player before it is left out


def avoid_lost_leads(
    choices: Sequence[tuple[Any, float, float]],
    species: Sequence[str],
    record: Mapping[tuple[str, ...], Sequence[int]],
) -> list:
    """Week 20 (PO, 10 Dec: don't repeat a losing plan against the same
    player): team preview's choices without the leads that have lost to this
    player at least `LOST_TWICE` times and won fewer games than they lost
    (`record`: our lead, as sorted species ids, to [games, won], from the
    opponent book); all of them when every lead would be left out. `species`:
    our six in sheet order."""
    from wpa.team_sheets import to_id

    def lost(pick) -> bool:
        key = tuple(sorted(to_id(species[int(i)]) for i in pick.leads))
        games, won = record.get(key, (0, 0))
        return games - won >= LOST_TWICE and won < games - won

    kept = [c for c in choices if not lost(c[0])]
    return kept if kept else list(choices)


def mega_four(pick: Pick, sheet: Sequence, odds: Sequence[float], dex) -> Pick:
    """Week 19, Task 11 (the PO: "at least one [Mega] should be brought 90+% of
    the time"), the rule until the four is valued: a four with no Pokemon
    holding its Mega Stone takes the likeliest one (by the bring odds) in place
    of the less likely of the back two."""
    from wpa.hidden import megas_of

    megas = megas_of(dex)

    def mega(i: int) -> bool:
        m = sheet[i]
        return any(stone == m.item for stone, _f in megas.get(m.species, ()))

    if any(mega(i) for i in (*pick.leads, *pick.back)):
        return pick
    out = [
        i for i in range(len(sheet)) if i not in (*pick.leads, *pick.back) and mega(i)
    ]
    if not out or not pick.back:
        return pick
    take = max(out, key=lambda i: (odds[i], -i))
    drop = min(pick.back, key=lambda i: (odds[i], -i))
    return Pick(pick.leads, tuple(sorted({*pick.back} - {drop} | {take})))


def usual_back(odds: Sequence[float], leads: Iterable[int]) -> tuple[int, ...]:
    """The two players most often bring with these leads: the likeliest four
    that holds them by the bring model's odds (`wpa.bring.set_chances`), less
    the leads. A tie goes to the earlier sheet positions."""
    from wpa.bring import set_chances

    chances = set_chances(list(odds), set(leads))
    four = max(sorted(chances, key=sorted), key=lambda f: chances[f])
    return tuple(sorted(four - set(leads)))


def advise_bring(
    tag: str,
    log: str,
    fmt: str,
    tools,
    role: str,
    prev: Mapping[str, frozenset[str]] | None = None,
    mega: bool = False,
) -> Advice:
    """Team preview as the app asks it: four to pick, the first two leading.
    The leads are ranked as `advise_preview` ranks them. With each pair of
    leads, the back two players most often bring with them (the bring model,
    and since Week 17 against the opponent's six: `bring_odds`); the win
    model does not rank back twos. On the 892 games of the resolver check's
    sample (validation, Week 12), its win chance at turn 1's start moved 6 to 8
    points between fours with the same leads, but for the four actually brought
    it predicted the result no better than for the others (it did better in
    50% of comparisons, in each format). `mega` (Week 19, Task 11): a four
    with no Mega takes one (`mega_four`)."""
    tools = _own(tools, fmt, log)  # own models (Week 15); by rating (rev 15)
    from wpa.team_sheets import sheets_from_log

    adv = advise_preview(tag, log, fmt, tools, role, prev)
    sh = sheets_from_log(log)
    mons = sh[role]
    theirs = [m.species for m in sh.get("p2" if role == "p1" else "p1", [])]
    odds = bring_odds(tools, fmt, [m.species for m in mons], theirs)
    choices: list[tuple[Any, float, float]] = []
    for j, v, p in adv.choices:
        leads = tuple(sorted(int(a.switch_to or 0) for a in j))
        pick = Pick(leads, usual_back(odds, leads))
        if mega:
            pick = mega_four(pick, mons, odds, tools.dexes[fmt])
        choices.append((pick, v, p))
    return replace(adv, choices=choices, kind="bring")


def bring_odds(
    tools, fmt: str, mine: Sequence[str], theirs: Sequence[str]
) -> list[float]:
    """Each of the player's six's odds of being brought (the bring model), moved
    by the opponent's six where the format has the matchup term and all six
    are known (Week 17, Task 5: `wpa.bring.MatchupTerm`)."""
    odds = (
        tools.bring.odds(fmt, tuple(mine), None)
        if tools.bring is not None
        else [1.0] * len(mine)
    )
    term = getattr(tools, "bring_pairs", None)
    if term is not None and len(theirs) == 6:
        odds = term.adjust(odds, mine, theirs)
    return odds


def draw_bring(leads, bring, fmt: str, sheet: Sequence, rng) -> Pick:
    """Team preview as players typically choose it (the bot's opponent "the
    choice model", Week 16 Task 3): the leads drawn from the lead model's
    chances, and the back two from the bring model's chances for the fours
    that hold them. `sheet`: the player's sheet (`SheetMon`s)."""
    from wpa.bring import set_chances
    from wpa.lead_model import pairs

    n = len(sheet)
    ps = np.asarray(leads.chances(sheet, fmt, None), dtype=float)
    lead = pairs(n)[int(rng.choice(len(ps), p=ps / ps.sum()))]
    species = tuple(getattr(m, "species", m) for m in sheet)
    odds = bring.odds(fmt, species, None) if bring is not None else [1.0] * n
    fours = sorted(
        set_chances(list(odds), set(lead)).items(), key=lambda x: sorted(x[0])
    )
    w = np.array([q for _, q in fours], dtype=float)
    four = fours[int(rng.choice(len(fours), p=w / w.sum()))][0]
    return Pick(tuple(lead), tuple(sorted(four - set(lead))))


def up_to_switch(log: str, turn: int | None) -> str:
    """The log up to the forced switch after `turn` (or after the last turn the
    log reaches, when None): its end of turn (`|upkeep`), with an empty block
    after it so the forced switch is a decision point. A turn in which nothing
    fell is refused."""
    lines = log.rstrip("\n").split("\n")
    while lines and lines[-1] == "|":
        lines.pop()
    starts = [i for i, x in enumerate(lines) if x.startswith("|turn|")]
    if turn is None:
        if not starts:
            raise ReplayError("the log has not reached turn 1 yet")
        turn = int(lines[starts[-1]].split("|")[2])
    i = next((k for k in starts if lines[k] == f"|turn|{turn}"), -1)
    if i < 0:
        raise ReplayError(f"this game never reached turn {turn}")
    end = next((k for k in starts if k > i), len(lines))
    up = next((k for k in range(i, end) if lines[k] == "|upkeep"), -1)
    # A Perish Song faint can arrive after upkeep but before the next switch.
    cut = up + 1
    if up >= 0:
        for k in range(up + 1, end):
            if lines[k].startswith(("|switch|", "|drag|", "|move|", "|win|", "|tie|")):
                break
            if lines[k].startswith("|faint|"):
                cut = k + 1
    if up < 0 or not any(x.startswith("|faint|") for x in lines[i:cut]):
        raise ReplayError(f"nothing fell at the end of turn {turn}: no forced switch")
    return "\n".join(lines[:cut]) + "\n|\n"


def unexpected_pivot(log: str, role: str) -> bool:
    """A forced exit trigger on this side that has not been followed by entry."""
    pending: set[str] = set()
    for line in log.splitlines():
        parts = line.split("|")
        if len(parts) < 3:
            continue
        event, ident = parts[1:3]
        if event == "turn":
            pending.clear()
        elif ident.startswith(role):
            slot = ident[:3]
            if event in ("switch", "drag"):
                pending.discard(slot)
            elif event in ("-activate", "-ability", "-enditem") and any(
                marker in line.lower()
                for marker in ("emergency exit", "wimp out", "eject button")
            ):
                pending.add(slot)
    return bool(pending)


def advise_pivot(
    tag: str,
    log: str,
    fmt: str,
    tools,
    role: str,
    choices: Sequence[Joint],
    stop: Callable[[], bool] | None = None,
) -> list[tuple[Joint, float]]:
    """Rate legal forced entries on the current board, including entry effects.

    Remaining actions are not simulated: this is a board-value comparison
    under the same time limit as the original turn.
    """
    from wpa import attribution as A

    tools = _own(tools, fmt, log)
    pt = _point(tag, log, fmt, tools, role, "pivot")
    tv = A.TurnValues(A.SwitchIns(pt.rv), pt.sides, pt.fld, pt.bw)
    ranked = []
    value = tv.for_role(role)
    for joint in choices:
        if stop is not None and stop():
            break
        pair = (joint, ()) if role == "p1" else ((), joint)
        # SwitchIns resolves a single entry, without a hard-stop parameter.
        if tv.prepare([pair], (lambda: stop()) if stop is not None else None) is False:
            break
        ranked.append((joint, value(joint, ())))
    return sorted(ranked, key=lambda x: -x[1])


def advise_replacement(
    tag: str, log: str, fmt: str, tools, role: str, own_four: set[int] | None = None
) -> Advice:
    """A forced switch after a turn (Week 10's model of who is sent in): each
    Pokemon the player could send in, valued at the next turn's start after
    both sides' newcomers come in (`Resolver.replace`), against the other's
    likely ones when they replace too. The log ends at the forced switch
    (`up_to_switch`)."""
    tools = _own(tools, fmt, log)  # own models (Week 15); by rating (rev 15)
    from wpa import attribution as A

    pt, turn, full = _replacement_mixes(tag, log, fmt, tools, role, own_four)
    tv = A.TurnValues(A.SwitchIns(pt.rv), pt.sides, pt.fld, pt.bw)
    other = "p2" if role == "p1" else "p1"
    return _advice(
        tag, turn, role, pt, tv, full[role], full[role], full[other], 1.0, "replacement"
    )


def typical_replacement(
    tag: str, log: str, fmt: str, tools, role: str, own_four: set[int] | None = None
) -> Mix:
    """Who players typically send in at a forced switch: the forced-switch
    model's chances, none valued (the bot's opponent "the choice model")."""
    tools = _own(tools, fmt, log)
    return _replacement_mixes(tag, log, fmt, tools, role, own_four)[2][role]


def _replacement_mixes(tag: str, log: str, fmt: str, tools, role: str, own_four):
    """A forced switch from `role`'s side: the decision point, the turn, and
    each side's choices with the forced-switch model's chances (a side that
    does not replace: one empty choice). `tools` already the format's own."""
    from wpa import attribution as A
    from wpa import choices as C
    from wpa import replace_model as RM
    from wpa.features import _field

    if tools.replace is None:
        raise ReplayError(
            "switch advice needs the forced-switch model (models_v4/replace.json, "
            "Runbook Section 19)"
        )
    other = "p2" if role == "p1" else "p1"
    pt = _point(tag, log, fmt, tools, role, "replacement")
    game = pt.game
    turn = game.states[role][pt.idx]["turn"]
    four = A.brought_four({r: pt.brought.get(r, set()) for r in ("p1", "p2")})
    if own_four:
        four[role] = set(own_four)
    full: dict[str, list] = {}
    for q in ("p1", "p2"):
        after = [
            i
            for i, s in enumerate(game.states[q])
            if s["moment"] == "after_turn" and s["turn"] == turn
        ]
        start = [
            i
            for i, s in enumerate(game.states[q])
            if s["moment"] == "turn_start" and s["turn"] == turn
        ]
        if not after:
            full[q] = [((), 1.0)]  # no forced switch on this side
            continue
        s = game.states[q][after[-1]]
        ours, theirs = s["our_pokemon"], s["opp_pokemon"]
        if pt.theirs is not None:  # the other's items as the player saw them
            if q == other:
                ours = pt.theirs
            else:
                theirs = pt.theirs
        before = game.states[q][start[-1]]["our_pokemon"] if start else ours
        slots = [
            j
            for j, (m, b) in enumerate(zip(ours, before))
            if m["fainted"] and not b["fainted"]
        ]
        bench = [j for j, m in enumerate(ours) if not m["active"] and not m["fainted"]]
        rep = C.Replacement(turn, q, ours, theirs, slots, {}, bench)
        j = game.joined[q][after[-1]]
        got = RM.options(
            rep,
            pt.policy_view or pt.view,
            pt.pol_spreads,
            tools.dexes[fmt],
            tools.calc,
            pt.odds,
            _field(j) if j else None,
            four[q],
        )
        if not got:
            full[q] = [((), 1.0)]
            continue
        full[q] = A.mixture(
            {
                slot: list(zip(o, tools.replace.chances(X)))
                for slot, (o, X) in got.items()
            }
        )
        full[q] = [(jn, float(p)) for jn, p in full[q]]
    if full[role] == [((), 1.0)]:
        raise ReplayError(f"you had no Pokemon to send in after turn {turn}")
    return pt, turn, full


def _advice(
    tag, turn, role, pt, tv, choices, mine, replies, kept, kind="turn", every=False
) -> Advice:
    """The choices ranked against the replies, and a typical choice (`mine`).
    `every`: `choices` is every choice the rules allow, ranked by `rank_all`
    (DEFINITIONS §4, revision 13)."""
    from wpa.attribution import expected

    def prepare(pairs) -> None:  # the resolver takes (p1's, p2's)
        tv.prepare([(j, y) if role == "p1" else (y, j) for j, y in pairs])

    value = tv.for_role(role)
    if every:
        ranked, compared = rank_all(value, choices, replies, prepare)
        prepare([(j, y) for j, _p in mine for y, _q in replies])
    else:
        prepare([(j, y) for j, _p in [*choices, *mine] for y, _q in replies])
        ranked, compared = rank(value, choices, replies), len(choices)
    return Advice(
        tag,
        turn,
        role,
        pt.wp,
        ranked,
        sorted(replies, key=lambda x: -x[1]),
        kept,
        pt.hidden,
        expected(value, mine, replies),
        kind,
        compared=compared,
        own_stats_warnings=list(getattr(pt, "own_stats_warnings", ())),
    )


def species_name(name: str, dex, known: set[str]) -> str:
    """A species as typed (any case and spacing), as the format's data names it.
    A name that is the start of only one species the format's statistics list
    (not a Mega form) is that species: "Floette" is Floette-Eternal."""
    from wpa.team_sheets import to_id

    sp = to_id(name)
    if sp in dex.species and (not known or sp in known):
        return dex.species[sp].get("name", name.strip())
    hits = sorted(
        k
        for k in known
        if k.startswith(sp) and k in dex.species and not dex.species[k].get("isMega")
    )
    if len(hits) == 1:
        return dex.species[hits[0]].get("name", hits[0])
    if not hits:  # a typo: the nearest names
        import difflib

        hits = difflib.get_close_matches(sp, sorted(known), n=3, cutoff=0.75)
    names = " or ".join(dex.species.get(k, {}).get("name", k) for k in hits)
    raise ReplayError(
        f"{name.strip()!r} is not a species this format's statistics know"
        + (f" (did you mean {names}?)" if hits else "")
    )


TIERS = {
    "regma": "[Gen 9 Champions] VGC 2026 Reg M-A",
    "regmb": "[Gen 9 Champions] VGC 2026 Reg M-B",
    "regmc": "[Gen 9 Champions] VGC 2026 Reg M-C",
    "regmd": "[Gen 9 Champions] VGC 2026 Reg M-D",
}


def preview_log(
    team: str,
    theirs: Sequence[str],
    fmt: str,
    now: float | None = None,
    opponent: str = "Opponent",
    leads: Mapping[str, Sequence[int]] | None = None,
    effects: Sequence[str] = (),
) -> tuple[str, str]:
    """A game at team preview, as the app shows it: your team paste and the six
    species of theirs. It reaches turn 1's start, with the first two of each
    side in as a template (the advice puts each pair of leads on it); their
    sheet shows only the species (`replay.with_sheets`). `opponent`: their
    name, so a player in the opponent book is known (Week 19). `leads`: the
    sheet positions each side leads with in place of the first two, and
    `effects` the lines their coming in showed (`entry_lines`), for turn 1's
    start with those leads (Week 19, Task 11)."""
    import time

    from wpa.replay import parse_team, with_sheets

    if len(theirs) != 6:
        raise ReplayError("give their six species, as team preview shows them")
    mine = parse_team(team)
    if len(mine) != 6:
        raise ReplayError("your team paste needs six Pokemon")
    theirs = [s.strip() for s in theirs]

    def details(species: str, level: int = 50, gender: str = "") -> str:
        return f"{species}, L{level}" + (f", {gender}" if gender else "")

    head = [
        "|player|p1|You|",
        f"|player|p2|{opponent or 'Opponent'}|",
        "|gametype|doubles",
        "|gen|9",
        f"|tier|{TIERS[fmt]}",
        "|clearpoke",
        *(f"|poke|p1|{details(m['species'], m['level'], m['gender'])}|" for m in mine),
        *(f"|poke|p2|{details(s)}|" for s in theirs),
        "|teampreview|4",
    ]
    log = with_sheets("\n".join(head), "p1", team)
    start = ["|", f"|t:|{int(now if now is not None else time.time())}", "|start"]
    for r, mons in (
        ("p1", [(m["name"], details(m["species"], m["level"])) for m in mine]),
        ("p2", [(s, details(s)) for s in theirs]),
    ):
        pick = (leads or {}).get(r) or (0, 1)
        for slot, i in zip("ab", pick):
            name, det = mons[i]
            start.append(f"|switch|{r}{slot}: {name}|{det}|100/100")
    start += [*effects, "|turn|1", "|", ""]
    return f"gen9championsvgc2026{fmt}-0", log + "\n" + "\n".join(start)


def advice_text(
    adv: Advice, log: str, dex_moves: Mapping | None = None, top: int = 5
) -> str:
    """The advice in words."""
    from wpa.attribution import joint_json
    from wpa.replay import HIDDEN_NOTE, move_names, pct, players, say_choice, shown

    sheets = shown_names(log)
    names = move_names(log, dex_moves)
    who = players(log)
    other = "p2" if adv.role == "p1" else "p1"
    kind = "preview" if adv.kind == "turn" and adv.turn == 0 else adv.kind
    pre = kind in ("preview", "bring")  # their side: likely leads
    typical = "typical leads" if pre else "a typical choice"
    head = {
        "preview": "Team preview.",
        "bring": "Team preview.",
        "turn": f"Turn {adv.turn}.",
        "replacement": f"After turn {adv.turn}: a forced switch.",
    }[kind]
    intro = {
        "preview": "Your leads, best first: your win chance at turn 1's start, on "
        "average over their likely leads, and against typical leads.",
        "bring": "Which four to pick (the first two you pick lead), best leads "
        "first: your win chance at turn 1's start, on average over their likely "
        "leads, and against typical leads. The back two are the two players most "
        "often bring with those leads: the model cannot yet tell which back two "
        "win more.",
        "turn": (
            f"Your choices, best first, of the {adv.compared} the rules allow: "
            if adv.compared
            else "Your likely choices, best first: "
        )
        + "your win chance after this turn, on average over their likely replies, "
        "and against a typical choice.",
        "replacement": "Who to send in, best first: your win chance at the next "
        "turn's start, on average over their likely switch-ins, and against a "
        "typical choice.",
    }[kind]
    theirs = {
        "preview": "Their likeliest leads (the model's chances):",
        "bring": "Their likeliest leads (the model's chances):",
        "turn": "Their likeliest replies (the model's chances):",
        "replacement": "Their likeliest switch-ins (the model's chances):",
    }[kind]
    me = who.get(adv.role, adv.role)
    lines = [
        ("You" if me == "You" else f"{me} (you)") + f" vs {who.get(other, other)}.",
        f"{head} Your win chance now: {pct(adv.wp)}; after {typical}: "
        f"{pct(adv.typical)}.",
        "",
    ]
    if adv.hidden:
        lines[-1:] = [HIDDEN_NOTE.split(" Team preview")[0], ""]
    from wpa.own_stats import notes

    stat_notes = notes(log, adv.role, adv.own_stats_warnings)
    if stat_notes:
        lines += [*stat_notes, ""]
    if adv.note:
        lines += [adv.note, ""]
    if adv.plan_disruptors:
        lines += [adv.plan_disruptors, ""]
    lines.append(intro)
    for n, (j, v, p) in enumerate(adv.choices[:top], 1):
        if kind == "bring":
            mine = sheets[adv.role]
            a, b = (mine[i] for i in j.leads)
            c, d = (mine[i] for i in j.back)
            words = f"pick {a} and {b} (they lead), then {c} and {d}"
            often = f"players lead them {pct(p)}"
        else:
            words = say_choice(joint_json(j), kind, adv.role, sheets, names)
            often = (
                f"players lead them {pct(p)}" if pre else f"players choose it {pct(p)}"
            )
        lines.append(
            f"  {n}. {words}: {pct(v)} ({shown(adv.typical, v)} against {typical}); "
            + often
        )
    if kind == "replacement" and adv.replies == [((), 1.0)]:
        lines += ["", "They have no forced switch."]
    else:
        lines += ["", theirs]
        for j, q in adv.replies[:top]:
            words = say_choice(
                joint_json(j), "preview" if pre else kind, other, sheets, names
            )
            lines.append(f"  {words}: {pct(q)}")
    lines += [
        "",
        "The best here is the model's, against the replies it expects: a coaching "
        "number, not a solver's answer.",
    ]
    return "\n".join(lines)


def lead_advice(team: str, theirs: Sequence[str], fmt: str, tools, top: int = 5) -> str:
    """Team preview's advice in words, from your team paste and their six
    species as typed (`species_name`), their sheet hidden."""
    tag, log = preview_log(team, theirs, fmt)  # checks there are six
    dex = tools.dexes[fmt]
    known = set(tools.hidden.for_game(tag, log))
    names = [species_name(s, dex, known) for s in theirs]
    tag, log = preview_log(team, names, fmt)
    adv = advise_preview(tag, log, fmt, tools, "p1")
    return advice_text(adv, log, dex.moves, top)


def pick_advice(team: str, theirs: Sequence[str], fmt: str, tools, top: int = 5) -> str:
    """Team preview as the app asks it, in words: which four to pick and which
    two lead, from your team paste and their six species as typed, their sheet
    hidden."""
    tag, log = preview_log(team, theirs, fmt)  # checks there are six
    dex = tools.dexes[fmt]
    known = set(tools.hidden.for_game(tag, log))
    names = [species_name(s, dex, known) for s in theirs]
    tag, log = preview_log(team, names, fmt)
    note = rough_team_note(team, tools.hidden.for_game(tag, log), dex)
    adv = replace(advise_bring(tag, log, fmt, tools, "p1"), note=note)
    return advice_text(adv, log, dex.moves, top)


def rough_team_note(team: str, usage, dex=None) -> str:
    """The warning for your Pokemon the format's statistics have not seen, or
    have seen on under 1% of teams ("" when it has seen them all)."""
    from wpa import team_check as TC
    from wpa.replay import parse_team
    from wpa.team_sheets import to_id

    species = [m["species"] for m in parse_team(team)]
    by_id = {to_id(s): s for s in species}
    missing, rare = TC.unseen(list(by_id), usage, dex)
    return TC.rough_note([by_id[s] for s in missing], [by_id[s] for s in rare])


def run_session(
    ask: Callable[[], str],
    answer: Callable[[list[str]], str],
    say: Callable[[str], None],
) -> None:
    """Team preview after team preview, from one load: each line their six
    species, separated by commas; an empty line asks again; "q" (or the end of
    the input) ends it. A line it cannot use is said, and the session goes on."""
    say("Their six species, separated by commas (q to stop):")
    while True:
        try:
            line = ask().strip()
        except (EOFError, StopIteration, KeyboardInterrupt):
            return
        if line.lower() in ("q", "quit", "exit"):
            return
        if not line:
            continue
        theirs = [s.strip() for s in line.split(",") if s.strip()]
        try:
            say(answer(theirs))
        except ReplayError as e:
            say(f"Sorry: {e}.")
        say("")
        say("Their six species (q to stop):")


def main(argv: Sequence[str] | None = None) -> None:  # pragma: no cover
    from wpa import attribution as A
    from wpa import replay as RP
    from wpa.bring import brought_from_log

    p = argparse.ArgumentParser(
        description="Your best choice at a turn's start, your best four and leads "
        "at team preview, or who to send in, against their likely replies."
    )
    p.add_argument("game", nargs="?", help="a replay link, or a saved replay or log")
    p.add_argument("--player", help="your name in the game")
    p.add_argument("--turn", type=int, default=None, help="the turn to advise on")
    p.add_argument("--preview", action="store_true", help="the leads, at team preview")
    p.add_argument(
        "--switch",
        action="store_true",
        help="the forced switch after the turn (--turn), or after the last turn",
    )
    p.add_argument(
        "--vs",
        help="team preview from the app: their six species, separated by commas "
        "(with --team and --format); which four to pick, the first two leading",
    )
    p.add_argument(
        "--session",
        action="store_true",
        help="team preview after team preview, loading once (with --team)",
    )
    p.add_argument("--format", choices=sorted(TIERS), default="regma")
    p.add_argument("--top", type=int, default=5, help="how many choices to show")
    p.add_argument(
        "--team",
        type=Path,
        default=None,
        help="your team paste (default: my_team.txt, if it is in this folder)",
    )
    p.add_argument("--hidden", action="store_true", help="their sheet hidden")
    p.add_argument("--public-models", type=Path, default=Path("models_v4_preview"))
    p.add_argument("--models", type=Path, default=None)
    p.add_argument("--moves-dir", type=Path, default=None)
    p.add_argument("--dex-tables", type=Path, default=None)
    a = p.parse_args(argv)
    reconfigure = getattr(sys.stdout, "reconfigure", None)
    if reconfigure is not None:
        reconfigure(errors="replace")
    own = None
    try:
        from wpa.team_check import TEAM_FILE, default_team

        path = default_team(a.team)
        team = path.read_text(encoding="utf-8") if path else None
        if a.session or a.vs:
            if not team:
                raise ReplayError(
                    f"team preview needs your team paste (--team, or {TEAM_FILE} "
                    "in this folder)"
                )
            if not (a.public_models / "regma").exists():
                raise ReplayError(
                    "their sheet hidden needs the model trained that way, in "
                    f"{a.public_models} (Runbook Section 23, step 3)"
                )
            a.hidden = True
    except (ReplayError, OSError) as e:
        sys.exit(f"Sorry: {e}.")
    if a.session or a.vs:
        assert team is not None
        print("Loading (about 20 seconds)...", flush=True)
        A._init(RP._options(a))
        tools = A._W["tools"]

        def answer(names: list[str]) -> str:  # the four to pick, as the app asks
            return pick_advice(team, names, a.format, tools, a.top)

        if a.session:
            run_session(input, answer, print)
            return
        try:
            print(answer([s.strip() for s in a.vs.split(",") if s.strip()]))
        except ReplayError as e:
            sys.exit(f"Sorry: {e}.")
        return
    try:
        if not a.game or not a.player:
            raise ReplayError("give a game and your name (--player), or --vs")
        tag, full_log = RP.load(a.game)
        fmt = RP.format_for(tag, full_log)
        role = RP.side_of(full_log, a.player)
        games, a.hidden = RP.prepare([(tag, full_log, fmt)], a.player, team, a.hidden)
        full_log = games[0][1]  # with the sheets put in, for a game showing none
        if a.switch:
            log = up_to_switch(full_log, a.turn)
        else:
            log = up_to_turn(full_log, 1 if a.preview else a.turn)
        # the four you brought, when the whole game shows them (you know them)
        seen = brought_from_log(full_log).get(role, set())
        if a.turn is not None and len(seen) >= 4:
            own = seen
        if a.hidden and not (a.public_models / "regma").exists():
            raise ReplayError(
                "their sheet hidden needs the model trained that way, in "
                f"{a.public_models} (Runbook Section 23, step 3)"
            )
    except (ReplayError, OSError) as e:
        sys.exit(f"Sorry: {e}.")
    print("Thinking (about half a minute)...", flush=True)
    A._init(RP._options(a))
    tools = A._W["tools"]
    try:
        if a.preview:
            adv = advise_preview(tag, log, fmt, tools, role)
        elif a.switch:
            adv = advise_replacement(tag, log, fmt, tools, role, own_four=own)
        else:
            adv = advise(tag, log, fmt, tools, role, own_four=own)
    except ReplayError as e:
        sys.exit(f"Sorry: {e}.")
    print(advice_text(adv, log, tools.dexes[fmt].moves, a.top))


if __name__ == "__main__":
    main()
