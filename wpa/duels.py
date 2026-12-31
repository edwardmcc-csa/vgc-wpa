"""Every one-on-one on a board: who beats whom from here.

For each of our Pokemon still able to fight and each of theirs, how many attacks
each needs to knock the other out (average rolls, from the hit points, stat
stages, status, items, weather, terrain and screens on the board) and who moves
first. It is a rough picture on purpose: no partner, no Protect, no switching, no
misses, no critical hits, and each side always uses its best attack. It says
which matchups are good, not what to do this turn; the engine's search does that.
"""

from __future__ import annotations

import math
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field

from wpa.team_sheets import Dex, SheetMon

NEVER = 99  # it can't knock the other out
MOST = 12  # more attacks than this is as good as never
# moves that can't be used turn after turn, or cost the user itself
ONE_OFF = {
    "fakeout",
    "firstimpression",
    "selfdestruct",
    "explosion",
    "mistyexplosion",
    "mindblown",
    "steelbeam",
    "focuspunch",
    "lastresort",
    "dreameater",
    "belch",
    "spitup",
    "futuresight",
    "doomdesire",
}
# their user's attacking stat falls by two stages each time
DROPS = {
    "dracometeor",
    "leafstorm",
    "overheat",
    "fleurcannon",
    "psychoboost",
    "makeitrain",
}
CHARGED_AT_ONCE = {"solarbeam": "sunnyday", "electroshot": "raindance"}


@dataclass(frozen=True)
class Duel:
    """Ours against theirs: the attacks each needs, the chance that ours moves
    first, and whether ours is on the bench and must take a hit coming in."""

    ours: int
    theirs: int
    first: float
    behind: bool = False

    @property
    def value(self) -> float:
        return settle(self.ours, self.theirs, self.first, self.behind)


def holds_on(state: Mapping, ability: str) -> bool:
    """One attack can't knock it out from full hit points."""
    return state["hp"] >= 1.0 and (
        state.get("item") == "focussash" or ability == "sturdy"
    )


def hits_needed(
    attacks: Sequence[tuple[float, int | str]], hp: float, holds: bool = False
) -> int:
    """The fewest turns to take `hp` (a share of full hit points) with the best
    of these attacks, each (share taken, turns it takes; "drop" for one that
    weakens its user by two stages each time). `holds`: it is left with 1 hit
    point by an attack that would have knocked it out at once (`holds_on`)."""
    best = NEVER
    for share, pace in attacks:
        if share <= 0:
            continue
        if pace == "drop":
            left, k = hp, 0
            while left > 1e-9 and k < MOST:
                left -= share * 2 / (2 + 2 * k)
                k += 1
            turns = k if left <= 1e-9 else NEVER
        else:
            turns = (math.ceil(hp / share - 1e-9) - 1) * int(pace) + 1
        if holds and turns == 1:
            turns = 2 if pace in (1, "drop") else 1 + int(pace)
        if turns <= MOST:
            best = min(best, turns)
    return best


def settle(ours: int, theirs: int, first: float, behind: bool = False) -> float:
    """The chance that ours wins the race; a half when neither can be hurt."""
    if behind and theirs < NEVER:
        theirs -= 1
        if theirs <= 0:
            return 0.0
    if ours >= NEVER and theirs >= NEVER:
        return 0.5
    if ours != theirs:
        return float(ours < theirs)
    return first


@dataclass
class Setting:
    """What is on the field, for both sides."""

    weather: str = ""
    terrain: str = ""
    trickroom: bool = False
    tailwind: Collection[str] = ()  # the roles that have it
    screens: Mapping[str, Collection[str]] = field(default_factory=dict)


Fighter = tuple[SheetMon, Mapping, object]  # sheet entry, state, spread


