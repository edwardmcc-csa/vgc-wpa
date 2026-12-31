"""A choice's expected win probability (Week 9 Task 4) and each turn's swing
split three ways (Task 5, the plan's M5 part 1), as DEFINITIONS rev 8 §3 and §4
set out. From the analysed player's side:

- your decision = E[WP | your choice] - WP(before);
- their decision = E[WP | your choice, their choice] - E[WP | your choice];
- the dice = WP(after) - E[WP | your choice, their choice];

and beside them, never alone, cost against the best and against the average of
the choices compared.

E[WP | ...] averages v4's win probability of every board the turn can end on:
the opponent's replies weighted by the opponent choice model (`wpa.policy`,
Task 3: the likeliest taken exactly, the rest of the chance estimated from
replies drawn in proportion to it, so none is dropped), and every roll,
critical hit, miss and Speed tie weighted by the resolver (`wpa.resolver`,
Task 2). A choice the log does not show (a Pokemon that could not move or fell
first, a hidden target) is averaged with the same model. Each Pokemon's spread is
its most likely one at the decision (`wpa.spreads`), not a mixture: what that
misses lands in the dice (the Week 9 report says how often).

The core (`decompose`, `mixture`, `trim`, `taken_mixture`, `TurnValues`) is
kept apart from the model and the logs so that the plan's M5 tests can run on a
stand-in. `python -m wpa.attribution` runs it on a fixed sample of validation
sets and `--report` summarises the results. The test split is never read.
"""

from __future__ import annotations

import copy
import dataclasses
import json
import os
import time
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from wpa.choices import Action, joint_routes

Joint = tuple[Action, ...]
Mix = list[tuple[Joint, float]]
REPLAY = "https://replay.pokemonshowdown.com/"
FORMAT_NAMES = {
    "regma": "Reg M-A",
    "regmb": "Reg M-B",
    "regmc": "Reg M-C",
    "regmd": "Reg M-D",
}


# --------------------------------------------------------------------------
# The split (DEFINITIONS §3, §4)
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Split:
    before: float
    after: float
    yours: float
    theirs: float
    dice: float
    vs_best: float | None = None
    vs_average: float | None = None
    kept: float = 1.0
    # DEFINITIONS revision 10: `yours` (revision 8's "your decision") is your
    # choice against the typical choice plus the position
    choice: float | None = None
    position: float | None = None

    @property
    def swing(self) -> float:
        return self.after - self.before

    def conserved(self, tol: float = 1e-3) -> bool:
        ok = abs(self.yours + self.theirs + self.dice - self.swing) <= tol
        if self.choice is not None and self.position is not None:
            four = self.choice + self.position + self.theirs + self.dice
            ok = ok and abs(four - self.swing) <= tol
        return ok


def expected(value: Callable[[Joint, Joint], float], ours: Mix, theirs: Mix) -> float:
    """The chance-weighted average of `value(our choice, their choice)`."""
    num = den = 0.0
    for o, p in ours:
        for t, q in theirs:
            w = p * q
            if w > 0:
                num += w * value(o, t)
                den += w
    return num / den


def decompose(
    value: Callable[[Joint, Joint], float],
    before: float,
    after: float,
    ours: Mix,
    theirs: Mix,
    likely: Mix,
    alternatives: Sequence[Mix] | None = None,
    kept: float = 1.0,
    typical: Mix | None = None,
    average: Sequence[Mix] | None = None,
) -> Split:
    """`value(ours, theirs)`: E[WP | both choices], from the analysed side.
    `ours`, `theirs`: the choices taken (a mixture where the log does not show
    one). `likely`: the opponent's likely replies. `alternatives`: our choices
    to compare with, for cost against the best and the (unweighted) average.
    `typical`: what players typically choose here (DEFINITIONS §3, revision
    10); with it, your decision splits into your choice and the position."""
    e_yours = expected(value, ours, likely)
    e_both = expected(value, ours, theirs)
    vs_best = vs_average = None
    if alternatives:
        es = [expected(value, alt, likely) for alt in alternatives]
        vs_best = e_yours - max(max(es), e_yours)
        if average:  # the usual choices only (revision 13), as before it
            es = [expected(value, alt, likely) for alt in average]
        vs_average = e_yours - float(np.mean(es))
    choice = position = None
    if typical:
        e_typ = expected(value, typical, likely)
        same = len(typical) == 1 and len(ours) == 1 and typical[0][0] == ours[0][0]
        choice = 0.0 if same else e_yours - e_typ
        position = (e_yours - before) - choice
    return Split(
        before,
        after,
        e_yours - before,
        e_both - e_yours,
        after - e_both,
        vs_best,
        vs_average,
        kept,
        choice,
        position,
    )


def best_choice(
    value: Callable[[Joint, Joint], float],
    alternatives: Sequence[Mix],
    likely: Mix,
    e_yours: float,
    tol: float = 1e-9,
) -> Joint | None:
    """The best of `alternatives` against `likely` (the best of DEFINITIONS §4),
    when it is worth more than your choice (`e_yours`, E[WP | your choice]);
    None when yours is the best, or when the best is not one joint choice."""
    if not alternatives:
        return None
    es = [expected(value, alt, likely) for alt in alternatives]
    i = int(np.argmax(es))
    if es[i] <= e_yours + tol or len(alternatives[i]) != 1:
        return None
    return alternatives[i][0][0]


def best_of_usual(
    value: Callable[[Joint, Joint], float],
    alternatives: Sequence[Mix],
    usual: set,
    likely: Mix,
    e_yours: float,
) -> float:
    """Cost against the best of the choices players usually make only (the
    comparison before revision 13), from the same values: what revision 13
    adds is the record's `vs_best` minus this."""
    es = [expected(value, alt, likely) for alt in alternatives if alt[0][0] in usual]
    return e_yours - max([e_yours, *es])


def joint_json(j: Joint) -> list[dict]:
    """A joint choice as the records keep it."""
    return [asdict(a) for a in j]


def joint_from_json(data: Sequence[Mapping]) -> Joint:
    """A joint choice back from the records."""
    out = []
    for d in data:
        t = d.get("target")
        out.append(Action(**{**d, "target": tuple(t) if t is not None else None}))
    return tuple(out)


# --------------------------------------------------------------------------
# Choices and their chances
# --------------------------------------------------------------------------


def mixture(per_mon: Mapping[int, Sequence[tuple[Action, float]]]) -> Mix:
    """One side's joint choices from each Pokemon's chances, taken as
    independent; pairs the game forbids (two switches to one Pokemon, two Mega
    Evolutions) dropped and the rest scaled back to 1. A switch followed by a
    pivot may instead return the Pokemon that left; its source weight is kept."""
    per = {k: list(v) for k, v in per_mon.items() if v}
    if not per:
        return [((), 1.0)]
    keys = sorted(per)
    chance = {k: dict(per[k]) for k in keys}
    out: dict[Joint, float] = {}
    for combo, source in joint_routes({k: [a for a, _ in per[k]] for k in keys}):
        q = 1.0
        for k, a in zip(keys, source):
            q *= chance[k][a]
        if q > 0:
            out[combo] = out.get(combo, 0.0) + q
    s = sum(out.values())
    return [(c, q / s) for c, q in out.items()] if s > 0 else []


def trim(mix: Mix, keep: float = 0.95, most: int | None = None) -> tuple[Mix, float]:
    """The likeliest joint choices until `keep` of the chance is covered (and
    at most `most`), scaled back to 1, with the share kept."""
    out: Mix = []
    s = 0.0
    for j, p in sorted(mix, key=lambda x: -x[1]):
        if s >= keep - 1e-12 or (most is not None and len(out) >= most):
            break
        out.append((j, p))
        s += p
    return [(j, p / s) for j, p in out], s


# DEFINITIONS §4, revision 13: how many of the choice model's likeliest choices
# count as the ones players usually make (a best choice outside them is "a play
# players rarely make")
USUAL = 10


def choices_to_compare(full: Mix, most: int | None) -> tuple[list[Mix], set]:
    """The choices your choice is compared with for cost vs. best (DEFINITIONS
    §4): every joint choice the rules allow when `most` is None (revision 13),
    likeliest first; the `most` likeliest otherwise (the old way, for a
    comparison run); none for 0. Also the `USUAL` likeliest, the ones players
    usually make. The choice model only orders them: it never drops one."""
    order = [j for j, _ in sorted(full, key=lambda x: -x[1])]
    usual = set(order[:USUAL])
    if most is not None:
        order = order[:most]
    return [[(j, 1.0)] for j in order], usual


# the first pass (Week 15): every choice against this many of the opponent's
# likeliest replies; this many of its best go on, beside the usual ones
SCREEN = 3
FINALISTS = 12


def finalists(
    value: Callable[[Joint, Joint], float],
    alternatives: list[Mix],
    usual: set,
    replies: Mix,
    screen: int = SCREEN,
    keep: int = FINALISTS,
) -> list[Mix]:
    """The choices valued in full against every likely reply, of `alternatives`
    (every choice the rules allow, revision 13). A first pass values each
    against the `screen` likeliest replies; its `keep` best go on, with the
    choices players usually make (`usual`) and any mixture (your own choice,
    where the log hides part of it). With few choices, all go on. The choice
    model orders the search but never drops a choice for being unusual: a choice
    is dropped only for being worth less in the first pass."""
    if len(alternatives) <= len(usual) + keep:
        return list(alternatives)
    top = sorted(replies, key=lambda x: -x[1])[:screen]
    total = sum(q for _, q in top) or 1.0
    top = [(y, q / total) for y, q in top]
    first = [expected(value, alt, top) for alt in alternatives]
    best = set(sorted(range(len(alternatives)), key=lambda i: -first[i])[:keep])
    return [
        alt
        for i, alt in enumerate(alternatives)
        if i in best or len(alt) != 1 or alt[0][0] in usual
    ]


def likely(full: Mix, top: int, draws: int, seed: str) -> tuple[Mix, float]:
    """The opponent's replies for E[WP | your choice]: the `top` likeliest with
    their own chances, and the rest of the chance shared by `draws` replies
    drawn from the rest in proportion to theirs (the same draws for the same
    `seed`). Nothing is dropped; the drawn part is an estimate with no lean.
    Returns the mixture and the share taken exactly. With no draws: the top,
    scaled back to 1, as `trim`."""
    import hashlib

    order = sorted(full, key=lambda x: -x[1])
    head, rest = order[:top], order[top:]
    exact = sum(p for _, p in head)
    if not rest or draws <= 0 or exact >= 1 - 1e-12:
        return [(j, p / exact) for j, p in head], exact
    rng = np.random.default_rng(int(hashlib.sha256(seed.encode()).hexdigest()[:16], 16))
    ps = np.array([p for _, p in rest], dtype=float)
    picks = rng.choice(len(rest), size=draws, p=ps / ps.sum())
    share = (1.0 - exact) / draws
    return list(head) + [(rest[i][0], share) for i in picks], exact


def expand_pivots(
    opts: Mapping[int, Sequence[Action]], chances: Mapping[int, Sequence[float]]
) -> tuple[dict, dict]:
    """Each switching move spread over the bench: the Pokemon it brings in is
    part of the choice (Week 10), weighted by the opponent model's chances for
    switching to each Pokemon. With nothing on the bench it stays as it is."""
    from dataclasses import replace

    from wpa.choices import PIVOT_MOVES

    o2: dict = {}
    c2: dict = {}
    for i, o in opts.items():
        ch = list(chances[i])
        sw = {a.switch_to: p for a, p in zip(o, ch) if a.kind == "switch"}
        total = sum(sw.values())
        no, nc = [], []
        for a, p in zip(o, ch):
            if a.kind == "move" and a.move in PIVOT_MOVES and sw:
                for j, q in sw.items():
                    no.append(replace(a, switch_to=j))
                    nc.append(p * (q / total if total > 0 else 1 / len(sw)))
            else:
                no.append(a)
                nc.append(p)
        o2[i], c2[i] = no, nc
    return o2, c2


def brought_four(brought: Mapping[str, set[int]]) -> dict[str, set[int] | None]:
    """Each side's four, where the log shows all four come out; else None (any
    Pokemon not seen could have been brought)."""
    from wpa.decisions import BRING

    return {r: (set(b) if len(b) >= BRING else None) for r, b in brought.items()}


def only_brought(
    opts: Mapping[int, Sequence[Action]],
    chances: Mapping[int, Sequence[float]],
    allowed: set[int] | None,
) -> tuple[dict, dict]:
    """A player's own options: no switch (or switching move) to a Pokemon they
    did not bring, the chances of the rest scaled back to 1. The opponent model
    offers such switches, as the opponent cannot tell; the player can."""
    if allowed is None:
        return dict(opts), dict(chances)
    o2, c2 = {}, {}
    for i, acts in opts.items():
        keep = [
            (a, p)
            for a, p in zip(acts, chances[i])
            if a.switch_to is None or a.switch_to in allowed
        ]
        tot = sum(p for _, p in keep)
        o2[i] = [a for a, _ in keep]
        c2[i] = [p / tot if tot > 0 else 1 / len(keep) for _, p in keep]
    return o2, c2


def taken_mixture(
    taken: Mapping[int, Action | str],
    hidden: set[int],
    opts: Mapping[int, Sequence[Action]],
    chances: Mapping[int, Sequence[float]],
    priority: Mapping[str, int] | None = None,
    megas: Collection[int] = (),
) -> Mix:
    """The choice a side took: what the log shows, and where it shows nothing
    (or a move but not its target) the model's chances over the options.

    With `priority` (each move's priority), only over the choices the log allows
    (Week 11): a switch or a Mega Evolution always shows, before any move, so a
    hidden choice is neither; a Pokemon knocked out before moving ("fainted")
    chose no move with raised priority, which would have gone first. A
    Pokemon in `megas` Mega Evolved (the log shows it): a Mega move."""
    per: dict[int, list[tuple[Action, float]]] = {}
    for idx, o in opts.items():
        a = taken.get(idx)
        pairs = list(zip(o, chances[idx]))
        if isinstance(a, Action) and idx in hidden:
            same = [(x, p) for x, p in pairs if x.kind == a.kind and x.move == a.move]
            pairs = same or pairs
        elif isinstance(a, Action):
            pairs = [(a, 1.0)]
        elif priority is not None:
            allowed = [
                (x, p)
                for x, p in pairs
                if x.kind == "move"
                and x.mega == (idx in megas)
                and not (a == "fainted" and priority.get(x.move, 0) > 0)
            ]
            pairs = allowed or pairs
        s = sum(p for _, p in pairs)
        per[idx] = [(x, p / s) for x, p in pairs] if s > 0 else []
    out = mixture(per)
    if not out:
        # the hidden choices cannot go with the shown ones (a hidden switch to
        # the Pokemon a partner switched to): the shown choices alone
        shown = {
            k: v
            for k, v in per.items()
            if isinstance(taken.get(k), Action) and k not in hidden
        }
        out = mixture(shown)
    return out


# --------------------------------------------------------------------------
# The opponent model's sharpness (PO decision, 6 Nov)
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class SharpSample:
    """One decision point for fitting the sharpness: WP(before) from the analysed
    side, and each of the opponent's replies with its chance at sharpness 1 and
    E[WP | the choice taken, that reply]."""

    before: float
    chances: list[float]
    values: list[float]


def mean_yours(samples: Sequence[SharpSample], b: float) -> float:
    """ "Your decision" on average when the opponent model has sharpness `b`
    (each reply's chance to the power `b`, scaled back to 1)."""
    out = 0.0
    for x in samples:
        p = np.asarray(x.chances, dtype=float)
        logq = b * np.log(np.clip(p, 1e-300, None))
        q = np.exp(logq - logq.max())
        out += float((q * np.asarray(x.values)).sum() / q.sum()) - x.before
    return out / len(samples)


def fit_sharpness(
    samples: Sequence[SharpSample], lo: float = 0.25, hi: float = 16.0
) -> tuple[float, list[tuple[float, float]]]:
    """The sharpness at which "your decision" averages zero (DEFINITIONS §3), or
    the closest to it in [lo, hi]; with the curve (sharpness, average)."""
    grid = list(np.exp(np.linspace(np.log(lo), np.log(hi), 49)))
    curve = [(float(b), mean_yours(samples, b)) for b in grid]
    for (b0, m0), (b1, m1) in zip(curve, curve[1:]):
        if m0 == 0:
            return b0, curve
        if (m0 > 0) != (m1 > 0):
            for _ in range(60):  # bisection on the log scale
                mid = float(np.sqrt(b0 * b1))
                mm = mean_yours(samples, mid)
                if (mm > 0) == (m0 > 0):
                    b0, m0 = mid, mm
                else:
                    b1 = mid
            return float(np.sqrt(b0 * b1)), curve
    return min(curve, key=lambda x: abs(x[1]))[0], curve


# --------------------------------------------------------------------------
# The stronger opponent model (Week 12 Task 3; DEFINITIONS §7 draft)
# --------------------------------------------------------------------------


def strengthen(mix: Mix, worth: Sequence[float], strength: float) -> Mix:
    """Each choice's chance also weighed by how good it is for the one choosing:
    chance x exp(strength x worth), scaled back to 1. `worth` is on the win
    probability scale (0 to 1). Strength 0 leaves the chances as they are."""
    if not strength or not mix:
        return list(mix)
    p = np.array([q for _, q in mix], dtype=float)
    w = np.asarray(worth, dtype=float)
    logq = np.log(np.clip(p, 1e-300, None)) + strength * (w - w.max())
    q = np.exp(logq - logq.max())
    q /= q.sum()
    return [(j, float(v)) for (j, _), v in zip(mix, q)]


def worth(
    value: Callable[[Joint, Joint], float], mine: Mix, theirs: Mix
) -> list[float]:
    """Each of `mine` against `theirs` (their chances): E[WP | it] for the one
    choosing (`value(mine, theirs)` from its side)."""
    return [expected(value, [(j, 1.0)], theirs) for j, _ in mine]


# a strength for both sides, or one per side (DEFINITIONS §7, revision 15)
Strength = float | Mapping[str, float]


def _side(strength: Strength, r: str) -> float:
    return float(strength[r] if isinstance(strength, Mapping) else strength)


def _none(strength: Strength) -> bool:
    if isinstance(strength, Mapping):
        return not any(strength.values())
    return not strength


def strengthened(
    value: Callable[[Joint, Joint], float], mine: Mix, theirs: Mix, strength: float
) -> Mix:
    """`mine` weighed by its worth against `theirs` (`strengthen`)."""
    if not strength:
        return list(mine)
    return strengthen(mine, worth(value, mine, theirs), strength)


