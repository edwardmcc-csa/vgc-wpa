"""When a foe will guard, from what the board shows (issue 94).

The choice model (`wpa.policy`) scores every option with one set of weights, and a
Protect has almost nothing there that differs from turn to turn. On games it had not
seen it gave a guard the same chance whether one came or not. This model asks one
question of its own: a Pokemon on the field knows Protect (or a move like it for itself
alone); does it use it this turn? The answer comes from signs on the board that a player
reads too (`SIGNS`): it guarded last turn, a foe can use Fake Out, how hard it can be
hit, a faster foe that knocks it out, Trick Room or Tailwind to wait out.

`adjusted` puts the answer in the choice model's place for the guard alone. The other
options keep their proportions among themselves, so they are guessed as before. With
whole hidden sets (`wpa.whole_sets.shared_out`) that is done for each set that holds a
guard, so a foe that may not have Protect is expected to use it less.

Two things are done differently from the choice model's own training:

* **Choices the log doesn't show count too, where they are known not to be a guard.** A
  guard comes before nearly every move. A Pokemon that fell or flinched before it could
  act had chosen something else. Learning from the shown choices alone makes guards look
  more common than they are.
* **Each player counts with a few games only**, not with hundreds.

    python -m wpa.guards build         learn the weights from the training games
    python -m wpa.guards check         ask the validation games, today's model beside it
    python -m wpa.guards build-check   both

The weights go to `reports/guards_regmd.json`, on this computer only. `--guards` in
`wpa.matches`, `wpa.ladder` and `wpa.twins` uses them; it is off by default. The test
split is never read.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import math
import random
import re
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, NamedTuple

import numpy as np

from wpa.choices import Action, Turn

FORMAT = "regmd"
DEFAULT = Path("reports/guards_regmd.json")
SCHEMA = 1
# moves that guard their user alone (Wide Guard and Quick Guard are other choices)
GUARDS = frozenset(
    {
        "protect",
        "detect",
        "spikyshield",
        "kingsshield",
        "banefulbunker",
        "silktrap",
        "burningbulwark",
        "obstruct",
    }
)
# moves whose user gains when its partner buys it a turn
SETS_UP = frozenset(
    "swordsdance nastyplot calmmind dragondance quiverdance bulkup irondefense "
    "shellsmash tailglow bellydrum coil cosmicpower agility rockpolish trickroom "
    "tailwind auroraveil reflect lightscreen shiftgear victorydance growth workup "
    "curse stockpile acidarmor amnesia geomancy torchsong electroshot "
    "meteorbeam".split()
)
# every sign, in plain words, from the side of the Pokemon that may guard
SIGNS = {
    "again": "it guarded last turn",
    "fake_out": "a foe can use Fake Out",
    "danger": "how hard it can be hit (share of its HP)",
    "falls_first": "a faster foe knocks it out (chance)",
    "two_can_fell": "both foes can knock it out",
    "one_foe": "only one foe is out",
    "boosted": "its attack is raised",
    "dropped": "its attack is lowered",
    "partner_fake_out": "its partner can use Fake Out",
    "partner_again": "its partner guarded last turn",
    "partner_new": "its partner just came in",
    "partner_falls": "its partner can be knocked out (chance)",
    "partner_sets_up": "its partner is new and has a move to set up",
    "room_against": "Trick Room is up and it moves last",
    "room_ends": "that Trick Room ends this turn",
    "room_for": "Trick Room is up and it moves first",
    "wind_against": "the foes have Tailwind",
    "wind_ends": "that Tailwind ends this turn",
    "wind_for": "its side has Tailwind",
    "foes_perish": "a Perish count runs on a foe",
    "perishes": "a Perish count runs on it",
    "moves_first": "it moves before both foes",
    "leftovers": "it holds Leftovers",
    "health": "its HP",
    "foe_again": "a foe guarded last turn",
    "foe_new": "a foe just came in",
    "has_guarded": "it has guarded earlier in the game",
    "never_guards": "three turns or more out, and never a guard",
}
RIDGE = 1e-4

Hits = Mapping[tuple[int, int], tuple[float, float]]
Speed = Mapping[str, Mapping[int, float]]


class Habit(NamedTuple):
    """The turns so far on which a Pokemon was seen to act, and those with a guard."""

    turns: int = 0
    guards: int = 0


def is_guard(a: Any) -> bool:
    return isinstance(a, Action) and a.kind == "move" and a.move in GUARDS


def habit(turns: Iterable[Turn], role: str, i: int, before: int) -> Habit:
    """What Pokemon `i` of `role` did on the turns before turn `before`."""
    did = [
        t.taken[i]
        for t in turns
        if t.role == role and t.turn < before and isinstance(t.taken.get(i), Action)
    ]
    return Habit(len(did), sum(map(is_guard, did)))


def _out(side: Sequence[Mapping]) -> list[int]:
    return [i for i, m in enumerate(side) if m["active"] and not m["fainted"]]


def _left(spans: Iterable, effect: str, target: str) -> int:
    """The turns left of an effect, the fewest it can be; 0 when it isn't up."""
    return max(
        (lo for e, t, lo, _hi in spans if e == effect and t == target), default=0
    )


