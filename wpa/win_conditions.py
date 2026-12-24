"""Issue 11: how each side wins from here, and which Pokemon it can't lose.

    python -m wpa.win_conditions GAME.json --player NAME --turn 5

From the duels on the board (`wpa.duels`) it reads, for either side:

- **their threats** and which of your Pokemon beats each one on;
- **keep**: a Pokemon that is the only answer to something that is left;
- **can go**: one that beats nothing that is left, the first to give up;
- **closer**: the one that beats most of what is left, and what still stops it;
- **time**: matchups that turn when a Tailwind or Trick Room runs out;
- **Perish Trap**: Perish Song with something that stops you from leaving, and
  who gets out or breaks it in time.

No Pokemon is named in the rules. It is a reading of matchups, not a win chance
and not a move to play. How far it can be trusted is in docs/WIN-CONDITIONS.md.
"""

from __future__ import annotations

import argparse
import math
from collections.abc import Collection, Hashable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from wpa.duels import Duel, Setting, fighters, table
from wpa.team_sheets import Dex, SheetMon, sheets_from_log, to_id

WINS = 0.5  # a duel is an answer when it is won more often than this
BRING, SIX = 4, 6


@dataclass(frozen=True)
class Board:
    answers: dict  # their Pokemon -> ours that beat it
    uncovered: tuple  # theirs that none of ours beats
    keep: tuple  # ours that are the only answer to something
    spare: tuple  # ours that beat nothing that is left
    closer: Hashable | None  # ours that beats most of what is left
    stoppers: tuple  # theirs that the closer doesn't beat
    risk: float  # the share of their side that ours don't beat, 0 to 1


def read_board(duels: Mapping[tuple, Duel], ours: Collection, theirs: Mapping) -> Board:
    """`ours`: our Pokemon still standing; `theirs`: theirs, each with the chance
    that it was brought. Everything is weighed by that chance."""
    answers = {
        j: tuple(i for i in ours if duels[(i, j)].value > WINS)
        for j, w in theirs.items()
        if w > 0
    }
    total = math.fsum(theirs[j] for j in answers) or 1.0
    risk = (
        math.fsum(
            theirs[j] * math.prod(1 - duels[(i, j)].value for i in ours)
            for j in answers
        )
        / total
    )
    beats = {i: [j for j in answers if i in answers[j]] for i in ours}
    worth = {i: math.fsum(theirs[j] for j in js) for i, js in beats.items()}
    top = max(worth, key=lambda i: worth[i], default=None)
    closer = top if top is not None and worth[top] > total / 2 else None
    return Board(
        answers,
        tuple(j for j, a in answers.items() if not a),
        tuple(i for i in ours if any(answers[j] == (i,) for j in answers)),
        tuple(i for i in ours if not beats[i]),
        closer,
        tuple(j for j in answers if closer is not None and closer not in answers[j]),
        risk,
    )


@dataclass(frozen=True)
class Trap:
    """Perish Song with a Pokemon that stops ours from leaving. `turns`: the
    turns left once it is sung (3 when it still has to be)."""

    trapper: int
    turns: int
    sung: bool = True


def perish_answers(
    trap: Trap, knock_out: Mapping, leaves: Collection, active: Collection
) -> dict:
    """Ours that get out of the trap or break it in time, with the turns they
    need. `knock_out`: turns each needs to knock the trapper out. `leaves`: ours
    that can't be held (a Ghost, a Shed Shell, a move that switches). Once the
    song is sung nobody comes in for a held Pokemon, so only `active` ones
    count; before that a Pokemon on the bench loses a turn coming in."""
    out = {}
    for i, turns in knock_out.items():
        if trap.sung and i not in active:
            continue
        late = int(i not in active)
        need = late if i in leaves else late + turns
        if need <= trap.turns:
            out[i] = need
    return out