def strong_mixes(tv, likely_: Mapping[str, Mix], strength: Strength) -> dict[str, Mix]:
    """Both sides' likely choices weighed by their worth, each against the
    other side's likely choices as the plain model gives them (one step of
    reasoning, so neither depends on the other's weighing). `tv`: p1's values,
    with `for_role` (TurnValues). `strength`: one for both sides, or each
    side's own (revision 15: by the player's rating)."""
    if _none(strength):
        return {r: list(m) for r, m in likely_.items()}
    return {
        r: strengthened(tv.for_role(r), likely_[r], likely_[o], _side(strength, r))
        for r, o in (("p1", "p2"), ("p2", "p1"))
    }


def strong_taken(
    tv, taken: Mapping[str, Mix], likely_: Mapping[str, Mix], strength: Strength
) -> dict[str, Mix]:
    """Each side's taken choice (`taken_mixture`) at a strength. Where the log
    hides part of it (a Pokemon knocked out before it moved), the hidden part
    is weighed by its worth as the likely choices are (`strong_mixes`), against
    the other side's plain likely choices. Averaged plainly, a player whose
    choice the log hides would be judged against a smarter typical choice than
    their own average. A choice the log shows whole stays as it is."""
    if _none(strength):
        return {r: list(m) for r, m in taken.items()}
    return {
        r: strengthened(tv.for_role(r), taken[r], likely_[o], _side(strength, r))
        if len(taken[r]) > 1
        else list(taken[r])
        for r, o in (("p1", "p2"), ("p2", "p1"))
    }


@dataclass(frozen=True)
class StrengthSample:
    """One choice a player made, for learning the strength: the likeliest of
    their choices (the candidates) with their chances from the plain model,
    each one's worth to them against the other side's likely choices, and which
    candidate they took (-1: none of them). And whose choice it was (p1 or
    p2; None in samples saved before 16 Nov), for the strength by rating."""

    chances: list[float]
    worth: list[float]
    taken: int
    role: str | None = None


def sample_row(s: StrengthSample) -> list:
    """How a sample is saved (one game's samples per line)."""
    return [s.chances, s.worth, s.taken, s.role]


def sample_from_row(row: Sequence) -> StrengthSample:
    """A saved sample; rows saved before 16 Nov have no role."""
    return StrengthSample(list(row[0]), list(row[1]), int(row[2]), *row[3:4])


def _in_fit(samples: Sequence[StrengthSample]) -> list[StrengthSample]:
    return [s for s in samples if 0 <= s.taken < len(s.chances)]


def mean_choice(samples: Sequence[StrengthSample], strength: float) -> float:
    """The choice made against the model's, on average: worth(taken) minus the
    worth the model expects, at `strength` (the candidates only)."""
    xs = _in_fit(samples)
    out = 0.0
    for s in xs:
        q = strengthen([((), p) for p in s.chances], s.worth, strength)
        out += s.worth[s.taken] - sum(qq * w for (_, qq), w in zip(q, s.worth))
    return out / len(xs) if xs else 0.0


def log_likelihood(samples: Sequence[StrengthSample], strength: float) -> float:
    """The log chance the model at `strength` gives the choices made, among the
    candidates."""
    out = 0.0
    for s in _in_fit(samples):
        q = strengthen([((), p) for p in s.chances], s.worth, strength)
        out += float(np.log(max(q[s.taken][1], 1e-300)))
    return out


def fit_strength(
    samples: Sequence[StrengthSample], hi: float = 400.0
) -> tuple[float, list[tuple[float, float]]]:
    """The strength that makes the choices made likeliest. Its likelihood's slope
    is the number of choices times `mean_choice`, which falls as the strength
    rises, so this is where the choice made averages zero against the model's:
    0 when it is already at or below zero. With the curve (strength, average)."""
    grid = [0.0] + list(np.exp(np.linspace(np.log(0.5), np.log(hi), 40)))
    curve = [(float(s), mean_choice(samples, s)) for s in grid]
    if curve[0][1] <= 0:
        return 0.0, curve
    lo_s, hi_s = 0.0, None
    for s, m in curve:
        if m <= 0:
            hi_s = s
            break
        lo_s = s
    if hi_s is None:
        return float(hi), curve
    for _ in range(60):
        mid = 0.5 * (lo_s + hi_s)
        if mean_choice(samples, mid) > 0:
            lo_s = mid
        else:
            hi_s = mid
    return 0.5 * (lo_s + hi_s), curve


# --------------------------------------------------------------------------
# The strength by the rating of the player choosing (PO, 16 Nov 2026: "If the
# opponents ELO is known, we should scale up/down accordingly"). Measured
# first; DEFINITIONS §7 changes only with the PO's approval.
# --------------------------------------------------------------------------

CENTER = 1200  # the line's rating at its intercept (about the ladder's median)


def _arrays(samples: Sequence[StrengthSample]):
    """The samples in the fit as arrays: log chances and worth (padded rows get
    no chance), and the candidate taken."""
    xs = _in_fit(samples)
    k = max((len(s.chances) for s in xs), default=1)
    L = np.full((len(xs), k), -np.inf)
    W = np.zeros((len(xs), k))
    for i, s in enumerate(xs):
        n = len(s.chances)
        L[i, :n] = np.log(np.clip(np.asarray(s.chances, float), 1e-300, None))
        W[i, :n] = s.worth
    T = np.array([s.taken for s in xs], dtype=int)
    return L, W, T


def _loglik(L, W, T, strength) -> float:
    """The log chance of the choices made, each at its own strength."""
    z = L + np.asarray(strength, float).reshape(-1, 1) * W
    zmax = z.max(axis=1, keepdims=True)
    lse = zmax[:, 0] + np.log(np.exp(z - zmax).sum(axis=1))
    return float((z[np.arange(len(T)), T] - lse).sum())


def _fit_one(L, W, T, hi: float = 400.0) -> float:
    """`fit_strength` on arrays: where the choice made averages zero against
    the model's (the likelihood's peak), by bisection."""
    if not len(T):
        return 0.0

    def slope(st: float) -> float:
        z = L + st * W
        q = np.exp(z - z.max(axis=1, keepdims=True))
        q /= q.sum(axis=1, keepdims=True)
        return float((W[np.arange(len(T)), T] - (q * W).sum(axis=1)).mean())

    if slope(0.0) <= 0:
        return 0.0
    lo, top = 0.0, hi
    if slope(top) > 0:
        return float(top)
    for _ in range(60):
        mid = 0.5 * (lo + top)
        lo, top = (mid, top) if slope(mid) > 0 else (lo, mid)
    return 0.5 * (lo + top)


def fit_strength_by_band(
    samples: Sequence[StrengthSample], ratings: Sequence[int | None]
) -> dict[str, tuple[float, int]]:
    """The strength fitted on each rating band's choices: {band: (strength,
    choices in the fit)}. `ratings`: the rating of the player making each
    choice (None: not shown)."""
    from wpa.ratings import band

    by: dict[str, list[StrengthSample]] = {}
    for s, r in zip(samples, ratings):
        by.setdefault(band(r), []).append(s)
    out = {}
    for b, xs in by.items():
        L, W, T = _arrays(xs)
        out[b] = (_fit_one(L, W, T), len(T))
    return out


def fit_strength_line(
    samples: Sequence[StrengthSample],
    ratings: Sequence[int | None],
    center: int = CENTER,
) -> tuple[float, float]:
    """strength = s0 + slope x (rating - center) / 100 (at least 0), by maximum
    likelihood on the choices whose player's rating is shown: (s0, slope)."""
    from scipy.optimize import minimize

    pairs = [(s, r) for s, r in zip(samples, ratings) if r is not None]
    xs = [s for s, _ in pairs]
    keep = [0 <= s.taken < len(s.chances) for s in xs]
    x = np.array([(r - center) / 100 for (_s, r), k in zip(pairs, keep) if k])
    L, W, T = _arrays(xs)
    if not len(T):
        return 0.0, 0.0

    def nll(v) -> float:
        return -_loglik(L, W, T, np.maximum(0.0, v[0] + v[1] * x))

    start = np.array([_fit_one(L, W, T), 0.0])
    res = minimize(nll, start, method="Nelder-Mead", options={"xatol": 1e-3})
    return float(res.x[0]), float(res.x[1])


def strength_by_rating_lines(
    samples: Sequence[StrengthSample],
    ratings: Sequence[int | None],
    games: Sequence[str],
    draws: int = 200,
    seed: int = 0,
) -> tuple[list[str], dict]:
    """The report's lines and the saved numbers: the strength per band with a
    95% range from resampling games, and the line."""
    from wpa.ratings import band, ordered_bands

    by = fit_strength_by_band(samples, ratings)
    rng = np.random.default_rng(seed)
    g = np.asarray(games)
    out: dict = {"by_band": {}, "center": CENTER}
    lines = ["  by the rating of the player choosing (95% range, resampling games):"]
    for b in ordered_bands(by):
        idx = [i for i, r in enumerate(ratings) if band(r) == b]
        ug = np.unique(g[idx])
        per = {u: [i for i in idx if g[i] == u] for u in ug}
        boots = []
        for _ in range(draws):
            pick = [i for u in rng.choice(ug, len(ug)) for i in per[u]]
            boots.append(_fit_one(*_arrays([samples[i] for i in pick])))
        lo, hi = np.percentile(boots, [2.5, 97.5]) if boots else (0.0, 0.0)
        s_b, n = by[b]
        out["by_band"][b] = {
            "strength": s_b,
            "range": [float(lo), float(hi)],
            "choices": n,
            "games": int(len(ug)),
        }
        lines.append(
            f"    {b}: {len(ug)} games, {n} choices; strength {s_b:.1f} "
            f"[{lo:.1f}, {hi:.1f}]"
        )
    s0, slope = fit_strength_line(samples, ratings)
    out["line"] = {"s0": s0, "slope_per_100": slope}
    lines.append(
        f"  as a line: {s0:.1f} at {CENTER}, {slope:+.2f} for each 100 rating points"
    )
    return lines, out


def sample_by_rating(
    logs: Path, splits: Mapping[str, str], fmt: str, per_band: int, split: str = "train"
) -> dict[str, list[tuple[str, str]]]:
    """Up to `per_band` games of each rating band (the game's rating, its two
    players' average), whole sets in a fixed order (a hash of the set id), so
    the higher bands are filled although most games are below them. Games
    whose log does not show both ratings are left out. Never the test split."""
    if split == "test":
        raise ValueError("the test split is never read here")
    import hashlib

    from wpa.features import unit_of
    from wpa.formats import format_of
    from wpa.policy_data import _iter_logs
    from wpa.ratings import BANDS, band, game_rating, ratings_from_log

    units: dict[str, list] = {}
    for tag, log in _iter_logs(logs):
        if splits.get(tag) != split:
            continue  # the test split is never read
        try:
            if format_of(tag) != fmt:
                continue
        except Exception:
            continue
        rating = game_rating(ratings_from_log(log))
        if rating is None:
            continue
        unit, n = unit_of(tag, log)
        units.setdefault(unit, []).append((n, tag, log, rating))
    out: dict[str, list[tuple[str, str]]] = {name: [] for _lo, _hi, name in BANDS}
    order = sorted(
        units,
        key=lambda u: hashlib.sha256(f"wpa-strength-rating:{u}".encode()).hexdigest(),
    )
    for u in order:
        games = sorted(units[u])
        b = band(games[0][3])
        if len(out[b]) < per_band:
            out[b] += [(tag, log) for _n, tag, log, _r in games]
    return out


def strength_value(a, s: str | None = None) -> float:
    """The opponent model's strength the run asks for: `--strength` as a number,
    or "fitted" for the one learned on training games (strength.json beside the
    policy). The command line's default is "fitted" (DEFINITIONS revision 11);
    options built in code without it get 0, revision 10's model."""
    s = str(s if s is not None else getattr(a, "strength", "0") or "0")
    if s == "fitted":
        path = Path(a.policy).with_name("strength.json")
        if not path.exists():
            raise SystemExit(
                f"No fitted strength yet ({path}): learn it first with "
                "python -m wpa.attribution --fit-strength (Runbook Section 23)"
            )
        return float(json.loads(path.read_text(encoding="utf-8"))["strength"])
    return float(s)


def measure_values(a) -> tuple[float, ...]:
    """The strengths `--measure-strengths` names (numbers, or "fitted")."""
    return tuple(
        strength_value(a, str(s)) for s in getattr(a, "measure_strengths", None) or ()
    )


# --------------------------------------------------------------------------
# One turn's values: the resolver and a win-probability function
# --------------------------------------------------------------------------


# Week 18: boards valued by the model in one go (it is far quicker on a large
# batch than on many small ones; between parts the clock can be looked at)
BOARDS_AT_ONCE = 256


class TurnValues:
    """E[WP | p1's choice, p2's choice] from p1's side at one turn: every board
    the resolver gives, valued by `board_wp` (a list of outcomes in, p1's win
    probabilities out). Resolves are kept, so each pair is resolved once."""

    def __init__(self, resolver, sides: Mapping, fld, board_wp) -> None:
        self.resolver = resolver
        self.sides = sides
        self.fld = fld
        self.board_wp = board_wp
        self.outcomes: dict[tuple[Joint, Joint], list] = {}
        self._value: dict[tuple[Joint, Joint], float] = {}

    def prepare(
        self,
        pairs: Sequence[tuple[Joint, Joint]],
        stop: Callable[[], bool] | None = None,
    ) -> bool:
        """Resolve every pair not yet resolved and value all their boards in one
        batch (the model is far quicker on one large batch than many small).
        `stop` (within a time, Week 17): looked at between pairs; once it says
        the time is up, the pairs resolved so far are valued and the rest left.
        True when every pair was valued. `stop.hard`, if it has one (Week 18):
        looked at inside each pair as it is resolved, since one pair can take
        many seconds; a pair cut short is left unvalued with the rest."""
        from wpa.resolver import Stopped

        todo = [k for k in dict.fromkeys(pairs) if k not in self._value]
        if not todo:
            return True
        got = {}
        whole = True
        hard = getattr(stop, "hard", None)
        more = {} if hard is None else {"stop": hard}
        for p1, p2 in todo:
            if got and stop is not None and stop():
                whole = False
                break
            try:
                got[(p1, p2)] = self.resolver.resolve(
                    copy.deepcopy(dict(self.sides)),
                    copy.deepcopy(self.fld),
                    {"p1": p1, "p2": p2},
                    **more,
                )
            except Stopped:
                whole = False
                break
        todo = [k for k in todo if k in got]
        empty = [k for k in todo if not got[k]]
        if empty:
            raise ValueError(f"the resolver gave no boards for {empty[0]}")
        # valued in parts of about BOARDS_AT_ONCE boards (Week 18): after a
        # long resolve, a thousand boards took seconds more; between parts the
        # hard stop is looked at, and pairs not yet valued are left
        part: list = []
        for n, k in enumerate(todo):
            part.append(k)
            if n + 1 < len(todo) and sum(len(got[x]) for x in part) < BOARDS_AT_ONCE:
                continue
            self._value_part(part, got)
            part = []
            if n + 1 < len(todo) and hard is not None and hard():
                return False
        return whole

    def stream(
        self,
        more: Callable[[int], Sequence[tuple[Joint, Joint]]],
        took: Callable[[Joint, Joint, float], None],
        stop: Callable[[], bool] | None = None,
    ) -> bool:
        """Pairs valued one after another (issue 123): `more(n)` names up to `n`
        further ones, and `took` is told each pair's value. On until `more` has none
        (True), or `stop` says that the time is up, looked at before each pair and
        inside it as `prepare` does (False)."""
        while asks := more(1):
            for p1, p2 in asks:
                if (p1, p2) not in self._value:
                    late = stop is not None and stop()
                    if late or not self.prepare([(p1, p2)], stop):
                        return False
                took(p1, p2, self._value[p1, p2])
        return True

    def _value_part(self, keys: Sequence[tuple[Joint, Joint]], got: Mapping) -> None:
        flat = [o for k in keys for o in got[k]]
        # a board where the game ended is worth its result; the rest, the model
        need = [o for o in flat if getattr(o, "winner", None) is None]
        rest = iter(np.asarray(self.board_wp(need), dtype=float) if need else ())
        wps = np.array(
            [
                next(rest)
                if getattr(o, "winner", None) is None
                else float(o.winner == "p1")
                for o in flat
            ],
            dtype=float,
        )
        i = 0
        for k in keys:
            outs = got[k]
            ps = np.array([o.prob for o in outs], dtype=float)
            w = wps[i : i + len(outs)]
            i += len(outs)
            self.outcomes[k] = outs
            self._value[k] = float((ps * w).sum() / ps.sum())

    def __call__(self, p1: Joint, p2: Joint) -> float:
        if (p1, p2) not in self._value:
            self.prepare([(p1, p2)])
        return self._value[(p1, p2)]

    def for_role(self, role: str) -> Callable[[Joint, Joint], float]:
        """The same values from `role`'s side: (its choice, the other's)."""
        if role == "p1":
            return self
        return lambda ours, theirs: 1.0 - self(theirs, ours)


class SwitchIns:
    """A forced switch in the shape `TurnValues` asks of a resolver: the board
    after both sides' Pokemon come in (`Resolver.replace`). A side that does not
    replace passes an empty choice."""

    def __init__(self, resolver) -> None:
        self.resolver = resolver

    def resolve(self, sides, fld, actions):
        return self.resolver.replace(sides, fld, actions)


class Leads:
    """Team preview's leads in the shape `TurnValues` asks of a resolver: the
    board at turn 1's start after both sides' leads come in (`Resolver.lead`)."""

    def __init__(self, resolver) -> None:
        self.resolver = resolver

    def resolve(self, sides, fld, actions):
        return self.resolver.lead(sides, fld, actions)


def lead_joint(pair: Sequence[int]) -> Joint:
    """A pair of leads as a joint choice."""
    i, j = sorted(pair)
    return (Action(0, "switch", switch_to=i), Action(1, "switch", switch_to=j))