def signs(
    t: Turn,
    i: int,
    timers: Any,
    sheets: Mapping[str, Sequence],
    hits: Hits,
    speed: Speed,
    habit: Habit = Habit(),
) -> dict[str, float]:
    """The signs (`SIGNS`) for Pokemon `i` of `t.role` at the start of turn `t`.
    `hits`: (ours, theirs) -> the hardest hit that foe has for it, as a share of its
    HP, and its chance to knock it out. `speed`: "ours" and "theirs", by position."""
    me, other = t.ours[i], "p2" if t.role == "p1" else "p1"
    foes = _out(t.theirs)
    mate = next((k for k in _out(t.ours) if k != i), None)
    ours, theirs, field = (
        (timers.ours, timers.theirs, timers.field) if timers else ((), (), ())
    )
    room = _left(field, "trickroom", "field")
    wind, their_wind = (_left(x, "tailwind", "side") for x in (ours, theirs))
    again = me.get("protect_streak", 0) > 0

    def first(k: int) -> bool:
        """Does it move before the foe `k`, both using a move of priority 0?"""
        a, b = speed["ours"].get(i, 0.0), speed["theirs"].get(k, 0.0)
        return a < b if room else a > b

    def fresh(m: Mapping) -> bool:
        return not m.get("moved")

    def fake_out(role: str, k: int, m: Mapping) -> bool:
        return fresh(m) and "fakeout" in sheets[role][k].moves

    mine = {k: hits.get((i, k), (0.0, 0.0)) for k in foes}
    order = [first(k) for k in foes]
    boosts = me.get("boosts") or {}
    attack = [boosts.get(x, 0) for x in ("atk", "spa")]
    partner = t.ours[mate] if mate is not None else None
    later = t.turn > 1
    out = dict.fromkeys(SIGNS, 0.0)
    out.update(
        again=again,
        fake_out=not again and any(fake_out(other, k, t.theirs[k]) for k in foes),
        danger=min(1.0, max((x for x, _ko in mine.values()), default=0.0)),
        falls_first=0.0
        if again
        else max(
            (ko for (_x, ko), f in zip(mine.values(), order) if not f), default=0.0
        ),
        two_can_fell=sum(ko > 0.5 for _x, ko in mine.values()) == 2,
        one_foe=len(foes) == 1,
        boosted=max(attack) > 0,
        dropped=min(attack) < 0,
        room_against=room > 0 and not any(order),
        room_ends=room == 1 and not any(order),
        room_for=room > 0 and all(order),
        wind_against=their_wind > 0,
        wind_ends=their_wind == 1,
        wind_for=wind > 0,
        foes_perish=any(t.theirs[k].get("perish") for k in foes),
        perishes=bool(me.get("perish")),
        moves_first=bool(order) and all(order),
        leftovers=me.get("item") == "leftovers",
        health=me["hp_fraction"],
        foe_again=any(t.theirs[k].get("protect_streak", 0) > 0 for k in foes),
        foe_new=later and any(fresh(t.theirs[k]) for k in foes),
        has_guarded=not again and habit.guards > 0,
        never_guards=habit.turns >= 3 and not habit.guards,
    )
    if partner is not None and mate is not None:
        moves = sheets[t.role][mate].moves
        out.update(
            partner_fake_out=fake_out(t.role, mate, partner),
            partner_again=partner.get("protect_streak", 0) > 0,
            partner_new=later and fresh(partner),
            partner_falls=max(
                (hits.get((mate, k), (0, 0))[1] for k in foes), default=0
            ),
            partner_sets_up=fresh(partner) and any(m in SETS_UP for m in moves),
        )
    return {k: float(v) for k, v in out.items()}


