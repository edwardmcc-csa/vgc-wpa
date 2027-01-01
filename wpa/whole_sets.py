"""Issue 81: what an opponent can do, from whole hidden sets with their chances.

The engine's guess at a hidden sheet (`wpa.hidden`) is one set: the four most
common moves and the likeliest item. A move outside those four cannot be played,
and a Choice item it only guessed locks the Pokemon to its last move. Here each
play counts by the chance that the Pokemon can make it (`wpa.set_inference`):
the opponent model says how a player with a given set chooses, and that is
averaged over the sets the game still allows. In a set with a Choice item the
last move is the only one; with an Assault Vest there are no status moves; a
Mega Evolution needs its stone. The set believed for everything else (damage,
Speed, items) is the likeliest whole one.

On for the ladder bot in Reg M-D (`--no-whole-sets` leaves it out), and with
`--whole-sets` for the local runs. The book of sets is built on this computer:

    python -m wpa.set_inference build --logs FOLDER --splits SPLITS.json
"""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from wpa import set_inference as SI
from wpa.set_inference import (
    CHOICE_ITEMS,
    Belief,
    FullSet,
    SetBook,
    sheet_guess,
    side_beliefs,
)
from wpa.team_sheets import SheetMon

FLOOR = 0.02  # a move less likely than this is not offered
MOST = 10  # nor more moves than this for one Pokemon
BINDING = CHOICE_ITEMS | {"assaultvest"}  # items that rule plays out
SETS = 40  # the likeliest sets of a Pokemon looked at one by one


@dataclass(frozen=True)
class Foe:
    """One opposing Pokemon's likeliest sets, scaled back to the chance of a set
    somebody was seen with, and the rest."""

    belief: Belief
    sets: tuple[tuple[FullSet, float], ...] = field(init=False)

    def __post_init__(self) -> None:
        ranked = sorted(self.belief.sets.items(), key=lambda kv: -kv[1])
        head = ranked[:SETS]
        whole, kept = sum(w for _s, w in ranked), sum(w for _s, w in head)
        scale = whole / kept if kept > 0 else 1.0
        object.__setattr__(self, "sets", tuple((s, w * scale) for s, w in head))


def _allowed(
    a: Any,
    s: FullSet,
    last: str,
    moves: Mapping[str, Mapping],
    stones: Collection[str] | None,
) -> bool:
    if a.kind != "move":
        return True
    if stones is not None and a.mega and s.item not in stones:
        return False
    if a.move not in s.moves:
        return False
    if s.item in CHOICE_ITEMS and last in s.moves and a.move != last:
        return False
    status = (moves.get(a.move) or {}).get("category") == "Status"
    return not (s.item == "assaultvest" and status)


def shared_out(
    options: Sequence[Any],
    chances: Sequence[float],
    foe: Foe,
    state: Mapping,
    moves: Mapping[str, Mapping],
    stones: Collection[str] | None = None,
    guard: float | None = None,
) -> tuple[list, list[float]]:
    """The options of one opposing Pokemon with their chances averaged over its
    sets. `chances`: the opponent model's over all of `options` at once; among
    the plays one set allows they keep their proportions. `state`: the Pokemon
    on the board. `stones`: the Mega Stones that make it Mega Evolve, where known.
    Plays that no set allows are left out; with none left all stay as they were.
    `guard`: how often it guards this turn when its set can (issue 94)."""
    from wpa.guards import adjusted, is_guard

    last = state.get("last_move") or ""
    out = [0.0] * len(options)
    parts = [
        ([float(_allowed(a, s, last, moves, stones)) for a in options], w)
        for s, w in foe.sets
    ]
    if foe.belief.unknown > 0:
        rest = foe.belief.other_moves
        parts.append(
            (
                [rest.get(a.move, 0.0) if a.kind == "move" else 1.0 for a in options],
                foe.belief.unknown,
            )
        )
    for can, w in parts:
        got = [p * c for p, c in zip(chances, can)]
        total = sum(got)
        if total > 0 and guard is not None:
            held = {a.move: c for a, c in zip(options, can) if is_guard(a)}
            got = adjusted(options, got, guard * min(1.0, sum(held.values())))
            total = sum(got)
        if total > 0:
            out = [x + w * g / total for x, g in zip(out, got)]
    total = sum(out)
    if total <= 0:
        return list(options), list(chances)
    keep = [(a, x / total) for a, x in zip(options, out) if x > 0]
    return [a for a, _x in keep], [x for _a, x in keep]