def chains(
    records: Sequence[Mapping], results: Mapping[str, float], tol: float = 1e-3
) -> list[dict]:
    """DEFINITIONS §2 on each game (Week 10 Task 6): its decision points in
    order, from p1's side, chain (each WP(after) is the next WP(before), within
    `tol`) and add up (the swings sum to the result minus WP at the first point).
    `results`: p1's result per game (1, 0, or 0.5 for a tie)."""
    games: dict[str, list[Mapping]] = {}
    for r in records:
        if r.get("role") == "p1":
            games.setdefault(r["tag"], []).append(r)
    out = []
    for tag, rs in games.items():
        rs = sorted(rs, key=lambda r: r.get("point", 0))
        forfeit = any(r.get("skipped") == "forfeit or timer" for r in rs)
        scored = [
            r for r in rs if r.get("before") is not None and r.get("after") is not None
        ]
        first_break, link = None, 0.0
        for i in range(1, len(rs)):
            a, b = rs[i - 1].get("after"), rs[i].get("before")
            gap = abs(a - b) if a is not None and b is not None else float("inf")
            link = max(link, gap)
            if gap > tol and first_break is None:
                first_break = i
        if len(scored) < len(rs) and first_break is None:
            first_break = next(i for i, r in enumerate(rs) if r not in scored)
        total = sum(r["after"] - r["before"] for r in scored)
        start = scored[0]["before"] if scored else float("nan")
        gap = total - (results.get(tag, float("nan")) - start)
        out.append(
            {
                "tag": tag,
                "points": len(rs),
                "chained": first_break is None,
                "first_break": first_break,
                "worst_link": link,
                "gap": gap,
                "adds_up": first_break is None and abs(gap) <= tol,
                "forfeit": forfeit,
            }
        )
    return out


# --------------------------------------------------------------------------
# The model's win probability of a board after the turn
# --------------------------------------------------------------------------


def wp_models(models: Path | None, groups: str, model=None) -> dict:
    """Each format's win model (`wp_model`, or `model`); a format with none yet
    (Reg M-C until Week 15) is left out. With no models folder (the resolver
    check, where a constant stands in), every format."""
    from wpa.durations import FORMAT_MODS

    model = model or wp_model
    return {
        # None only where a constant stands in for the model (the check)
        f: model(models, f, groups)  # pyright: ignore[reportArgumentType]
        for f in FORMAT_MODS
        if models is None or (Path(models) / ("pooled" if f == "regmb" else f)).exists()
    }


def wp_model(models: Path, fmt: str, groups: str):
    """v4's prediction as the Week 8 test opening used it: Reg M-A's model
    (recalibrated if it was), Reg M-B the pooled model with its temperature; or
    the averaged model, when `wpa.ensemble finish` has made one."""
    from wpa.ensemble import load_averaged
    from wpa.evaluate import _temperature, apply_temperature, use_recalibration
    from wpa.features import columns
    from wpa.model import load

    which = "pooled" if fmt == "regmb" else fmt
    d = Path(models) / which
    cols = columns(groups) + (["z_format_regmb"] if which == "pooled" else [])
    # the averaged model (Week 10, DEFINITIONS §10.2 revision 9) when there is
    # one: it carries its own Reg M-B temperature
    avg = load_averaged(Path(models), which, groups, cols)
    if avg is not None:
        model, temp = avg, None
    else:
        model = load(d / f"{groups}.pkl", cols)
        recal = d / f"{groups}.recal.pkl"
        if recal.exists() and use_recalibration(fmt):
            model = load(recal, cols)
        temp = _temperature(d, groups) if fmt == "regmb" else None

    def predict(X: np.ndarray) -> np.ndarray:
        X = np.asarray(X, dtype=np.float32)
        if which == "pooled":
            X = np.hstack([X, np.ones((len(X), 1), dtype=np.float32)])
        p = model.predict(X)
        return apply_temperature(p, temp) if temp is not None else p

    return predict


def _board_key(
    p1: Sequence[Mapping], p2: Sequence[Mapping], fld, grid: float | None = None
) -> str:
    """A board's identity; with `grid`, hit points to the nearest cell of it."""

    def clean(side):
        out = []
        for m in side:
            d = {k: v for k, v in m.items() if not k.startswith("_")}
            if grid:
                d["hp_fraction"] = round(d["hp_fraction"] / grid)
            out.append(d)
        return out

    return json.dumps([clean(p1), clean(p2), fld.key()], sort_keys=True, default=str)


class BoardWP:
    """p1's win probability of a board the turn can end on: the decision's
    state with the new board and timers, at the next decision (after the turn
    if a Pokemon fell, else the next turn's start), from what was known at the
    decision (the turn's own end-of-turn observations left out).

    `same_point`: the board is valued as state `k` itself instead (a forced
    switch's boards, valued at the next turn's start they lead to).

    `budget` (Week 10 Task 7): at most this many boards valued at once. Over it,
    boards are grouped by hit points on a coarser grid (0.05, doubling) until
    the groups fit, and each group takes the value of its first board: nothing
    is dropped. The coarsest grid needed is kept in `grid`. Time per turn is
    almost all valuing boards (about 7 ms each in Week 9's run).

    `role` (Week 12 Task 5): the board is valued from that player's own row
    (`states`, `k` and `joined` are theirs), and given back as p1's chance.
    `public`: the row as that player saw it, the opponent's items the game has
    not shown left out (`features.blank_state`), for the model trained so."""

    def __init__(
        self,
        predict,
        states,
        k,
        joined,
        sheets,
        dex,
        table,
        groups,
        ctx,
        same_point: bool = False,
        budget: int | None = None,
        role: str = "p1",
        public: bool = False,
    ) -> None:
        self.same_point = same_point
        self.budget = budget
        self.role = role
        self.public = public
        self.grid = 0.0
        s0 = states[k]
        self.turn = s0["turn"]
        self.prior = [
            dict(s, observations=[]) if s["turn"] >= self.turn else s
            for s in states[: k + 1]
        ]
        self.s0, self.k, self.joined = s0, k, joined
        self.sheets, self.dex, self.table, self.groups, self.ctx = (
            sheets,
            dex,
            table,
            groups,
            ctx,
        )
        self.predict = predict
        self.fell0 = sum(m["fainted"] for m in s0["our_pokemon"] + s0["opp_pokemon"])
        self._cache: dict[str, float] = {}

    def _stayed(self, ours, theirs):
        """Whether the Pokemon a timer names ("p1a: Sneasler": its side and
        place at the decision) is still on the field after the turn."""
        before = {self.role: self.s0["our_pokemon"]}
        before["p2" if self.role == "p1" else "p1"] = self.s0["opp_pokemon"]
        after = {self.role: ours}
        after["p2" if self.role == "p1" else "p1"] = theirs

        def stayed(target: str) -> bool:
            side, slot = target[:2], {"a": 0, "b": 1}.get(target[2:3])
            for m0, m1 in zip(before.get(side, ()), after.get(side, ())):
                if m0.get("active") and m0.get("slot") == slot:
                    return bool(m1["active"]) and not m1["fainted"]
            return True  # not found: kept, as before

        return stayed

    def _row(self, ours, theirs, fld) -> list[float]:
        from wpa import features as F
        from wpa.resolver import timers_for

        if self.role == "p2":  # the board from p2's side
            ours, theirs = theirs, ours
        board = {
            "our_pokemon": [dict(m) for m in ours],
            "opp_pokemon": [dict(m) for m in theirs],
            "observations": [],
        }
        if self.same_point:
            s = dict(self.s0, **board)
            rows = [*self.prior[: self.k], s]
        else:
            fell = sum(m["fainted"] for m in list(ours) + list(theirs)) > self.fell0
            s = dict(
                self.s0,
                **board,
                moment="after_turn" if fell else "turn_start",
                turn=self.turn if fell else self.turn + 1,
                decision_index=(self.s0["decision_index"] + 1) if fell else 0,
            )
            rows = [*self.prior, s]
        if self.public:
            rows[-1] = F.blank_state(rows[-1])
        if os.environ.get("WPA_OLD_TIMERS"):  # as before 10 Dec, to measure
            j = timers_for(fld, self.role, before=self.joined)
        else:
            j = self._turn_timers(ours, theirs, fld)
        f = F.state_features(
            rows,
            len(rows) - 1,
            self.role,
            j,
            self.sheets,
            self.dex,
            self.table,
            self.groups,
            self.ctx,
        )
        return [f[c] for c in F.columns(self.groups)]

    def _turn_timers(self, ours, theirs, fld):
        """The timers of the board after the turn as it played out (Week 20):
        a Pokemon's own timers leave with it, and the Perish Song counts are
        the turn's."""
        from wpa.resolver import timers_for

        return timers_for(
            fld,
            self.role,
            before=self.joined,
            stayed=self._stayed(ours, theirs),
            perish=tuple(
                [m.get("perish", 0) for m in side if m["active"] and not m["fainted"]]
                for side in (ours, theirs)
            ),
        )

    def boards(self, items: Sequence[tuple[Sequence, Sequence, object]]) -> np.ndarray:
        keys = [_board_key(a, b, f) for a, b, f in items]
        todo = {}
        for key, item in zip(keys, items):
            if key not in self._cache and key not in todo:
                todo[key] = item
        if todo:
            groups = {key: [key] for key in todo}
            if self.budget is not None and len(todo) > self.budget:
                g = 0.05
                while True:
                    cells: dict[str, list[str]] = {}
                    for key, item in todo.items():
                        cells.setdefault(_board_key(*item, grid=g), []).append(key)
                    if len(cells) <= self.budget or g >= 0.5:
                        break
                    g *= 2
                groups = {ks[0]: ks for ks in cells.values()}
                self.grid = max(self.grid, g)
            X = np.array([self._row(*todo[k]) for k in groups], dtype=np.float32)
            for rep, p in zip(groups, self.predict(X)):
                v = float(p) if self.role == "p1" else 1.0 - float(p)
                for key in groups[rep]:
                    self._cache[key] = v
        return np.array([self._cache[k] for k in keys])

    def __call__(self, outs) -> np.ndarray:
        return self.boards([(o.sides["p1"], o.sides["p2"], o.field) for o in outs])


# --------------------------------------------------------------------------
# One game
# --------------------------------------------------------------------------


def _mirror(j):
    from wpa.timer_join import JoinedTimers

    if j is None:
        return None
    return JoinedTimers(
        j.theirs, j.ours, j.field, j.their_counters, j.our_counters, j.moment
    )


def end_of_turn(game, k: int):
    """The board turn `states[k]["turn"]` ended on, from p1's side, before any
    replacement: the first after-turn snapshot of that turn on either side, else
    p1's next turn start or the end of the game. (board p1, board p2, timers,
    terminal state or None)."""
    states = game.states["p1"]
    t = states[k]["turn"]
    best = None
    for r in ("p1", "p2"):
        for i, s in enumerate(game.states[r]):
            if (
                s["turn"] == t
                and s["moment"] == "after_turn"
                and i < len(game.points[r])
            ):
                pt = game.points[r][i]
                if best is None or pt < best[0]:
                    best = (pt, r, i)
    if best is not None:
        _, r, i = best
        s, j = game.states[r][i], game.joined[r][i]
        if r == "p1":
            return s["our_pokemon"], s["opp_pokemon"], j, None
        return s["opp_pokemon"], s["our_pokemon"], _mirror(j), None
    for i in range(k + 1, len(states)):
        s = states[i]
        if s["moment"] == "terminal":
            return s["our_pokemon"], s["opp_pokemon"], game.joined["p1"][i], s
        if s["turn"] > t:
            return s["our_pokemon"], s["opp_pokemon"], game.joined["p1"][i], None
    return None


POINTS = ("turn_start", "after_turn")  # decision points that are split


def next_point(
    game, k: int, after_replacement: bool = False, role: str = "p1"
) -> tuple[str, int]:
    """The decision point after the one at `game.states[role][k]` (DEFINITIONS
    §2, Week 10 Task 6): the forced switch after a turn if either side must send
    a Pokemon in, else the next turn's start, else the end of the game (p1's
    terminal state). `after_replacement`: the forced switches after this turn
    passed over. As (role, index into `game.states[role]`): p1's state where p1
    decides, else p2's. A switching move's switch-in ("mid_turn") is part of the
    turn's choice (Task 3), not a point of its own."""
    s = game.states[role][k]
    pt0 = game.points[role][k]
    best = None
    for r in ("p1", "p2"):
        pts = game.points[r]
        for i, st in enumerate(game.states[r][: len(pts)]):
            if st["moment"] not in POINTS or pts[i] <= pt0:
                continue
            if (
                after_replacement
                and st["moment"] == "after_turn"
                and st["turn"] == s["turn"]
            ):
                continue
            cand = (pts[i], r != "p1", r, i)  # p1's state first at the same point
            if best is None or cand < best:
                best = cand
    if best is None:
        return "p1", len(game.states["p1"]) - 1
    return best[2], best[3]


def _close(a: Mapping, b: Mapping, tol: float) -> bool:
    for r in ("p1", "p2"):
        for x, y in zip(a[r], b[r]):
            if bool(x["fainted"]) != bool(y["fainted"]):
                return False
            if not x["fainted"] and abs(x["hp_fraction"] - y["hp_fraction"]) > tol:
                return False
    return True


@dataclass
class Tools:
    """What a run shares across games (one per worker)."""

    dexes: dict
    tables: dict
    moves: dict
    calc: Any
    store: Any
    bring: Any
    policy: Any
    predict: dict
    groups: str = "ABCDEFGHIJ"
    resolution: float = 0.05
    cap: int = 300
    top: int = 6
    draws: int = 6
    # the choices compared for cost vs. best: None, every choice the rules allow
    # (DEFINITIONS §4, revision 13); a number, that many of the likeliest
    alternatives: int | None = None
    # value every choice against every likely reply, with no first pass: slower,
    # for checking the first pass (Week 15)
    exact_best: bool = False
    # the forced-switch model (`wpa.replace_model`); without it forced switches
    # keep their WPs (so a game still chains) but are not split
    replace: Any = None
    # most boards valued at once per decision point (`BoardWP`); None: no limit
    budget: int | None = None
    # each player's typical choice (DEFINITIONS §3, revision 10); off only to
    # measure what it costs
    typical: bool = True
    # the lead model (`wpa.lead_model`); without it team preview keeps its WPs
    # (so a game still chains) but is not split
    leads: Any = None
    # move order from each Pokemon's spread belief (Week 11 Task 2): off by
    # default, as it cost 2.6 times the time and changed nothing measured
    speed_beliefs: bool = False
    # the opponent model's strength (Week 12 Task 3, DEFINITIONS §7 draft): 0, the
    # model of revision 10, until the PO approves; and strengths whose split is
    # recorded beside the one reported, to measure them
    strength: float = 0.0
    measure_strengths: tuple[float, ...] = ()
    # hits branch on the likely spreads where they decide a knock-out (Week 12
    # Task 4); off until measured
    spread_hits: bool = False
    spread_damage: bool = True
    # the opponent's sheet hidden (Week 12 Task 5): the sets in the statistics
    # (`wpa.hidden.SetStore`) and, per format, the one-sided model trained with
    # the opponent's sheet blanked; None: the sheets as the log shows them
    hidden: Any = None
    predict_public: dict | None = None
    # Week 15: models fitted on one format alone (Reg M-C), used for that format
    # in place of the shared ones: {format: {"bring" | "policy" | "leads" |
    # "replace": model}} (`own_models`)
    by_format: dict = field(default_factory=dict)
    # DEFINITIONS revision 15: the strength by the rating of the player choosing,
    # {"s0", "slope", "center"} (a format's own, `own_models`); and, for one
    # game, each player's strength by their rating (`for_game`)
    rating_line: dict | None = None
    by_role: dict | None = None
    bring_pairs: Any = None  # the four against their six (Week 17, Task 5)
    # a turn's pairs worked out on several cores (`wpa.cores.Cores`, Week 19
    # Task 9); None: on this one
    cores: Any = None
    # Week 20, Task 5: the bot's search goes the plays in this ranker's order
    # (`wpa.ranker`); None: the search's own order
    ranker: Any = None
    # issue 81: the opponent's hidden sets guessed whole, each play counted by the
    # chance that they can make it (`wpa.whole_sets.WholeSets`); None: one guess
    whole_sets: Any = None
    # issue 82: with one Pokemon left on each side, the boards after a turn
    # counted to the end (`wpa.duel`), at most so many opened; 0: the win model
    duels: int = 0
    # issue 90: boards less likely than this left out while a pair of plays is
    # worked out (live advice only); 0: none (the DEFINITIONS)
    rare: float = 0.0
    # issue 123: a turn within a time is searched by `wpa.adaptive_search`
    # (live advice only); False: `wpa.advise.strong_within` and `rank_within`
    adaptive: bool = False
    # issue 94: when a foe will guard, from what the board shows
    # (`wpa.guards.GuardModel`, live advice only); None: the choice model's number
    guards: Any = None

    def for_format(self, fmt: str) -> Tools:
        """These tools with `fmt`'s own models where it has them (DEFINITIONS
        §15: models are fitted per format); itself when it has none."""
        own = self.by_format.get(fmt)
        return dataclasses.replace(self, **own) if own else self

    def strength_at(self, rating: int | None) -> float:
        """The strength for the choices of a player with this rating (revision
        15): the line, the rating held within RATING_LO to RATING_HI; without a
        rating or a line, the format's own strength."""
        line = self.rating_line
        if rating is None or not line or not self.strength:
            return self.strength
        r = min(max(rating, RATING_LO), RATING_HI)
        return max(0.0, line["s0"] + line["slope"] * (r - line["center"]) / 100)

    def for_game(self, log: str) -> Tools:
        """These tools for one game: each player's strength by the rating the
        log shows them with (revision 15); itself when the format has no line."""
        if not self.rating_line or not self.strength:
            return self
        from wpa.ratings import ratings_from_log

        r1, r2 = ratings_from_log(log)
        return dataclasses.replace(
            self, by_role={"p1": self.strength_at(r1), "p2": self.strength_at(r2)}
        )

    @property
    def main_strength(self) -> Strength:
        """The strength the analysis uses: each player's own, else one for both."""
        return self.by_role or self.strength


# the ratings the line is used within (revision 15: where the measurement has
# its data; 30 training games above 1700)
RATING_LO, RATING_HI = 1000, 1700


# the models a format can have of its own, beside the shared file of each
OWN_MODELS = ("bring", "policy", "leads", "replace")