def fighters(
    side: Sequence[Mapping], sheet: Sequence[SheetMon], dex: Dex, usage
) -> dict[int, Fighter]:
    """Each standing Pokemon by sheet position, as the calculator needs it. One
    that holds its own Mega Stone counts as Mega Evolved while its side still
    can. A Pokemon not seen yet is at full hit points."""
    from wpa.features import _board_state, _has_own_stone
    from wpa.spreads import prior

    used = any(p.get("mega") for p in side)
    down = sum(bool(p["fainted"]) for p in side)
    out: dict[int, Fighter] = {}
    for i, (p, mon) in enumerate(zip(side, sheet)):
        if p["fainted"] or not mon.species:
            continue
        st = _board_state(p, down)
        if not used and _has_own_stone(mon, dex):
            st["mega"] = True
        spread = max(prior(usage, mon, dex), key=lambda c: c.weight)
        out[i] = (mon, st, spread)
    return out


def _pace(move: str, dex: Dex, weather: str) -> int | str:
    if move in DROPS:
        return "drop"
    flags = (dex.moves.get(move) or {}).get("flags") or ()
    if "recharge" in flags:
        return 2
    if "charge" in flags and CHARGED_AT_ONCE.get(move) != (weather or "none"):
        return 2
    return 1


def table(
    ours: Mapping[int, Fighter],
    theirs: Mapping[int, Fighter],
    dex: Dex,
    calc,
    role: str = "p1",
    setting: Setting | None = None,
    bench: Collection[int] = (),
) -> dict[tuple[int, int], Duel]:
    """(our position, their position) -> `Duel`. `bench`: ours that would have
    to come in first."""
    from wpa.features import _usable_moves
    from wpa.spreads import damage_request, speed_request

    s = setting or Setting()
    other = "p2" if role == "p1" else "p1"
    jobs: list[tuple[tuple, int | str]] = []
    asks = []

    def attacks(a: Fighter, d: Fighter, key: tuple, screens: Collection[str]) -> None:
        a_mon, a_st, a_sp = a
        d_mon, d_st, d_sp = d
        for move in _usable_moves(a_mon, a_st, dex):
            m = dex.moves.get(move) or {}
            if m.get("category") not in ("Physical", "Special") or move in ONE_OFF:
                continue
            jobs.append((key, _pace(move, dex, s.weather)))
            asks.append(
                damage_request(
                    a_mon,
                    a_st,
                    a_sp,  # type: ignore[arg-type]
                    d_mon,
                    d_st,
                    d_sp,  # type: ignore[arg-type]
                    move,
                    dex,
                    spread=m.get("target") in ("allAdjacentFoes", "allAdjacent"),
                    field={
                        "weather": s.weather or None,
                        "terrain": s.terrain or None,
                        **{x: True for x in screens},
                    },
                )
            )

    for i, a in ours.items():
        for j, d in theirs.items():
            attacks(a, d, (0, i, j), s.screens.get(other, ()))
            attacks(d, a, (1, i, j), s.screens.get(role, ()))
    hits: dict[tuple, list[tuple[float, int | str]]] = {}
    for (key, pace), got in zip(jobs, calc.run(asks)):
        rolls = got.get("rolls")
        if rolls and not got.get("error") and not got.get("unknown"):
            share = sum(rolls) / len(rolls) / got["max_hp"]
            hits.setdefault(key, []).append((share, pace))

    def speeds(side: Mapping[int, Fighter], r: str) -> dict[int, float]:
        air = {"weather": s.weather or None, "terrain": s.terrain or None}
        got = calc.run(
            [
                speed_request(m, st, sp, dex, air, r in s.tailwind)  # type: ignore[arg-type]
                for m, st, sp in side.values()
            ]
        )
        return {i: float(x.get("speed", 0)) for i, x in zip(side, got)}

    mine, foes = speeds(ours, role), speeds(theirs, other)
    out = {}
    for i, (a_mon, a_st, _s) in ours.items():
        for j, (d_mon, d_st, _s2) in theirs.items():
            gap = (mine[i] - foes[j]) * (-1 if s.trickroom else 1)
            out[(i, j)] = Duel(
                hits_needed(
                    hits.get((0, i, j), ()), d_st["hp"], holds_on(d_st, d_mon.ability)
                ),
                hits_needed(
                    hits.get((1, i, j), ()), a_st["hp"], holds_on(a_st, a_mon.ability)
                ),
                1.0 if gap > 0 else 0.0 if gap < 0 else 0.5,
                i in bench,
            )
    return out