def measured(
    t: Turn, timers: Any, sheets: Mapping, spreads: Mapping, dex, moves: Mapping, calc
) -> tuple[Hits, Speed]:
    """From the damage calculator: the foes' hardest hits on each Pokemon of `t.role`
    that is out, and everyone's Speed, with the most likely spreads."""
    from wpa.features import _field
    from wpa.policy import SPREAD, DamageInfo
    from wpa.spreads import default_spread, speed_request

    role, other = t.role, "p2" if t.role == "p1" else "p1"
    field = _field(timers) if timers else {}
    board = {"our_pokemon": t.theirs, "opp_pokemon": t.ours}
    theirs = DamageInfo(board, sheets, other, spreads, dex, calc, field)
    mine, foes = _out(t.ours), _out(t.theirs)
    hits: dict[tuple[int, int], tuple[float, float]] = {}
    for i in mine:
        for k in foes:
            best = (0.0, 0.0)
            for move in sheets[other][k].moves:
                facts = moves.get(move) or {}
                if facts.get("category") == "Status":
                    continue
                spread = facts.get("target") in SPREAD
                best = max(best, theirs.share(k, move, ("foe", i), spread))
            hits[i, k] = best

    def ask(r: str, k: int, st: Mapping, spans) -> dict:
        m = sheets[r][k]
        spread = spreads.get((r, k)) or default_spread(
            m.nature, (dex.species.get(m.species) or {}).get("baseStats")
        )
        wind = _left(spans, "tailwind", "side") > 0
        return speed_request(m, st, spread, dex, field, wind)

    asked = [ask(role, i, t.ours[i], timers.ours if timers else ()) for i in mine] + [
        ask(other, k, t.theirs[k], timers.theirs if timers else ()) for k in foes
    ]
    got = [float(a.get("speed", 0)) for a in calc.run(asked)]
    speed = {
        "ours": dict(zip(mine, got[: len(mine)])),
        "theirs": dict(zip(foes, got[len(mine) :])),
    }
    return hits, speed


# --------------------------------------------------------------------------
# The model
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class GuardModel:
    """The chance of a guard: the signs' weights added up, as log-odds."""

    weights: dict[str, float]
    base: float

    def chance(self, x: Mapping[str, float]) -> float:
        z = self.base + math.fsum(w * x[k] for k, w in self.weights.items())
        return 1.0 / (1.0 + math.exp(-z))

    def save(self, path: Path, **more) -> None:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        data = {
            "schema": SCHEMA,
            "format": FORMAT,
            "base": self.base,
            "weights": self.weights,
            **more,
        }
        path.write_text(json.dumps(data, indent=1), encoding="utf-8")

    @classmethod
    def load(cls, path: Path) -> GuardModel:
        d = json.loads(Path(path).read_text(encoding="utf-8"))
        same = d.get("schema") == SCHEMA and d.get("format") == FORMAT
        if not same or list(d["weights"]) != list(SIGNS):
            raise ValueError(
                f"{path} doesn't fit this version: build it again with "
                "python -m wpa.guards build"
            )
        return cls(d["weights"], d["base"])


