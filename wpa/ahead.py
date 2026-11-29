"""Week 19, Task 6 (the PO, 26 Nov): looking ahead. Until now a board after a
turn was valued by the win model at once. In pilot game 7 that kept Archaludon
in a Protect loop in a one-on-one it could not win: the model read 63% for a
board where none of its moves could hurt Whimsicott, and looking one turn
ahead, a Protect kept that board.

Here a board is valued by playing further turns first: each side's plays on
it (`choices`), each pair resolved, the likeliest boards after it valued the
same way one turn shallower, and the win model asked only at the last turn
looked at. A board where a side has no Pokemon left is a win or a loss
outright. On each board looked at, the side looking (`me`, p1 unless said)
takes its best play against the other's likely plays: the other's plays
weighed by their
worth at the fitted strength against p1's plays taken evenly (one step of
reasoning, as `wpa.attribution.strong_mixes`); with `me` "p2", the other way
round. The strongest few plays of
each side (`keep`) are looked at further; the rest are left out there.

`Ahead.values` stands in for the board values of `TurnValues`: boards with
two or fewer Pokemon left on each side (`endgame`) are looked at `depth`
turns ahead; the rest go to the model as before."""

from __future__ import annotations

import copy
import json
import math
from collections.abc import Callable, Mapping, Sequence
from typing import Any

Joint = tuple


BRING = 4  # Pokemon each side brings (as `wpa.decisions.BRING`)


def left(side: Sequence[Mapping], four: set[int] | None) -> int:
    """A side's Pokemon still able to fight: on the field, or brought and not
    fainted. `four`: the side's four; None until all four are seen, when the
    side has four less those fainted (the look-ahead run of 26 Nov: the
    opponent's unseen two had been counted as gone)."""
    if four is not None:
        return sum(
            1
            for i, m in enumerate(side)
            if not m.get("fainted") and (m.get("active") or i in four)
        )
    return max(0, BRING - sum(1 for m in side if m.get("fainted")))


def endgame(sides: Mapping, four: Mapping, most: int = 2) -> bool:
    """Both sides down to `most` Pokemon or fewer (and neither out)."""
    n = [left(sides[r], four.get(r)) for r in ("p1", "p2")]
    return all(0 < k <= most for k in n)


def ended(sides: Mapping, four: Mapping) -> float | None:
    """p1's chance if a side has no Pokemon left (1 or 0), else None."""
    n1, n2 = (left(sides[r], four.get(r)) for r in ("p1", "p2"))
    if n1 and n2:
        return None
    return 0.0 if not n1 else 1.0


def board_key(sides: Mapping, fld: Any) -> str:
    """A board as a key for the values already found: hit points on a 1% grid,
    everything else as it is."""

    def plain(x):
        if isinstance(x, float):
            return round(x, 2)
        if isinstance(x, Mapping):
            return {str(k): plain(v) for k, v in sorted(x.items(), key=str)}
        if isinstance(x, (list, tuple)):
            return [plain(v) for v in x]
        if isinstance(x, set):
            return sorted(str(v) for v in x)
        return x if isinstance(x, (int, str, bool, type(None))) else repr(x)

    return json.dumps([plain(dict(sides)), repr(fld)], sort_keys=True, default=str)


def likeliest(outcomes: Sequence, mass: float, most: int) -> list[tuple[Any, float]]:
    """The likeliest outcomes that together reach `mass` of the chance (at
    most `most` of them), with their chances scaled back to 1."""
    ranked = sorted(outcomes, key=lambda o: -o.prob)
    kept, got = [], 0.0
    total = sum(o.prob for o in ranked) or 1.0
    for o in ranked:
        kept.append(o)
        got += o.prob / total
        if got >= mass or len(kept) >= most:
            break
    s = sum(o.prob for o in kept) or 1.0
    return [(o, o.prob / s) for o in kept]


def quantal(worths: Sequence[float], strength: float) -> list[float]:
    """Chances in proportion to exp(strength x worth); even at strength 0."""
    if not worths:
        return []
    top = max(worths)
    ws = [math.exp(strength * (w - top)) for w in worths]
    s = sum(ws)
    return [w / s for w in ws]