def own_models(a) -> dict:
    """Each format's own models (Week 15): `<folder>/<format>/<name>` beside each
    shared model file `<folder>/<name>` (`--bring`, `--policy`, `--leads`,
    `--replace`), for the formats that have them."""
    from wpa.bring import BringModel
    from wpa.durations import FORMAT_MODS
    from wpa.lead_model import LeadModel
    from wpa.policy import PolicyModel
    from wpa.replace_model import ReplaceModel

    kinds = {
        "bring": BringModel,
        "policy": PolicyModel,
        "leads": LeadModel,
        "replace": ReplaceModel,
    }
    out: dict = {}
    for fmt in FORMAT_MODS:
        for key in OWN_MODELS:
            shared = getattr(a, key, None)
            if not shared:
                continue
            path = Path(shared).parent / fmt / Path(shared).name
            if path.exists():
                out.setdefault(fmt, {})[key] = kinds[key].load(path)
        bring = getattr(a, "bring", None)
        pairs = Path(bring).parent / fmt / "bring_pairs.json" if bring else None
        if pairs is not None and pairs.exists():  # Week 17, Task 5
            from wpa.bring import MatchupTerm

            out.setdefault(fmt, {})["bring_pairs"] = MatchupTerm.load(pairs)
        if _own_strength_file(a, fmt) is not None:  # DEFINITIONS rev 14
            out.setdefault(fmt, {})["strength"] = strength_for(a, fmt)
            line = rating_line_for(a, fmt)
            if line:  # revision 15
                out[fmt]["rating_line"] = line
    # Week 20 (the PO, 4 Dec): a format's own copy of the damage calculator,
    # once built (Reg M-D: `damage-calc-md`), started when its first game asks
    from wpa.damage import CALC_DIR, Calc
    from wpa.durations import calc_for

    for fmt in FORMAT_MODS:
        package = calc_for(fmt, CALC_DIR.parent)
        if package is not None and (package / "dist" / "index.js").exists():
            out.setdefault(fmt, {})["calc"] = Calc(package=package)
    return out


def rating_line_for(a, fmt: str) -> dict | None:
    """A format's strength by rating (revision 15): the line measured into
    `<policy folder>/<format>/strength_by_rating.json`, when the run asks for
    the fitted strength; None otherwise."""
    if _own_strength_file(a, fmt) is None:
        return None
    path = Path(a.policy).parent / fmt / "strength_by_rating.json"
    if not path.exists():
        return None
    d = json.loads(path.read_text(encoding="utf-8"))
    line = d.get("line")
    if not line:
        return None
    return {
        "s0": float(line["s0"]),
        "slope": float(line["slope_per_100"]),
        "center": float(d.get("center", CENTER)),
    }


def _own_strength_file(a, fmt: str) -> Path | None:
    """A format's own fitted strength, when the run asks for the fitted one."""
    if str(getattr(a, "strength", "0") or "0") != "fitted" or not getattr(
        a, "policy", None
    ):
        return None
    path = Path(a.policy).parent / fmt / "strength.json"
    return path if path.exists() else None


def strength_for(a, fmt: str) -> float:
    """The opponent model's strength for one format's games (DEFINITIONS §7,
    revision 14, PO 16 Nov 2026): the format's own fitted strength
    (`<policy folder>/<format>/strength.json`) when the run asks for the fitted
    one and the format has its own; otherwise `strength_value` (Reg M-A and
    M-B share theirs)."""
    path = _own_strength_file(a, fmt)
    if path is not None:
        return float(json.loads(path.read_text(encoding="utf-8"))["strength"])
    return strength_value(a)


@dataclass
class TurnSetup:
    """One turn of one game, ready to value: the resolver's values, both WPs
    from p1's side, and each player's options with the opponent model's chances.
    `after` is WP at the next decision point (DEFINITIONS §2); `after_board` is
    the turn's actual board valued as the resolver's boards are (a diagnostic:
    their difference is the model's, not the game's)."""

    base: dict
    turn: int
    tv: TurnValues
    bw: BoardWP
    before: float
    after: float
    actual: dict
    turns: dict  # role -> wpa.choices.Turn
    opts: dict  # role -> {Pokemon: options}
    chances: dict  # role -> {Pokemon: chances}
    t0: float
    after_board: float = float("nan")
    # Week 12 Task 5: the one player whose turn this is, from what they knew
    # (the values and WPs still p1's chances); None: both, from one set
    only: str | None = None
    # Public values, used to weigh likely replies without private SP evidence.
    reply_tv: TurnValues | None = None


@dataclass
class ReplacementSetup:
    """One forced switch of one game (both sides', when both replace), ready to
    value: the board after each pair of choices (`Resolver.replace`), valued at
    the next turn's start it leads to; both WPs from p1's side; each replacing
    side's options with the forced-switch model's chances."""

    base: dict
    turn: int
    tv: TurnValues
    bw: BoardWP
    before: float
    after: float
    actual: dict  # the board at the next turn's start
    taken: dict  # role -> {fainted: incoming}
    opts: dict  # role -> {slot: options}
    chances: dict  # role -> {slot: chances}
    t0: float


@dataclass
class PreviewSetup:
    """Team preview of one game (Week 11 Task 1), ready to value: the board at
    turn 1's start after each pair of leads (`Resolver.lead`), valued there;
    both WPs from p1's side; each side's 15 lead pairs with the lead model's
    chances. The back two are not scored: the model cannot see them."""

    base: dict
    tv: TurnValues
    bw: BoardWP
    before: float
    after: float
    actual: dict  # the board at turn 1's start
    taken: dict  # role -> joint (the leads)
    opts: dict  # role -> [joints]
    chances: dict  # role -> [chances]
    t0: float


def pivot_chooser(tools, sheets, spreads, dex, odds) -> Callable | None:
    """Who a player sends in after a pivot move (U-turn, Parting Shot ...) where
    the log does not say: the forced-switch model's chances (Week 13), from the
    board at that moment, as for a forced switch. None without the model."""
    model = getattr(tools, "replace", None)
    if model is None:
        return None
    from types import SimpleNamespace

    from wpa import replace_model as RM
    from wpa.bring import marginals
    from wpa.policy import DamageInfo

    memo: dict = {}

    def choose(sides, fld, role, bench) -> list[float]:
        other = "p2" if role == "p1" else "p1"
        key = (
            role,
            tuple(bench),
            tuple(
                (x["active"], x["fainted"], round(x["hp_fraction"], 2))
                for r in ("p1", "p2")
                for x in sides[r]
            ),
            fld.weather,
            fld.terrain,
        )
        if key not in memo:
            revealed = [
                i
                for i, p in enumerate(sides[role])
                if p["active"] or p["fainted"] or p["hp_fraction"] > 0
            ]
            bring_p = marginals(odds[role], revealed) if role in odds else None
            ctx = (
                DamageInfo(
                    {"our_pokemon": sides[role], "opp_pokemon": sides[other]},
                    sheets,
                    role,
                    spreads,
                    dex,
                    tools.calc,
                    {"weather": fld.weather or None, "terrain": fld.terrain or None},
                )
                if getattr(tools, "calc", None) is not None
                else None
            )
            here: Any = SimpleNamespace(ours=sides[role])  # as a Replacement
            X = np.array(
                [
                    RM.option_features(here, j, sheets[role], ctx, bring_p)
                    for j in bench
                ],
                dtype=float,
            )
            memo[key] = [float(p) for p in model.chances(X)]
        return memo[key]

    return choose


def _error(base: dict, e: Exception) -> list[dict]:
    why = f"error: {type(e).__name__}: {str(e)[:80]}"
    return [dict(base, role=r, skipped=why) for r in ("p1", "p2")]


def _skipped(base: dict, why: str, before: float, after: float) -> list[dict]:
    """A decision point left out of the split, with its WPs kept (from each
    player's side) so the game still chains."""
    return [
        dict(base, role="p1", skipped=why, before=before, after=after),
        dict(base, role="p2", skipped=why, before=1 - before, after=1 - after),
    ]


def turn_setups(
    tag: str,
    log: str,
    fmt: str,
    tools: Tools,
    forced: bool = False,
    prev_leads: Mapping[str, frozenset[str]] | None = None,
    *,
    private_role: str | None = None,
):
    """Each decision point of one game: a TurnSetup for each turn, and with
    `forced` a PreviewSetup for team preview and a ReplacementSetup for each
    forced switch; or a list of records saying why a point is left out.
    `prev_leads`: each player's leads in the set's previous game (species)."""
    from wpa import choices as C
    from wpa import decisions as D
    from wpa import own_stats as O
    from wpa import resolver as R
    from wpa.bring import brought_from_log
    from wpa.features import _field, columns, damage_contexts, state_features, unit_of
    from wpa.policy_data import _timers_by_turn, game_tools, turn_options
    from wpa.state_timing import loser_has_pokemon_left

    # its own models where it has them (Week 15); each player's strength by
    # their rating (revision 15)
    tools = tools.for_format(fmt).for_game(log)
    dex, table = tools.dexes[fmt], tools.tables[fmt]
    sheets, spreads, odds = game_tools(
        tag, O.strip(log), fmt, tools.store, tools.bring, dex
    )
    if set(sheets) != {"p1", "p2"}:
        return
    game = D.build_game(O.strip(log), table)
    states, joined = game.states["p1"], game.joined["p1"]
    if not states or states[-1]["outcome"] is None:
        return
    public_sheets = sheets
    public_ctx = damage_contexts(
        tag,
        O.strip(log),
        game,
        public_sheets,
        dex,
        tools.calc,
        tools.store,
        tools.bring,
    )
    ctx_all = public_ctx
    warnings = []
    if private_role is not None:
        sheets = O.sheets_for(log, private_role, public_sheets)
        priors, warnings = O.review_priors(
            log,
            private_role,
            sheets,
            tools.store.for_game(tag, O.strip(log)),
            dex,
            tools.calc,
            O.real_from(tools.store, tag, log),
        )
        ctx_all = damage_contexts(
            tag,
            O.strip(log),
            game,
            sheets,
            dex,
            tools.calc,
            tools.store,
            tools.bring,
            starting_priors=priors,
        )
    ctxs = ctx_all["p1"]
    timers = {r: _timers_by_turn(game, r) for r in ("p1", "p2")}
    brought = brought_from_log(log)
    four = brought_four({r: brought.get(r, set()) for r in ("p1", "p2")})
    turns: dict[int, dict[str, C.Turn]] = {}
    for t in C.turns(log, dex):
        turns.setdefault(t.turn, {})[t.role] = t
    rates = (
        tools.policy.rates.get(fmt, {}) if isinstance(tools.policy.rates, dict) else {}
    )
    cols = columns(tools.groups)
    result = float(bool(states[-1]["outcome"]))
    wps: dict[tuple[str, int], float] = {}

    def wp_at(r: str, i: int) -> float:
        """p1's WP at a decision point: the model on that player's own row (one
        minus it for p2's), or the result at the end of the game."""
        if (r, i) not in wps:
            s = game.states[r][i]
            if s["moment"] == "terminal":
                v = result
            else:
                f = state_features(
                    game.states[r],
                    i,
                    r,
                    game.joined[r][i],
                    sheets,
                    dex,
                    table,
                    tools.groups,
                    ctx_all[r][i],
                )
                x = np.array([[f[c] for c in cols]], dtype=np.float32)
                v = float(tools.predict[fmt](x)[0])
                v = v if r == "p1" else 1.0 - v
            wps[(r, i)] = v
        return wps[(r, i)]

    def with_brought(sides: dict) -> dict:
        for r in ("p1", "p2"):
            for i in brought.get(r, ()):
                if i < len(sides[r]):
                    sides[r][i]["_brought"] = True
        return sides

    for k, s in enumerate(states[:-1]):
        if s["moment"] != "turn_start":
            continue
        base = {
            "tag": tag,
            "format": fmt,
            "turn": s["turn"],
            "kind": "turn",
            "point": game.points["p1"][k],
            "result": result,
            "plan_set": unit_of(tag, log)[0],
        }
        tt = turns.get(s["turn"], {})
        if set(tt) != {"p1", "p2"}:
            try:
                yield _skipped(
                    base,
                    "choices not in the log",
                    wp_at("p1", k),
                    wp_at(*next_point(game, k)),
                )
            except Exception as e:  # pragma: no cover - reported, not hidden
                yield _error(base, e)
            continue
        end = end_of_turn(game, k)
        if end is None:
            continue
        if end[3] is not None and loser_has_pokemon_left(end[3]):
            yield [dict(base, role=r, skipped="forfeit or timer") for r in ("p1", "p2")]
            continue
        t0 = time.time()
        try:
            sides = with_brought(
                {
                    "p1": [dict(m) for m in s["our_pokemon"]],
                    "p2": [dict(m) for m in s["opp_pokemon"]],
                }
            )
            fld = R.field_from_timers(joined[k], "p1")
            rv = R.Resolver(
                dex,
                tools.moves[fmt],
                tools.calc,
                sheets,
                ctxs[k].spreads,
                resolution=tools.resolution,
                cap=tools.cap,
                dists=(
                    ctxs[k].dists
                    if tools.speed_beliefs or tools.spread_hits or tools.spread_damage
                    else None
                ),
                spread_hits=tools.spread_hits,
                spread_damage=tools.spread_damage,
                speed_beliefs=tools.speed_beliefs,
                switch_in=pivot_chooser(
                    tools, public_sheets, public_ctx["p1"][k].spreads, dex, odds
                ),
            )
            bw = BoardWP(
                tools.predict[fmt],
                states,
                k,
                joined[k],
                sheets,
                dex,
                table,
                tools.groups,
                ctxs[k],
                budget=tools.budget,
            )
            before = wp_at("p1", k)
            after = wp_at(*next_point(game, k))
            a_p1, a_p2, a_j, _term = end
            after_board = float(
                bw.boards([(a_p1, a_p2, R.field_from_timers(a_j, "p1"))])[0]
            )
            opts, chances = {}, {}
            for r in ("p1", "p2"):
                t = tt[r]
                feats = turn_options(
                    t,
                    timers[r].get(t.turn),
                    public_sheets,
                    spreads,
                    dex,
                    tools.moves[fmt],
                    rates,
                    tools.calc,
                    odds,
                )
                opts[r], chances[r] = only_brought(
                    *expand_pivots(
                        {i: o for i, (o, _X) in feats.items()},
                        {
                            i: list(tools.policy.chances(X))
                            for i, (_o, X) in feats.items()
                        },
                    ),
                    four[r],
                )
            reply_tv = None
            if private_role is not None:
                ctx = public_ctx["p1"][k]
                public_rv = R.Resolver(
                    dex,
                    tools.moves[fmt],
                    tools.calc,
                    public_sheets,
                    ctx.spreads,
                    resolution=tools.resolution,
                    cap=tools.cap,
                    dists=ctx.dists
                    if (tools.speed_beliefs or tools.spread_hits or tools.spread_damage)
                    else None,
                    spread_hits=tools.spread_hits,
                    spread_damage=tools.spread_damage,
                    speed_beliefs=tools.speed_beliefs,
                    switch_in=pivot_chooser(
                        tools, public_sheets, ctx.spreads, dex, odds
                    ),
                )
                public_bw = BoardWP(
                    tools.predict[fmt],
                    states,
                    k,
                    joined[k],
                    public_sheets,
                    dex,
                    table,
                    tools.groups,
                    ctx,
                    budget=tools.budget,
                )
                reply_tv = TurnValues(public_rv, sides, fld, public_bw)
                if warnings:
                    base["own_stats_warnings"] = warnings
        except Exception as e:  # pragma: no cover - reported, not hidden
            yield _error(base, e)
            continue
        yield TurnSetup(
            base,
            s["turn"],
            TurnValues(rv, sides, fld, bw),
            bw,
            before,
            after,
            {"p1": a_p1, "p2": a_p2},
            tt,
            opts,
            chances,
            t0,
            after_board,
            only=private_role,
            reply_tv=reply_tv,
        )
    if not forced:
        return
    yield from _preview_setup(
        tag,
        log,
        fmt,
        tools,
        game,
        sheets,
        ctx_all,
        wp_at,
        with_brought,
        prev_leads,
        policy_sheets=public_sheets,
    )
    from wpa import replace_model as RM

    reps: dict[tuple[str, int], list] = {}
    for rep in C.replacements(log):
        reps.setdefault((rep.role, rep.turn), []).append(rep)
    at: dict[int, dict[str, int]] = {}  # point -> role -> its after-turn state
    for r in ("p1", "p2"):
        for i, st in enumerate(game.states[r][: len(game.points[r])]):
            if st["moment"] == "after_turn":
                at.setdefault(game.points[r][i], {})[r] = i
    nth: dict[tuple[str, int], int] = {}
    for pt in sorted(at):
        idx = at[pt]
        r0 = "p1" if "p1" in idx else "p2"
        i0 = idx[r0]
        s = game.states[r0][i0]
        t = s["turn"]
        base = {
            "tag": tag,
            "format": fmt,
            "turn": t,
            "kind": "replacement",
            "point": pt,
            "result": result,
        }
        mine = {}
        for r in idx:
            n = nth.get((r, t), 0)
            nth[(r, t)] = n + 1
            got = reps.get((r, t), [])
            if n < len(got):
                mine[r] = got[n]
        try:
            nr, ni = next_point(game, i0, role=r0)
            before, after = wp_at(r0, i0), wp_at(nr, ni)
        except Exception as e:  # pragma: no cover - reported, not hidden
            yield _error(base, e)
            continue
        if tools.replace is None:
            yield _skipped(base, "no forced-switch model", before, after)
            continue
        if not mine:
            yield _skipped(base, "forced switch not in the log", before, after)
            continue
        if nr != "p1" or game.states["p1"][ni]["moment"] != "turn_start":
            yield _skipped(base, "next point not a turn's start", before, after)
            continue
        t0 = time.time()
        try:
            ours, theirs = s["our_pokemon"], s["opp_pokemon"]
            if r0 == "p2":
                ours, theirs = theirs, ours
            sides = with_brought(
                {"p1": [dict(m) for m in ours], "p2": [dict(m) for m in theirs]}
            )
            fld = R.field_from_timers(game.joined[r0][i0], r0)
            rv = R.Resolver(
                dex,
                tools.moves[fmt],
                tools.calc,
                sheets,
                ctx_all[r0][i0].spreads,
                resolution=tools.resolution,
                cap=tools.cap,
            )
            bw = BoardWP(
                tools.predict[fmt],
                states,
                ni,
                joined[ni],
                sheets,
                dex,
                table,
                tools.groups,
                ctxs[ni],
                same_point=True,
                budget=tools.budget,
            )
            opts, chances, taken = {}, {}, {}
            for r, rep in mine.items():
                j = game.joined[r][idx[r]]
                got = RM.options(
                    rep,
                    public_sheets,
                    spreads,
                    dex,
                    tools.calc,
                    odds,
                    _field(j) if j else None,
                    four[r],
                )
                opts[r] = {slot: o for slot, (o, _X) in got.items()}
                chances[r] = {
                    slot: list(tools.replace.chances(X))
                    for slot, (_o, X) in got.items()
                }
                taken[r] = dict(rep.taken)
            nxt = states[ni]
            actual = {"p1": nxt["our_pokemon"], "p2": nxt["opp_pokemon"]}
        except Exception as e:  # pragma: no cover - reported, not hidden
            yield _error(base, e)
            continue
        yield ReplacementSetup(
            base,
            t,
            TurnValues(SwitchIns(rv), sides, fld, bw),
            bw,
            before,
            after,
            actual,
            taken,
            opts,
            chances,
            t0,
        )