def fit(rows: Sequence[tuple[Mapping[str, float], bool]]) -> GuardModel:
    """Maximum likelihood with a small ridge: (signs, whether a guard came)."""
    from scipy.optimize import minimize

    X = np.array([[x[k] for k in SIGNS] for x, _y in rows], dtype=float)
    y = np.array([bool(y) for _x, y in rows], dtype=float)
    X = np.column_stack([X, np.ones(len(X))])
    keep = np.append(np.ones(len(SIGNS)), 0.0)  # the average is not pulled to zero

    def loss(w):
        z = X @ w
        total = np.logaddexp(0.0, z).mean() - (y * z).mean()
        slope = X.T @ (1.0 / (1.0 + np.exp(-z)) - y) / len(y)
        return total + 0.5 * RIDGE * float(keep @ w**2), slope + RIDGE * keep * w

    found = minimize(loss, np.zeros(X.shape[1]), jac=True, method="L-BFGS-B")
    *weights, base = (float(v) for v in found.x)
    return GuardModel(dict(zip(SIGNS, weights)), base)


def adjusted(
    options: Sequence[Action], chances: Sequence[float], guard: float
) -> list[float]:
    """The options' chances with a guard as likely as `guard`; the guards among
    themselves, and the other options among themselves, keep their proportions."""
    is_one = [is_guard(a) for a in options]
    now = math.fsum(p for p, g in zip(chances, is_one) if g)
    rest = math.fsum(p for p, g in zip(chances, is_one) if not g)
    if now <= 0 or rest <= 0:
        return list(chances)
    return [
        p * (guard / now if g else (1 - guard) / rest) for p, g in zip(chances, is_one)
    ]


def foreseen(
    model: Any,
    turns: Sequence[Turn],
    t: Turn,
    timers: Any,
    sheets: Mapping,
    spreads: Mapping,
    dex,
    moves: Mapping,
    calc,
    options: Mapping[int, Sequence[Action]],
) -> dict[int, float]:
    """The chance that each Pokemon of `t.role` guards this turn, for those that have a
    guard among their `options`: as often as it does when its set holds one. `turns`:
    the game so far (`wpa.choices.turns`)."""
    who = [i for i, o in options.items() if any(map(is_guard, o))]
    if not who:
        return {}
    hits, speed = measured(t, timers, sheets, spreads, dex, moves, calc)
    out = {}
    for i in who:
        x = signs(t, i, timers, sheets, hits, speed, habit(turns, t.role, i, t.turn))
        out[i] = model.chance(x)
    return out


def with_guards(tools, path: Path):
    """`tools` with the opponent's guards foreseen from the board."""
    model = GuardModel.load(path)
    print(f"The opponent's guards are foreseen from the board ({path})")
    return replace(tools, guards=model)


def add_switch(p: argparse.ArgumentParser) -> None:
    p.add_argument(
        "--guards",
        nargs="?",
        type=Path,
        const=DEFAULT,
        default=None,
        metavar="FILE",
        help="when a foe will use Protect, from what the board shows (issue 94; "
        "built with `python -m wpa.guards build`)",
    )


# --------------------------------------------------------------------------
# The games
# --------------------------------------------------------------------------


def guarded(t: Turn, i: int, others_moved: bool) -> bool | None:
    """Did Pokemon `i` choose a guard? None when nobody can say. A guard comes before
    nearly every move, so one that fell or flinched before it acted chose otherwise."""
    a = t.taken.get(i)
    if isinstance(a, Action):
        return is_guard(a)
    if a in ("fainted", "notarget", "confused"):
        return False
    if a == "cant":
        return False if t.why.get(i) == "flinch" else None
    return False if a == "none" and others_moved else None


def games(
    logs: Path, splits: Path, split: str, most: int, each: int
) -> Iterator[tuple[str, str]]:
    """At most `most` games of a split in a fixed random order, at most `each` of any
    player. The test split is never read."""
    if split not in ("train", "validation"):
        raise ValueError("only training and validation games; the test split is closed")
    where = json.loads(Path(splits).read_text(encoding="utf-8"))["games"]
    rows = []
    for path in sorted(Path(logs).glob("part-*.jsonl.gz")):
        with gzip.open(path, "rt", encoding="utf-8") as f:
            for line in f:
                r = json.loads(line)
                if where.get(r["tag"]) == split and FORMAT in r["tag"]:
                    rows.append((r["tag"], r["log"]))
    rows.sort(key=lambda r: hashlib.sha256(f"guards {r[0]}".encode()).hexdigest())
    seen: Counter[str] = Counter()
    given = 0
    for tag, log in rows:
        names: dict[str, str] = {}
        for m in re.finditer(r"^\|player\|(p[12])\|([^|\n]+)", log, re.M):
            names.setdefault(m[1], m[2].strip().lower())
        if len(names) < 2 or any(seen[n] >= each for n in names.values()):
            continue
        if given >= most:
            return
        seen.update(names.values())
        given += 1
        yield tag, log