class Ahead:
    """Boards valued by looking `depth` turns ahead (see the module's notes).

    `resolver`: `.resolve(sides, fld, {"p1": joint, "p2": joint})` -> outcomes
    (`.prob`, `.sides`, `.field`, `.winner`); `choices(sides, role)` -> the
    side's joints on that board; `board_wp(outcomes)` -> p1's chances from the
    model; `four`: each side's four; `replace(outcome, parent_sides)` -> the
    board after a forced replacement, the same outcome if none is due, or None
    if the replacement is a real choice (the board is then left to the model).
    `stop()`: when it says the time is up, boards not yet looked at are left
    to the model."""

    def __init__(
        self,
        resolver,
        choices: Callable[[Mapping, str], Sequence[Joint]],
        board_wp: Callable[[Sequence], Sequence[float]],
        four: Mapping[str, set[int] | None],
        *,
        strength: float = 10.0,
        depth: int = 3,
        keep: int = 3,
        mass: float = 0.9,
        most: int = 6,
        replace: Callable[[Any, Mapping], Any] | None = None,
        stop: Callable[[], bool] | None = None,
        me: str = "p1",
        race: int = 8,
        strongest: Callable[[Mapping, Any], Mapping[str, Joint]] | None = None,
        race_branches: int = 2,
    ) -> None:
        self.resolver = resolver
        self.choices = choices
        self.board_wp = board_wp
        self.four = four
        self.strength = strength
        self.depth = depth
        self.keep = keep
        self.mass = mass
        self.most = most
        self.replace = replace
        self.stop = stop
        self.me = me
        self.race = race
        self.strongest = strongest
        self.race_branches = race_branches
        self.known: dict[tuple[str, int], float] = {}
        self.known_race: dict[str, float] = {}
        self.strong_for: dict[tuple, dict[str, Joint]] = {}
        self.looked = 0  # turns looked at (for the decision's record)

    # -- the stand-in for TurnValues' board values -------------------------

    def values(self, outcomes: Sequence, parent: Mapping | None = None) -> list[float]:
        """p1's chance for each board after a turn: endgame boards looked at
        ahead, the rest valued by the model in one batch."""
        out: list[float | None] = [None] * len(outcomes)
        rest = []
        for n, o in enumerate(outcomes):
            if endgame(o.sides, self.four) and not self._over():
                out[n] = self.value(o, self.depth, parent)
            else:
                rest.append(n)
        if rest:
            got = self.board_wp([outcomes[n] for n in rest])
            for n, v in zip(rest, got):
                out[n] = float(v)
        return [float(v) for v in out]  # type: ignore[arg-type]

    # -- looking ahead -------------------------------------------------------

    def value(
        self,
        o,
        depth: int,
        parent: Mapping | None = None,
        chance: float = 1.0,
        ext: int = 0,
    ) -> float:
        """p1's chance of a board after a turn, looking `depth` turns ahead.
        `chance`: the chance of reaching it from where the looking began;
        `ext`: turns already looked at past `depth` (`_child`)."""
        if getattr(o, "winner", None) is not None:
            return float(o.winner == "p1")
        done = ended(o.sides, self.four)
        if done is not None:
            return done
        if self.stop is not None and self.stop():
            return float(self.board_wp([o])[0])
        if depth <= 0:  # the race played out at once, else the model
            if self.race and endgame(o.sides, self.four):
                return self._race(o, parent or o.sides, self.race, chance)
            return float(self.board_wp([o])[0])
        nxt = o if self.replace is None else self.replace(o, parent or o.sides)
        if nxt is None:  # a replacement that is a real choice: the model
            return float(self.board_wp([o])[0])
        key = (board_key(nxt.sides, nxt.field), depth)
        if key not in self.known:
            self.known[key] = self._turn(nxt.sides, nxt.field, depth, chance, ext)
        return self.known[key]

    def _turn(
        self, sides: Mapping, fld: Any, depth: int, chance: float = 1.0, ext: int = 0
    ) -> float:
        """p1's chance at a turn's start: the looking side's best play against
        the other's likely plays. Every pair is resolved and its boards valued
        by the model in one batch; then the strongest few plays of each side
        have their boards looked at further (`_child`)."""
        self.looked += 1
        mine = list(self.choices(sides, "p1"))
        theirs = list(self.choices(sides, "p2"))
        if not mine or not theirs:
            return float(self.board_wp([_Board(sides, fld)])[0])
        kept = self._pairs(sides, fld, mine, theirs)
        if kept is None:  # the time is up: the model
            return float(self.board_wp([_Board(sides, fld)])[0])
        need = [o for k in kept for o, _ in kept[k] if _end(o, self.four) is None]
        got = dict(zip(map(id, need), self.board_wp(need))) if need else {}

        def now(o) -> float:
            done = _end(o, self.four)
            return done if done is not None else float(got[id(o)])

        v = {k: sum(p * now(o) for o, p in kept[k]) for k in kept}
        further = depth > 1 or any(
            self._waits(k) and _still(o, sides) for k in kept for o, _ in kept[k]
        )
        if further and not (self.stop is not None and self.stop()):
            ones = sorted(mine, key=lambda a: -sum(v[(a, b)] for b in theirs))
            twos = sorted(theirs, key=lambda b: sum(v[(a, b)] for a in mine))
            mine, theirs = ones[: self.keep], twos[: self.keep]
            for a in mine:
                for b in theirs:
                    if self.stop is not None and self.stop():
                        break
                    waits = self._waits((a, b))
                    v[(a, b)] = sum(
                        p * self._child(o, p, now(o), sides, depth, chance, ext, waits)
                        for o, p in kept[(a, b)]
                    )
        return self._play(mine, theirs, v)

    def _waits(self, pair) -> bool:
        """The looking side only protected this turn (`_child`)."""
        mine = pair[0] if self.me == "p1" else pair[1]
        return bool(mine) and all(getattr(x, "move", x) in WAITS for x in mine)

    def _child(self, o, p, model, sides, depth, chance, ext, waits=False) -> float:
        """A board after a looked-at turn: looked at one turn shallower; where
        the looking side only protected and no hit points changed, at the same
        depth, so that putting things off does not use up the look-ahead (while
        its chance stays over `FLOOR`, for at most `EXTRA` such turns). Where
        the looking stops: the race played out (`_race`, with each side's
        strongest attack), else the model's value (`model`)."""
        if _end(o, self.four) is not None:
            return model
        if waits and _still(o, sides) and ext < EXTRA and chance * p >= FLOOR:
            return self.value(o, depth, sides, chance * p, ext + 1)
        if depth > 1:
            return self.value(o, depth - 1, sides, chance * p, ext)
        if self.race and endgame(o.sides, self.four):
            return self._race(o, sides, self.race, chance * p)
        return model

    # -- the race at the end ---------------------------------------------------

    def _strongest(self, kept: Mapping, sides: Mapping) -> dict[str, Joint]:
        """Each side's play that takes the most hit points off the other side
        on average over the other's plays (a play that only protects, last)."""
        mine = list(dict.fromkeys(a for a, _ in kept))
        theirs = list(dict.fromkeys(b for _, b in kept))

        def taken(q: str, pair) -> float:
            return sum(p * _drop(o.sides[q], sides[q]) for o, p in kept[pair])

        def rank(x, worth: float):
            return (not all(getattr(y, "move", y) in WAITS for y in x), worth)

        a = max(mine, key=lambda a: rank(a, sum(taken("p2", (a, b)) for b in theirs)))
        b = max(theirs, key=lambda b: rank(b, sum(taken("p1", (a2, b)) for a2 in mine)))
        return {"p1": a, "p2": b}

    def _race(self, o, parent: Mapping, turns: int, chance: float) -> float:
        """p1's chance from a board, each side playing its strongest attack
        turn after turn (`_strong`: chosen once for each pair of Pokemon on
        the field) until a side is out, for at most `turns` turns. The two
        likeliest boards each turn are followed while their chance stays over
        `FLOOR`; otherwise, and at the end, the model."""
        done = _end(o, self.four)
        if done is not None:
            return done
        if turns <= 0 or chance < FLOOR or (self.stop is not None and self.stop()):
            return float(self.board_wp([o])[0])
        nxt = o if self.replace is None else self.replace(o, parent)
        if nxt is None:
            return float(self.board_wp([o])[0])
        acts = self._strong(nxt.sides, nxt.field)
        if not acts:
            return float(self.board_wp([o])[0])
        key = board_key(nxt.sides, nxt.field)
        if key not in self.known_race:
            self.known_race[key] = 0.5  # a board met again on the way: even
            outs = self.resolver.resolve(
                copy.deepcopy(dict(nxt.sides)), copy.deepcopy(nxt.field), dict(acts)
            )
            self.known_race[key] = sum(
                p * self._race(c, nxt.sides, turns - 1, chance * p)
                for c, p in likeliest(outs, self.mass, self.race_branches)
            )
        return self.known_race[key]

    def _strong(self, sides: Mapping, fld: Any) -> dict[str, Joint]:
        """Each side's strongest attack with these Pokemon on the field (found
        once, on the first such board): from `strongest` (the damage alone)
        when given, else from every pair of plays resolved (the look-ahead run
        of 27 Nov: 49 of a turn's 61 seconds on one board)."""
        field_ = tuple(
            tuple(
                i
                for i, m in enumerate(sides[q])
                if m.get("active") and not m.get("fainted")
            )
            for q in ("p1", "p2")
        )
        if field_ not in self.strong_for and self.strongest is not None:
            got = dict(self.strongest(sides, fld))
            if got.get("p1") and got.get("p2"):
                self.strong_for[field_] = got
            else:
                return {}
        if field_ not in self.strong_for:
            kept = self._pairs(sides, fld)
            if not kept:  # the time is up, or no plays
                return {}
            self.strong_for[field_] = self._strongest(kept, sides)
        return self.strong_for[field_]

    def _pairs(self, sides: Mapping, fld: Any, mine=None, theirs=None) -> dict | None:
        """Every pair of plays resolved, its likeliest boards kept; None if
        the time runs out on the way."""
        mine = list(self.choices(sides, "p1")) if mine is None else mine
        theirs = list(self.choices(sides, "p2")) if theirs is None else theirs
        kept = {}
        for a in mine:
            for b in theirs:
                if self._over():
                    return None
                outs = self.resolver.resolve(
                    copy.deepcopy(dict(sides)), copy.deepcopy(fld), {"p1": a, "p2": b}
                )
                kept[(a, b)] = likeliest(outs, self.mass, self.most)
        return kept

    def _over(self) -> bool:
        return self.stop is not None and bool(self.stop())

    def _play(self, ones: Sequence, twos: Sequence, v: Mapping) -> float:
        """p1's chance when the side looking (`me`) takes its best play against
        the other's plays weighed by their worth to the other (against the
        looking side's plays taken evenly)."""
        if self.me == "p1":
            worth = [1.0 - sum(v[(a, b)] for a in ones) / len(ones) for b in twos]
            q = quantal(worth, self.strength)
            return max(sum(p * v[(a, b)] for b, p in zip(twos, q)) for a in ones)
        worth = [sum(v[(a, b)] for b in twos) / len(twos) for a in ones]
        q = quantal(worth, self.strength)
        return min(sum(p * v[(a, b)] for a, p in zip(ones, q)) for b in twos)


