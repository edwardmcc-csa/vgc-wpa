"""Scripted sparring partners for the archetypes the bot meets on the ladder
(issue 13, the PO's scope: sun, rain, sand, snow, Trick Room, balance, hyper
offense and setup; Perish Trap is `perish_player.py`).

Each plays a team of its kind by a few rules, as a strong player of that kind
would at the level of detail the rules can see. `plan` decides on a plain
description of the turn (`View`), so the rules are tested without a server;
`SparringPlayer` reads poke_env's battle into one and turns the plan into
Showdown's choice, the way `PerishPlayer` does.

- **Weather** (sun, rain, sand, snow): the setter leads (ability or move) with
  the hardest hitter; the weather goes up on turn 1 and, when someone
  overwrites it, a bench setter comes in; Fake Out on a Pokemon's first turn;
  otherwise the strongest attack.
- **Room** (Trick Room): a Trick Room user leads with a Fake Out or redirect
  partner; the room goes up when it is down and is never used while it is up
  (that would end it); a fast Pokemon swaps for a slow one on the bench while
  it runs; the slowest hitters are brought.
- **Balance**: Fake Out and a pivot lead; a hurt Pokemon pivots out or leaves
  for the bench (Intimidate first); otherwise the strongest attack.
- **Offense**: the fastest hitters and Tailwind lead; Tailwind, Fake Out, a
  spread move when both foes are up; never Protects or switches unless forced.
- **Setup** (protect the queen): a Follow Me or Rage Powder user covers a
  partner that sets up (to +2); then both attack.

These are scripted stand-ins: they play the plan, not the game. A win against
them is not evidence of how the bot does against people who play these teams
(issue 13; gate 5 of docs/COMPETITIVE-BENCHMARK.md)."""

from __future__ import annotations

import random
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Protocol

# --------------------------------------------------------------------------
# What each kind of player knows how to do
# --------------------------------------------------------------------------