@dataclass
class Plan:
    """One side's reading at a turn's start."""

    names: tuple[str, ...]
    foes: tuple[str, ...]
    duels: dict[tuple[int, int], Duel]
    board: Board
    theirs: Board  # the same, read for the other side
    trap: Trap | None = None
    trap_answers: dict[int, int] = field(default_factory=dict)
    later: list[tuple[str, int, tuple[tuple[int, int], ...]]] = field(
        default_factory=list
    )  # what runs out, in how many turns, and the duels we then win

    def text(self) -> str:
        def ours(xs) -> str:
            return ", ".join(self.names[i] for i in xs)

        def gone(names) -> str:
            got = list(names)
            return " and ".join(got) + (" is" if len(got) == 1 else " are") * bool(got)

        b, out = self.board, []
        for j, a in b.answers.items():
            out.append(f"  {self.foes[j]}: {ours(a) or 'NOBODY beats it one on one'}")
        out.insert(0, "Who beats what they have left, one on one:")
        if b.keep:
            why = [
                f"{self.names[i]} (your only answer to "
                + ", ".join(self.foes[j] for j, a in b.answers.items() if a == (i,))
                + ")"
                for i in b.keep
            ]
            out.append("Keep: " + "; ".join(why))
        if b.spare:
            out.append(f"Can go first: {ours(b.spare)} (beats nothing they have left)")
        if b.closer is not None:
            left = gone(self.foes[j] for j in b.stoppers)
            name = self.names[b.closer]  # type: ignore[index]
            out.append(
                f"Your way to win: {name}, once {left} gone"
                if left
                else f"Your way to win: {name} beats everything they have left"
            )
        t = self.theirs
        if t.closer is not None:
            left = gone(self.names[i] for i in t.stoppers)
            name = self.foes[t.closer]  # type: ignore[index]
            out.append(
                f"Their way to win: {name}, once {left} gone"
                if left
                else f"Their way to win: {name} beats everything you have left"
            )
        for what, turns, gained in self.later:
            pairs = ", ".join(
                f"{self.names[i]} beats {self.foes[j]}" for i, j in gained
            )
            out.append(f"When {what} ends (turns left: {turns}): {pairs}")
        if self.trap is not None:
            how = (
                f"Perish Song is on you: {self.trap.turns} left"
                if self.trap.sung
                else "Perish Trap is possible"
            )
            who = self.foes[self.trap.trapper]
            safe = ours(sorted(self.trap_answers, key=lambda i: self.trap_answers[i]))
            out.append(
                f"{how}, and {who} stops you from leaving. In time against it: "
                + (safe or "NOBODY")
            )
        return "\n".join(out)


def _ability(mon: SheetMon, st: Mapping, dex: Dex) -> str:
    from wpa.team_sheets import form_of

    if st.get("mega"):
        entry = form_of(mon, dex)
        if entry.get("isMega"):
            return to_id((entry.get("abilities") or {}).get("0", mon.ability))
    return mon.ability


def _free_to_go(mon: SheetMon, st: Mapping, dex: Dex) -> bool:
    from wpa.choices import PIVOT_MOVES
    from wpa.team_sheets import form_of

    entry = form_of(mon, dex) if st.get("mega") else dex.species.get(mon.species, {})
    return (
        "Ghost" in (entry.get("types") or ())
        or st.get("item") == "shedshell"
        or bool(PIVOT_MOVES & set(mon.moves))
    )


def _find_trap(us, them, side, foes_side, duels, dex: Dex, chance):
    """The Perish Trap on this board, and ours that get out of it in time."""
    singers = [j for j, (m, _s, _p) in them.items() if "perishsong" in m.moves]
    holders = [
        j for j, (m, s, _p) in them.items() if _ability(m, s, dex) == "shadowtag"
    ]
    counts = [
        p["perish"]
        for p in side
        if p["active"] and not p["fainted"] and p.get("perish")
    ]
    if not holders or not (singers or counts):
        return None, {}
    holder = max(holders, key=lambda j: (foes_side[j]["active"], chance[j]))
    trap = Trap(holder, min(counts), True) if counts else Trap(holder, 3, False)
    active = {i for i in us if side[i]["active"]}
    leaves = {i for i, (m, s, _p) in us.items() if _free_to_go(m, s, dex)}
    turns = {i: duels[(i, holder)].ours for i in us}
    return trap, perish_answers(trap, turns, leaves, active)


def chances(side: Sequence[Mapping]) -> dict[int, float]:
    """The chance that each standing Pokemon is one of the four brought, from
    what has been on the field."""
    seen = [p["active"] or p["fainted"] or p["hp_fraction"] > 0 for p in side]
    unseen = seen.count(False)
    rest = max(0, BRING - sum(seen)) / unseen if unseen else 0.0
    return {i: 1.0 if seen[i] else rest for i, p in enumerate(side) if not p["fainted"]}