FLOOR = 0.02  # a board reached with less chance is not looked at past `depth`
EXTRA = 2  # turns of only protecting, looked at past `depth`
# the plays that only protect the user (Week 19: no credit for putting off)
WAITS = frozenset(
    {"protect", "detect", "spikyshield", "kingsshield", "banefulbunker"}
    | {"silktrap", "burningbulwark", "obstruct", "maxguard"}
)


def _end(o, four) -> float | None:
    if getattr(o, "winner", None) is not None:
        return float(o.winner == "p1")
    return ended(o.sides, four)


def delay_last(ranked: list, valued: int | None = None) -> list:
    """No credit for delay (the PO, 26 Nov): a play that only protects does
    not top the ranking over another play valued within a point of it (the
    shortcuts' near-tie rule, `wpa.shortcuts.prefer_over_last`)."""
    from wpa.shortcuts import prefer_over_last

    waits = {
        j
        for j, _v, _p in ranked
        if j and all(getattr(x, "move", x) in WAITS for x in j)
    }
    return prefer_over_last(ranked, waits, valued=valued)


def _drop(side: Sequence[Mapping], before: Sequence[Mapping]) -> float:
    """Hit points a side lost (a fainted Pokemon has none left)."""

    def hp(m: Mapping) -> float:
        return 0.0 if m.get("fainted") else float(m.get("hp_fraction", 0.0))

    return sum(max(0.0, hp(y) - hp(x)) for x, y in zip(side, before))