MOVE_WEATHER = {
    "sunnyday": "sun",
    "raindance": "rain",
    "sandstorm": "sand",
    "snowscape": "snow",
    "chillyreception": "snow",
}
ABILITY_WEATHER = {
    "drought": "sun",
    "orichalcumpulse": "sun",
    "drizzle": "rain",
    "sandstream": "sand",
    "snowwarning": "snow",
}
REDIRECTS = ("followme", "ragepowder")
PIVOTS = ("uturn", "voltswitch", "flipturn", "partingshot")
SETUP_MOVES = frozenset(
    {
        "swordsdance",
        "nastyplot",
        "dragondance",
        "calmmind",
        "quiverdance",
        "bulkup",
        "shellsmash",
        "tailglow",
        "bellydrum",
        "victorydance",
        "coil",
        "workup",
        "growth",
        "geomancy",
    }
)
HURT = 0.4  # below this a Pokemon is "hurt": balance pivots it out
HEALTHY = 0.5  # a bench Pokemon this healthy may come in; a setup attacker
#                this healthy sets up
FAST = 90  # base Speed from which a Pokemon is "fast" under Trick Room
SLOWER_BY = 40  # a bench Pokemon this much slower is worth the swap
BOOSTED = 2  # attacking stages a setup attacker wants before it attacks
PROTECTS = frozenset(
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
HEALS = (
    "lifedew",
    "junglehealing",
    "healpulse",
    "pollenpuff",
    "recover",
    "roost",
    "softboiled",
    "slackoff",
    "milkdrink",
    "moonlight",
    "synthesis",
    "morningsun",
    "shoreup",
    "strengthsap",
    "wish",
)


@dataclass(frozen=True)
class Style:
    kind: str  # weather, room, balance, offense, setup
    weather: str = ""


@dataclass(frozen=True)
class Mix:
    """How often people of the archetype play each part of the plan, so the
    sparring player is not the same every game (`sparring_fidelity.py`).

    19 Dec: set from Reg M-D ladder sides rated 1100+ of each archetype in the
    corpus (2-6 Dec). The scripted players had never Protected and always
    opened the same way; people Protect in 12-20% of their choices, lead the
    weather setter in 25-49% of games and play the plan's turn-1 move in 4-68%.

    20 Dec: reset from sides rated 1300+ in the corpus and the 30,813 games
    downloaded since (139 to 2,176 games an archetype), against what the
    players did in 40 games each: the 19 Dec turn-1 Follow Me rate (4%, 26
    games) was 39% at 1300+; spread moves, switching and putting the weather
    back were added (the players used spread moves in 0-2% of their attacks
    where people use 13-20%, hyper offense 48% where people use 18%; switched
    in 0-5% of choices where people switch in 8-11%; never put rain or sun
    back where people do in 56-59% of games where it was replaced). Each rate
    is scaled by what the players did with the last one."""

    lead: float = 1.0  # weather: the setter leads
    key: float = 1.0  # the plan's own move on a Pokemon's first turn
    setup: float = 1.0  # setup: the setup move on its first turn
    fakeout: float = 1.0  # Fake Out on a Pokemon's first turn
    protect: float = 0.0  # Protect, each choice it can (not every Pokemon has
    #                       it, nor every turn, so above people's share)
    spread: float = 0.0  # a spread move before the strongest attack
    single: float = 0.0  # the strongest single-target attack before a spread
    switch: float = 0.0  # switch to a healthy bench Pokemon, not on its first turn
    back: float = 0.0  # weather: its setter leaves so it can come back and put
    #                    the weather back (no other setter on the bench)


MIX = {
    "sun": Mix(lead=0.36, key=0.77, fakeout=0.55, protect=0.23, spread=0.3, back=0.6),
    "rain": Mix(lead=0.42, key=0.99, fakeout=1.0, protect=0.16, spread=0.2, back=0.6),
    "sand": Mix(lead=0.25, key=1.0, fakeout=0.41, protect=0.16, back=0.5),
    "snow": Mix(lead=0.62, key=0.82, fakeout=0.54, protect=0.21, switch=0.05, back=0.6),
    "room": Mix(key=0.33, fakeout=0.48, protect=0.17, spread=0.25, switch=0.05),
    "balance": Mix(fakeout=0.50, protect=0.21, spread=0.25, switch=0.09),
    "offense": Mix(key=0.28, fakeout=0.94, protect=0.24, single=0.45, switch=0.08),
    "setup": Mix(
        key=0.45, setup=0.28, fakeout=0.46, protect=0.18, spread=0.15, switch=0.11
    ),
}


class Dice(Protocol):
    def random(self) -> float: ...


STYLES = {
    "sun": Style("weather", "sun"),
    "rain": Style("weather", "rain"),
    "sand": Style("weather", "sand"),
    "snow": Style("weather", "snow"),
    "room": Style("room"),
    "balance": Style("balance"),
    "offense": Style("offense"),
    "setup": Style("setup"),
}


# --------------------------------------------------------------------------
# The turn, as the rules see it
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Ours:
    """One of our Pokemon on the field."""

    species: str
    moves: frozenset[str] = frozenset()  # the moves it can use this turn
    ability: str = ""
    first_turn: bool = False  # its first turn in: Fake Out works
    protected_last: bool = False
    can_mega: bool = False
    hp: float = 1.0  # fraction left
    speed: int = 0  # base Speed
    boost: int = 0  # attacking stages above 0 (Attack and Sp. Atk added)
    spreads: frozenset[str] = frozenset()  # moves that hit both foes
    attacks: frozenset[str] | None = None  # its damaging moves; None: not known


@dataclass(frozen=True)
class Foe:
    """One of theirs on the field."""

    species: str
    threat: float = 0.0  # its higher attacking base stat
    ghost: bool = False  # Fake Out does not touch it


@dataclass(frozen=True)
class Spare:
    """One of ours on the bench that can come in."""

    species: str
    moves: frozenset[str] = frozenset()
    ability: str = ""
    speed: int = 0
    hp: float = 1.0


@dataclass(frozen=True)
class Field:
    weather: str = ""  # sun, rain, sand, snow or ""
    room: bool = False  # Trick Room
    tailwind: bool = False  # ours


@dataclass(frozen=True)
class View:
    ours: tuple[Ours | None, Ours | None]
    foes: tuple[Foe | None, Foe | None]
    spares: tuple[Spare, ...] = ()
    forced: tuple[bool, bool] = (False, False)  # a switch Showdown asks for
    field: Field = field(default_factory=Field)


# An intent, best first in each place's list: ("move", id), ("fakeout", foe
# place), ("protect",), ("switch", species), ("spread", mega), ("attack", mega).
# Each list ends in an attack or a switch.
Intent = tuple


def _weather_move(moves: frozenset[str], weather: str) -> str | None:
    return next((m for m in sorted(moves) if MOVE_WEATHER.get(m) == weather), None)


def _sets(ability: str, weather: str) -> bool:
    return ABILITY_WEATHER.get(ability) == weather


def _threat(foes: Sequence[Foe | None], fake_out: bool = False) -> int | None:
    """The place of the bigger threat on their side (for Fake Out, not a
    Ghost); None when there is none."""
    got = [
        (f.threat, -i, i)
        for i, f in enumerate(foes)
        if f is not None and not (fake_out and f.ghost)
    ]
    return max(got)[2] if got else None


def _bench(st: Style, v: View) -> list[Spare]:
    """Who comes in, best first, when the game asks for a switch."""
    sp = list(v.spares)
    if st.kind == "weather" and v.field.weather != st.weather:
        sp.sort(
            key=lambda s: not (
                _sets(s.ability, st.weather) or _weather_move(s.moves, st.weather)
            )
        )
    elif st.kind == "room":
        if v.field.room:
            sp.sort(key=lambda s: s.speed)
        else:
            sp.sort(key=lambda s: "trickroom" not in s.moves)
    elif st.kind == "balance":
        sp.sort(key=lambda s: (s.ability != "intimidate", -s.hp))
    return sp


class _Roll:
    """Whether to play a part of the plan this time: with no dice, always if
    people ever do it (its rate is above 0); otherwise as often as people do
    (`MIX`)."""

    def __init__(self, style: str, dice: Dice | None) -> None:
        self.mix, self.dice = MIX[style], dice

    def __call__(self, q: float) -> bool:
        if self.dice is None:
            return q > 0
        return self.dice.random() < q

    def chance(self, q: float) -> bool:
        """A part people play only now and then: never with no dice."""
        return self.dice is not None and self.dice.random() < q

    def first(self, m: Ours, q: float) -> bool:
        """A plan move on a Pokemon's first turn is mixed; later, it is played."""
        return not m.first_turn or self(q)

    def protect(self, m: Ours) -> bool:
        return (
            self.dice is not None
            and bool(m.moves & PROTECTS)
            and not m.protected_last
            and self.dice.random() < self.mix.protect
        )


def _first_turn(m: Ours, v: View, roll: _Roll) -> list[Intent]:
    if m.first_turn and "fakeout" in m.moves and roll(roll.mix.fakeout):
        t = _threat(v.foes, fake_out=True)
        if t is not None:
            return [("fakeout", t)]
    return []


def _weather(st: Style, v: View, p: int, m: Ours, roll: _Roll) -> list[Intent]:
    out: list[Intent] = []
    w = st.weather
    if v.field.weather != w:
        with_move = [
            q
            for q, x in enumerate(v.ours)
            if x is not None and _weather_move(x.moves, w)
        ]
        if with_move:
            if p == with_move[0] and roll.first(m, roll.mix.key):
                out.append(("move", _weather_move(m.moves, w)))
        elif any(_sets(s.ability, w) or _weather_move(s.moves, w) for s in v.spares):
            # a bench setter comes in for the one that is not a setter itself
            plain = [
                q
                for q, x in enumerate(v.ours)
                if x is not None and not _sets(x.ability, w)
            ]
            live = [q for q, x in enumerate(v.ours) if x is not None]
            if p == (plain or live)[0]:
                out.extend(("switch", s.species) for s in _bench(st, v))
        elif _sets(m.ability, w) and roll.chance(roll.mix.back):
            # the setter on the field leaves, to come back and put it back
            out.extend(("switch", s.species) for s in _bench(st, v) if s.hp >= HEALTHY)
    return out + _first_turn(m, v, roll)


def _room(st: Style, v: View, p: int, m: Ours, roll: _Roll) -> list[Intent]:
    live = [q for q, x in enumerate(v.ours) if x is not None]
    if not v.field.room:
        users = [q for q in live if "trickroom" in v.ours[q].moves]  # type: ignore[union-attr]
        if users:
            setter = min(users, key=lambda q: (v.ours[q].speed, q))  # type: ignore[union-attr]
            if p == setter:
                return [("move", "trickroom")] if roll.first(m, roll.mix.key) else []
            out = _first_turn(m, v, roll)
            red = next((r for r in REDIRECTS if r in m.moves), None)
            return out + ([("move", red)] if red else [])
        if any("trickroom" in s.moves for s in v.spares):
            slowest_last = max(live, key=lambda q: (v.ours[q].speed, -q))  # type: ignore[union-attr]
            if p == slowest_last:  # the fastest on the field makes way
                return [("switch", s.species) for s in _bench(st, v)]
        return _first_turn(m, v, roll)
    out = _first_turn(m, v, roll)
    if m.speed >= FAST:
        slow = [
            s
            for s in sorted(v.spares, key=lambda s: s.speed)
            if s.speed <= m.speed - SLOWER_BY and s.hp >= HEALTHY
        ]
        out.extend(("switch", s.species) for s in slow)
    return out


def _balance(st: Style, v: View, p: int, m: Ours, roll: _Roll) -> list[Intent]:
    out = _first_turn(m, v, roll)
    if m.hp >= HURT:
        return out
    ok = [s for s in _bench(st, v) if s.hp >= HEALTHY]
    if not ok:
        return out
    pivot = next((x for x in PIVOTS if x in m.moves), None)
    if pivot:
        return out + [("move", pivot)]
    return out + [("switch", s.species) for s in ok]


def _offense(st: Style, v: View, p: int, m: Ours, roll: _Roll) -> list[Intent]:
    out: list[Intent] = []
    if not v.field.tailwind:
        users = [
            q for q, x in enumerate(v.ours) if x is not None and "tailwind" in x.moves
        ]
        if users and p == users[0] and roll.first(m, roll.mix.key):
            out.append(("move", "tailwind"))
    return out + _first_turn(m, v, roll)


def _setup(st: Style, v: View, p: int, m: Ours, roll: _Roll) -> list[Intent]:
    partner = v.ours[1 - p]

    def wants_setup(x: Ours | None) -> bool:
        return (
            x is not None
            and bool(x.moves & SETUP_MOVES)
            and x.boost < BOOSTED
            and x.hp >= HEALTHY
        )

    red = next((r for r in REDIRECTS if r in m.moves), None)
    if red and wants_setup(partner) and roll.first(m, roll.mix.key):
        return [("move", red)]
    if wants_setup(m) and roll.first(m, roll.mix.setup):
        return [("move", sorted(m.moves & SETUP_MOVES)[0])]
    return _first_turn(m, v, roll)


def _support(v: View, m: Ours, have: list[Intent]) -> list[Intent]:
    """Smoke run, 19 Dec: a Pokemon with no damaging move (Audino) has no
    "strongest attack", so the first legal choice, a switch, was played at
    full health. It uses a support move instead: Helping Hand, then a heal,
    then the rest in name order (not Trick Room or Tailwind while they run),
    then Protect (not twice in a row)."""
    done = {i[1] for i in have if i[0] == "move"}
    skip = set(PROTECTS) | done
    if v.field.room:
        skip.add("trickroom")
    if v.field.tailwind:
        skip.add("tailwind")
    left = [x for x in m.moves if x not in skip]
    first = [x for x in ("helpinghand", *HEALS) if x in left]
    out: list[Intent] = [("move", x) for x in first]
    out += [("move", x) for x in sorted(left) if x not in first]
    if m.moves & PROTECTS and not m.protected_last:
        out.append(("protect",))
    return out


_RULES = {
    "weather": _weather,
    "room": _room,
    "balance": _balance,
    "offense": _offense,
    "setup": _setup,
}


def plan(
    style: str, v: View, dice: Dice | None = None
) -> tuple[list[Intent], list[Intent]]:
    """Each place's intents, best first (an empty list for an empty place).
    With `dice` (a random.Random), the plan is mixed as people mix it (`MIX`);
    without, it is the same every time."""
    st = STYLES[style]
    roll = _Roll(style, dice)
    out: tuple[list[Intent], list[Intent]] = ([], [])
    if any(v.forced):
        for p in (0, 1):
            if v.forced[p]:
                out[p].extend(("switch", s.species) for s in _bench(st, v))
        return out
    for p, m in enumerate(v.ours):
        if m is None:
            continue
        if roll.protect(m):
            out[p].append(("protect",))
        elif not m.first_turn and roll.chance(roll.mix.switch):
            out[p].extend(
                ("switch", s.species) for s in _bench(st, v) if s.hp >= HEALTHY
            )
        out[p].extend(_RULES[st.kind](st, v, p, m, roll))
        if m.attacks is not None and not m.attacks:
            out[p].extend(_support(v, m, out[p]))
        if m.spreads & m.moves and all(f is not None for f in v.foes):
            if roll.chance(roll.mix.spread):
                out[p].append(("spread", m.can_mega))
            elif roll.chance(roll.mix.single):
                out[p].append(("single", m.can_mega))
        out[p].append(("attack", m.can_mega))
    return out


# --------------------------------------------------------------------------
# Team preview
# --------------------------------------------------------------------------

# (species, moves, ability, base Speed, higher attacking base stat)
Sheet = tuple[str, frozenset[str], str, int, int]


def preview_order(style: str, team: Sequence[Sheet], dice: Dice | None = None) -> str:
    """Team preview from the team in its order: the four to bring, the first
    two leading. Each kind leads what its plan needs on turn 1 and brings the
    rest in team order (Trick Room: the slowest). With `dice`, a weather
    setter leads as often as people lead it (`MIX`); otherwise it is brought
    third, behind the two hardest hitters."""
    st = STYLES[style]
    picked: list[int] = []

    def take(ok, key=None) -> None:
        got = [i for i, t in enumerate(team) if i not in picked and ok(t)]
        if got:
            picked.append(min(got, key=key or (lambda i: i)))

    def anything(_t) -> bool:
        return True

    def speed(i: int) -> int:
        return team[i][3]

    def hardest(i: int) -> int:
        return -team[i][4]

    if st.kind == "weather":
        take(
            lambda t: _sets(t[2], st.weather)
            or _weather_move(t[1], st.weather) is not None
        )
        setter = bool(picked)
        take(anything, hardest)
        if len(picked) < 2:
            take(anything, hardest)
        if setter and dice is not None and dice.random() >= MIX[style].lead:
            take(anything, hardest)
            picked[:] = picked[1:3] + picked[:1] + picked[3:]
    elif st.kind == "room":
        take(lambda t: "trickroom" in t[1])
        take(lambda t: bool(t[1] & {"fakeout", *REDIRECTS}))
        take(anything, speed)
        take(anything, speed)
    elif st.kind == "balance":
        take(lambda t: "fakeout" in t[1])
        take(lambda t: bool(t[1] & set(PIVOTS)) or t[2] == "intimidate")
    elif st.kind == "offense":
        take(lambda t: "tailwind" in t[1])
        take(anything, lambda i: -speed(i))
        if len(picked) < 2:
            take(anything, lambda i: -speed(i))
    else:  # setup
        take(lambda t: bool(t[1] & set(REDIRECTS)))
        take(lambda t: bool(t[1] & SETUP_MOVES))
    while len(picked) < min(4, len(team)):  # the rest: the hardest hitters
        take(anything, hardest)
    return "/team " + "".join(str(i + 1) for i in picked[:4])


# --------------------------------------------------------------------------
# poke_env's battle, read and answered
# --------------------------------------------------------------------------

_WEATHER_NAMES = {
    "SUNNYDAY": "sun",
    "DESOLATELAND": "sun",
    "RAINDANCE": "rain",
    "PRIMORDIALSEA": "rain",
    "SANDSTORM": "sand",
    "SNOWSCAPE": "snow",
    "SNOW": "snow",
    "HAIL": "snow",
}


def _is_spread(move) -> bool:  # pragma: no cover - poke_env's objects
    from wpa.opponents import _SPREAD, _target_name

    return _target_name(move) in _SPREAD


def view_of(battle) -> View:  # pragma: no cover - poke_env's objects
    """The turn as the rules see it, from poke_env's battle."""
    from poke_env.battle import Field as PField
    from poke_env.battle import Move, SideCondition

    valid = battle.valid_orders
    ours: list[Ours | None] = []
    for p, mon in enumerate(battle.active_pokemon):
        if mon is None or mon.fainted:
            ours.append(None)
            continue
        moves = {o.order.id: o.order for o in valid[p] if isinstance(o.order, Move)}
        ours.append(
            Ours(
                mon.species,
                frozenset(moves),
                mon.ability or "",
                bool(mon.first_turn),
                mon.protect_counter > 0,
                any(o.mega for o in valid[p]),
                float(mon.current_hp_fraction),
                int(mon.base_stats["spe"]),
                sum(max(0, mon.boosts.get(k, 0)) for k in ("atk", "spa")),
                frozenset(i for i, mv in moves.items() if _is_spread(mv)),
                attacks=frozenset(
                    i for i, mv in moves.items() if mv.category.name != "STATUS"
                ),
            )
        )
    foes: list[Foe | None] = []
    for mon in battle.opponent_active_pokemon:
        if mon is None or mon.fainted:
            foes.append(None)
            continue
        foes.append(
            Foe(
                mon.species,
                float(max(mon.base_stats["atk"], mon.base_stats["spa"])),
                any(t.name == "GHOST" for t in mon.types if t is not None),
            )
        )
    seen: dict[str, Spare] = {}
    for place in battle.available_switches:
        for mon in place:
            seen[mon.species] = Spare(
                mon.species,
                frozenset(mon.moves),
                mon.ability or "",
                int(mon.base_stats["spe"]),
                float(mon.current_hp_fraction),
            )
    weather = next((_WEATHER_NAMES.get(w.name, "") for w in battle.weather), "")
    return View(
        (ours[0], ours[1]),
        (foes[0], foes[1]),
        tuple(seen.values()),
        (bool(battle.force_switch[0]), bool(battle.force_switch[1])),
        Field(
            weather,
            PField.TRICK_ROOM in battle.fields,
            SideCondition.TAILWIND in battle.side_conditions,
        ),
    )


def _orders(battle, place: int, intent: Intent) -> list:  # pragma: no cover
    """Showdown's choices for one intent in one place."""
    from poke_env.battle import Move

    from wpa.opponents import _score
    from wpa.perish_player import _orders as basic

    valid = battle.valid_orders[place]
    kind = intent[0]
    if kind == "protect":
        return [
            o for o in valid if isinstance(o.order, Move) and o.order.id in PROTECTS
        ]
    if kind == "move":
        return [
            o for o in valid if isinstance(o.order, Move) and o.order.id == intent[1]
        ]
    if kind == "single":
        got = [
            (_score(battle, place, o), o)
            for o in valid
            if isinstance(o.order, Move) and not _is_spread(o.order)
        ]
        top = max((s for s, _ in got), default=0.0)
        mega = bool(intent[1])
        return sorted(
            (o for s, o in got if s > 0 and s >= top - 1e-9),
            key=lambda o: o.mega != mega,
        )
    if kind == "spread":
        got = [
            (_score(battle, place, o), o)
            for o in valid
            if isinstance(o.order, Move) and _is_spread(o.order)
        ]
        top = max((s for s, _ in got), default=0.0)
        mega = bool(intent[1])
        return sorted(
            (o for s, o in got if s > 0 and s >= top - 1e-9),
            key=lambda o: o.mega != mega,
        )
    return basic(battle, place, intent)


def sparring_order(style: str, battle, dice: Dice | None = None):  # pragma: no cover
    """The player's choice: each place's intents in turn, the first pair
    Showdown allows."""
    from poke_env.player.battle_order import DoubleBattleOrder

    from wpa.bot import legal_orders
    from wpa.perish_player import pick

    legal = legal_orders(battle)
    if not legal:
        return DoubleBattleOrder()
    a, b = plan(style, view_of(battle), dice)
    firsts = [o for i in a for o in _orders(battle, 0, i)]
    seconds = [o for i in b for o in _orders(battle, 1, i)]
    return pick(legal, firsts, seconds)


def _player():  # pragma: no cover - poke_env imported only to play
    from poke_env.player import Player

    return Player


class SparringPlayer(_player()):  # type: ignore[misc]  # pragma: no cover
    """A scripted archetype player on the local server."""

    def __init__(self, *a, style: str, seed: int = 0, **kw) -> None:
        super().__init__(*a, **kw)
        if style not in STYLES:
            raise ValueError(f"no sparring style {style!r}")
        self.style = style
        self.rng = random.Random(seed)

    def choose_move(self, battle):
        return sparring_order(self.style, battle, self.rng)

    def teampreview(self, battle) -> str:
        mons = list(battle.team.values())
        order = preview_order(
            self.style,
            [
                (
                    m.species,
                    frozenset(m.moves),
                    m.ability or "",
                    int(m.base_stats["spe"]),
                    int(max(m.base_stats["atk"], m.base_stats["spa"])),
                )
                for m in mons
            ],
            self.rng,
        )
        for c in order.split()[1]:  # poke_env's mark for the four brought
            mons[int(c) - 1]._selected_in_teampreview = True
        return order