class Chance(NamedTuple):
    """One Pokemon that could guard: the signs, whether it did, today's number, and the
    chance today's model gave to the choice made, where the log shows it."""

    signs: dict[str, float]
    came: bool
    said: float | None = None
    made: float | None = None


class Tools(NamedTuple):
    """What reading a game takes."""

    dex: Any
    moves: Mapping
    table: Any
    calc: Any
    store: Any
    bring: Any = None
    policy: Any = None


def chances_in(tag: str, log: str, tools: Tools) -> list[Chance]:
    """Every chance to guard in one game with both sheets known. Without a choice model
    in `tools`, no numbers of today."""
    from wpa import choices as C
    from wpa import decisions as D
    from wpa.policy_data import _timers_by_turn, game_tools, turn_options

    dex, moves, calc, policy = tools.dex, tools.moves, tools.calc, tools.policy
    sheets, spreads, odds = game_tools(tag, log, FORMAT, tools.store, tools.bring, dex)
    if set(sheets) != {"p1", "p2"}:
        return []
    game = D.build_game(log, tools.table)
    timers = {r: _timers_by_turn(game, r) for r in ("p1", "p2")}
    turns = C.turns(log, dex)
    moved = {
        t.turn
        for t in turns
        for a in t.taken.values()
        if a in ("fainted", "notarget") or (isinstance(a, Action) and a.kind == "move")
    }
    out = []
    for t in turns:
        foe = sheets["p2" if t.role == "p1" else "p1"]
        listed = C.options(t.ours, t.theirs, sheets[t.role], dex, None, foe)
        came = {
            i: guarded(t, i, t.turn in moved)
            for i, options in listed.items()
            if any(map(is_guard, options)) and not all(map(is_guard, options))
        }
        came = {i: y for i, y in came.items() if y is not None}
        if not came:
            continue
        j = timers[t.role].get(t.turn)
        hits, speed = measured(t, j, sheets, spreads, dex, moves, calc)
        now = {}
        if policy is not None:
            rates = policy.rates.get(FORMAT, {})
            now = turn_options(t, j, sheets, spreads, dex, moves, rates, calc, odds)
        for i, y in came.items():
            seen = habit(turns, t.role, i, t.turn)
            x = signs(t, i, j, sheets, hits, speed, seen)
            said = made = None
            if policy is not None and i in now:
                options, X = now[i]
                p = policy.chances(X)
                said = float(sum(v for a, v in zip(options, p) if is_guard(a)))
                a = t.taken.get(i)
                if isinstance(a, Action) and i not in t.hidden:
                    a = C.base(a)
                    made = float(p[options.index(a)]) if a in options else None
            out.append(Chance(x, y, said, made))
    return out


def ranked(rows: Sequence[tuple[float, bool]]) -> float:
    """How often a chance with a guard has the higher number than one without: 0.5 is a
    coin toss, 1 is perfect."""
    p = np.array([a for a, _y in rows])
    y = np.array([b for _a, b in rows], dtype=bool)
    if y.all() or not y.any():
        return 0.5
    _v, at, n = np.unique(p, return_inverse=True, return_counts=True)
    rank = (np.cumsum(n) - (n - 1) / 2)[at]
    yes = int(y.sum())
    return float((rank[y].sum() - yes * (yes + 1) / 2) / (yes * (len(y) - yes)))