def _still(o, sides: Mapping) -> bool:
    """No hit points changed on either side (nor a Pokemon fainted)."""
    for r in ("p1", "p2"):
        for x, y in zip(o.sides[r], sides[r]):
            if bool(x.get("fainted")) != bool(y.get("fainted")):
                return False
            if round(x.get("hp_fraction", 0), 2) != round(y.get("hp_fraction", 0), 2):
                return False
    return True


def forced_replacement(resolver, four: Mapping[str, set[int] | None]):
    """`Ahead`'s `replace`: after a turn, each place emptied by a faint is
    filled when the side has no choice to make (no more Pokemon left to bring
    in than places to fill), as Showdown would. A side with a real choice of
    who comes in leaves the board to the model (None)."""
    from wpa.choices import Action

    def replace(o, parent: Mapping):
        acts: dict[str, tuple] = {}
        for q in ("p1", "p2"):
            side, before = o.sides[q], parent[q]
            empty = [
                i
                for i, m in enumerate(side)
                if m.get("fainted") and i < len(before) and before[i].get("active")
            ]
            mine = four.get(q)
            bench = [
                j
                for j, m in enumerate(side)
                if not m.get("fainted")
                and not m.get("active")
                and (
                    mine is None
                    and m.get("hp_fraction", 0) > 0
                    or mine is not None
                    and j in mine
                )
            ]
            if empty and len(bench) > len(empty):
                return None
            acts[q] = tuple(
                Action(i, "switch", switch_to=j) for i, j in zip(empty, bench)
            )
        if not any(acts.values()):
            return o
        outs = resolver.replace(
            copy.deepcopy(dict(o.sides)), copy.deepcopy(o.field), acts
        )
        return outs[0] if outs else o

    return replace


class _Board:
    """A board at a turn's start in the shape the model takes."""

    def __init__(self, sides: Mapping, fld: Any) -> None:
        self.sides, self.field, self.prob, self.winner = sides, fld, 1.0, None