def _preview_setup(
    tag,
    log,
    fmt,
    tools,
    game,
    sheets,
    ctx_all,
    wp_at,
    with_brought,
    prev_leads,
    *,
    policy_sheets=None,
):
    """Team preview's leads (Week 11 Task 1), as one decision point per game."""
    from wpa import resolver as R
    from wpa.bring import leads_from_log
    from wpa.lead_model import pairs

    states, joined = game.states["p1"], game.joined["p1"]
    k0 = next((k for k, s in enumerate(states) if s["moment"] == "preview"), None)
    if k0 is None or k0 >= len(game.points["p1"]):
        return
    base = {
        "tag": tag,
        "format": fmt,
        "turn": 0,
        "kind": "preview",
        "point": game.points["p1"][k0],
        "result": float(bool(states[-1]["outcome"])),
    }
    try:
        nr, k1 = next_point(game, k0)
        before, after = wp_at("p1", k0), wp_at(nr, k1)
    except Exception as e:  # pragma: no cover - reported, not hidden
        yield _error(base, e)
        return
    leads = leads_from_log(log)
    if tools.leads is None:
        yield _skipped(base, "no lead model", before, after)
        return
    if (
        nr != "p1"
        or states[k1]["moment"] != "turn_start"
        or any(len(sheets[r]) != 6 or len(leads.get(r, ())) != 2 for r in ("p1", "p2"))
    ):
        yield _skipped(base, "team preview not in the log", before, after)
        return
    t0 = time.time()
    try:
        s = states[k0]
        sides = with_brought(
            {
                "p1": [dict(m) for m in s["our_pokemon"]],
                "p2": [dict(m) for m in s["opp_pokemon"]],
            }
        )
        rv = R.Resolver(
            tools.dexes[fmt],
            tools.moves[fmt],
            tools.calc,
            sheets,
            ctx_all["p1"][k0].spreads,
            resolution=tools.resolution,
            cap=tools.cap,
        )
        bw = BoardWP(
            tools.predict[fmt],
            states,
            k1,
            joined[k1],
            sheets,
            tools.dexes[fmt],
            tools.tables[fmt],
            tools.groups,
            ctx_all["p1"][k1],
            same_point=True,
            budget=tools.budget,
        )
        opts, chances, taken = {}, {}, {}
        for r in ("p1", "p2"):
            prev = (prev_leads or {}).get(r)
            opts[r] = [lead_joint(p) for p in pairs(6)]
            chances[r] = list(
                tools.leads.chances(
                    (policy_sheets if policy_sheets is not None else sheets)[r],
                    fmt,
                    prev,
                )
            )
            taken[r] = lead_joint(sorted(leads[r]))
        nxt = states[k1]
        actual = {"p1": nxt["our_pokemon"], "p2": nxt["opp_pokemon"]}
    except Exception as e:  # pragma: no cover - reported, not hidden
        yield _error(base, e)
        return
    yield PreviewSetup(
        base,
        TurnValues(Leads(rv), sides, R.field_from_timers(joined[k0], "p1"), bw),
        bw,
        before,
        after,
        actual,
        taken,
        opts,
        chances,
        t0,
    )


# --------------------------------------------------------------------------
# Week 12 Task 5: the opponent's sheet hidden
# --------------------------------------------------------------------------


def next_own(states: Sequence[Mapping], i: int) -> int:
    """A player's own next decision point after their state `i`: a turn's start,
    a forced switch after a turn, or the end of the game. With the opponent's
    sheet hidden, each player's WPs chain on their own points."""
    for j in range(i + 1, len(states)):
        if states[j]["moment"] in (*POINTS, "terminal"):
            return j
    return len(states) - 1


def player_view(
    sheets: Mapping[str, Sequence],
    role: str,
    theirs: Sequence[Mapping],
    sets: Mapping,
    dex,
    taken: Mapping[int, Action | str] | None = None,
) -> tuple[dict, list[dict]]:
    """What `role` knew at a turn's start: their own sheet whole, and the
    other's believed from what the game had shown (`theirs`: the other's side
    as `role` saw it; `wpa.hidden.belief_sheet`), with the Mega Stone of a
    Pokemon that Mega Evolves this turn (that shows before any move); and the
    other's side with the believed items. The other's moves this turn are not
    put in: their likely replies stay what `role` could expect, and the
    resolver plays any move."""
    from dataclasses import replace

    from wpa import hidden as H
    from wpa.features import public_sheet

    other = "p2" if role == "p1" else "p1"
    belief = list(H.belief_sheet(public_sheet(sheets[other], theirs), sets, dex))
    for idx, act in (taken or {}).items():
        if isinstance(act, Action) and act.mega and idx < len(belief):
            belief[idx] = replace(belief[idx], item=sheets[other][idx].item)
    view = {role: tuple(sheets[role]), other: tuple(belief)}
    return view, H.hidden_side(theirs, belief)


def split_roles(sheets: Mapping[str, Sequence]) -> set[str]:
    """The players whose own sheet is in the log, with its moves: only their
    choices can be listed and split. The bot's saved ladder games, and games
    read with a team paste, show the other side's species alone (Week 21)."""
    return {r for r, mons in sheets.items() if any(m.moves for m in mons)}


def public_setups(tag: str, log: str, fmt: str, tools: Tools):
    """Each decision point of one game with the opponent's sheet hidden, from
    each player's own side: a TurnSetup per turn and player (`only`), valued
    from what that player knew (`player_view`; spreads from the statistics
    alone) by the one-sided model trained with the opponent's sheet blanked
    (`tools.predict_public`). Team preview and forced switches keep each
    player's own WPs, so each player's game chains, but are not split. The
    records say "sheets": "hidden"."""
    # its own models where it has them (Week 15); each player's strength by
    # their rating (revision 15)
    tools = tools.for_format(fmt).for_game(log)
    from dataclasses import replace

    from wpa import choices as C
    from wpa import decisions as D
    from wpa import own_stats as O
    from wpa import resolver as R
    from wpa.bring import brought_from_log
    from wpa.features import (
        DamageContext,
        _blank_contexts,
        blank_state,
        columns,
        public_sheet,
        state_features,
        unit_of,
    )
    from wpa.policy_data import _timers_by_turn, game_tools, turn_options
    from wpa.spreads import Belief, priors_for
    from wpa.state_timing import loser_has_pokemon_left

    assert tools.hidden is not None and tools.predict_public is not None
    dex, table = tools.dexes[fmt], tools.tables[fmt]
    annotated = log
    log = O.strip(log)
    sheets, _spreads, odds = game_tools(tag, log, fmt, tools.store, tools.bring, dex)
    if set(sheets) != {"p1", "p2"}:
        return
    known = split_roles(sheets)
    game = D.build_game(log, table)
    states = game.states["p1"]
    if not states or states[-1]["outcome"] is None:
        return
    usage = tools.store.for_game(tag, log)
    real = O.real_from(tools.store, tag, log)
    sets = tools.hidden.for_game(tag, log)
    context_for = _blank_contexts(
        tag, log, "p1", sheets, dex, tools.calc, tools.store, tools.bring
    )
    predict = tools.predict_public[fmt]
    timers = {r: _timers_by_turn(game, r) for r in ("p1", "p2")}
    brought = brought_from_log(log)
    four = brought_four({r: brought.get(r, set()) for r in ("p1", "p2")})
    turns: dict[int, dict[str, C.Turn]] = {}
    for t in C.turns(log, dex):
        turns.setdefault(t.turn, {})[t.role] = t
    rates = (
        tools.policy.rates.get(fmt, {}) if isinstance(tools.policy.rates, dict) else {}
    )
    cols = columns(tools.groups)
    result = float(bool(states[-1]["outcome"]))
    starts = {
        r: {
            s["turn"]: i
            for i, s in enumerate(game.states[r])
            if s["moment"] == "turn_start"
        }
        for r in ("p1", "p2")
    }
    wps: dict[tuple[str, int], float] = {}

    def other_of(r: str) -> str:
        return "p2" if r == "p1" else "p1"

    def public_of(r: str, i: int) -> dict:
        o = other_of(r)
        return {
            r: O.sheets_for(annotated, r, sheets)[r],
            o: public_sheet(sheets[o], game.states[r][i]["opp_pokemon"]),
        }

    def own_context(r, i, pub):
        ctx = context_for(i, pub)
        evidence = O.read(annotated)
        if evidence is None or evidence["role"] != r or not evidence["hp"]:
            return ctx
        pri, _ = O.review_priors(annotated, r, pub, usage, dex, tools.calc, real)
        return DamageContext(
            tools.calc, {k: Belief(v).best() for k, v in pri.items() if v}, ctx.odds
        )

    def wp_own(r: str, i: int) -> float:
        """`r`'s own chance at its state `i`, from what it knew then."""
        if (r, i) not in wps:
            s = game.states[r][i]
            if s["moment"] == "terminal":
                v = result if r == "p1" else 1.0 - result
            else:
                pub = public_of(r, i)
                f = state_features(
                    [*game.states[r][:i], blank_state(s)],
                    i,
                    r,
                    game.joined[r][i],
                    pub,
                    dex,
                    table,
                    tools.groups,
                    own_context(r, i, pub),
                )
                x = np.array([[f[c] for c in cols]], dtype=np.float32)
                v = float(predict(x)[0])
            wps[(r, i)] = v
        return wps[(r, i)]

    def kept(base: dict, r: str, i: int, why: str) -> dict:
        """A point not split, with `r`'s own WPs, so its game chains."""
        try:
            b, a = wp_own(r, i), wp_own(r, next_own(game.states[r], i))
        except Exception as e:  # pragma: no cover - reported, not hidden
            return dict(base, role=r, skipped=f"error: {type(e).__name__}: {e}"[:90])
        return dict(base, role=r, skipped=why, before=b, after=a)

    def point(kind: str, turn: int, r: str, i: int) -> dict:
        return {
            "tag": tag,
            "format": fmt,
            "turn": turn,
            "kind": kind,
            "point": game.points[r][i],
            "result": result,
            "sheets": "hidden",
            "plan_set": unit_of(tag, log)[0],
        }

    for r in ("p1", "p2"):
        for i, s in enumerate(game.states[r][: len(game.points[r])]):
            if s["moment"] == "preview":
                why = "team preview: not split with the sheet hidden"
                yield [kept(point("preview", 0, r, i), r, i, why)]
            elif s["moment"] == "after_turn":
                why = "forced switch: not split with the sheet hidden"
                yield [kept(point("replacement", s["turn"], r, i), r, i, why)]

    for k, s in enumerate(states[:-1]):
        if s["moment"] != "turn_start":
            continue
        idx = {r: starts[r].get(s["turn"]) for r in ("p1", "p2")}
        bases = {
            r: point("turn", s["turn"], r, i) for r, i in idx.items() if i is not None
        }
        tt = turns.get(s["turn"], {})
        if set(tt) != {"p1", "p2"} or set(bases) != {"p1", "p2"}:
            yield [
                kept(bases[r], r, i, "choices not in the log")
                for r, i in idx.items()
                if i is not None
            ]
            continue
        end = end_of_turn(game, k)
        if end is None:
            continue
        if end[3] is not None and loser_has_pokemon_left(end[3]):
            yield [dict(bases[r], role=r, skipped="forfeit or timer") for r in bases]
            continue
        a_p1, a_p2, a_j, _term = end
        fld = R.field_from_timers(game.joined["p1"][k], "p1")
        for r in ("p1", "p2"):
            o, i, base = other_of(r), idx[r], bases[r]
            assert i is not None
            if r not in known:
                yield [kept(base, r, i, "their own sheet is not in the log")]
                continue
            t0 = time.time()
            try:
                mine = game.states[r][i]
                view, theirs = player_view(
                    O.sheets_for(annotated, r, sheets),
                    r,
                    mine["opp_pokemon"],
                    sets,
                    dex,
                    tt[o].taken,
                )
                sides = {
                    r: [dict(m) for m in mine["our_pokemon"]],
                    o: [dict(m) for m in theirs],
                }
                for q in ("p1", "p2"):
                    for j in brought.get(q, ()):
                        if j < len(sides[q]):
                            sides[q][j]["_brought"] = True
                sides = {"p1": sides["p1"], "p2": sides["p2"]}
                pri, warnings = O.review_priors(
                    annotated, r, view, usage, dex, tools.calc, real
                )
                if warnings:
                    base["own_stats_warnings"] = warnings
                # The opponent's reply policy and value weighting must use
                # guesses, not the owner's pasted or recorded private stats.
                evidence = O.read(annotated)
                private = any(m.sps is not None for m in view[r]) or (
                    evidence is not None
                    and evidence["role"] == r
                    and bool(evidence["hp"])
                )
                policy_view = view
                if private:
                    policy_view = {
                        **view,
                        r: tuple(replace(m, sps=None, nature="") for m in view[r]),
                    }
                policy_pri = priors_for(policy_view, usage, dex)
                policy_spreads = {
                    k: Belief(v).best() for k, v in policy_pri.items() if v
                }
                spreads = {key: Belief(v).best() for key, v in pri.items() if v}
                dists = {key: [(c, c.weight) for c in v] for key, v in pri.items() if v}
                rv = R.Resolver(
                    dex,
                    tools.moves[fmt],
                    tools.calc,
                    view,
                    spreads,
                    resolution=tools.resolution,
                    cap=tools.cap,
                    dists=dists
                    if tools.speed_beliefs or tools.spread_hits or tools.spread_damage
                    else None,
                    spread_hits=tools.spread_hits,
                    spread_damage=tools.spread_damage,
                    switch_in=pivot_chooser(
                        tools, policy_view, policy_spreads, dex, odds
                    ),
                    speed_beliefs=tools.speed_beliefs,
                )
                pub = public_of(r, i)
                bw = BoardWP(
                    predict,
                    game.states[r],
                    i,
                    game.joined[r][i],
                    pub,
                    dex,
                    table,
                    tools.groups,
                    own_context(r, i, pub),
                    budget=tools.budget,
                    role=r,
                    public=True,
                )
                before = wp_own(r, i)
                after = wp_own(r, next_own(game.states[r], i))
                if r == "p2":  # as p1's chances, as the values are
                    before, after = 1.0 - before, 1.0 - after
                after_board = float(
                    bw.boards([(a_p1, a_p2, R.field_from_timers(a_j, "p1"))])[0]
                )
                opts, chances = {}, {}
                for q in ("p1", "p2"):
                    # each side's options, with the other's items as `r` saw them
                    t = tt[q]
                    t = (
                        replace(t, ours=[dict(m) for m in theirs])
                        if q == o
                        else replace(t, theirs=[dict(m) for m in theirs])
                    )
                    feats = turn_options(
                        t,
                        timers[q].get(t.turn),
                        policy_view,
                        policy_spreads,
                        dex,
                        tools.moves[fmt],
                        rates,
                        tools.calc,
                        odds,
                    )
                    opts[q], chances[q] = only_brought(
                        *expand_pivots(
                            {j: x for j, (x, _X) in feats.items()},
                            {
                                j: list(tools.policy.chances(X))
                                for j, (_x, X) in feats.items()
                            },
                        ),
                        four[q],
                    )
                reply_tv = None
                if private:
                    policy_dists = {
                        k: [(c, c.weight) for c in v]
                        for k, v in policy_pri.items()
                        if v
                    }
                    reply_rv = R.Resolver(
                        dex,
                        tools.moves[fmt],
                        tools.calc,
                        policy_view,
                        policy_spreads,
                        resolution=tools.resolution,
                        cap=tools.cap,
                        dists=policy_dists
                        if (
                            tools.speed_beliefs
                            or tools.spread_hits
                            or tools.spread_damage
                        )
                        else None,
                        spread_hits=tools.spread_hits,
                        spread_damage=tools.spread_damage,
                        speed_beliefs=tools.speed_beliefs,
                        switch_in=pivot_chooser(
                            tools, policy_view, policy_spreads, dex, odds
                        ),
                    )
                    reply_pub = {**pub, r: policy_view[r]}
                    reply_bw = BoardWP(
                        predict,
                        game.states[r],
                        i,
                        game.joined[r][i],
                        reply_pub,
                        dex,
                        table,
                        tools.groups,
                        context_for(i, reply_pub),
                        budget=tools.budget,
                        role=r,
                        public=True,
                    )
                    reply_tv = TurnValues(reply_rv, sides, fld, reply_bw)
            except Exception as e:  # pragma: no cover - reported, not hidden
                why = f"error: {type(e).__name__}: {str(e)[:80]}"
                yield [dict(base, role=r, skipped=why)]
                continue
            yield TurnSetup(
                base,
                s["turn"],
                TurnValues(rv, sides, fld, bw),
                bw,
                before,
                after,
                {"p1": a_p1, "p2": a_p2},
                tt,
                opts,
                chances,
                t0,
                after_board,
                only=r,
                reply_tv=reply_tv,
            )