def measures(rows: Sequence[tuple[Chance, float]]) -> dict[str, float]:
    """Today's numbers and the new ones on the same chances: (a chance, the new one)."""
    came = np.array([c.came for c, _p in rows], dtype=float)
    out: dict[str, float] = {"came": float(came.mean())}
    for name, p in (
        ("today", np.array([c.said for c, _p in rows], dtype=float)),
        ("new", np.array([p for _c, p in rows], dtype=float)),
    ):
        yes, no = p[came == 1], p[came == 0]
        out[f"{name}_mean"] = float(p.mean())
        out[f"{name}_when_it_came"] = float(yes.mean())
        out[f"{name}_when_not"] = float(no.mean())
        out[f"{name}_gap"] = float(yes.mean() - no.mean())
        out[f"{name}_error"] = float(((p - came) ** 2).mean())
        out[f"{name}_ranked"] = ranked(list(zip(p, came == 1)))
    logs: dict[str, list[float]] = {"today": [], "new": []}
    for c, p in rows:
        if c.made is None or c.said is None or not 0 < c.said < 1:
            continue
        logs["today"].append(math.log(max(c.made, 1e-12)))
        scale = p / c.said if c.came else (1 - p) / (1 - c.said)
        logs["new"].append(math.log(max(c.made * scale, 1e-12)))
    for name in ("today", "new"):
        if logs[name]:
            out[f"{name}_choice"] = float(np.mean(logs[name]))
    return out


def interval(
    groups: Sequence[Sequence],
    value: Callable[[Sequence], float],
    rounds: int = 300,
    seed: int = 94,
) -> tuple[float, float]:
    """The middle 95% of `value` when whole groups (sets of games) are drawn again."""
    rng = random.Random(seed)
    got = sorted(
        value([x for g in rng.choices(groups, k=len(groups)) for x in g])
        for _ in range(rounds)
    )
    return got[int(0.025 * rounds)], got[int(0.975 * rounds) - 1]


BANDS = (0.0, 0.05, 0.1, 0.15, 0.2, 0.3, 0.4, 0.5, 1.01)


def report(
    groups: Sequence[Sequence[tuple[Chance, float]]], rounds: int = 300
) -> tuple[str, dict]:
    """The check in words and in numbers; `groups`: the chances by set of games."""
    rows = [x for g in groups for x in g]
    m = measures(rows)
    grows = interval(groups, lambda r: _gap_grows(r), rounds)
    less = interval(groups, lambda r: _error_falls(r), rounds)
    lines = [
        f"{len(rows)} chances to guard in {len(groups)} sets; a guard came on "
        f"{100 * m['came']:.1f}%",
        "",
        f"{'':46}{'today':>9}{'new':>9}",
        f"{'expected on average':46}{100 * m['today_mean']:8.1f}%"
        f"{100 * m['new_mean']:8.1f}%",
        f"{'expected when a guard came':46}{100 * m['today_when_it_came']:8.1f}%"
        f"{100 * m['new_when_it_came']:8.1f}%",
        f"{'expected when none came':46}{100 * m['today_when_not']:8.1f}%"
        f"{100 * m['new_when_not']:8.1f}%",
        f"{'told apart (0.5 a coin toss, 1 perfect)':46}{m['today_ranked']:9.2f}"
        f"{m['new_ranked']:9.2f}",
        f"{'squared error (lower is better)':46}{m['today_error']:9.4f}"
        f"{m['new_error']:9.4f}",
        f"{'mean log chance of the choice made':46}{m.get('today_choice', 0):9.3f}"
        f"{m.get('new_choice', 0):9.3f}",
        "",
        "The gap between a guard and none grows by "
        f"{100 * (m['new_gap'] - m['today_gap']):.1f} points "
        f"({100 * grows[0]:.1f} to {100 * grows[1]:.1f}); the squared error falls by "
        f"{m['today_error'] - m['new_error']:.4f} ({less[0]:.4f} to {less[1]:.4f}).",
        "",
        f"{'The new model says':24}{'chances':>9}{'a guard came':>14}",
    ]
    for lo, hi in zip(BANDS, BANDS[1:]):
        band = [c.came for c, p in rows if lo <= p < hi]
        if band:
            name = f"{100 * lo:.0f} to {100 * min(hi, 1):.0f}%"
            lines.append(f"{name:24}{len(band):9}{100 * np.mean(band):13.1f}%")
    gates = {
        "the gap grows for sure": grows[0] > 0,
        "the average is closer than today": abs(m["new_mean"] - m["came"])
        <= abs(m["today_mean"] - m["came"]),
        "the choices made are no less likely": m.get("new_choice", 0)
        >= m.get("today_choice", 0),
    }
    lines += ["", *(f"{'PASS' if ok else 'FAIL'}  {k}" for k, ok in gates.items())]
    numbers = {**m, "gap_grows": grows, "error_falls": less, "gates": gates}
    return "\n".join(lines), {**numbers, "chances": len(rows), "sets": len(groups)}


