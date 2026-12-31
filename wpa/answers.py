"""Team preview's answers rule (Week 21). Off by default since issue 140: in its
test it won 17 of 200 games, 81 of 200 without it (runbook section 48).

The PO, 14 Dec: "Are you bringing av rillaboom and fairy type primarina into
that matchup and preserving them in case the drago is in the back?". Against
SunRainCoach's Regidrago team the bot never brought both, led Salamence (weak
to Dragon) in all seven games, and twice led Primarina into their Mega Gengar,
whose Sludge Bomb knocked it out on turn 1.

Against a player the opponent book knows:

- their **threats** are the Pokemon in this team preview they brought in at
  least half our games against them (`threats`);
- an **answer** to a threat is one of our six that survives each of its likely
  attacks from full health (it at its strongest: 32 points and a raising
  nature in its attacking stat, its believed item and ability; we as our sheet
  says, a Mega with its stone as the Mega), and either hits it back for at
  least `HIT_BACK` of its hit points or has Fake Out or a priority move that
  hits it first (`answers_for`);
- an answer is **exposed** when a Pokemon they lead with (in two games and a
  third of ours at least, from the book) knocks it out from full health and
  moves first even at its slowest;
- the four keeps an answer to each threat that has one, and does not lead an
  exposed answer when another pick avoids it (`keep_answers`). The damage
  comes from the calculator alone; nothing is played out.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

HIT_BACK = 0.5  # the share of a threat's hit points an answer's best hit takes
THREAT_SHARE = 0.5  # brought in at least this share of our games against them
THREATS_MOST = 3
PRIORITY_IN_TERRAIN = {"grassyglide": "grassysurge"}  # priority with our terrain
SPEED_UP = {"timid", "hasty", "jolly", "naive"}
SPEED_DOWN = {"brave", "relaxed", "quiet", "sassy"}


@dataclass
class Answers:
    """For each threat (species id), our sheet positions that answer it; the
    answers exposed to their usual lead; a note for the record."""

    answers: dict[str, set[int]] = field(default_factory=dict)
    exposed: set[int] = field(default_factory=set)
    note: str = ""


def threats(player, species: Sequence[str]) -> list[str]:
    """Their Pokemon in this preview (species ids) that the book shows this
    player brought in at least `THREAT_SHARE` of our games against them (and
    two at least), most brought first, at most `THREATS_MOST`."""
    if player is None or not player.games:
        return []
    out = []
    for sp in species:
        sh = player.mons.get(sp)
        if sh and sh.games >= 2 and sh.games >= THREAT_SHARE * player.games:
            out.append((sh.games, sp))
    out.sort(key=lambda x: -x[0])
    return [sp for _, sp in out[:THREATS_MOST]]


def stat(base: int, points: int, nature_up: bool, nature_down: bool) -> int:
    """A stat at level 50 in Champions (checked against our sheets: Rillaboom's
    Speed 85 + 20 + 2 = 107): base + 20 + points, then the nature."""
    v = base + 20 + points
    if nature_up:
        return int(v * 1.1)
    if nature_down:
        return int(v * 0.9)
    return v


def keep_answers(
    choices: Sequence[tuple[Any, float, float]],
    answers: Mapping[str, Collection[int]],
    exposed: Collection[int],
    hold: Collection[int] = (),
) -> list:
    """Team preview's choices, best first, with those whose four keeps an
    answer to every threat that has one put first, and among them those that
    do not lead an exposed answer first. When no choice keeps them all, the
    best one with its less likely back one (the second) swapped for an answer
    it lacks, one not exposed if there is one, comes first; never the last
    of `hold` in the four (our Mega Stone holders: the Mega rule)."""
    from wpa.advise import Pick

    needed = [set(a) for a in answers.values() if a]
    if not needed or not choices:
        return list(choices)

    def keeps(pick) -> bool:
        four = {*pick.leads, *pick.back}
        return all(four & a for a in needed)

    def leads_exposed(pick) -> bool:
        every = set().union(*needed)
        return any(i in every and i in exposed for i in pick.leads)

    best = [c for c in choices if keeps(c[0]) and not leads_exposed(c[0])]
    good = [c for c in choices if keeps(c[0]) and c not in best]
    if best or good:
        return best + good + [c for c in choices if c not in best and c not in good]
    pick, *rest = choices[0]
    four = {*pick.leads, *pick.back}
    back = list(pick.back)
    for a in needed:
        if four & a:
            continue
        add = sorted(a, key=lambda i: (i in exposed, i))[0]
        slot = len(back) - 1
        if back[slot] in hold and len(four & set(hold)) == 1:
            slot = 0
        back[slot] = add
        four = {*pick.leads, *back}
    made = (Pick(tuple(pick.leads), tuple(back)), *rest)
    return [made, *choices]


def answers_for(
    tools, fmt: str, paste: str, theirs: Sequence[str], opponent: str
) -> Answers:
    """The threats of this player's (the book), our answers to each, and the
    answers their usual lead exposes. Empty when the book does not know them."""
    from wpa import hidden as H
    from wpa.advise import preview_log
    from wpa.damage import for_format, request
    from wpa.team_sheets import SheetMon, sheets_from_log, to_id

    store = getattr(tools, "hidden", None)
    if store is None or not hasattr(store, "player"):
        return Answers()
    player = store.player(opponent)
    species = [to_id(s) for s in theirs]
    found = threats(player, species)
    if not found:
        return Answers()
    dex = tools.dexes[fmt]
    calc = for_format(tools.calc, fmt)
    tag, log = preview_log(paste, theirs, fmt, opponent=opponent)
    ours = list(sheets_from_log(log).get("p1", ()))
    sets = store.for_game(tag, log)
    shown = [SheetMon(i + 1, sp, "", "", (), "") for i, sp in enumerate(species)]
    believed = {m.species: m for m in H.belief_sheet(shown, sets, dex)}
    megas = H.megas_of(dex)

    def form(sp: str, item: str) -> str:
        return next((f for s, f in megas.get(sp, ()) if s == item), sp)

    def sps(points) -> dict[str, int]:
        keys = ("hp", "atk", "def", "spa", "spd", "spe")
        return dict(zip(keys, points or (0,) * 6))

    def ours_as(m) -> dict:
        fm = form(m.species, m.item)
        ab = m.ability
        if fm != m.species:
            ab = to_id((dex.species.get(fm, {}).get("abilities") or {}).get("0", ab))
        return {
            "species": fm,
            "nature": to_id(m.nature) or "serious",
            "sps": sps(m.sps),
            "item": m.item,
            "ability": ab,
            "hp": 1.0,
            "boosts": {},
            "status": "",
        }

    def theirs_as(m, attacking: str = "") -> dict:
        nature = {"atk": "adamant", "spa": "modest"}.get(attacking, "serious")
        points = {attacking: 32} if attacking else {"hp": 32}
        return {
            "species": form(m.species, m.item),
            "nature": nature,
            "sps": points,
            "item": m.item,
            "ability": m.ability,
            "hp": 1.0,
            "boosts": {},
            "status": "",
        }

    def attacks(m) -> list[str]:
        return [
            mv
            for mv in m.moves
            if dex.moves.get(mv, {}).get("category") in ("Physical", "Special")
        ]

    def top_share(answer: Mapping) -> float:
        rolls, top = answer.get("rolls") or [], answer.get("max_hp") or 0
        return max(rolls) / top if rolls and top else 0.0

    # their hits on each of ours, and ours on each threat, in one batch
    asks: list[tuple[str, Any]] = []
    for sp in set(found) | set(_lead_species(player)):
        m = believed.get(sp)
        if m is None:
            continue
        for mv in attacks(m):
            cat = dex.moves[mv]["category"]
            a = theirs_as(m, "atk" if cat == "Physical" else "spa")
            for i, o in enumerate(ours):
                asks.append((f"them|{sp}|{mv}|{i}", request(a, ours_as(o), mv)))
    for sp in found:
        m = believed.get(sp)
        if m is None:
            continue
        for i, o in enumerate(ours):
            for mv in o.moves:
                if dex.moves.get(mv, {}).get("category") in ("Physical", "Special"):
                    asks.append(
                        (f"us|{sp}|{mv}|{i}", request(ours_as(o), theirs_as(m), mv))
                    )
    got = dict(zip((k for k, _ in asks), calc.run([r for _, r in asks])))

    def taken(sp: str, i: int) -> float:
        m = believed.get(sp)
        return (
            max(
                (top_share(got.get(f"them|{sp}|{mv}|{i}", {})) for mv in attacks(m)),
                default=0.0,
            )
            if m
            else 0.0
        )

    def first(i: int, mv: str) -> bool:
        if mv == "fakeout":
            return True
        prio = dex.moves.get(mv, {}).get("priority", 0) or 0
        need = PRIORITY_IN_TERRAIN.get(mv)
        return prio > 0 or bool(need and any(o.ability == need for o in ours))

    out = Answers()
    for sp in found:
        keep = set()
        for i, o in enumerate(ours):
            if taken(sp, i) >= 1.0:
                continue
            back = max(
                (top_share(got.get(f"us|{sp}|{mv}|{i}", {})) for mv in o.moves),
                default=0.0,
            )
            if back >= HIT_BACK or any(first(i, mv) for mv in o.moves):
                keep.add(i)
        out.answers[sp] = keep
    every = set().union(*out.answers.values()) if out.answers else set()
    for i in every:
        mine = _speed(ours[i], dex, form(ours[i].species, ours[i].item))
        for sp in _lead_species(player):
            m = believed.get(sp)
            if m is None or sp not in species or taken(sp, i) < 1.0:
                continue
            if _least_speed(m, dex, form(m.species, m.item)) > mine:
                out.exposed.add(i)
    names = [o.species for o in ours]
    out.note = "; ".join(
        f"answers to {sp}: " + (", ".join(names[i] for i in sorted(a)) or "none")
        for sp, a in out.answers.items()
    )
    if out.exposed:
        out.note += "; not led into their lead: " + ", ".join(
            names[i] for i in sorted(out.exposed)
        )
    return out


def stone_holders(paste: str, dex) -> set[int]:
    """Our sheet positions (paste order) holding their own Mega Stone."""
    from wpa import hidden as H
    from wpa.team_sheets import to_id

    megas = H.megas_of(dex)
    out, i = set(), 0
    for block in paste.strip().split("\n\n"):
        head = block.strip().split("\n")[0] if block.strip() else ""
        if not head:
            continue
        name, _, item = head.partition(" @ ")
        species = to_id(name.split(" (")[0])
        if any(st == to_id(item) for st, _f in megas.get(species, ())):
            out.add(i)
        i += 1
    return out


def _lead_species(player) -> list[str]:
    """The Pokemon they lead with: led in two games at least, and in a third
    of our games against them."""
    if player is None or not player.games:
        return []
    led: dict[str, int] = {}
    for lead, n in player.leads.items():
        for sp in lead:
            led[sp] = led.get(sp, 0) + n
    return [sp for sp, n in led.items() if n >= 2 and 3 * n >= player.games]


def _speed(mon, dex, fm: str) -> int:
    """Our Pokemon's Speed, from its sheet."""
    from wpa.team_sheets import to_id

    base = dex.species.get(fm, {}).get("baseStats", {}).get("spe", 0)
    points = (mon.sps or (0,) * 6)[5]
    nature = to_id(mon.nature)
    return stat(base, points, nature in SPEED_UP, nature in SPEED_DOWN)


def _least_speed(mon, dex, fm: str) -> float:
    """Their Pokemon's Speed at the least it can be on a likely set: no points,
    a neutral nature, its Choice Scarf if believed."""
    base = dex.species.get(fm, {}).get("baseStats", {}).get("spe", 0)
    return stat(base, 0, False, False) * (1.5 if mon.item == "choicescarf" else 1.0)
