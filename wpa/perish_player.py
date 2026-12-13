"""A scripted Perish Trap player, the local opponent for the Perish tests.

Week 20 (the PO, 12 Dec: "Scripted Perish player first"). SilverGale24 beat
the bot 7 times in 8 in the M-D pilot with Perish Trap: Mega Gengar (Shadow
Tag: foes cannot switch while it is on the field) and Politoed, both with
Perish Song (everything that hears it faints three turns later unless it
switches out). The engine, given his team, sang in only 69% of games and won
mostly by attacking, so the local tests measured the bot against a different
opponent. This player plays the strategy as he did and as WolfeyVGC
describes it (the project's PERISH-TRAP-LESSONS.md):

- **Team preview:** the trapper and a Fake Out user lead, a second singer and
  a Protect user behind (SilverGale24's four, every game).
- **No song running:** sing, the trapper itself if it can (Mega Evolving); a
  trapper on the bench comes in as the song lands.
- **A Pokemon's first turn in:** Fake Out the bigger threat (not a Ghost).
- **Their count running, and they cannot leave** (the trapper on the field,
  not a Ghost): survive it, with Protect (not twice in a row), or Parting Shot
  out at a count of 2. Week 20 (13 Dec), as SilverGale24 did: the trapper
  attacks while its own count runs if it has somewhere to go at 1; a singer
  that came in after the song Protects, then switches out to a bench Pokemon
  that is not a singer, keeping itself for the next song and the trapper an
  escape.
- **Our own count at 1** (it faints at the end of the turn): switch out.
- **Otherwise:** the strongest attack (`opponents.strongest_order`'s
  estimate), Mega Evolving when it can.

`plan` decides on a plain description of the turn (`View`), so the rules are
tested without a server; `PerishPlayer` reads poke_env's battle into one and
turns the plan into Showdown's choice."""

from __future__ import annotations

import random
from collections.abc import Sequence
from dataclasses import dataclass

# --------------------------------------------------------------------------
# The turn, as the rules see it
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Ours:
    """One of our Pokemon on the field."""

    species: str
    count: int | None = None  # its Perish Song count, or None
    moves: frozenset[str] = frozenset()  # the moves it can use this turn
    first_turn: bool = False  # its first turn in: Fake Out works
    protected_last: bool = False  # Protect again would likely fail
    can_mega: bool = False
    trapper: bool = False  # Shadow Tag, now or once it Mega Evolves


@dataclass(frozen=True)
class Foe:
    """One of theirs on the field."""

    species: str
    count: int | None = None
    ghost: bool = False  # cannot be trapped; Fake Out does not touch it
    threat: float = 0.0  # its higher attacking base stat


@dataclass(frozen=True)
class Spare:
    """One of ours on the bench that can come in."""

    species: str
    trapper: bool = False
    singer: bool = False


@dataclass(frozen=True)
class View:
    ours: tuple[Ours | None, Ours | None]
    foes: tuple[Foe | None, Foe | None]
    spares: tuple[Spare, ...] = ()
    forced: tuple[bool, bool] = (False, False)  # a switch Showdown asks for


# An intent, best first in each place's list: ("sing", mega), ("fakeout",
# foe place), ("protect",), ("partingshot", foe place), ("switch", species),
# ("attack", mega). Each list ends in an attack or a switch.
Intent = tuple


def _bench_order(spares: Sequence[Spare], sing_next: bool) -> list[str]:
    """Who comes in: with no song running the trapper first, to be in before
    the next song; with one running a singer first, for the next one."""

    def key(s: Spare) -> tuple:
        return (
            (not s.trapper, not s.singer)
            if sing_next
            else (not s.singer, not s.trapper)
        )

    return [s.species for s in sorted(spares, key=key)]


def _threat(foes: Sequence[Foe | None], fake_out: bool = False) -> int | None:
    """The place of the bigger threat on their side (for Fake Out, not a
    Ghost); None when there is none."""
    got = [
        (f.threat, -i, i)
        for i, f in enumerate(foes)
        if f is not None and not (fake_out and f.ghost)
    ]
    return max(got)[2] if got else None