def _gap_grows(rows) -> float:
    m = measures(rows)
    return m["new_gap"] - m["today_gap"]


def _error_falls(rows) -> float:
    m = measures(rows)
    return m["today_error"] - m["new_error"]


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="When a foe will guard, from what the board shows (issue 94)."
    )
    p.add_argument("what", choices=("build", "check", "build-check"))
    p.add_argument("--logs", type=Path, default=Path("data_md2/logs"))
    p.add_argument("--splits", type=Path, default=Path("data_md2/splits.json"))
    p.add_argument("--showdown", type=Path, default=Path("pokemon-showdown"))
    p.add_argument("--usage", type=Path, default=Path("usage_stats"))
    p.add_argument(
        "--models",
        type=Path,
        default=Path("models_v4/regmd"),
        help="check: the folder with today's policy.json and bring.json",
    )
    p.add_argument("--games", type=int, default=6000, help="build: at most so many")
    p.add_argument("--val-games", type=int, default=2000, help="check: the same")
    p.add_argument("--each", type=int, default=6, help="at most, of any one player")
    p.add_argument("--file", type=Path, default=DEFAULT)
    p.add_argument("--report", type=Path, default=Path("reports/guards_check.txt"))
    return p


def main(argv: Sequence[str] | None = None) -> None:  # pragma: no cover - real games
    from wpa.bring import BringModel
    from wpa.damage import Calc, for_format
    from wpa.durations import FORMAT_MODS, load_all, showdown_for
    from wpa.features import unit_of
    from wpa.policy import PolicyModel
    from wpa.resolver import load_moves
    from wpa.spreads import UsageStore
    from wpa.team_sheets import load_dex

    a = parser().parse_args(argv)
    code, mod = showdown_for(FORMAT, a.showdown), FORMAT_MODS[FORMAT]
    with Calc() as calc:
        tools = Tools(
            load_dex(code, mod),
            load_moves(code, mod),
            load_all(a.showdown)[FORMAT],
            for_format(calc, FORMAT),
            UsageStore(a.usage),
        )

        def read(split: str, most: int, tools: Tools) -> dict[str, list[Chance]]:
            by: dict[str, list[Chance]] = defaultdict(list)
            n = 0
            for n, (tag, log) in enumerate(
                games(a.logs, a.splits, split, most, a.each), start=1
            ):
                by[unit_of(tag, log)[0]] += chances_in(tag, log, tools)
                if n % 500 == 0:
                    print(f"  {n} games", flush=True)
            print(f"{n} {split} games read, {sum(map(len, by.values()))} chances")
            return by

        if a.what != "check":
            got = read("train", a.games, tools)
            rows = [(c.signs, c.came) for v in got.values() for c in v]
            model = fit(rows)
            model.save(a.file, chances=len(rows), sets=len(got))
            print(f"Saved {a.file}. What each sign does to the odds of a guard:")
            for k, w in sorted(model.weights.items(), key=lambda kv: -abs(kv[1])):
                print(f"  x{math.exp(w):5.2f}  {SIGNS[k]}")
        if a.what == "build":
            return
        model = GuardModel.load(a.file)
        today = tools._replace(
            policy=PolicyModel.load(a.models / "policy.json"),
            bring=BringModel.load(a.models / "bring.json"),
        )
        got = read("validation", a.val_games, today)
    text, numbers = report(
        [[(c, model.chance(c.signs)) for c in v] for v in got.values() if v]
    )
    print("\n" + text)
    a.report.parent.mkdir(parents=True, exist_ok=True)
    a.report.write_text(text + "\n", encoding="utf-8")
    a.report.with_suffix(".json").write_text(json.dumps(numbers), encoding="utf-8")
    if not all(numbers["gates"].values()):
        raise SystemExit("The check did not pass: keep the switch off.")


if __name__ == "__main__":  # pragma: no cover
    main()
