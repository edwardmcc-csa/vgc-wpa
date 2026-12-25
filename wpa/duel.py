"""Issue 82: one Pokemon left on each side, counted to the end.

The win model values a board from what such boards were worth on average. With one
Pokemon left on each side that isn't needed: few plays are left, and the turns can
be played out. In 13 tournament games the engine was far off on several of the 11
turns that a Toxapex had alone against one foe (34% where the count says 75%).

`Duel.values` stands in for the board values of `TurnValues`, as `wpa.ahead` does.
From the boards after this turn it opens board after board: every play of the one
against every play of the other, resolved by the engine's own resolver, so that
poison, Leftovers, traps, recoil, a second Protect in a row and the timers count as
they do everywhere else. Boards that are the same (hit points within 2%) are
one. After every few boards the whole graph is solved again: each board is worth
what two good players get from it (`fair`, both mixing their plays where it is a
guessing game). The next boards opened are those that such play reaches most often.
When the time or the number of boards is up, the boards not opened are left to the
win model.

Off unless asked: `--duels` for the local runs and the ladder."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from typing import Any

import numpy as np

from wpa.ahead import board_key, ended, left

Joint = tuple

MOST = 1500  # boards opened for one turn
BATCH = 40  # boards opened between two solvings, at least (an eighth of all)
ASKED = 200  # closed boards that the win model is asked about, at most
SURE = 0.004  # boards reached less often than this together are left closed
GRID = 0.02  # hit points this near each other are taken as the same
SHARE = 0.6  # of a turn's time for the count; the search takes it from there
FEW = 6  # uses left of a move from which on they are told apart
TRIES = 0.05  # how often a play counts as made though good play leaves it


def one_each(sides: Mapping, four: Mapping) -> bool:
    """One Pokemon left on each side."""
    return all(left(sides[r], four.get(r)) == 1 for r in ("p1", "p2"))


def fair(
    m: np.ndarray, rows: np.ndarray, cols: np.ndarray, rounds: int = 300, start=None
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """What two good players get from each of many small tables at once: `m` is
    (tables, the first player's plays, the second's), the first wants it high;
    `rows` and `cols` say which plays there are. Gives the values and how often
    each play is made (regret matching, the later rounds weighing more)."""
    n, a, b = m.shape
    rx, ry = (np.zeros((n, a)), np.zeros((n, b))) if start is None else start
    sx, sy = np.zeros((n, a)), np.zeros((n, b))
    ex = rows / rows.sum(1, keepdims=True)
    ey = cols / cols.sum(1, keepdims=True)

    def mix(r, even):
        s = r.sum(1, keepdims=True)
        return np.where(s > 1e-12, r / np.where(s > 1e-12, s, 1.0), even)

    y = mix(ry, ey)
    for t in range(1, rounds + 1):
        x = mix(rx, ex)
        gain = np.einsum("nij,nj->ni", m, y)
        rx = np.maximum(0, rx + gain - (x * gain).sum(1, keepdims=True)) * rows
        x = mix(rx, ex)
        cost = np.einsum("nij,ni->nj", m, x)
        ry = np.maximum(0, ry - cost + (y * cost).sum(1, keepdims=True)) * cols
        y = mix(ry, ey)
        sx += t * x
        sy += t * y
    x, y = sx / sx.sum(1, keepdims=True), sy / sy.sum(1, keepdims=True)
    high = np.where(rows, np.einsum("nij,nj->ni", m, y), -np.inf).max(1)
    low = np.where(cols, np.einsum("nij,ni->nj", m, x), np.inf).min(1)
    return (high + low) / 2, x, y


def share_of(stop, share: float):
    """A stop at `share` of the time that `stop` (a `wpa.advise.Budget`'s) has
    left; one without a clock as it is."""
    budget = getattr(stop, "budget", None)
    if budget is None:
        return stop
    end = budget.clock() + share * (budget.end - budget.clock())
    return lambda: budget.clock() > end


def counted(
    pt,
    choices: Callable[[Mapping, str], Sequence[Joint]],
    four: Mapping[str, set[int] | None],
    full: Mapping[str, Sequence[tuple[Joint, float]]],
    most: int,
    stop: Callable[[], bool] | None,
) -> Duel | None:
    """The boards after every pair of plays of a turn (`full`: each side's
    plays), counted together in `SHARE` of the time; None unless each side has
    one Pokemon left. `pt`: the turn (`wpa.advise._Point`)."""
    if not one_each(pt.sides, four):
        return None
    duel = Duel(pt.rv, choices, pt.bw, four, stop=share_of(stop, SHARE), most=most)
    duel.values(
        [
            o
            for a, _p in full["p1"]
            for b, _q in full["p2"]
            for o in pt.rv.resolve(pt.sides, pt.fld, {"p1": a, "p2": b})
        ]
    )
    return duel


def turn_values(pt, duel: Duel):
    """The turn's values with the boards after it counted."""
    from wpa.attribution import TurnValues

    return TurnValues(pt.rv, pt.sides, pt.fld, duel.values)


class _Node:
    """A board: closed (its value a guess), open (its turns resolved) or over."""

    __slots__ = ("sides", "field", "worth", "over", "cells", "shape")
    prob = 1.0  # what the win model reads of a board after a turn
    winner = None
    partial: frozenset[str] = frozenset()

    def __init__(self, sides: Mapping, fld: Any, worth: float, over: bool) -> None:
        self.sides, self.field, self.worth, self.over = sides, fld, worth, over
        # for each pair of plays: [(its chance, the board it leads to)]
        self.cells: list[list[tuple[float, int]]] | None = None
        self.shape: tuple[int, int] = (0, 0)


class Duel:
    """`resolver`, `choices`, `board_wp`, `four` and `stop` as for
    `wpa.ahead.Ahead`. `most`: boards opened at most; `cut`: whether boards that
    mattered were left closed."""

    def __init__(
        self,
        resolver,
        choices: Callable[[Mapping, str], Sequence[Joint]],
        board_wp: Callable[[Sequence], Sequence[float]],
        four: Mapping[str, set[int] | None],
        *,
        stop: Callable[[], bool] | None = None,
        most: int = MOST,
        batch: int = BATCH,
    ) -> None:
        self.resolver, self.choices, self.board_wp = resolver, choices, board_wp
        self.four, self.stop, self.most, self.batch = four, stop, most, batch
        dex = getattr(resolver, "dex", None)
        self.pp = (
            {k: m["pp"] for k, m in dex.moves.items() if m.get("pp")} if dex else {}
        )
        self.nodes: list[_Node] = []
        self.at: dict[Any, int] = {}
        self.opened = 0
        self.cut = False
        self.lean = 0.0  # what the model says more than the hit points do

    # -- the stand-in for TurnValues' board values -------------------------

    def values(self, outcomes: Sequence) -> list[float]:
        """p1's chance for each board after a turn: those with one Pokemon left
        on each side counted, the rest valued by the model."""
        got: list[float | None] = []
        roots: dict[int, int] = {}
        new = False
        for n, o in enumerate(outcomes):
            done = self._over(o)
            if done is None and one_each(o.sides, self.four):
                known = self._key(o) in self.at
                if known or not self._stopped():
                    roots[n] = self._node(o)
                    new |= not known
            got.append(done)
        rest = [n for n, v in enumerate(got) if v is None and n not in roots]
        if rest:
            for n, v in zip(rest, self.board_wp([outcomes[n] for n in rest])):
                got[n] = float(v)
        if roots:
            if new:
                self._count(list(roots.values()))
            for n, k in roots.items():
                got[n] = self.nodes[k].worth
        return [float(v) for v in got]  # type: ignore[arg-type]

    # -- the boards ----------------------------------------------------------

    def _stopped(self) -> bool:
        return self.stop is not None and bool(self.stop())

    def _over(self, o) -> float | None:
        if getattr(o, "winner", None) is not None:
            return float(o.winner == "p1")
        return ended(o.sides, self.four)

    def _key(self, o) -> tuple:
        return board_print(o.sides, o.field, self.pp) + (getattr(o, "winner", None),)

    def _node(self, o) -> int:
        key = self._key(o)
        if key not in self.at:
            done = self._over(o)
            worth = done if done is not None else self._guess(o.sides)
            self.at[key] = len(self.nodes)
            self.nodes.append(_Node(o.sides, o.field, worth, done is not None))
        return self.at[key]

    def _guess(self, sides: Mapping) -> float:
        return min(0.98, max(0.02, _by_hp(sides) + self.lean))

    def _ask(self, boards: list[int]) -> None:
        """The win model's number for these boards, and from it how much the guess
        for the others has to lean."""
        got = [float(v) for v in self.board_wp([self.nodes[k] for k in boards])]
        off = [v - _by_hp(self.nodes[k].sides) for k, v in zip(boards, got)]
        self.lean = sum(off) / len(off)
        for k, v in zip(boards, got):
            self.nodes[k].worth = v

    def _open(self, k: int) -> bool:
        """Every pair of plays on the board resolved; False when there are none."""
        node = self.nodes[k]
        mine = list(self.choices(node.sides, "p1"))
        theirs = list(self.choices(node.sides, "p2"))
        if not mine or not theirs:
            node.over = True  # nothing to choose: the guess stays
            return False
        cells = []
        for a in mine:
            for b in theirs:
                # (the resolver works on its own copy of the board)
                outs = self.resolver.resolve(node.sides, node.field, {"p1": a, "p2": b})
                total = sum(o.prob for o in outs) or 1.0
                cells.append([(o.prob / total, self._node(o)) for o in outs])
        node.cells, node.shape = cells, (len(mine), len(theirs))
        self.opened += 1
        return True

    # -- the count -----------------------------------------------------------

    def _count(self, roots: list[int]) -> None:
        """Opens boards from `roots` on, the ones that good play reaches first,
        until the rest hardly matters, then values the closed ones with the win
        model and solves it all once more."""
        reach = {k: 1.0 / len(roots) for k in roots}
        self.cut = False
        fresh = [k for k in dict.fromkeys(roots) if self.nodes[k].cells is None]
        if fresh:
            self._ask(fresh[:ASKED])
        while True:
            todo = [
                k
                for k in sorted(reach, key=lambda k: -reach[k])
                if self.nodes[k].cells is None and not self.nodes[k].over
            ]
            if sum(reach[k] for k in todo) < SURE:
                break
            for k in todo[: max(self.batch, self.opened // 8)]:
                if self.opened >= self.most or self._stopped():
                    self.cut = True
                    break
                self._open(k)
            reach = self._solve(roots, rounds=40, sweeps=12)
            if self.cut:
                break
        shut = [
            k for k in reach if self.nodes[k].cells is None and not self.nodes[k].over
        ]
        shut = sorted(shut, key=lambda k: -reach[k])
        if shut:
            self._ask(shut[:ASKED])
            for k in shut[ASKED:]:
                self.nodes[k].worth = self._guess(self.nodes[k].sides)
        self._solve(roots, rounds=80, sweeps=40)

    def _solve(self, roots: list[int], rounds: int, sweeps: int) -> dict[int, float]:
        """Every open board's worth from the boards it leads to, again and again
        until nothing moves; then how often each board is reached from `roots`."""
        opened = [k for k, x in enumerate(self.nodes) if x.cells is not None]
        if not opened:
            return dict.fromkeys(roots, 1.0 / len(roots))
        a = max(self.nodes[k].shape[0] for k in opened)
        b = max(self.nodes[k].shape[1] for k in opened)
        rows = np.zeros((len(opened), a), bool)
        cols = np.zeros((len(opened), b), bool)
        cell, to, chance = [], [], []
        for n, k in enumerate(opened):
            x = self.nodes[k]
            rows[n, : x.shape[0]] = cols[n, : x.shape[1]] = True
            for c, outs in enumerate(x.cells or ()):
                i, j = divmod(c, x.shape[1])
                for p, t in outs:
                    cell.append((n * a + i) * b + j)
                    to.append(t)
                    chance.append(p)
        cell_, to_, chance_ = np.array(cell), np.array(to), np.array(chance)
        size = len(opened) * a * b
        worth = np.array([x.worth for x in self.nodes])
        at = np.array(opened)
        x = y = None
        for sweep in range(sweeps):
            m = np.bincount(cell_, chance_ * worth[to_], size).reshape(-1, a, b)
            v, x, y = fair(m, rows, cols, rounds)
            moved = np.abs(v - worth[at]).max()
            worth[at] = v
            if moved < 0.0005:
                break
        for k, v in zip(opened, worth[at]):
            self.nodes[k].worth = float(v)
        assert x is not None and y is not None
        # how often each board is met, each play now and then made all the same
        x = (1 - TRIES) * x + TRIES * rows / rows.sum(1, keepdims=True)
        y = (1 - TRIES) * y + TRIES * cols / cols.sum(1, keepdims=True)
        flow = np.einsum("ni,nj->nij", x, y).reshape(-1)[cell_] * chance_
        source = at[cell_ // (a * b)]
        now = np.zeros(len(self.nodes))
        now[roots] = 1.0 / len(roots)
        met = now.copy()
        for _ in range(60):
            now = np.bincount(to_, now[source] * flow, len(self.nodes))
            met += now
            if now[at].sum() < 1e-4:
                break
        return {int(k): float(met[k]) for k in np.flatnonzero(met)}


def _running_out(m: Mapping, pp: Mapping[str, int]) -> tuple:
    """The moves with `FEW` uses left or fewer, and how many."""
    used = m.get("pp_used") or {}
    left = ((mv, pp[mv] - n) for mv, n in used.items() if mv in pp)
    return tuple(sorted((mv, max(0, n)) for mv, n in left if n <= FEW))


def board_print(sides: Mapping, fld: Any, pp: Mapping[str, int]) -> tuple:
    """The same board has the same print: the resolver's own fingerprint of the
    Pokemon still standing (hit points to `GRID`), the uses left of the moves
    that are running out (`pp`: each move's uses), and the field."""
    from wpa.resolver import _mon_print

    try:
        up = tuple(
            tuple(
                (n, _mon_print(m, lambda h: round(h / GRID)), _running_out(m, pp))
                for n, m in enumerate(sides[r])
                if not m.get("fainted")
            )
            for r in ("p1", "p2")
        )
    except KeyError:  # a stand-in's board (the tests)
        return (board_key(sides, fld),)
    return (up, repr(fld))


def _by_hp(sides: Mapping) -> float:
    """A first guess at a board not opened yet: who has more hit points left."""
    h = [
        max((m.get("hp_fraction", 0.0) for m in sides[r] if m.get("active")), default=0)
        for r in ("p1", "p2")
    ]
    return 0.5 + (h[0] - h[1]) / 4