def plan(v: View) -> tuple[list[Intent], list[Intent]]:
    """Each place's intents, best first (an empty list for an empty place)."""
    out: tuple[list[Intent], list[Intent]] = ([], [])
    foes = [f for f in v.foes if f is not None]
    running = any(f.count is not None for f in foes)
    if any(v.forced):
        for p in (0, 1):
            if v.forced[p]:
                out[p].extend(
                    ("switch", s) for s in _bench_order(v.spares, not running)
                )
        return out
    trap_now = any(m is not None and m.trapper for m in v.ours)
    stuck = trap_now and any(f.count is not None and not f.ghost for f in foes)
    singer = None
    if not running:  # one song a turn: the trapper's if it can sing
        can = [
            p
            for p, m in enumerate(v.ours)
            if m is not None and "perishsong" in m.moves and m.count is None
        ]
        singer = min(can, key=lambda p: not v.ours[p].trapper) if can else None  # type: ignore[union-attr]
    trapper_spare = next((s.species for s in v.spares if s.trapper), None)

    def rotate(m: Ours) -> list[str]:
        """Week 20 (SilverGale24's games): a singer that came in after the
        song (no count of its own) and Protected last turn switches out to a
        bench Pokemon that is neither the trapper nor a singer, keeping
        itself for the next song and the trapper somewhere to go at 1."""
        if m.trapper or m.count is not None or not m.protected_last:
            return []
        if "perishsong" not in m.moves:
            return []
        return [s.species for s in v.spares if not s.trapper and not s.singer]

    for p, m in enumerate(v.ours):
        if m is None:
            continue
        prefs = out[p]
        if m.count == 1:  # it faints at the end of this turn unless it leaves
            prefs.extend(("switch", s) for s in _bench_order(v.spares, not running))
        if p == singer:
            prefs.append(("sing", m.can_mega))
        elif singer is not None and not trap_now and trapper_spare and m.count != 1:
            prefs.append(("switch", trapper_spare))  # in as the song lands
        if m.first_turn and "fakeout" in m.moves:
            t = _threat(v.foes, fake_out=True)
            if t is not None:
                prefs.append(("fakeout", t))
        if stuck:  # their count runs and they cannot leave: survive it
            if m.count == 2 and "partingshot" in m.moves:
                prefs.append(("partingshot", _threat(v.foes)))
            if m.trapper and m.count is not None and v.spares:
                pass  # Week 20: it attacks while its count runs, and leaves at 1
            elif rotate(m):  # Week 20: the singer waits on the bench
                prefs.extend(("switch", s) for s in rotate(m))
            elif "protect" in m.moves and not m.protected_last:
                prefs.append(("protect",))
        prefs.append(("attack", m.can_mega))
    return out


def preview_order(team: Sequence[tuple[str, frozenset[str], bool]]) -> str:
    """Team preview from the team in its order, as (species, moves, trapper):
    the trapper and a Fake Out user lead (one that can also Parting Shot out
    first), a second singer and a Protect user behind, each the first in team
    order; the rest in team order if one is missing."""
    picked: list[int] = []

    def take(ok) -> None:
        for i, (sp, mv, tr) in enumerate(team):
            if i not in picked and ok(sp, mv, tr):
                picked.append(i)
                return

    take(lambda sp, mv, tr: tr)
    take(lambda sp, mv, tr: "fakeout" in mv and "partingshot" in mv)  # it can pivot out
    if len(picked) < 2:
        take(lambda sp, mv, tr: "fakeout" in mv)
    take(lambda sp, mv, tr: "perishsong" in mv)
    take(lambda sp, mv, tr: "protect" in mv)
    for i in range(len(team)):
        if len(picked) < 4 and i not in picked:
            picked.append(i)
    return "/team " + "".join(str(i + 1) for i in picked[:4])


# --------------------------------------------------------------------------
# poke_env's battle, read and answered
# --------------------------------------------------------------------------

_PROTECTS = {"protect", "detect", "spikyshield", "kingsshield", "banefulbunker"}
_PROTECTS |= {"silktrap", "burningbulwark", "obstruct"}


def perish_count(mon) -> int | None:  # pragma: no cover - poke_env's objects
    """The Perish Song count Showdown last showed for it (the lowest of the
    perishN effects poke_env keeps; switching out clears them)."""
    got = [int(e.name[-1]) for e in mon.effects if e.name.startswith("PERISH")]
    return min(got) if got else None


def _trapper(mon) -> bool:  # pragma: no cover - poke_env's objects
    return (
        (mon.ability or "") == "shadowtag"
        or mon.species == "gengarmega"
        or (mon.species == "gengar" and (mon.item or "") == "gengarite")
    )