def _analyse_preview(ps: PreviewSetup, tools: Tools) -> list[dict]:
    """Team preview's leads split as a turn is (DEFINITIONS §3): your choice
    against the typical pair, the position, their decision against their likely
    pairs, and the dice (nothing is random at team preview: only the model's
    own difference between a board and the next row)."""
    tv = ps.tv
    mixes = {r: list(zip(ps.opts[r], ps.chances[r])) for r in ("p1", "p2")}
    tv.prepare([(x, y) for x, _ in mixes["p1"] for y, _ in mixes["p2"]])
    t1, t2 = ps.taken["p1"], ps.taken["p2"]
    board = tv(t1, t2)
    recs = []
    for r, other in (("p1", "p2"), ("p2", "p1")):
        b, a = (ps.before, ps.after) if r == "p1" else (1 - ps.before, 1 - ps.after)
        alts = [[(j, 1.0)] for j, _ in mixes[r]]
        sp = decompose(
            tv.for_role(r),
            b,
            a,
            [(ps.taken[r], 1.0)],
            [(ps.taken[other], 1.0)],
            mixes[other],
            alts,
            typical=mixes[r],
        )
        best = best_choice(tv.for_role(r), alts, mixes[other], b + sp.yours)
        recs.append(
            dict(
                ps.base,
                role=r,
                unknown=0,
                choices=len(mixes[r]),
                after_board=board if r == "p1" else 1 - board,
                **asdict(sp),
                best=joint_json(best) if best else None,
            )
        )
    outs = tv.outcomes.get((t1, t2), [])
    tol = max(0.03, tools.resolution + 0.01)
    found = any(_close(o.sides, ps.actual, tol) for o in outs)
    partial = sorted(set().union(*(o.partial for o in outs))) if outs else []
    secs = time.time() - ps.t0
    for rec in recs:
        rec.update(
            found=found,
            partial=partial,
            seconds=secs,
            resolves=len(tv.outcomes),
            boards=len(ps.bw._cache),
        )
    return recs


def analyse_game(
    tag: str,
    log: str,
    fmt: str,
    tools: Tools,
    with_alternatives: bool = True,
    prev_leads: Mapping[str, frozenset[str]] | None = None,
) -> list[dict]:
    """One record per decision point (team preview, each turn and each forced
    switch, each player) of one game."""
    out: list[dict] = []
    # its own models where it has them (Week 15); each player's strength by
    # their rating (revision 15)
    tools = tools.for_format(fmt).for_game(log)
    from wpa import own_stats as O

    evidence = O.read(log)

    def collect(setups, only=None):
        records = []
        for ts in setups:
            if isinstance(ts, list):
                rows = ts
            else:
                try:
                    if isinstance(ts, PreviewSetup):
                        rows = _analyse_preview(ts, tools)
                    elif isinstance(ts, ReplacementSetup):
                        rows = _analyse_replacement(ts, tools)
                    else:
                        if only is not None:
                            ts = dataclasses.replace(ts, only=only)
                        rows = _analyse_turn(ts, tools, with_alternatives)
                except Exception as e:  # pragma: no cover - reported, not hidden
                    rows = _error(ts.base, e)
            records.extend(r for r in rows if only is None or r["role"] == only)
        return records

    if tools.hidden is not None:
        return collect(public_setups(tag, log, fmt, tools))
    if evidence is None or not (evidence["exact"] or evidence["hp"]):
        return collect(
            turn_setups(
                tag, O.strip(log), fmt, tools, forced=True, prev_leads=prev_leads
            )
        )
    role = evidence["role"]
    other = "p2" if role == "p1" else "p1"
    out = collect(
        turn_setups(tag, O.strip(log), fmt, tools, forced=True, prev_leads=prev_leads),
        other,
    )
    out += collect(
        turn_setups(
            tag, log, fmt, tools, forced=True, prev_leads=prev_leads, private_role=role
        ),
        role,
    )
    return out


_PRIORITY: dict[int, dict[str, int]] = {}


def _priorities(dex) -> dict[str, int]:
    """Each move's priority in the format's data (kept per dex)."""
    if id(dex) not in _PRIORITY:
        _PRIORITY[id(dex)] = {
            k: int((v or {}).get("priority", 0) or 0) for k, v in dex.moves.items()
        }
    return _PRIORITY[id(dex)]


def _analyse_turn(ts: TurnSetup, tools: Tools, with_alternatives: bool) -> list[dict]:
    tv = ts.tv
    roles = (ts.only,) if ts.only else ("p1", "p2")
    mixes = {}
    for r in ("p1", "p2"):
        t, opts, ch = ts.turns[r], ts.opts[r], ts.chances[r]
        taken = taken_mixture(
            t.taken,
            t.hidden,
            opts,
            ch,
            _priorities(tools.dexes[ts.base["format"]]),
            getattr(t, "megas", ()),
        )
        full = mixture({i: list(zip(opts[i], ch[i])) for i in opts})
        seed = f"{ts.base['tag']} {ts.turn} {r}"
        lk, kept = likely(full, tools.top, tools.draws, seed)
        alts = None
        usual: set = set()
        if with_alternatives and tools.alternatives != 0 and r in roles:
            alts, usual = choices_to_compare(full, tools.alternatives)
            if not (len(taken) == 1 and any(taken[0][0] == j[0][0] for j in alts)):
                alts.append(taken)
        unknown = sum(
            1 for i in opts if not isinstance(t.taken.get(i), Action) or i in t.hidden
        )
        mixes[r] = (taken, lk, kept, alts, unknown, usual)
    t1, l1, _k1, _a1, _u1, _s1 = mixes["p1"]
    t2, l2, _k2, _a2, _u2, _s2 = mixes["p2"]
    # p1's split: p1's choice against p2's likely and taken ones; p2's: p1's
    # likely and taken choices against p2's
    pairs = [(x, y) for x, _ in t1 for y, _ in l2 + t2] if "p1" in roles else []
    if "p2" in roles:
        pairs += [(x, y) for x, _ in l1 + t1 for y, _ in t2]
    # each player's typical choice against the other's likely replies
    # (DEFINITIONS §3, revision 10): one block serves both players
    if tools.typical:
        pairs += [(x, y) for x, _ in l1 for y, _ in l2]
    tv.prepare(pairs)
    plain = {"p1": l1, "p2": l2}
    # each side's likely choices: the plain model, or weighed by their worth
    # (the stronger model, Week 12 Task 3); measured strengths besides
    # "main": the strength reported (each side's own, revision 15)
    strengths: dict = {"main": getattr(tools, "main_strength", tools.strength)}
    strengths.update({s: s for s in tools.measure_strengths})
    reply_tv = ts.reply_tv or tv
    if ts.reply_tv is not None and any(not _none(s) for s in strengths.values()):
        reply_tv.prepare([(x, y) for x, _ in l1 for y, _ in l2])
    strong = {k: strong_mixes(reply_tv, plain, s) for k, s in strengths.items()}
    # the choices to compare (revision 13): a first pass against their
    # likeliest replies, then the best of it and the usual ones in full
    for r, other in (("p1", "p2"), ("p2", "p1")):
        alts, usual = mixes[r][3], mixes[r][5]
        if not alts:
            continue

        def pair(x: Joint, y: Joint, r: str = r) -> tuple[Joint, Joint]:
            return (x, y) if r == "p1" else (y, x)

        if not tools.exact_best and len(alts) > len(usual) + FINALISTS:
            lk = strong["main"][other]
            top = sorted(lk, key=lambda x: -x[1])[:SCREEN]
            tv.prepare([pair(x, y) for alt in alts for x, _ in alt for y, _ in top])
            alts = finalists(tv.for_role(r), alts, usual, lk)
        tv.prepare(
            [pair(x, y) for alt in alts for x, _ in alt for y, _ in plain[other]]
        )
        mixes[r] = (*mixes[r][:3], alts, *mixes[r][4:], len(mixes[r][3]))
    # the taken choices, their hidden parts weighed as the likely choices are
    taken_s = {
        k: strong_taken(reply_tv, {q: mixes[q][0] for q in ("p1", "p2")}, plain, s)
        for k, s in strengths.items()
    }
    recs = []
    for r, other in (("p1", "p2"), ("p2", "p1")):
        if r not in roles:
            continue
        taken, _l, _k, alts, unknown, usual, *n_all = mixes[r]
        _t, _lk, kept, _a, _u, _s, *_n = mixes[other]
        average = [a for a in alts or () if len(a) != 1 or a[0][0] in usual]
        b, a = (ts.before, ts.after) if r == "p1" else (1 - ts.before, 1 - ts.after)

        def split(s) -> Split:
            mine = taken_s[s][r]
            return decompose(
                tv.for_role(r),
                b,
                a,
                mine,
                taken_s[s][other],
                strong[s][other],
                [mine if alt is taken else alt for alt in alts] if alts else alts,
                kept,
                typical=strong[s][r] if tools.typical else None,
                average=[mine if alt is taken else alt for alt in average] or None,
            )

        sp = split("main")
        board = ts.after_board if r == "p1" else 1 - ts.after_board
        recs.append(
            dict(ts.base, role=r, unknown=unknown, after_board=board, **asdict(sp))
        )
        # VGC-101: explanatory only; never pass this into the value model.
        from wpa.plan_disruptors import describe

        if getattr(tv, "resolver", None) is not None:
            sentence = describe(
                tv.resolver.sheets,
                tv.sides,
                tv.fld,
                tools.dexes[ts.base["format"]],
                r,
                hidden=ts.only is not None,
            )
            # Empty is also recorded: the local held-out evaluation must
            # distinguish "no known disruptor" from older, unannotated rows.
            recs[-1]["plan_disruptors"] = sentence
        if tools.strength:
            recs[-1]["strength"] = tools.strength
        by_role = getattr(tools, "by_role", None)
        if by_role:  # revision 15: each player's, by their rating
            recs[-1]["strength_by_role"] = dict(by_role)
            recs[-1]["strength_line"] = dict(tools.rating_line or {})
        if tools.measure_strengths:
            recs[-1]["at_strength"] = {
                f"{s:g}": {
                    k: getattr(x, k)
                    for k in ("choice", "position", "theirs", "dice", "vs_best")
                }
                for s in tools.measure_strengths
                for x in (split(s),)
            }
        if alts:
            lk = strong["main"][other]
            best = best_choice(tv.for_role(r), alts, lk, b + sp.yours)
            recs[-1]["best"] = joint_json(best) if best else None
            # revision 13: a best choice players rarely make, and how many
            recs[-1]["best_rare"] = best is not None and best not in usual
            recs[-1]["compared"] = n_all[0] if n_all else len(alts)
            recs[-1]["valued"] = len(alts)  # in full, after the first pass
            recs[-1]["vs_best_usual"] = best_of_usual(
                tv.for_role(r), alts, usual, lk, b + sp.yours
            )
    pairs = [(x, y) for x, _ in t1 for y, _ in t2]
    outs = [o for key in pairs for o in tv.outcomes.get(key, ())]
    tol = max(0.03, tools.resolution + 0.01)
    found = any(_close(o.sides, ts.actual, tol) for o in outs)
    partial = sorted(set().union(*(o.partial for o in outs))) if outs else []
    secs = time.time() - ts.t0
    for rec in recs:
        rec.update(
            found=found,
            partial=partial,
            seconds=secs,
            resolves=len(tv.outcomes),
            boards=len(ts.bw._cache),
            valued_grid=ts.bw.grid,
        )
    return recs


def _analyse_replacement(rs: ReplacementSetup, tools: Tools) -> list[dict]:
    """A forced switch split as a turn is (DEFINITIONS §3): your decision and
    theirs (0 when only you replace), the dice whatever is random on entry and
    the model's own difference between the board and the next turn's row."""
    tv = rs.tv
    none: Mix = [((), 1.0)]
    mixes: dict[str, tuple[Mix, Mix, list[Mix] | None]] = {}
    for r in ("p1", "p2"):
        opts = rs.opts.get(r)
        if not opts:
            mixes[r] = (none, none, None)
            continue
        keys = sorted(opts)
        ch = rs.chances[r]
        taken = tuple(
            Action(i, "switch", switch_to=rs.taken[r][i])
            for i in keys
            if i in rs.taken[r]
        )
        full = mixture({i: list(zip(opts[i], ch[i])) for i in keys})
        mixes[r] = ([(taken, 1.0)], full, [[(j, 1.0)] for j, _ in full])
    one = [x for x, _ in [*mixes["p1"][0], *mixes["p1"][1]]]
    two = [y for y, _ in [*mixes["p2"][0], *mixes["p2"][1]]]
    tv.prepare([(x, y) for x in dict.fromkeys(one) for y in dict.fromkeys(two)])
    t1, t2 = mixes["p1"][0][0][0], mixes["p2"][0][0][0]
    board = tv(t1, t2)
    recs = []
    for r, other in (("p1", "p2"), ("p2", "p1")):
        taken, _full, alts = mixes[r]
        b, a = (rs.before, rs.after) if r == "p1" else (1 - rs.before, 1 - rs.after)
        sp = decompose(
            tv.for_role(r),
            b,
            a,
            taken,
            mixes[other][0],
            mixes[other][1],
            alts,
            typical=mixes[r][1],
        )
        recs.append(
            dict(
                rs.base,
                role=r,
                unknown=0,
                replacing=r in rs.opts,
                choices=len(mixes[r][1]) if r in rs.opts else 0,
                after_board=board if r == "p1" else 1 - board,
                **asdict(sp),
            )
        )
        if alts:
            best = best_choice(tv.for_role(r), alts, mixes[other][1], b + sp.yours)
            recs[-1]["best"] = joint_json(best) if best else None
    outs = tv.outcomes.get((t1, t2), [])
    tol = max(0.03, tools.resolution + 0.01)
    found = any(_close(o.sides, rs.actual, tol) for o in outs)
    partial = sorted(set().union(*(o.partial for o in outs))) if outs else []
    secs = time.time() - rs.t0
    for rec in recs:
        rec.update(
            found=found,
            partial=partial,
            seconds=secs,
            resolves=len(tv.outcomes),
            boards=len(rs.bw._cache),
        )
    return recs


def sharp_samples(
    tag: str, log: str, fmt: str, tools: Tools, most: int = 150
) -> list[SharpSample]:
    """For fitting the sharpness: at each turn, for each player whose choice the
    log shows in full, E[WP | that choice, each reply] over the opponent's replies
    (the likeliest `most`), with each reply's chance at sharpness 1."""
    out: list[SharpSample] = []
    for ts in turn_setups(tag, log, fmt, tools):
        if not isinstance(ts, TurnSetup):
            continue
        try:
            want = {}
            for r, other in (("p1", "p2"), ("p2", "p1")):
                t, opts = ts.turns[r], ts.opts[r]
                if not opts or any(
                    not isinstance(t.taken.get(i), Action) or i in t.hidden
                    for i in opts
                ):
                    continue
                taken = taken_mixture(t.taken, t.hidden, opts, ts.chances[r])
                o_opts, o_ch = ts.opts[other], ts.chances[other]
                full = mixture({i: list(zip(o_opts[i], o_ch[i])) for i in o_opts})
                top = sorted(full, key=lambda x: -x[1])[:most]
                want[r] = (taken[0][0], top)
            pairs = []
            for r, (c, top) in want.items():
                pairs += [(c, j) if r == "p1" else (j, c) for j, _ in top]
            ts.tv.prepare(pairs)
            for r, (c, top) in want.items():
                v = ts.tv.for_role(r)
                before = ts.before if r == "p1" else 1 - ts.before
                out.append(
                    SharpSample(before, [p for _, p in top], [v(c, j) for j, _ in top])
                )
        except Exception:  # pragma: no cover - a turn left out of the fit
            continue
    return out


def strength_samples(
    tag: str, log: str, fmt: str, tools: Tools, most: int = 12
) -> list[StrengthSample]:
    """For learning the opponent model's strength (Week 12 Task 3): at each
    turn, for each player whose choice the log shows in full, their `most`
    likeliest choices by the plain model, each one's worth to them against the
    other side's likely choices (as the analysis takes those), and which of them
    they made."""
    out: list[StrengthSample] = []
    for ts in turn_setups(tag, log, fmt, tools):
        if not isinstance(ts, TurnSetup):
            continue
        try:
            fulls, lks, made = {}, {}, {}
            for r in ("p1", "p2"):
                t, opts, ch = ts.turns[r], ts.opts[r], ts.chances[r]
                fulls[r] = mixture({i: list(zip(opts[i], ch[i])) for i in opts})
                seed = f"{ts.base['tag']} {ts.turn} {r}"
                lks[r], _ = likely(fulls[r], tools.top, tools.draws, seed)
                if opts and all(
                    isinstance(t.taken.get(i), Action) and i not in t.hidden
                    for i in opts
                ):
                    made[r] = taken_mixture(t.taken, t.hidden, opts, ch)[0][0]
            cands, pairs = {}, []
            for r, other in (("p1", "p2"), ("p2", "p1")):
                if r in made:
                    cands[r] = sorted(fulls[r], key=lambda x: -x[1])[:most]
                    pairs += [
                        (c, y) if r == "p1" else (y, c)
                        for c, _ in cands[r]
                        for y, _ in lks[other]
                    ]
            ts.tv.prepare(pairs)
            for r, other in (("p1", "p2"), ("p2", "p1")):
                if r not in cands:
                    continue
                joints = [j for j, _ in cands[r]]
                out.append(
                    StrengthSample(
                        [p for _, p in cands[r]],
                        worth(ts.tv.for_role(r), cands[r], lks[other]),
                        joints.index(made[r]) if made[r] in joints else -1,
                        r,
                    )
                )
        except Exception:  # pragma: no cover - a turn left out of the fit
            continue
    return out


# --------------------------------------------------------------------------
# The run and the report
# --------------------------------------------------------------------------


def sample_sets(
    logs: Path,
    splits: Mapping[str, str],
    sets: Mapping[str, int],
    split: str = "validation",
) -> dict[str, list[tuple[str, str]]]:
    """A fixed sample of sets per format from `split` (by a hash of the set id,
    so the same sets every run), with all their games. Never the test split."""
    if split == "test":
        raise ValueError("the test split is never read here")
    import hashlib

    from wpa.features import unit_of
    from wpa.formats import format_of
    from wpa.policy_data import _iter_logs

    by_unit: dict[str, dict[str, list]] = {f: {} for f in sets}
    for tag, log in _iter_logs(logs):
        if splits.get(tag) != split:
            continue  # the test split is never read
        try:
            fmt = format_of(tag)
        except Exception:
            continue
        if fmt not in sets:
            continue
        unit, n = unit_of(tag, log)
        by_unit[fmt].setdefault(unit, []).append((n, tag, log))
    out = {}
    for fmt, units in by_unit.items():
        order = sorted(
            units,
            key=lambda u: hashlib.sha256(f"wpa-attribution:{u}".encode()).hexdigest(),
        )
        out[fmt] = [
            (tag, log) for u in order[: sets[fmt]] for _n, tag, log in sorted(units[u])
        ]
    return out