def sheet_for_options(mon: SheetMon, foe: Foe, floor: float = FLOOR) -> SheetMon:
    """The Pokemon as believed (`mon`) with every move it may well know, the
    shown ones first: what its options are listed from."""
    known = foe.belief.moves()
    shown = [m for m in foe.belief.shown.moves if m in known]
    more = sorted(
        (m for m, p in known.items() if m not in shown and p >= floor),
        key=lambda m: -known[m],
    )
    return replace(mon, moves=tuple((shown + more)[:MOST]))


def foes(
    beliefs: Sequence[Belief], engine: Sequence[SheetMon]
) -> tuple[list[Foe | None], tuple[SheetMon, ...]]:
    """Each opposing Pokemon's sets, and the likeliest whole sheet in place of
    the engine's own guess (`engine`). A species the book has no set of keeps
    the engine's guess (None)."""
    whole = sheet_guess(beliefs)
    out: list[Foe | None] = []
    sheet = []
    for b, mon, old in zip(beliefs, whole, engine):
        out.append(Foe(b) if b.sets else None)
        sheet.append(replace(mon, position=old.position) if b.sets else old)
    return out, tuple(sheet)


def offered(
    side: Sequence[Mapping], sheet: Sequence[SheetMon], foes: Sequence[Foe | None]
) -> tuple[list[Mapping], tuple[SheetMon, ...]]:
    """The opponent's side and sheet as their options are listed from: every
    move a Pokemon may know, and no Choice item or Assault Vest that is only
    guessed (each set's own item decides in `shared_out`)."""
    mons: list[Mapping] = []
    listed = []
    for st, mon, foe in zip(side, sheet, foes):
        if foe is None:
            mons.append(st)
            listed.append(mon)
            continue
        guessed = not st.get("rev_item") and st.get("item") in BINDING
        mons.append({**st, "item": ""} if guessed else st)
        listed.append(sheet_for_options(mon, foe))
    return mons, tuple(listed)


def stones_of(species: str, dex: Any) -> set[str]:
    """The items that let this species Mega Evolve."""
    from wpa.hidden import megas_of

    return {stone for stone, _mega in megas_of(dex).get(species, ())}


class WholeSets:
    """The book of sets, asked for what a player can believe at a turn's start.
    With `clues` (the format's calculator and the usage statistics), damage and
    turn order count too (issue 131). With `teams`, so do the teams that other
    players were seen with (`wpa.known_teams`, issue 103)."""

    def __init__(
        self, book: SetBook, clues: tuple[Any, Any] | None = None, teams: Any = None
    ) -> None:
        self.book = book
        self.clues = clues
        self.teams = teams
        self._last: tuple[tuple, list[Belief]] | None = None

    def beliefs(
        self, log: str, viewer: str, turn: int, dex: Any, tag: str = ""
    ) -> list[Belief]:
        if self.clues is None:
            return side_beliefs(log, viewer, turn, self.book, dex, teams=self.teams)
        key = (tag, log, viewer, turn)
        if self._last is None or self._last[0] != key:  # the bot asks twice a turn
            self._last = (key, self._with_clues(*key, dex))
        return self._last[1]

    def _with_clues(
        self, tag: str, log: str, viewer: str, turn: int, dex: Any
    ) -> list[Belief]:
        calc, store = self.clues or (None, None)
        ask = SI.battle_evidence(tag, log, dex, calc, store, guessed=True)
        rows = SI._shown_by_turn(log, dex)[viewer].get(turn)
        found = ask(viewer, turn, rows) if rows else None
        return side_beliefs(log, viewer, turn, self.book, dex, found, teams=self.teams)