def view_of(battle) -> View:  # pragma: no cover - poke_env's objects
    """The turn as the rules see it, from poke_env's battle."""
    from poke_env.battle import Move, PokemonType

    valid = battle.valid_orders
    ours: list[Ours | None] = []
    for p, mon in enumerate(battle.active_pokemon):
        if mon is None or mon.fainted:
            ours.append(None)
            continue
        moves = frozenset(o.order.id for o in valid[p] if isinstance(o.order, Move))
        ours.append(
            Ours(
                mon.species,
                perish_count(mon),
                moves,
                bool(mon.first_turn),
                mon.protect_counter > 0,
                any(o.mega for o in valid[p]),
                _trapper(mon),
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
                perish_count(mon),
                PokemonType.GHOST in mon.types,
                float(max(mon.base_stats["atk"], mon.base_stats["spa"])),
            )
        )
    seen: dict[str, Spare] = {}
    for place in battle.available_switches:
        for mon in place:
            seen[mon.species] = Spare(
                mon.species, _trapper(mon), "perishsong" in mon.moves
            )
    return View(
        (ours[0], ours[1]),
        (foes[0], foes[1]),
        tuple(seen.values()),
        (bool(battle.force_switch[0]), bool(battle.force_switch[1])),
    )


def _orders(battle, place: int, intent: Intent) -> list:  # pragma: no cover
    """Showdown's choices for one intent in one place, Mega Evolution first
    when the intent asks for it."""
    from poke_env.battle import Move

    from wpa.opponents import _score

    valid = battle.valid_orders[place]
    kind = intent[0]

    def move(o) -> str:
        return o.order.id if isinstance(o.order, Move) else ""

    if kind == "switch":
        return [
            o
            for o in valid
            if not isinstance(o.order, Move)
            and getattr(o.order, "species", "") == intent[1]
        ]
    if kind == "sing":
        got = [o for o in valid if move(o) == "perishsong"]
    elif kind == "protect":
        got = [o for o in valid if move(o) in _PROTECTS]
    elif kind in ("fakeout", "partingshot"):
        got = [o for o in valid if move(o) == kind and o.move_target == intent[1] + 1]
    else:  # the strongest attack
        scored = [(_score(battle, place, o), o) for o in valid if move(o)]
        top = max((s for s, _ in scored), default=0.0)
        got = [o for s, o in scored if s > 0 and s >= top - 1e-9]
    mega = len(intent) > 1 and intent[1] is True
    return (
        sorted(got, key=lambda o: not o.mega)
        if mega
        else sorted(got, key=lambda o: o.mega)
    )


def pick(legal: Sequence, firsts: Sequence, seconds: Sequence):
    """The legal pair whose first half comes earliest in `firsts` and, among
    those, whose second half comes earliest in `seconds` (each a place's
    choices, best first; a place with none takes whatever is legal, as an
    empty place does)."""

    def rank(order, prefs: Sequence) -> int:
        if not prefs:
            return 0
        msgs = [p.message for p in prefs]
        m = order.message if order is not None else ""
        return msgs.index(m) if m in msgs else len(msgs)

    return min(
        legal,
        key=lambda o: (rank(o.first_order, firsts), rank(o.second_order, seconds)),
    )


def perish_order(battle, rng: random.Random):  # pragma: no cover - poke_env
    """The Perish player's choice: each place's intents in turn, the first
    pair Showdown allows (`pick`)."""
    from poke_env.player.battle_order import DoubleBattleOrder

    from wpa.bot import legal_orders

    legal = legal_orders(battle)
    if not legal:
        return DoubleBattleOrder()
    a, b = plan(view_of(battle))
    firsts = [o for i in a for o in _orders(battle, 0, i)]
    seconds = [o for i in b for o in _orders(battle, 1, i)]
    return pick(legal, firsts, seconds)


def _player():  # pragma: no cover - poke_env imported only to play
    from poke_env.player import Player

    return Player


class PerishPlayer(_player()):  # type: ignore[misc]  # pragma: no cover
    """The scripted Perish Trap player on the local server."""

    def __init__(self, *a, seed: int = 0, **kw) -> None:
        super().__init__(*a, **kw)
        self.rng = random.Random(seed)

    def choose_move(self, battle):
        return perish_order(battle, self.rng)

    def teampreview(self, battle) -> str:
        mons = list(battle.team.values())
        order = preview_order(
            [(m.species, frozenset(m.moves), _trapper(m)) for m in mons]
        )
        for c in order.split()[1]:  # poke_env's mark for the four brought
            mons[int(c) - 1]._selected_in_teampreview = True
        return order