def _tools(a) -> Tools:  # pragma: no cover - runs on the corpus
    import pickle

    from wpa.bring import BringModel
    from wpa.damage import Calc
    from wpa.policy import PolicyModel
    from wpa.resolver import load_moves, load_moves_file
    from wpa.spreads import UsageStore

    if a.dex_tables:
        dexes, tables = pickle.load(open(a.dex_tables, "rb"))
    else:
        from wpa.durations import load_all
        from wpa.team_sheets import load_dexes

        dexes, tables = load_dexes(a.showdown), load_all(a.showdown)
    from wpa.durations import FORMAT_MODS, showdown_for

    # each format's moves from its own copy of Showdown's code (revision 12),
    # or from a saved file
    moves = {
        f: (
            load_moves_file(Path(a.moves_dir) / f"moves_{f}.json")
            if a.moves_dir and (Path(a.moves_dir) / f"moves_{f}.json").exists()
            else load_moves(showdown_for(f, a.showdown), mod)
        )
        for f, mod in FORMAT_MODS.items()
        if f in dexes  # Week 20: a copy not built is left out (`load_dexes`)
    }
    tools = Tools(
        dexes,
        tables,
        moves,
        Calc(),
        UsageStore(a.usage),
        BringModel.load(a.bring) if Path(a.bring).exists() else None,
        PolicyModel.load(a.policy),
        wp_models(a.models, a.groups),
        a.groups,
        a.resolution,
        a.cap,
        a.top,
        a.draws,
        a.alternatives,
    )
    tools.budget = getattr(a, "budget", None) or None
    tools.typical = not getattr(a, "no_typical", False)
    tools.speed_beliefs = bool(getattr(a, "speed_beliefs", False))
    tools.strength = strength_value(a)
    tools.spread_hits = bool(getattr(a, "spread_hits", False))
    tools.spread_damage = bool(getattr(a, "spread_damage", True))
    tools.exact_best = bool(getattr(a, "exact_best", False))
    tools.measure_strengths = measure_values(a)
    if getattr(a, "hidden_sets", False):
        from wpa.hidden import SetStore

        tools.hidden = SetStore(a.usage)
        tools.predict_public = wp_models(a.public_models, a.groups)
    if getattr(a, "leads", None) and Path(a.leads).exists():
        from wpa.lead_model import LeadModel

        tools.leads = LeadModel.load(a.leads)
    if getattr(a, "replace", None) and Path(a.replace).exists():
        from wpa.replace_model import ReplaceModel

        tools.replace = ReplaceModel.load(a.replace)
    tools.by_format = own_models(a)  # Reg M-C's own (Week 15)
    # one thread for the model, set once it is loaded (its thread pool comes
    # with it): on small batches the pool costs seconds per call
    from threadpoolctl import threadpool_limits

    threadpool_limits(1)
    return tools


_W: dict = {}


def _init(a) -> None:  # pragma: no cover
    _W["tools"] = _tools(a)
    if getattr(a, "fit_sharpness", False):
        _W["tools"].policy.sharpness = 1.0  # the fit starts from the plain model


def _one_sharp(job) -> list[SharpSample]:  # pragma: no cover
    tag, log, fmt, _alt = job
    return sharp_samples(tag, log, fmt, _W["tools"])


def _one_strength(job) -> tuple[str, str, list[StrengthSample]]:  # pragma: no cover
    tag, log, fmt = job
    try:
        return tag, fmt, strength_samples(tag, log, fmt, _W["tools"])
    except Exception:  # a game left out of the fit
        return tag, fmt, []


def strength_path(a) -> Path:
    """Where a fit of the strength is saved: `--strength-out`, or beside the
    policy (`strength.json`, the one every run reads)."""
    out = getattr(a, "strength_out", None)
    return Path(out) if out else Path(a.policy).with_name("strength.json")


def per_format(a, counts) -> dict[str, int]:
    """One count per format of `--formats` (`--sets`, `--max-games`)."""
    formats = list(getattr(a, "formats", None) or ["regma", "regmb"])
    if len(counts) != len(formats):
        raise SystemExit(f"one count per format {formats}: {list(counts)}")
    return dict(zip(formats, counts))


def fit_strength_run(a) -> None:  # pragma: no cover - runs on the corpus
    """Learn the opponent model's strength on training sets (Week 12 Task 3).
    Each game's samples are kept in --strength-samples, so a stopped run
    carries on (--max-new: at most that many new games this time). The fit,
    per format and both together, is printed and saved beside the policy
    (strength.json, strength.txt). Nothing else changes: the analysis uses it
    only when asked (--strength fitted)."""
    from multiprocessing import Pool

    from wpa.ratings import ratings_from_log
    from wpa.resolver_check import done_tags

    bands = getattr(a, "rating_bands", None)
    if bands and not getattr(a, "strength_out", None):
        raise SystemExit(
            "--rating-bands measures; give it its own --strength-out, so the "
            "strength in use (strength.json) stays as it is"
        )
    splits = json.loads(Path(a.splits).read_text(encoding="utf-8"))["games"]
    if bands:  # the strength by rating (PO, 16 Nov): games band by band
        games = {
            f: [
                g
                for gs in sample_by_rating(a.logs, splits, f, bands).values()
                for g in gs
            ]
            for f in getattr(a, "formats", None) or ["regma", "regmb"]
        }
    else:
        games = sample_sets(a.logs, splits, per_format(a, a.sets), split="train")
    shown = {tag: ratings_from_log(log) for gs in games.values() for tag, log in gs}
    path = Path(a.strength_samples)
    path.parent.mkdir(parents=True, exist_ok=True)
    done = done_tags(path)  # also mends a line cut off when a run stopped
    jobs = [
        (tag, log, fmt)
        for fmt, gs in games.items()
        for tag, log in gs
        if tag not in done
    ]
    left = len(jobs)
    jobs = jobs[: a.max_new] if a.max_new else jobs
    print(f"{len(jobs)} training games to sample ({len(done)} done before)", flush=True)
    if jobs:
        with (
            open(path, "a", encoding="utf-8") as f,
            Pool(a.workers, _init, (a,)) as pool,
        ):
            for i, (tag, fmt, got) in enumerate(
                pool.imap_unordered(_one_strength, jobs), 1
            ):
                rows = [sample_row(s) for s in got]
                line = {"tag": tag, "format": fmt, "samples": rows}
                line["ratings"] = list(shown.get(tag, (None, None)))
                f.write(json.dumps(line) + "\n")
                f.flush()
                if i % 10 == 0:
                    print(f"{i}/{len(jobs)} games", flush=True)
    if len(jobs) < left:
        print(f"{left - len(jobs)} games left: the same command carries on")
    by: dict[str, list[StrengthSample]] = {f: [] for f in games}
    n_games: dict[str, int] = {f: 0 for f in by}
    rated: list[tuple[StrengthSample, int | None, str]] = []  # with its player's
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            d = json.loads(line)
            n_games[d["format"]] = n_games.get(d["format"], 0) + 1
            got = [sample_from_row(row) for row in d["samples"]]
            by.setdefault(d["format"], []).extend(got)
            pair = d.get("ratings") or [None, None]
            for s in got:
                if s.role in ("p1", "p2"):
                    rated.append((s, pair[0 if s.role == "p1" else 1], d["tag"]))
    both = [s for xs in by.values() for s in xs]
    fits = {f: fit_strength(xs) for f, xs in (*by.items(), ("both", both)) if xs}
    lines = [
        "The opponent model's strength (Week 12 Task 3), learned on training sets",
        "  each choice weighed by chance x exp(strength x its worth); the strength",
        "  that makes the choices players made likeliest",
    ]
    for f, xs in (*by.items(), ("both", both)):
        if f not in fits:
            continue
        s, curve = fits[f]
        inn = len(_in_fit(xs))
        name = {**FORMAT_NAMES, "both": "Both"}.get(f, f)
        games_f = sum(n_games.values()) if f == "both" else n_games.get(f, 0)
        lines += [
            f"{name}: {games_f} games, {len(xs)} choices, "
            f"{100 * inn / max(1, len(xs)):.0f}% among the 12 likeliest (the fit)",
            f"  the choice made against the plain model: "
            f"{100 * mean_choice(xs, 0.0):+.1f} points on average",
            f"  learned strength {s:.1f}: {100 * mean_choice(xs, s):+.1f} points; "
            f"log likelihood {log_likelihood(xs, 0.0):.0f} -> "
            f"{log_likelihood(xs, s):.0f}",
            "  the curve (strength: the choice made against the model's, points):",
            "    " + ", ".join(f"{x:.0f}: {100 * m:+.1f}" for x, m in curve[::5]),
        ]
    extra: dict = {}
    if bands and rated:
        more, extra = strength_by_rating_lines(
            [s for s, _r, _g in rated],
            [r for _s, r, _g in rated],
            [g for *_x, g in rated],
        )
        lines += more
    text = "\n".join(lines)
    print(text)
    if "both" in fits:
        out = strength_path(a)
        out.write_text(
            json.dumps(
                {
                    "strength": fits["both"][0],
                    "by_format": {f: fits[f][0] for f in fits if f != "both"},
                    "games": sum(n_games.values()),
                    "choices": len(both),
                    **extra,
                }
            )
            + "\n",
            encoding="utf-8",
        )
        out.with_suffix(".txt").write_text(text + "\n", encoding="utf-8")


def fit_run(a) -> None:  # pragma: no cover - runs on the corpus
    """Fit the opponent model's sharpness on training sets (PO decision, 6 Nov)
    and save it into the policy file."""
    from multiprocessing import Pool

    from wpa.policy import PolicyModel

    splits = json.loads(Path(a.splits).read_text(encoding="utf-8"))["games"]
    games = sample_sets(a.logs, splits, per_format(a, a.sets), split="train")
    jobs = [(tag, log, fmt, False) for fmt, gs in games.items() for tag, log in gs]
    print(f"{len(jobs)} training games", flush=True)
    samples: list[SharpSample] = []
    with Pool(a.workers, _init, (a,)) as pool:
        for i, got in enumerate(pool.imap_unordered(_one_sharp, jobs), 1):
            samples += got
            if i % 5 == 0:
                print(
                    f"{i}/{len(jobs)} games, {len(samples)} decision points", flush=True
                )
    fitted, curve = fit_sharpness(samples)
    # the PO's chosen setting, when given (6 Nov: 4; zero is out of reach)
    b = a.sharpness if a.sharpness is not None else fitted
    model = PolicyModel.load(a.policy)
    plain = mean_yours(samples, 1.0)
    model.sharpness = b
    model.save(a.policy)
    lines = [
        "Opponent model sharpness (PO decision, 6 Nov 2026), fitted on training sets",
        f"  {len(jobs)} games, {len(samples)} decision points",
        f"  your decision on average: {100 * plain:+.1f} points at sharpness 1",
        f"  closest to zero: sharpness {fitted:.2f}, "
        f"{100 * mean_yours(samples, fitted):+.1f} points",
        f"  saved: sharpness {b:.2f}, {100 * mean_yours(samples, b):+.1f} points",
        "  the curve (sharpness: your decision on average, points):",
    ]
    lines += [f"    {x:.2f}: {100 * m:+.1f}" for x, m in curve[::4]]
    text = "\n".join(lines)
    print(text)
    Path(a.policy).with_name("policy_sharpness.txt").write_text(
        text + "\n", encoding="utf-8"
    )


def _one(job) -> list[dict]:  # pragma: no cover
    tag, log, fmt, alt, prev = job
    t0 = time.time()
    recs = analyse_game(tag, log, fmt, _W["tools"], alt, prev)
    for r in recs:
        r["game_seconds"] = time.time() - t0
    return recs


def previous_leads(
    games: Sequence[tuple[str, str]],
) -> dict[str, dict[str, frozenset[str]]]:
    """For each game, each player's leads (species) in the set's previous game,
    from games in set order (as `sample_sets` gives them)."""
    from wpa.bring import leads_from_log, players
    from wpa.features import unit_of
    from wpa.team_sheets import sheets_from_log, to_id

    memory: dict[tuple[str, str], frozenset[str]] = {}
    out: dict[str, dict[str, frozenset[str]]] = {}
    for tag, log in games:
        unit, _n = unit_of(tag, log)
        names, sheets, leads = players(log), sheets_from_log(log), leads_from_log(log)
        here = {}
        for role, sheet in sheets.items():
            name = names.get(role, role)
            if (unit, name) in memory:
                here[role] = memory[(unit, name)]
            lead = leads.get(role, frozenset())
            if len(lead) == 2:
                memory[(unit, name)] = frozenset(to_id(sheet[i].species) for i in lead)
        out[tag] = here
    return out


def run(a) -> None:  # pragma: no cover - runs on the corpus
    from multiprocessing import Pool

    splits = json.loads(Path(a.splits).read_text(encoding="utf-8"))["games"]
    games = sample_sets(a.logs, splits, per_format(a, a.sets), split=a.split)
    done = set()
    if a.out.exists():
        for line in a.out.read_text(encoding="utf-8").splitlines():
            done.add(json.loads(line)["tag"])
    jobs = []
    for fmt, gs in games.items():
        cap = per_format(a, a.max_games)[fmt] if a.max_games else None
        prev = previous_leads(gs)
        for n, (tag, log) in enumerate(gs[:cap] if cap else gs):
            if tag not in done:
                jobs.append(
                    (tag, log, fmt, n % a.alternatives_every == 0, prev.get(tag, {}))
                )
    print(f"{len(jobs)} games to do ({len(done)} done before)", flush=True)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    with open(a.out, "a", encoding="utf-8") as f, Pool(a.workers, _init, (a,)) as pool:
        for i, recs in enumerate(pool.imap_unordered(_one, jobs), 1):
            if not recs:
                recs = [{"tag": "", "skipped": "no usable game"}]
            for r in recs:
                f.write(json.dumps(r) + "\n")
            f.flush()
            if i % 10 == 0:
                print(f"{i}/{len(jobs)} games", flush=True)


def _pts(xs) -> str:
    xs = np.asarray(xs, dtype=float)
    return (
        f"mean {100 * xs.mean():+.1f}, typical size {100 * np.sqrt((xs**2).mean()):.1f}"
    )


def _turn_line(pair: Mapping[str, Mapping]) -> str:
    """One turn, both players: p1's swing, then each player's split."""

    def pt(x: float) -> str:
        return f"{100 * x:+.0f}"

    r1 = pair.get("p1") or pair["p2"]
    sw = r1["after"] - r1["before"] if "p1" in pair else r1["before"] - r1["after"]
    text = f"    {REPLAY}{r1['tag']} turn {r1['turn']}: p1 {pt(sw)}"
    for role in ("p1", "p2"):
        r = pair.get(role)
        if r is None:
            continue
        if r.get("choice") is not None:
            text += (
                f"; {role} choice {pt(r['choice'])}, position {pt(r['position'])}, "
                f"theirs {pt(r['theirs'])}, dice {pt(r['dice'])}"
            )
            if r.get("vs_best") is not None:
                text += f" (vs best {pt(r['vs_best'])})"
            continue
        text += (
            f"; {role} yours {pt(r['yours'])}, theirs {pt(r['theirs'])}, "
            f"dice {pt(r['dice'])}"
        )
        if r.get("vs_best") is not None:
            text += f" (vs best {pt(r['vs_best'])}, vs average {pt(r['vs_average'])})"
    if not r1["found"]:
        text += "; the board that happened is not among the resolver's"
    if r1.get("partial"):
        text += "; partly modelled: " + ", ".join(_reason(x) for x in r1["partial"])
    return text


def _reason(code: str) -> str:
    """A resolver reason in plain words: "move:leechseed" -> "leechseed",
    "power:lastrespects" -> "lastrespects power"."""
    kind, _, what = code.partition(":")
    if not what:
        return code
    return f"{what} power" if kind == "power" else what


BIG = 0.40  # a swing over 40 points, for the table by cause
THRESHOLD = 0.03  # DEFINITIONS §10.2, revision 9: 3 points


def _by_cause(turns: Mapping) -> list[str]:
    """Turns with a swing over 40 points, by cause (Week 9's table, kept each
    week so progress can be compared), with the commonest reasons."""
    big = []
    for d in turns.values():
        r = next(iter(d.values()))
        if abs(r["after"] - r["before"]) > BIG:
            big.append(r)
    cause: dict[str, int] = {}
    reasons: dict[str, int] = {}
    for r in big:
        key = ("found, " if r["found"] else "not found, ") + (
            "partly modelled" if r.get("partial") else "fully modelled"
        )
        cause[key] = cause.get(key, 0) + 1
        for x in r.get("partial") or ():
            reasons[_reason(x)] = reasons.get(_reason(x), 0) + 1
    order = (
        "found, fully modelled",
        "found, partly modelled",
        "not found, partly modelled",
        "not found, fully modelled",
    )
    lines = [
        f"  turns with a swing over 40 points: {len(big)}; "
        + "; ".join(f"{k} {cause.get(k, 0)}" for k in order)
    ]
    if reasons:
        top = sorted(reasons.items(), key=lambda x: -x[1])[:8]
        lines.append("    commonest reasons: " + ", ".join(f"{k} {n}" for k, n in top))
    return lines