def from_state(
    state: Mapping, joined, role: str, sheets: Mapping, dex: Dex, calc, usage=None
) -> Plan | None:
    """The reading of one board (`wpa.decisions.build_game`'s state at a turn's
    start) for `role`; None when a side has nobody left."""
    from wpa.resolver import field_from_timers

    other = "p2" if role == "p1" else "p1"
    mine, foes = state["our_pokemon"], state["opp_pokemon"]
    us = fighters(mine, sheets[role], dex, usage or {})
    them = fighters(foes, sheets[other], dex, usage or {})
    here, there = chances(mine), chances(foes)
    us = {i: f for i, f in us.items() if here.get(i, 0) > 0}
    them = {j: f for j, f in them.items() if there.get(j, 0) > 0}
    if not us or not them:
        return None
    f = field_from_timers(joined, role)
    winds = {r: f.sides[r].get("tailwind", 0) for r in (role, other)}

    def setting(tailwind, room) -> Setting:
        return Setting(
            f.weather,
            f.terrain,
            room,
            tailwind,
            {
                r: [
                    x
                    for x in ("reflect", "lightscreen", "auroraveil")
                    if f.sides[r].get(x)
                ]
                for r in (role, other)
            },
        )

    on = {r for r, n in winds.items() if n}
    bench = {i for i in us if not mine[i]["active"]}
    far = {j for j in them if not foes[j]["active"]}
    now = table(us, them, dex, calc, role, setting(on, bool(f.trickroom)), bench)

    def flipped(duels) -> dict:
        return {
            (j, i): Duel(d.theirs, d.ours, 1 - d.first, j in far)
            for (i, j), d in duels.items()
        }

    later = []
    ends = [
        ("their Tailwind", winds[other], on - {other}, bool(f.trickroom)),
        ("Trick Room", f.trickroom, on, False),
    ]
    for what, turns, tail, room in ends:
        if turns:
            then = table(us, them, dex, calc, role, setting(tail, room), bench)
            gained = tuple(
                k
                for k in now
                if then[k].value > WINS >= now[k].value and there[k[1]] == 1
            )
            if gained:
                later.append((what, int(turns), gained))
    trap, out = _find_trap(us, them, mine, foes, now, dex, there)
    return Plan(
        tuple(
            dex.species.get(m.species, {}).get("name", m.species) for m in sheets[role]
        ),
        tuple(
            dex.species.get(m.species, {}).get("name", m.species) for m in sheets[other]
        ),
        now,
        read_board(now, list(us), {j: there[j] for j in them}),
        read_board(flipped(now), list(them), {i: here[i] for i in us}),
        trap,
        out,
        later,
    )


def plan(log: str, role: str, turn: int, dex: Dex, durations, calc, usage=None) -> Plan:
    """The reading at the start of `turn`, from the log before it."""
    from wpa.advise import up_to_turn
    from wpa.decisions import build_game

    sheets = sheets_from_log(log)
    game = build_game(up_to_turn(log, turn), durations)
    at = [
        k
        for k, s in enumerate(game.states[role])
        if s["moment"] == "turn_start" and s["turn"] == turn
    ]
    if not at:
        raise ValueError(f"the log has no turn {turn}")
    got = from_state(
        game.states[role][at[0]],
        game.joined[role][at[0]],
        role,
        sheets,
        dex,
        calc,
        usage,
    )
    if got is None:
        raise ValueError("one side has nobody left")
    return got


def main(argv: Sequence[str] | None = None) -> None:  # pragma: no cover
    from wpa import replay as R
    from wpa.damage import Calc, for_format
    from wpa.durations import FORMAT_MODS, load_all, showdown_for
    from wpa.spreads import UsageStore
    from wpa.team_sheets import load_dex

    p = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    p.add_argument("game", help="a saved replay with both team sheets")
    p.add_argument("--player", required=True, help="your Showdown name (or p1, p2)")
    p.add_argument("--turn", type=int, required=True)
    p.add_argument("--showdown", type=Path, default=Path("pokemon-showdown"))
    p.add_argument("--usage", type=Path, default=Path("usage_stats"))
    a = p.parse_args(argv)
    try:
        tag, log = R.load(a.game)
        fmt = R.format_for(tag, log)
        role = a.player if a.player in ("p1", "p2") else R.side_of(log, a.player)
        if not R.has_sheets(log):
            raise R.ReplayError("this game shows no team sheets")
        dex = load_dex(showdown_for(fmt, a.showdown), FORMAT_MODS[fmt])
        usage = UsageStore(a.usage).for_game(tag, log)
        calc = for_format(Calc(), fmt)
        got = plan(log, role, a.turn, dex, load_all(a.showdown)[fmt], calc, usage)
    except (R.ReplayError, ValueError) as e:
        raise SystemExit(str(e)) from e
    print(f"The start of turn {a.turn}, for {a.player}\n")
    print(got.text())


if __name__ == "__main__":  # pragma: no cover
    main()