class FixedSets:
    """The beliefs the bot had, for a worker process that builds its turn again
    (`wpa.cores.Turn`)."""

    def __init__(self, beliefs: Sequence[Belief]) -> None:
        self._beliefs = list(beliefs)

    def beliefs(
        self, log: str, viewer: str, turn: int, dex: Any, tag: str = ""
    ) -> list[Belief]:
        return self._beliefs


def beliefs_for(
    tools: Any, log: str, viewer: str, turn: int, dex: Any, tag: str = ""
) -> list[Belief] | None:
    """What `viewer` can believe about the other side's sets, or None when the
    engine sees their sheets or doesn't guess them whole. A Pokemon that the
    opponent book (`wpa.book.BookStore`) saw this very player bring is left to
    the book, which knows more about it than everybody's sets do: its belief
    comes back empty, and `foes` keeps the engine's guess for it."""
    whole = getattr(tools, "whole_sets", None)
    if whole is None or tools.hidden is None:
        return None
    return _but_for_the_book(tools, log, whole.beliefs(log, viewer, turn, dex, tag))


def _but_for_the_book(tools: Any, log: str, beliefs: list[Belief]) -> list[Belief]:
    who = getattr(tools.hidden, "opponent", None)
    player = who(log) if who else None
    mons = player.mons if player else {}
    seen = {sp for sp, shown in mons.items() if shown.games}
    return [replace(b, sets={}) if b.species in seen else b for b in beliefs]


def recognizes(tools: Any, species: Sequence[str]) -> bool:
    """Was somebody else seen with these six, and does this run go by it?"""
    teams = getattr(getattr(tools, "whole_sets", None), "teams", None)
    if teams is None or tools.hidden is None:
        return False
    return teams.find(species) is not None


def preview_beliefs(
    tools: Any, log: str, species: Sequence[str]
) -> list[Belief] | None:
    """What can be believed about the other six at team preview when somebody else
    was seen with them (issue 103); None when they are not known, and then the
    engine's guess stays as it is."""
    if not recognizes(tools, species):
        return None
    whole = tools.whole_sets
    rows = [(sp, False, SI.Shown()) for sp in species]
    return _but_for_the_book(tools, log, SI._team(whole.book, rows, teams=whole.teams))


def with_whole_sets(tools: Any, path: Path) -> Any:
    """`tools` with the book of whole sets (`python -m wpa.set_inference build`)."""
    import dataclasses

    from wpa.set_inference import load

    if not Path(path).exists():
        raise SystemExit(
            f"No book of sets at {path}: run `python -m wpa.set_inference build` first"
        )
    book = load(Path(path))
    print(f"The opponent's sets are guessed whole ({path}, {book.games} games)")
    return dataclasses.replace(tools, whole_sets=WholeSets(book))


def with_clues(tools: Any, fmt: str) -> Any:
    """`tools` whose guess at a hidden set also counts damage and turn order."""
    import dataclasses

    from wpa.damage import for_format

    whole = tools.whole_sets
    if not isinstance(whole, WholeSets):
        raise SystemExit("--damage-clues needs --whole-sets")
    print("Damage and turn order count in the guess at their sets (issue 131)")
    clues = (for_format(tools.calc, fmt), tools.store)
    return dataclasses.replace(
        tools, whole_sets=WholeSets(whole.book, clues, whole.teams)
    )


def with_known_teams(tools: Any, path: Path) -> Any:
    """`tools` that know a team somebody else was seen with (issue 103)."""
    import dataclasses

    from wpa import known_teams as KT

    whole = tools.whole_sets
    if not isinstance(whole, WholeSets):
        raise SystemExit("--known-teams needs --whole-sets")
    if not Path(path).exists():
        raise SystemExit(
            f"No teams at {path}: run `python -m wpa.known_teams build` first"
        )
    teams = KT.load(Path(path))
    print(
        f"Teams seen before count in the guess at their sets ({path}, "
        f"{len(teams.teams)} teams of {teams.games} games)"
    )
    return dataclasses.replace(
        tools, whole_sets=WholeSets(whole.book, whole.clues, teams)
    )