def _format_lines(name: str, rs: Sequence[Mapping], top: int) -> list[str]:
    games = len({r["tag"] for r in rs})
    every = rs
    rs = [r for r in rs if r.get("kind", "turn") == "turn"]
    ok = [r for r in rs if "skipped" not in r]
    if not ok:
        return []
    skipped: dict[str, int] = {}
    for r in rs:
        if "skipped" in r:
            key = r["skipped"].split(":")[0]
            skipped[key] = skipped.get(key, 0) + 1
    split = _has_split(ok)
    parts = ("choice", "position", "theirs", "dice") if split else PARTS8
    err = max(abs(sum(r[k] for k in parts) - (r["after"] - r["before"])) for r in ok)
    turns = {(r["tag"], r["turn"]): r["seconds"] for r in ok}
    secs = np.array(list(turns.values()))
    head = f"{name}: {games} games, {len(ok)} decision points ({len(turns)} turns)"
    used = {r.get("strength", 0) for r in ok}
    if used != {0}:
        head += (
            f"; opponent model strength {', '.join(f'{s:.3g}' for s in sorted(used))}"
        )
    by = [v for r in ok for v in (r.get("strength_by_role") or {}).values()]
    if by:  # revision 15
        head += f" (by each player's rating: {min(by):.3g} to {max(by):.3g})"
    if skipped:
        head += f"; left out: {skipped}"
    lines = [
        head,
        f"  swing (after - before): {_pts([r['after'] - r['before'] for r in ok])}",
    ]
    if split:
        lines += [
            "  your choice (against the typical choice): "
            f"{_pts([r['choice'] for r in ok])}",
            f"  the position (credited to no one): {_pts([r['position'] for r in ok])}",
        ]
    else:
        lines.append(f"  your decision: {_pts([r['yours'] for r in ok])}")
    lines += [
        f"  their decision: {_pts([r['theirs'] for r in ok])}",
        f"  the dice: {_pts([r['dice'] for r in ok])}",
    ]
    if split:
        lines.append(
            "  your decision (revision 8: your choice + the position): "
            f"{_pts([r['yours'] for r in ok])}"
        )
    lines += _strength_lines(ok)
    lines += [
        f"  the parts add up: largest error {err:.2e} (allowed 1e-3)",
        "  a part of 3 points or more (the reporting threshold): "
        + ", ".join(
            f"{PART_NAMES[k]} "
            f"{100 * np.mean([abs(r[k]) >= THRESHOLD for r in ok]):.0f}%"
            for k in parts
        ),
    ]
    alt = [r for r in ok if r.get("vs_best") is not None]
    if alt:
        vb = np.array([r["vs_best"] for r in alt])
        va = np.array([r["vs_average"] for r in alt])
        lines += [
            f"  cost vs best ({len(alt)} decision points compared): "
            f"mean {100 * vb.mean():.1f} points; best choice taken "
            f"{100 * np.mean(vb > -1e-9):.0f}%; cost of 5+ points "
            f"{100 * np.mean(vb < -0.05):.0f}%",
            f"  cost vs average{' (unweighted, as in Weeks 9 and 10)' if split else ''}"
            f": mean {100 * va.mean():+.1f} points",
        ]
    kept = np.array([r["kept"] for r in ok])
    found = 100 * np.mean([r["found"] for r in ok])
    unknown = 100 * np.mean([r["unknown"] > 0 for r in ok])
    lines += [
        f"  their replies taken exactly (the rest drawn): mean {100 * kept.mean():.0f}%"
        f" of the chance, lowest {100 * kept.min():.0f}%",
        f"  the board that happened was among the resolver's: {found:.0f}%",
        f"  a choice the log does not show (averaged): {unknown:.0f}%",
        f"  time per turn: median {np.median(secs):.1f} s, mean {secs.mean():.1f} s, "
        f"slowest {secs.max():.0f} s",
        "",
        f"  the {top} biggest swings (points; p1's swing, then each player's split):",
    ]
    turns_: dict = {}
    for r in ok:
        turns_.setdefault((r["tag"], r["turn"]), {})[r["role"]] = r
    lines[-2:-2] = _by_cause(turns_)
    big = sorted(
        turns_.values(),
        key=lambda d: (
            -abs(next(iter(d.values()))["after"] - next(iter(d.values()))["before"])
        ),
    )[:top]
    lines += [_turn_line(d) for d in big] + [""]
    if split:
        lines.append(f"  the {top} biggest choices (points; by your choice):")
        lines += [
            _choice_line(r) for r in sorted(ok, key=lambda r: -abs(r["choice"]))[:top]
        ]
        lines.append("")
    return (
        lines
        + _preview_lines(every, top)
        + _forced_lines(every, top)
        + _chain_lines(every)
    )


def _strength_lines(ok: Sequence[Mapping]) -> list[str]:
    """The split's averages at each strength measured (Week 12 Task 3)."""
    at = [r for r in ok if r.get("at_strength")]
    if not at:
        return []
    keys = sorted({k for r in at for k in r["at_strength"]}, key=float)
    lines = ["  the opponent model's strength (measured, Week 12 Task 3):"]
    for k in keys:
        xs = [r["at_strength"][k] for r in at if k in r["at_strength"]]
        best = [x["vs_best"] for x in xs if x.get("vs_best") is not None]
        line = (
            f"    strength {float(k):.3g}: "
            f"your choice {_pts([x['choice'] for x in xs])}; "
            f"their decision {_pts([x['theirs'] for x in xs])}"
        )
        if best:
            line += f"; cost vs best mean {100 * float(np.mean(best)):.1f}"
        lines.append(line)
    return lines


def _preview_lines(rs: Sequence[Mapping], top: int) -> list[str]:
    """Team preview's leads (Week 11 Task 1): the split and the biggest choices."""
    pv = [r for r in rs if r.get("kind") == "preview"]
    ok = [r for r in pv if "skipped" not in r]
    if not pv:
        return []
    skipped: dict[str, int] = {}
    for r in pv:
        if "skipped" in r and r["role"] == "p1":
            key = r["skipped"].split(":")[0]
            skipped[key] = skipped.get(key, 0) + 1
    head = (
        f"  team preview (the leads): {len({r['tag'] for r in pv})} games, "
        f"{len(ok)} decisions"
    )
    if skipped:
        head += f"; left out: {skipped}"
    lines = [head]
    if ok and _has_split(ok):
        vb = np.array([r["vs_best"] for r in ok if r.get("vs_best") is not None])
        lines += [
            "    your choice (against the typical pair): "
            f"{_pts([r['choice'] for r in ok])}",
            "    the position (credited to no one): "
            f"{_pts([r['position'] for r in ok])}",
            f"    their decision: {_pts([r['theirs'] for r in ok])}",
            f"    the dice: {_pts([r['dice'] for r in ok])}",
        ]
        if len(vb):
            lines.append(
                f"    cost vs best: mean {100 * vb.mean():.1f} points; best pair led "
                f"{100 * np.mean(vb > -1e-9):.0f}%"
            )
        lines.append(f"    the {top} biggest team-preview choices (points):")
        lines += [
            _choice_line(r) for r in sorted(ok, key=lambda r: -abs(r["choice"]))[:top]
        ]
    return lines + [""]


PARTS8 = ("yours", "theirs", "dice")
PART_NAMES = {
    "yours": "yours",
    "choice": "choice",
    "position": "position",
    "theirs": "theirs",
    "dice": "dice",
}


def _has_split(rs: Sequence[Mapping]) -> bool:
    """Whether the records carry revision 10's split (Week 11 on)."""
    return bool(rs) and all(r.get("choice") is not None for r in rs)


def _choice_line(r: Mapping) -> str:
    def pt(x: float | None) -> str:
        return "n/a" if x is None else f"{100 * x:+.0f}"

    kind = r.get("kind", "turn")
    where = (
        f"turn {r['turn']}"
        if kind == "turn"
        else "team preview"
        if kind == "preview"
        else f"after turn {r['turn']}"
    )
    text = (
        f"    {REPLAY}{r['tag']} {where}: {r['role']} choice {pt(r['choice'])}, "
        f"position {pt(r['position'])}, theirs {pt(r['theirs'])}, dice {pt(r['dice'])}"
    )
    if r.get("vs_best") is not None:
        text += f" (vs best {pt(r['vs_best'])})"
    return text


def _forced_lines(rs: Sequence[Mapping], top: int) -> list[str]:
    """Forced switches (Week 10 Task 6): the split of the player replacing, and
    the biggest decisions."""
    reps = [r for r in rs if r.get("kind") == "replacement"]
    if not reps:
        return []

    def pt(x: float | None) -> str:
        return "n/a" if x is None else f"{100 * x:+.0f}"

    skipped: dict[str, int] = {}
    for r in reps:
        if "skipped" in r and r["role"] == "p1":
            key = r["skipped"].split(":")[0]
            skipped[key] = skipped.get(key, 0) + 1
    mine = [r for r in reps if "skipped" not in r and r.get("replacing")]
    head = (
        f"  forced switches: {len({(r['tag'], r.get('point')) for r in reps})} "
        f"({len(mine)} decisions by the player replacing)"
    )
    if skipped:
        head += f"; left out: {skipped}"
    lines = [head]
    if mine:
        alt = [r for r in mine if r.get("vs_best") is not None]
        vb = np.array([r["vs_best"] for r in alt]) if alt else np.zeros(1)
        split = _has_split(mine)
        parts = ("choice", "position", "theirs", "dice") if split else PARTS8
        if split:
            lines += [
                "    your choice (against the typical choice): "
                f"{_pts([r['choice'] for r in mine])}",
                "    the position (credited to no one): "
                f"{_pts([r['position'] for r in mine])}",
            ]
        else:
            lines.append(f"    your decision: {_pts([r['yours'] for r in mine])}")
        lines += [
            f"    their decision (0 unless both replace): "
            f"{_pts([r['theirs'] for r in mine])}",
            f"    the dice: {_pts([r['dice'] for r in mine])}",
            f"    cost vs best: mean {100 * vb.mean():.1f} points; best choice taken "
            f"{100 * np.mean(vb > -1e-9):.0f}%",
            "    a part of 3 points or more: "
            + ", ".join(
                f"{PART_NAMES[k]} "
                f"{100 * np.mean([abs(r[k]) >= THRESHOLD for r in mine]):.0f}%"
                for k in parts
            ),
            f"    the {top} biggest forced-switch "
            f"{'choices' if split else 'decisions'} (points):",
        ]
        key = "choice" if split else "yours"
        big = sorted(mine, key=lambda r: -abs(r[key]))[:top]
        for r in big:
            head = f"      {REPLAY}{r['tag']} after turn {r['turn']}: {r['role']} "
            if split:
                head += f"choice {pt(r['choice'])}, position {pt(r['position'])}"
            else:
                head += f"yours {pt(r['yours'])}"
            lines.append(
                head + f", vs best {pt(r.get('vs_best'))}, dice {pt(r['dice'])}"
                f" ({r.get('choices', 0)} choices)"
            )
    return lines + [""]


def _chain_lines(rs: Sequence[Mapping]) -> list[str]:
    """DEFINITIONS §2 on every game (Week 10 Task 6), and how far the next
    point's WP is from the board as the resolver's boards are valued."""
    if not any("point" in r for r in rs):
        return []
    results = {r["tag"]: r["result"] for r in rs if "result" in r}
    cs = [c for c in chains(rs, results) if not c["forfeit"]]
    if not cs:
        return []
    lines = [
        f"  games whose decision points chain: {sum(c['chained'] for c in cs)} of "
        f"{len(cs)}; whose swings add up to the result: "
        f"{sum(c['adds_up'] for c in cs)} of {len(cs)} (within 0.001; "
        "games with no forfeit or timer)"
    ]
    gaps = [
        abs(r["after"] - r["after_board"])
        for r in rs
        if r.get("role") == "p1"
        and "skipped" not in r
        and r.get("after_board") is not None
        and r.get("kind", "turn") == "turn"
    ]
    if gaps:
        g = np.array(gaps)
        lines.append(
            "  WP at the next point vs the turn's board as the resolver's are "
            f"valued: median {100 * np.median(g):.1f} points, within 0.1 point "
            f"{100 * np.mean(g <= 0.001):.0f}% (in the dice)"
        )
    return lines + [""]


def report(path: Path, top: int = 10) -> str:
    """The Week 9 first look: per format, the parts, both costs, the checks,
    the time, and the biggest swings with their replay links."""
    text = Path(path).read_text(encoding="utf-8")
    recs = [json.loads(x) for x in text.splitlines() if x.strip()]
    lines = ["Decision versus luck (DEFINITIONS §3 and §4)", ""]
    present = {str(r.get("format")) for r in recs}
    for fmt in [*FORMAT_NAMES, *sorted(present - set(FORMAT_NAMES))]:
        if fmt in present:
            rs = [r for r in recs if r.get("format") == fmt]
            lines += _format_lines(FORMAT_NAMES.get(fmt, fmt), rs, top)
    return "\n".join(lines)


def parser():
    """The run's options (Runbook Sections 20 to 23)."""
    import argparse

    p = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else "")
    p.add_argument("--logs", type=Path, default=Path("logs_shards"))
    p.add_argument("--splits", type=Path, default=Path("splits.json"))
    p.add_argument(
        "--split",
        choices=("train", "validation"),
        default="validation",
        help="corpus review split; use train to fit exploratory adjustments",
    )
    p.add_argument("--usage", type=Path, default=Path("usage_stats"))
    p.add_argument("--bring", type=Path, default=Path("models_v4/bring.json"))
    p.add_argument("--policy", type=Path, default=Path("models_v4/policy.json"))
    p.add_argument(
        "--replace",
        type=Path,
        default=Path("models_v4/replace.json"),
        help="the forced-switch model (Week 10 Task 6); without it, not split",
    )
    p.add_argument("--models", type=Path, default=Path("models_v4"))
    p.add_argument("--groups", default="ABCDEFGHIJ")
    p.add_argument("--showdown", type=Path, default=Path("pokemon-showdown"))
    p.add_argument("--dex-tables", type=Path, default=None)
    p.add_argument("--moves-dir", type=Path, default=None)
    p.add_argument(
        "--formats",
        nargs="+",
        default=["regma", "regmb"],
        help="the formats whose sets are taken (Reg M-C: Week 15)",
    )
    p.add_argument(
        "--sets",
        type=int,
        nargs="+",
        default=[300, 199],
        help="sets, one count per format (default: Reg M-A 300, Reg M-B 199)",
    )
    p.add_argument(
        "--max-games",
        type=int,
        nargs="+",
        default=None,
        help="at most this many games per format (a timing run)",
    )
    p.add_argument(
        "--exact-best",
        action="store_true",
        help="value every choice against every likely reply (no first pass)",
    )
    p.add_argument(
        "--alternatives",
        type=int,
        default=None,
        help="compare with this many of our likeliest choices only (default: "
        "every choice the rules allow, DEFINITIONS §4 revision 13)",
    )
    p.add_argument(
        "--alternatives-every",
        type=int,
        default=1,
        help="compare in every n-th game only",
    )
    p.add_argument(
        "--top", type=int, default=6, help="their likeliest replies, exactly"
    )
    p.add_argument("--draws", type=int, default=6, help="replies drawn from the rest")
    p.add_argument("--resolution", type=float, default=0.05)
    p.add_argument(
        "--leads",
        type=Path,
        default=Path("models_v4/leads.json"),
        help="the lead model (Week 11 Task 1); without it, team preview not split",
    )
    p.add_argument(
        "--speed-beliefs",
        action="store_true",
        help="move order from each Pokemon's spread belief (Week 11 Task 2; "
        "2.6 times slower and no change measured, so off by default)",
    )
    p.add_argument(
        "--spread-hits",
        action="store_true",
        help="hits branch on the likely spreads where they decide whether the "
        "target is knocked out (Week 12 Task 4)",
    )
    p.add_argument(
        "--spread-damage",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="every hit's damage weighed over the likely spreads (Week 13 Task 1; "
        "on since the PO's decision of 14 Nov: about twice the resolver's time)",
    )
    p.add_argument(
        "--hidden-sets",
        action="store_true",
        help="the opponent's sheet hidden: each player's turns from what they "
        "knew, with --public-models (Week 12 Task 5)",
    )
    p.add_argument(
        "--public-models",
        type=Path,
        default=Path("models_v4_preview"),
        help="with --hidden-sets: the one-sided model trained with the "
        "opponent's sheet blanked",
    )
    p.add_argument(
        "--no-typical",
        action="store_true",
        help="leave out each player's typical choice (revision 8's split); "
        "only to measure what it costs",
    )
    p.add_argument(
        "--budget",
        type=int,
        default=4000,
        help="most boards valued per decision point; over it, a coarser grid "
        "(0 for no limit)",
    )
    p.add_argument("--cap", type=int, default=300)
    p.add_argument("--workers", type=int, default=2)
    p.add_argument("--out", type=Path, default=Path("reports/attribution.jsonl"))
    p.add_argument("--report", action="store_true", help="summarise --out and stop")
    p.add_argument(
        "--fit-sharpness",
        action="store_true",
        help="fit the opponent model sharpness on training sets, into --policy",
    )
    p.add_argument(
        "--sharpness",
        type=float,
        default=None,
        help="with --fit-sharpness: save this setting instead of the fitted one",
    )
    p.add_argument(
        "--strength",
        default="fitted",
        help="the opponent model's strength (DEFINITIONS §7, revision 11): "
        "'fitted', the one learned on training games (the default), a number, "
        "or 0 for revision 10's model",
    )
    p.add_argument(
        "--measure-strengths",
        nargs="*",
        default=(),
        help="record the split at these strengths too, to measure them "
        "(numbers, or 'fitted')",
    )
    p.add_argument(
        "--fit-strength",
        action="store_true",
        help="learn the opponent model's strength on training sets (--sets of them)",
    )
    p.add_argument(
        "--strength-samples", type=Path, default=Path("reports/strength_samples.jsonl")
    )
    p.add_argument(
        "--strength-out",
        type=Path,
        default=None,
        help="--fit-strength: save the fit here (default: strength.json beside the "
        "policy, the one every run reads)",
    )
    p.add_argument(
        "--rating-bands",
        type=int,
        default=None,
        help="with --fit-strength: this many training games in each rating band, "
        "and the strength by the rating of the player choosing (needs its own "
        "--strength-out)",
    )
    p.add_argument(
        "--max-new",
        type=int,
        default=None,
        help="with --fit-strength: at most this many new games this run",
    )
    return p


def main() -> None:  # pragma: no cover
    a = parser().parse_args()
    if a.fit_strength:
        fit_strength_run(a)
        return
    if a.fit_sharpness:
        fit_run(a)
        return
    if a.report:
        text = report(a.out)
        print(text)
        a.out.with_suffix(".txt").write_text(text + "\n", encoding="utf-8")
        return
    # what is missing stops the run here, not in each worker
    _ = (strength_value(a), measure_values(a))
    if a.hidden_sets and not (Path(a.public_models) / "regma").exists():
        raise SystemExit(
            f"No model trained with the opponent's sheet blanked in "
            f"{a.public_models}: train it first (Runbook Section 23)"
        )
    run(a)
    text = report(a.out)
    print(text)
    a.out.with_suffix(".txt").write_text(text + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()


__all__ = [
    "BoardWP",
    "ReplacementSetup",
    "SharpSample",
    "StrengthSample",
    "SwitchIns",
    "TurnSetup",
    "Split",
    "TurnValues",
    "analyse_game",
    "best_choice",
    "brought_four",
    "chains",
    "decompose",
    "expand_pivots",
    "expected",
    "fit_sharpness",
    "fit_strength",
    "joint_from_json",
    "joint_json",
    "likely",
    "mean_yours",
    "mixture",
    "next_point",
    "only_brought",
    "sharp_samples",
    "report",
    "taken_mixture",
    "trim",
    "wp_model",
]
