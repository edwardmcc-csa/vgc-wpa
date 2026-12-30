"""Week 19, Task 8 (the PO, 26 Nov: "tracking common opponents and their
sets"): an opponent book.

The ladder meets the same few players again and again (the pilot: 64 games, 23
players; SunRainCoach 18 times, Bowish44832 10). For each player, from the
games kept, what each of their Pokemon has shown: the moves it used, the item
and ability the game revealed, the leads they opened with, and what the turn
order and one-move games say about a Choice item (`choice_item`). The next
time we meet them, their own sets come first when guessing what is hidden
(`player_sets`, `BookStore`); the ladder's usage fills the rest.

    python -m wpa.book build --logs reports/pilot_regmc/logs
    python -m wpa.book show Bowish44832
    python -m wpa.book check --logs reports/pilot_regmc/logs

The book is a file (`reports/opponent_book_regmc.json`), not committed: the
ladder adds each game it plays to it (`wpa.ladder --book`)."""

from __future__ import annotations

import argparse
import json
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path

from wpa.hidden import SetUsage, belief_sheet, megas_of
from wpa.team_sheets import Dex, SheetMon, to_id

ROLES = ("p1", "p2")
DEFAULT = "reports/opponent_book_{fmt}.json"
FASTER_BY = 15  # base Speed: a Pokemon this much faster should move first
# abilities that raise Speed in weather or terrain, or once the item is gone
SPEED_ABILITIES = {
    "chlorophyll",
    "swiftswim",
    "sandrush",
    "slushrush",
    "surgesurfer",
    "unburden",
    "quickfeet",
}
# a turn whose order these may have changed is not read for Speed
ORDER_CHANGERS = (
    "Quick Claw",
    "Quick Draw",
    "Custap",
    "After You",
    "Quash",
    "Instruct",
    "Dancer",
    "Trick Room",
)
CHOICE = ("choicescarf", "choiceband", "choicespecs")
NO_RECOIL = {"magicguard", "sheerforce"}  # Life Orb does not hurt these (Week 21)
LIFT = 1e3  # their own set's weight over the ladder's (`player_sets`)


@dataclass
class Shown:
    """One of a player's Pokemon over the games it was brought in: the games
    each move was used in, each item and ability revealed; the games it used
    one attacking move only (twice or more) or several, and the games it moved
    before one of ours that should have been faster (`turn_facts`)."""

    games: int = 0
    moves: dict[str, int] = field(default_factory=dict)
    items: dict[str, int] = field(default_factory=dict)
    abilities: dict[str, int] = field(default_factory=dict)
    one_move: int = 0
    many_moves: int = 0
    outsped: int = 0
    # Week 21 (14 Dec): the games it used Struggle while locked (a Choice item's
    # lock is what forces it), and the items the games ruled out, each with the
    # games that did (no Life Orb damage after hitting; a hit too strong for it)
    struggled: int = 0
    ruled_out: dict[str, int] = field(default_factory=dict)


@dataclass
class Player:
    name: str = ""
    games: int = 0
    mons: dict[str, Shown] = field(default_factory=dict)
    leads: dict[tuple[str, ...], int] = field(default_factory=dict)
    # Week 20 (PO, 10 Dec): our leads against them, each [games, games won]
    against: dict[tuple[str, ...], list[int]] = field(default_factory=dict)


@dataclass
class Book:
    players: dict[str, Player] = field(default_factory=dict)
    games: list[str] = field(default_factory=list)  # the games in it, by tag


@dataclass
class Facts:
    """One Pokemon in one game: the moves it used (not called by another
    move), how many times, and whether it moved before a faster one."""

    uses: int = 0
    moves: set[str] = field(default_factory=set)
    outsped: bool = False
    lead: bool = False
    struggled: bool = False  # Week 21
    dealt: bool = False  # its attack hurt one of the other side's
    recoil: bool = False  # it took Life Orb damage


def _who(ref: str) -> tuple[str, str]:
    """'p1a: Garchomp' -> ('p1', 'Garchomp')."""
    side, _, name = ref.partition(": ")
    return side[:2], name


def _species(details: str) -> str:
    return to_id(details.split(",")[0])


def _base_speed(dex: Dex, form: str) -> int:
    return int((dex.species.get(form, {}).get("baseStats") or {}).get("spe", 0))


def _can_have(dex: Dex, form: str, abilities: Collection[str]) -> bool:
    own = (dex.species.get(form, {}).get("abilities") or {}).values()
    return any(to_id(a) in abilities for a in own)


def players(log: str) -> dict[str, str]:
    """Each role's player name, as the log shows it."""
    out: dict[str, str] = {}
    for line in log.split("\n"):
        if line.startswith("|player|"):
            p = line.split("|")
            if len(p) > 3 and p[2] in ROLES and p[3] and p[2] not in out:
                out[p[2]] = p[3]
    return out


def turn_facts(log: str, dex: Dex) -> dict[str, dict[str, Facts]]:
    """Each side's Pokemon that came out in the game (by their team preview
    species), with what they did (`Facts`). A Pokemon outsped another (the
    other side's, or since Week 21 its partner) when it moved first with an
    attack of no priority, against an attack of no priority, from a Pokemon
    at least `FASTER_BY` base Speed faster, with no Tailwind on its side or
    Trick Room, no Speed stage up on it or down on the other, the other not
    paralysed, and no ability of its that raises Speed (`SPEED_ABILITIES`)."""
    preview: dict[str, set[str]] = {r: set() for r in ROLES}
    out: dict[str, dict[str, Facts]] = {r: {} for r in ROLES}
    names: dict[tuple[str, str], str] = {}  # (role, name) -> preview species
    form: dict[tuple[str, str], str] = {}
    stage: dict[tuple[str, str], int] = {}
    par: set[tuple[str, str]] = set()
    tailwind = {r: False for r in ROLES}
    trickroom = False
    started = False
    turn: list[tuple] = []  # this turn's moves: (role, name, move, conditions)
    changed = False
    last: tuple[str, str] | None = None  # who moved last (Week 21)

    def preview_species(role: str, sp: str) -> str:
        if sp in preview[role]:
            return sp
        base = to_id(dex.species.get(sp, {}).get("baseSpecies", ""))
        return base if base in preview[role] else sp

    def plain(move: str) -> bool:
        m = dex.moves.get(move, {})
        return (
            int(m.get("priority") or 0) == 0
            and m.get("category") not in (None, "Status")
            and move != "grassyglide"
        )

    def settle() -> None:
        if changed:
            return
        for i, (r, n, mv, mine) in enumerate(turn):
            for r2, n2, mv2, theirs in turn[i + 1 :]:
                if not (plain(mv) and plain(mv2)):
                    continue
                # Week 21: its own partner counts too (SunRainCoach's Regidrago
                # moved before their Sneasler); one Tailwind speeds both
                if r2 != r and (mine["tailwind"] or theirs["tailwind_other"]):
                    continue
                if mine["tr"]:
                    continue
                if theirs["tr"] or mine["stage"] > 0 or theirs["stage"] < 0:
                    continue
                if theirs["par"] or mine["speedy"]:
                    continue
                if theirs["spe"] >= mine["spe"] + FASTER_BY:
                    out[r][names[(r, n)]].outsped = True

    for line in log.split("\n"):
        p = line.split("|")
        if len(p) < 2:
            continue
        kind = p[1]
        if kind == "poke" and len(p) > 3:
            preview[p[2]].add(_species(p[3]))
        elif kind in ("switch", "drag", "replace") and len(p) > 3:
            r, n = _who(p[2])
            sp = _species(p[3])
            if (r, n) not in names:
                names[(r, n)] = preview_species(r, sp)
            out[r].setdefault(names[(r, n)], Facts()).lead |= not started
            form[(r, n)], stage[(r, n)] = sp, 0
        elif kind == "detailschange" and len(p) > 3:
            form[_who(p[2])] = _species(p[3])
        elif kind == "turn":
            settle()
            started, turn, changed = True, [], False
        elif kind in ("win", "tie"):
            settle()
            turn = []
        elif kind in ("-boost", "-unboost") and len(p) > 4 and p[3] == "spe":
            k = _who(p[2])
            n = int(p[4]) if p[4].lstrip("-").isdigit() else 0
            stage[k] = stage.get(k, 0) + (n if kind == "-boost" else -n)
        elif kind == "-clearallboost":
            stage = {k: 0 for k in stage}
        elif kind in ("-clearboost", "-clearnegativeboost") and len(p) > 2:
            k = _who(p[2])
            low = kind == "-clearnegativeboost"
            stage[k] = max(0, stage.get(k, 0)) if low else 0
        elif kind == "-status" and len(p) > 3 and p[3] == "par":
            par.add(_who(p[2]))
        elif kind == "-curestatus" and len(p) > 2:
            par.discard(_who(p[2]))
        elif kind in ("-sidestart", "-sideend") and len(p) > 3 and "Tailwind" in p[3]:
            tailwind[p[2][:2]] = kind == "-sidestart"
        elif (
            kind in ("-fieldstart", "-fieldend") and len(p) > 2 and "Trick Room" in p[2]
        ):
            trickroom = kind == "-fieldstart"
        elif kind == "-damage" and len(p) > 2 and last is not None:
            r, n = _who(p[2])
            if "[from] item: Life Orb" in p[4:]:
                if (r, n) in names:
                    out[r][names[(r, n)]].recoil = True
            elif not any(x.startswith("[from]") for x in p[4:]) and r != last[0]:
                if last in names:
                    out[last[0]][names[last]].dealt = True
        elif kind == "move" and len(p) > 3:
            r, n = _who(p[2])
            if (r, n) not in names or any(x.startswith("[from]") for x in p[4:]):
                continue
            f = out[r][names[(r, n)]]
            mv = to_id(p[3])
            last = (r, n)
            if mv == "struggle":  # Week 21: not a move it chose
                f.struggled = True
                continue
            f.uses += 1
            f.moves.add(mv)
            if not started or any(t == r and nn == n for t, nn, *_x in turn):
                continue
            fm = form.get((r, n), names[(r, n)])
            other = "p2" if r == "p1" else "p1"
            turn.append(
                (
                    r,
                    n,
                    mv,
                    {
                        "tailwind": tailwind[r],
                        "tailwind_other": tailwind[other],
                        "tr": trickroom,
                        "stage": stage.get((r, n), 0),
                        "par": (r, n) in par,
                        "spe": _base_speed(dex, fm),
                        "speedy": _can_have(dex, fm, SPEED_ABILITIES),
                    },
                )
            )
        if any(x in line for x in ORDER_CHANGERS):
            changed = True
    return out


# --------------------------------------------------------------------------
# Week 21 (the PO, 14 Dec): what a hit says about the attacker's item
# --------------------------------------------------------------------------

# how much an item can raise one hit (an upper bound; Expert Belt as if super
# effective); any other item, 1
TYPE_ITEMS = {
    "blackbelt": "Fighting",
    "blackglasses": "Dark",
    "charcoal": "Fire",
    "dragonfang": "Dragon",
    "fairyfeather": "Fairy",
    "hardstone": "Rock",
    "magnet": "Electric",
    "metalcoat": "Steel",
    "miracleseed": "Grass",
    "mysticwater": "Water",
    "nevermeltice": "Ice",
    "poisonbarb": "Poison",
    "sharpbeak": "Flying",
    "silkscarf": "Normal",
    "silverpowder": "Bug",
    "softsand": "Ground",
    "spelltag": "Ghost",
    "twistedspoon": "Psychic",
}
# the items a hit can rule out (Week 21): the Choice items, Life Orb, and the
# ones ladder sets hold that raise no hit
ITEMS_READ = (
    "choicescarf",
    "choiceband",
    "choicespecs",
    "lifeorb",
    "expertbelt",
    "sitrusberry",
    "focussash",
    "leftovers",
    "assaultvest",
    "rockyhelmet",
    "safetygoggles",
    "covertcloak",
    "clearamulet",
    "mentalherb",
    "whiteherb",
    "lumberry",
    "boosterenergy",
    *TYPE_ITEMS,
)
# moves whose power the turn order, the game so far or a hidden stat decides
UNREAD_MOVES = {
    "lastrespects",
    "ragefist",
    "payback",
    "avalanche",
    "assurance",
    "boltbeak",
    "fishiousrend",
    "retaliate",
    "stompingtantrum",
    "temperflare",
    "lashout",
    "revenge",
    "furycutter",
    "echoedvoice",
    "rollout",
    "iceball",
    "fling",
    "beatup",
    "present",
    "spitup",
    "punishment",
    "storedpower",
    "powertrip",
    "electroball",
    "gyroball",
    "flail",
    "reversal",
    "foulplay",
    "bodypress",
    "terablast",
    "photongeyser",
    "naturalgift",
    "hiddenpower",
    "magnitude",
}
FULL_POWER_AT_HP = {"eruption", "waterspout", "dragonenergy"}  # 150 x its HP
HIT_SLACK = 1.5  # percent: the log rounds each side's hit points


def item_boost(item: str, move: Mapping) -> float:
    """The most `item` can raise a hit of `move` (Week 21)."""
    cat, kind = move.get("category"), move.get("type")
    if item == "choiceband":
        return 1.5 if cat == "Physical" else 1.0
    if item == "choicespecs":
        return 1.5 if cat == "Special" else 1.0
    if item == "lifeorb":
        return 1.3
    if item == "expertbelt" or TYPE_ITEMS.get(item) == kind:
        return 1.2
    if item == "muscleband":
        return 1.1 if cat == "Physical" else 1.0
    if item == "wiseglasses":
        return 1.1 if cat == "Special" else 1.0
    if item == "punchingglove":
        return 1.1
    return 1.0


@dataclass
class Hit:
    """One clean hit by their Pokemon on one of ours: who, with what, how much
    (percent of our Pokemon's hit points), and the requests that give the most
    it could do holding no item, one for each ability its form can have."""

    species: str  # their Pokemon, by its team preview species
    move: str
    dealt: float
    requests: list[dict]


def clean_hits(log: str, dex: Dex, theirs: str) -> list[Hit]:
    """The hits by `theirs`' Pokemon on the other side's whose most possible
    damage can be worked out (Week 21): our Pokemon's sheet is in the log, the
    hit was no critical hit, not a multi-hit move nor one whose power the game
    so far decides, and Helping Hand did not boost it. Their Pokemon is taken
    at its strongest: 32 points and a raising nature in its attacking stat,
    each ability its form can have; the field, both sides' stat stages, our
    screens and our item as the log shows them."""
    from wpa.damage import request
    from wpa.team_sheets import sheets_from_log

    ours = "p2" if theirs == "p1" else "p1"
    sheet = {m.species: m for m in sheets_from_log(log).get(ours, ())}
    if not sheet or not any(m.sps for m in sheet.values()):
        return []
    preview: dict[str, set[str]] = {r: set() for r in ROLES}
    names: dict[tuple[str, str], str] = {}
    form: dict[tuple[str, str], str] = {}
    hp: dict[tuple[str, str], float] = {}
    boosts: dict[tuple[str, str], dict[str, int]] = {}
    unsure: set[tuple[str, str]] = set()
    item: dict[str, str] = {sp: m.item for sp, m in sheet.items()}
    weather = terrain = ""
    screens = {"reflect": False, "lightscreen": False, "auroraveil": False}
    helped: set[tuple[str, str]] = set()
    out: list[Hit] = []
    move: tuple | None = None  # (attacker key, move id, spread, crit targets)
    pending: list[tuple] = []  # this move's hits: (target key, before, after)

    def frac(cond: str) -> float | None:
        head = cond.split()[0] if cond else ""
        if head == "0":
            return 0.0
        a, _, b = head.partition("/")
        try:
            return float(a) / float(b)
        except ValueError:
            return None

    def flush() -> None:
        nonlocal move, pending
        if move is not None:
            k, mv, spread_hit, crits = move
            for tk, before, after in pending:
                if tk in crits or k in unsure or tk in unsure or k in helped:
                    continue
                h = hit(k, mv, spread_hit, tk, before, after)
                if h is not None:
                    out.append(h)
        move, pending = None, []

    def hit(k, mv, spread_hit, tk, before, after) -> Hit | None:
        m = dex.moves.get(mv, {})
        if mv in UNREAD_MOVES or m.get("multihit") or m.get("category") == "Status":
            return None
        our_sp = names.get(tk, "")
        mine = sheet.get(our_sp)
        if mine is None or mine.sps is None or before is None or after is None:
            return None
        atk = "atk" if m.get("category") == "Physical" else "spa"
        fm = form.get(k, names.get(k, ""))
        abilities = (dex.species.get(fm, {}).get("abilities") or {}).values()
        our_fm = form.get(tk, our_sp)
        our_ab = mine.ability
        if our_fm != our_sp:  # Mega Evolved: its Mega's ability
            our_ab = to_id(
                (dex.species.get(our_fm, {}).get("abilities") or {}).get("0", our_ab)
            )
        stats = ("hp", "atk", "def", "spa", "spd", "spe")
        d = {
            "species": our_fm,
            "nature": to_id(mine.nature) or "serious",
            "sps": dict(zip(stats, mine.sps)),
            "item": item.get(our_sp, ""),
            "ability": our_ab,
            "hp": before,
            "boosts": dict(boosts.get(tk, {})),
            "status": "",
        }
        bp = None
        if mv in FULL_POWER_AT_HP:
            bp = max(1, int(150 * min(1.0, hp.get(k, 1.0) + 0.01)))
        field = {"weather": weather, "terrain": terrain, **screens}
        reqs = []
        for ab in sorted({to_id(a) for a in abilities} or {""}):
            a = {
                "species": fm,
                "nature": "adamant" if atk == "atk" else "modest",
                "sps": {atk: 32},
                "item": "",
                "ability": ab,
                "hp": hp.get(k, 1.0),
                "boosts": dict(boosts.get(k, {})),
                "status": "",
            }
            reqs.append(request(a, d, mv, spread=spread_hit, field=field, bp=bp))
        dealt = 100.0 * (before - after)
        return Hit(names.get(k, fm), mv, dealt, reqs)

    for line in log.split("\n"):
        p = line.split("|")
        if len(p) < 2:
            continue
        kind = p[1]
        if kind == "poke" and len(p) > 3:
            preview[p[2]].add(_species(p[3]))
        elif kind in ("switch", "drag", "replace") and len(p) > 3:
            flush()
            k = _who(p[2])
            sp = _species(p[3])
            if k not in names:
                base = to_id(dex.species.get(sp, {}).get("baseSpecies", ""))
                names[k] = (
                    base if base in preview[k[0]] and sp not in preview[k[0]] else sp
                )
            form[k], boosts[k] = sp, {}
            unsure.discard(k)
            if len(p) > 4:
                hp[k] = frac(p[4]) or hp.get(k, 1.0)
        elif kind == "detailschange" and len(p) > 3:
            form[_who(p[2])] = _species(p[3])
        elif kind == "turn":
            flush()
            helped = set()
        elif kind == "move" and len(p) > 3:
            flush()
            k = _who(p[2])
            if k[0] == theirs and not any(x.startswith("[from]") for x in p[4:]):
                tag = next((x for x in p[4:] if x.startswith("[spread]")), "")
                spread_hit = len(tag.split(",")) > 1 if tag else False
                move = (k, to_id(p[3]), spread_hit, set())
        elif kind == "-crit" and len(p) > 2 and move is not None:
            move[3].add(_who(p[2]))
        elif kind == "-damage" and len(p) > 3:
            k = _who(p[2])
            now = frac(p[3])
            if (
                move is not None
                and k[0] == ours
                and not any(x.startswith("[from]") for x in p[4:])
            ):
                pending.append((k, hp.get(k, 1.0), now))
            if now is not None:
                hp[k] = now
        elif kind in ("-heal", "-sethp") and len(p) > 3:
            now = frac(p[3])
            if now is not None:
                hp[_who(p[2])] = now
        elif kind in ("-boost", "-unboost", "-setboost") and len(p) > 4:
            k = _who(p[2])
            n = int(p[4]) if p[4].lstrip("-").isdigit() else 0
            b = boosts.setdefault(k, {})
            if kind == "-setboost":
                b[p[3]] = n
            else:
                b[p[3]] = max(
                    -6, min(6, b.get(p[3], 0) + (n if kind == "-boost" else -n))
                )
        elif kind == "-clearallboost":
            boosts = {k: {} for k in boosts}
        elif kind == "-clearboost" and len(p) > 2:
            boosts[_who(p[2])] = {}
        elif kind == "-clearnegativeboost" and len(p) > 2:
            k = _who(p[2])
            boosts[k] = {s: v for s, v in boosts.get(k, {}).items() if v > 0}
        elif kind in ("-copyboost", "-swapboost", "-invertboost") and len(p) > 2:
            unsure.update(_who(x) for x in p[2:4] if x.startswith("p"))
        elif kind == "-weather" and len(p) > 2:
            weather = "" if p[2] == "none" else to_id(p[2])
        elif kind in ("-fieldstart", "-fieldend") and len(p) > 2 and "Terrain" in p[2]:
            terrain = to_id(p[2].split(": ")[-1]) if kind == "-fieldstart" else ""
        elif kind in ("-sidestart", "-sideend") and len(p) > 3 and p[2][:2] == ours:
            key = to_id(p[3].split(": ")[-1])
            if key in screens:
                screens[key] = kind == "-sidestart"
        elif kind == "-singleturn" and len(p) > 3 and "Helping Hand" in p[3]:
            helped.add(_who(p[2]))
        elif kind == "-enditem" and len(p) > 2:
            k = _who(p[2])
            if k[0] == ours and k in names:
                item[names[k]] = ""
        elif kind == "-item" and len(p) > 3:
            k = _who(p[2])
            if k[0] == ours and k in names:
                item[names[k]] = to_id(p[3])
    flush()
    return out


def ruled_out_by_hits(
    hits: Sequence[Hit], calc, dex: Dex, items: Collection[str]
) -> dict[str, set[str]]:
    """For each of their Pokemon, the items among `items` that one of its hits
    was too strong for: the most it could do with no item, raised as far as
    the item can (`item_boost`), still short of what it dealt (Week 21)."""
    if not hits:
        return {}
    answers = calc.run([r for h in hits for r in h.requests])
    out: dict[str, set[str]] = {}
    i = 0
    for h in hits:
        got = answers[i : i + len(h.requests)]
        i += len(h.requests)
        most = 0.0
        for a in got:
            rolls, top = a.get("rolls") or [], a.get("max_hp") or 0
            if not rolls or not top:
                most = -1.0
                break
            most = max(most, 100.0 * max(rolls) / top)
        if most <= 0:
            continue
        m = dex.moves.get(h.move, {})
        for it in items:
            if most * item_boost(it, m) + HIT_SLACK < h.dealt:
                out.setdefault(h.species, set()).add(it)
    return out


def _own_abilities(dex: Dex, species: str) -> set[str]:
    return {
        to_id(a) for a in (dex.species.get(species, {}).get("abilities") or {}).values()
    }


def add_game(
    book: Book, tag: str, log: str, dex: Dex, table, ours: Collection[str], calc=None
) -> bool:
    """Adds what one game showed of each player in it who is not one of `ours`
    (by name); a game already in the book is not added again. False if not
    added."""
    from wpa.decisions import build_game

    tag = tag.removeprefix("battle-")
    if tag in book.games:
        return False
    mine = {to_id(x) for x in ours}
    who = players(log)
    theirs = [r for r in ROLES if r in who and to_id(who[r]) not in mine]
    if not theirs:
        return False
    game = build_game(log, table)
    facts = turn_facts(log, dex)
    strong: dict[str, dict[str, set[str]]] = {}
    if calc is not None:  # Week 21: what each clean hit says about their items
        for r in theirs:
            hits = clean_hits(log, dex, r)
            strong[r] = ruled_out_by_hits(hits, calc, dex, ITEMS_READ)
    winner = next(
        (to_id(x.split("|")[2]) for x in log.split("\n") if x.startswith("|win|")), None
    )
    for r in theirs:
        other = "p2" if r == "p1" else "p1"
        states = game.states.get(other) or []
        if not states:
            continue
        pl = book.players.setdefault(to_id(who[r]), Player(who[r]))
        pl.name, pl.games = who[r], pl.games + 1
        for mon in states[-1]["opp_pokemon"]:
            sp = to_id(mon["species"])
            f = facts[r].get(sp)
            if f is None:  # not brought, or never came out
                continue
            sh = pl.mons.setdefault(sp, Shown())
            sh.games += 1
            for m in mon.get("rev_moves") or ():
                if m != "struggle":
                    sh.moves[m] = sh.moves.get(m, 0) + 1
            item = mon.get("rev_item") or ""
            if item:
                sh.items[item] = sh.items.get(item, 0) + 1
            ab = mon.get("rev_ability") or ""
            if ab and ab in _own_abilities(dex, sp):  # not its Mega's
                sh.abilities[ab] = sh.abilities.get(ab, 0) + 1
            attacks = {
                m for m in f.moves if dex.moves.get(m, {}).get("category") != "Status"
            }
            if len(f.moves) > 1:
                sh.many_moves += 1
            elif f.uses >= 2 and attacks:
                sh.one_move += 1
            sh.outsped += f.outsped
            sh.struggled += f.struggled
            for it in strong.get(r, {}).get(sp, ()):
                sh.ruled_out[it] = sh.ruled_out.get(it, 0) + 1
            if f.dealt and not f.recoil and not (_own_abilities(dex, sp) & NO_RECOIL):
                sh.ruled_out["lifeorb"] = sh.ruled_out.get("lifeorb", 0) + 1
        lead = tuple(sorted(sp for sp, f in facts[r].items() if f.lead))
        if lead:
            pl.leads[lead] = pl.leads.get(lead, 0) + 1
        ours_led = tuple(sorted(sp for sp, f in facts.get(other, {}).items() if f.lead))
        if ours_led:
            rec = pl.against.setdefault(ours_led, [0, 0])
            rec[0] += 1
            rec[1] += int(winner is not None and winner == to_id(who.get(other, "")))
    book.games.append(tag)
    return True


def choice_item(sh: Shown, usage: SetUsage | None, dex: Dex) -> str:
    """The Choice item a Pokemon whose item the game never showed likely holds:
    a Choice Scarf when it outsped a faster Pokemon in two games, or in one
    and used one move all game; with one attacking move a game in two games
    or more (and never several), or Struggle forced by the lock (Week 21),
    the Choice item the ladder holds most on its set that its moves allow (a
    Band only with physical moves, Specs only with special ones) and the games
    did not rule out (`Shown.ruled_out`: a hit too strong for a Scarf, Week
    21). "" when nothing says so."""
    if sh.items:
        return ""
    out = {i for i, n in sh.ruled_out.items() if n > 0}
    clean = sh.many_moves == 0
    if "choicescarf" not in out and (
        sh.outsped >= 2 or (sh.outsped >= 1 and sh.one_move >= 1 and clean)
    ):
        return "choicescarf"
    if not (clean and (sh.one_move >= 2 or sh.struggled >= 1)):
        return ""
    cats = {dex.moves.get(m, {}).get("category") for m in sh.moves}
    allowed = ["choicescarf"]
    if cats <= {"Physical"}:
        allowed.append("choiceband")
    if cats <= {"Special"}:
        allowed.append("choicespecs")
    allowed = [i for i in allowed if i not in out]
    if not allowed:
        return ""
    items = usage.items if usage is not None else {}
    return max(allowed, key=lambda i: (items.get(i, 0.0), i == "choicescarf"))


def _lifted(
    u: SetUsage | None,
    moves: Mapping[str, int],
    count: float | None = None,
    item: str = "",
    ability: str = "",
    without: Collection[str] = (),
) -> SetUsage:
    """A set with the player's own moves (most used first), item and ability
    put first; the items their games ruled out (`without`) left out."""
    base = u or SetUsage(1.0, {}, {}, {})
    first = {m: 1.0 for m in sorted(moves, key=lambda m: -moves[m])}
    rest = {m: c for m, c in base.moves.items() if m not in first}
    items = {k: v for k, v in base.items.items() if k not in without}
    if item:
        items = {item: 1.0, **{k: v for k, v in items.items() if k != item}}
    abilities = dict(base.abilities)
    if ability:
        abilities = {
            ability: 1.0,
            **{k: v for k, v in abilities.items() if k != ability},
        }
    return SetUsage(
        base.count if count is None else count,
        {**first, **rest},
        items,
        abilities,
        base.pre_mega_abilities,
    )


def player_sets(
    sets: Mapping[str, SetUsage], player: Player, dex: Dex
) -> dict[str, SetUsage]:
    """The ladder's sets (`wpa.hidden`) with this player's own put first: for
    each Pokemon they have shown, the moves it used, and its item and ability
    (or the Choice item `choice_item` reads), on its own set or, with its Mega
    Stone, on its Mega's; that set weighed far over the rest."""
    out = dict(sets)
    megas = megas_of(dex)
    for sp, sh in player.mons.items():
        if not sh.games:
            continue
        base = to_id(dex.species.get(sp, {}).get("baseSpecies", ""))
        own_key = sp if sp in sets or base not in sets or not base else base
        own = sets.get(own_key)
        item = max(sh.items, key=lambda i: sh.items[i]) if sh.items else ""
        item = item or choice_item(sh, own, dex)
        ability = (
            max(sh.abilities, key=lambda a: sh.abilities[a]) if sh.abilities else ""
        )
        stones = {stone: mega for stone, mega in megas.get(sp, ()) if mega in sets}
        total = (own.count if own else 0.0) + sum(
            sets[m].count for m in stones.values()
        )
        lift = LIFT * max(total, 1.0)
        chosen = stones.get(item, own_key if item else "")
        out[own_key] = _lifted(
            own,
            sh.moves,
            count=lift if chosen == own_key else None,
            item="" if item in stones else item,
            ability=ability,
            without={i for i, n in sh.ruled_out.items() if n > 0} - set(sh.items),
        )
        for mega in stones.values():
            out[mega] = _lifted(
                sets[mega],
                sh.moves,
                count=lift if chosen == mega else None,
                ability=ability if sets[mega].pre_mega_abilities else "",
            )
    return out


BOOK_PRIOR = 2  # games: past leads count for games / (games + BOOK_PRIOR)


def book_leads(
    mix: Sequence[tuple], six: Sequence[str], leads: Mapping[tuple, int], games: int
) -> list[tuple]:
    """Week 19, Task 11: the guess at a player's leads (the lead model's
    chances over each pair of their six, as (joint, chance)) moved toward the
    leads they opened with before, the more the more games: their share is
    games / (games + `BOOK_PRIOR`). Leads with a Pokemon not in this six are
    left out."""
    from wpa.attribution import lead_joint

    pos = {to_id(s): i for i, s in enumerate(six)}
    seen: dict = {}
    for lead, n in leads.items():
        if len(lead) == 2 and all(x in pos for x in lead):
            j = lead_joint(sorted(pos[x] for x in lead))
            seen[j] = seen.get(j, 0) + n
    total = sum(seen.values())
    if games <= 0 or not total:
        return list(mix)
    w = games / (games + BOOK_PRIOR)
    out = [(j, (1 - w) * p + w * seen.get(j, 0) / total) for j, p in mix]
    z = sum(p for _j, p in out) or 1.0
    return [(j, p / z) for j, p in out]


def record_against(tools, name: str) -> dict[tuple[str, ...], list[int]]:
    """Week 20: our leads against the player called `name`, each [games, won],
    from the opponent book in `tools.hidden` (none when there is no book or
    they are not in it)."""
    store = getattr(tools, "hidden", None)
    if isinstance(store, BookStore):
        pl = store.player(name)
    else:
        book = getattr(store, "book", None)
        pl = book.players.get(to_id(name)) if isinstance(book, Book) else None
    return dict(pl.against) if pl is not None else {}


class BookStore:
    """The hidden sets (`wpa.hidden.SetStore`) with the book: against a player
    in it, their own sets first (`player_sets`); anyone else, the ladder's.
    `as_player` (Week 21, local tests): every opponent is taken for that
    player of the book (the sparring account playing SunRainCoach's team)."""

    def __init__(
        self,
        base,
        book: Book,
        dex: Dex,
        ours: Collection[str] = (),
        as_player: str = "",
    ) -> None:
        self.base, self.book, self.dex = base, book, dex
        self.ours = {to_id(x) for x in ours}
        self.as_player = to_id(as_player)
        self._cache: dict[tuple, Mapping[str, SetUsage]] = {}

    def player(self, name: str) -> Player | None:
        """The book's record of the opponent called `name`."""
        if self.as_player:
            return self.book.players.get(self.as_player)
        return self.book.players.get(to_id(name))

    def opponent(self, log: str) -> Player | None:
        for name in players(log).values():
            if to_id(name) not in self.ours:
                pl = self.player(name)
                if pl is not None:
                    return pl
        return None

    def for_game(self, tag: str, log: str):
        base = self.base.for_game(tag, log)
        pl = self.opponent(log)
        key = (id(base), to_id(pl.name) if pl else "", len(self.book.games))
        if key not in self._cache:
            sets = topped_up(base, self.book)  # Week 21
            self._cache[key] = player_sets(sets, pl, self.dex) if pl else sets
        return self._cache[key]

    def __getattr__(self, name: str):
        return getattr(self.base, name)


def save(book: Book, path: Path | str) -> None:
    data = {
        "games": book.games,
        "players": {
            k: {
                "name": p.name,
                "games": p.games,
                "leads": [[list(lead), n] for lead, n in p.leads.items()],
                "against": [[list(lead), rec] for lead, rec in p.against.items()],
                "mons": {sp: asdict(sh) for sp, sh in p.mons.items()},
            }
            for k, p in book.players.items()
        },
    }
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(data, indent=1, sort_keys=True), encoding="utf-8")


def load(path: Path | str) -> Book:
    """The book in the file; an empty one when there is none."""
    if not Path(path).exists():
        return Book()
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return Book(
        {
            k: Player(
                p["name"],
                p["games"],
                {sp: Shown(**sh) for sp, sh in p["mons"].items()},
                {tuple(lead): n for lead, n in p["leads"]},
                {tuple(lead): list(rec) for lead, rec in p.get("against", [])},
            )
            for k, p in data["players"].items()
        },
        list(data["games"]),
    )


@dataclass
class Check:
    """Against players met before: what their Pokemon went on to show, and how
    much of it the guess at team preview had right, with the book ("book")
    and with the ladder's usage alone ("usage"), as [right, shown]."""

    games: int = 0
    moves: dict[str, list[int]] = field(
        default_factory=lambda: {"book": [0, 0], "usage": [0, 0]}
    )
    items: dict[str, list[int]] = field(
        default_factory=lambda: {"book": [0, 0], "usage": [0, 0]}
    )
    abilities: dict[str, list[int]] = field(
        default_factory=lambda: {"book": [0, 0], "usage": [0, 0]}
    )
    # Pokemon that went on to outspeed a faster one: guessed a Choice Scarf
    speed: dict[str, list[int]] = field(
        default_factory=lambda: {"book": [0, 0], "usage": [0, 0]}
    )


def check(
    games: Iterable[tuple[str, str]],
    sets_for: Callable[[str, str], Mapping[str, SetUsage]],
    dex: Dex,
    table,
    ours: Collection[str],
) -> Check:
    """The games in the order played (tag, log): each against a player met
    before is checked (`Check`) with the book of the games before it, then
    added to it."""
    from wpa.decisions import build_game

    book, got = Book(), Check()
    mine = {to_id(x) for x in ours}
    for tag, log in games:
        who = players(log)
        game = None
        for r in ROLES:
            pl = book.players.get(to_id(who.get(r, "")))
            if r not in who or to_id(who[r]) in mine or pl is None:
                continue
            game = game or build_game(log, table)
            facts = turn_facts(log, dex)
            other = "p2" if r == "p1" else "p1"
            states = game.states.get(other) or []
            if not states:
                continue
            got.games += 1
            shown = states[-1]["opp_pokemon"]
            public = tuple(
                SheetMon(i, to_id(m["species"]), "", "", (), "")
                for i, m in enumerate(shown, start=1)
            )
            base = sets_for(tag, log)
            guess = {
                "usage": belief_sheet(public, base, dex),
                "book": belief_sheet(public, player_sets(base, pl, dex), dex),
            }
            for i, m in enumerate(shown):
                sp = to_id(m["species"])
                if sp not in facts[r]:
                    continue
                moves = set(m.get("rev_moves") or ())
                item = m.get("rev_item") or ""
                ab = m.get("rev_ability") or ""
                for k, g in guess.items():
                    got.moves[k][0] += len(moves & set(g[i].moves))
                    got.moves[k][1] += len(moves)
                    if item:
                        got.items[k][0] += g[i].item == item
                        got.items[k][1] += 1
                    if ab and ab in _own_abilities(dex, sp):
                        got.abilities[k][0] += g[i].ability == ab
                        got.abilities[k][1] += 1
                    if facts[r][sp].outsped and not item:
                        got.speed[k][0] += g[i].item == "choicescarf"
                        got.speed[k][1] += 1
        add_game(book, tag, log, dex, table, ours)
    return got


# --------------------------------------------------------------------------
# The command line
# --------------------------------------------------------------------------


def _tag(path: Path) -> str:
    """'00051-battle-gen9...-2720145487.log' -> 'gen9...-2720145487'."""
    stem = path.stem
    head, _, rest = stem.partition("-")
    tag = rest if head.isdigit() and rest else stem
    return tag.removeprefix("battle-")


def kept_logs(folders: Sequence[Path]) -> list[tuple[str, str]]:
    """The kept games in the folders, in the order played (by file name)."""
    files = sorted(f for d in folders for f in Path(d).glob("*.log"))
    return [(_tag(f), f.read_text(encoding="utf-8").replace("\r", "")) for f in files]


def describe(p: Player, dex: Dex | None = None) -> str:
    lines = [f"{p.name}: {p.games} games"]
    leads = sorted(p.leads.items(), key=lambda kv: -kv[1])
    if leads:
        lines.append(
            "  leads: " + ", ".join(f"{' + '.join(k)} ({n})" for k, n in leads)
        )
    ours = sorted(p.against.items(), key=lambda kv: -kv[1][0])
    if ours:
        lines.append(
            "  our leads against them: "
            + ", ".join(f"{' + '.join(k)} ({g} games, won {w})" for k, (g, w) in ours)
        )
    for sp, sh in sorted(p.mons.items(), key=lambda kv: -kv[1].games):
        moves = ", ".join(sorted(sh.moves, key=lambda m: -sh.moves[m]))
        parts = [f"  {sp} ({sh.games} games): {moves or '-'}"]
        # Week 21: the items the games showed, apart from the ones read
        if sh.items:
            shown = sorted(sh.items, key=lambda i: -sh.items[i])
            parts.append(
                "item shown: "
                + ", ".join(
                    f"{i} ({sh.items[i]} game{'s' if sh.items[i] > 1 else ''})"
                    for i in shown
                )
            )
        elif dex is not None and (read := choice_item(sh, None, dex)):
            parts.append(f"item read: {read}")
        if sh.abilities:
            parts.append(f"ability {', '.join(sh.abilities)}")
        if sh.one_move:
            parts.append(f"one move all game in {sh.one_move}")
        if sh.outsped:
            parts.append(f"moved before a faster Pokemon in {sh.outsped}")
        if sh.struggled:
            parts.append(f"Struggle in {sh.struggled}")
        out = [f"{i} ({n})" for i, n in sorted(sh.ruled_out.items()) if n > 0]
        if out and not sh.items:
            parts.append("not " + ", not ".join(out))
        lines.append("; ".join(parts))
    return "\n".join(lines)


def items_seen(book: Book, dex: Dex) -> dict[str, dict]:
    """Across every player in the book (Week 21): for each species, the games
    it was in, the items the games showed and the Choice items read
    (`choice_item`), each counted over its games."""
    out: dict[str, dict] = {}
    for pl in book.players.values():
        for sp, sh in pl.mons.items():
            got = out.setdefault(sp, {"games": 0, "shown": {}, "read": {}})
            got["games"] += sh.games
            for i, n in sh.items.items():
                got["shown"][i] = got["shown"].get(i, 0) + n
            read = choice_item(sh, None, dex)
            if read:
                got["read"][read] = got["read"].get(read, 0) + sh.games
    return out


THIN = 100  # games: statistics this thin take the ladder's shown items too


def topped_up(sets: Mapping[str, SetUsage], book: Book) -> Mapping[str, SetUsage]:
    """The statistics with, for a species they hold fewer than `THIN` games of,
    the items our ladder games showed added in, each game as one (Week 21:
    M-D's added statistics are thin for some of its new Pokemon). The same
    statistics when nothing is added."""
    shown: dict[str, dict[str, int]] = {}
    for pl in book.players.values():
        for sp, sh in pl.mons.items():
            for i, n in sh.items.items():
                shown.setdefault(sp, {})[i] = shown.setdefault(sp, {}).get(i, 0) + n
    out: dict[str, SetUsage] = {}
    for sp, extra in shown.items():
        u = sets.get(sp)
        if u is None or u.count >= THIN:  # a species they lack stays as it was
            continue
        total = u.count + sum(extra.values())
        items = {i: w * u.count / total for i, w in u.items.items()}
        for i, k in extra.items():
            items[i] = items.get(i, 0.0) + k / total
        out[sp] = SetUsage(
            u.count, dict(u.moves), items, dict(u.abilities), u.pre_mega_abilities
        )
    return {**sets, **out} if out else sets


def _pct(rs: list[int]) -> str:
    return f"{rs[0]} of {rs[1]} ({100 * rs[0] / rs[1]:.0f}%)" if rs[1] else "none shown"


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="python -m wpa.book", description=__doc__)
    p.add_argument("what", choices=["build", "show", "check", "items"])
    p.add_argument("player", nargs="?", default="", help="show: the player's name")
    p.add_argument(
        "--logs", type=Path, nargs="*", default=[Path("reports/pilot_regmc/logs")]
    )
    p.add_argument("--format", default="regmc")
    p.add_argument("--book", type=Path, default=None)
    p.add_argument("--me", default="chasemunk", help="our name on the ladder")
    p.add_argument(
        "--fresh", action="store_true", help="build: start from an empty book"
    )
    p.add_argument("--showdown", type=Path, default=Path("pokemon-showdown"))
    return p


def main(argv: Sequence[str] | None = None) -> None:  # pragma: no cover
    from wpa.durations import FORMAT_MODS, load_all, showdown_for
    from wpa.team_sheets import load_dex

    a = parser().parse_args(argv)
    path = a.book or Path(DEFAULT.format(fmt=a.format))
    dex = load_dex(showdown_for(a.format, a.showdown), FORMAT_MODS[a.format])
    if a.what == "show":
        book = load(path)
        p = book.players.get(to_id(a.player))
        print(describe(p, dex) if p else f"{a.player} is not in the book ({path}).")
        return
    if a.what == "items":
        seen = items_seen(load(path), dex)
        print(f"Items across the players in {path} (shown, and Choice items read):")
        for sp, got in sorted(seen.items(), key=lambda kv: -kv[1]["games"]):
            if not (got["shown"] or got["read"]):
                continue
            shown = ", ".join(f"{i} {n}" for i, n in got["shown"].items()) or "-"
            read = ", ".join(f"{i} {n}" for i, n in got["read"].items()) or "-"
            print(f"  {sp} ({got['games']} games): shown {shown}; read {read}")
        return
    from wpa.damage import Calc, for_format

    calc = for_format(Calc(), a.format)  # Week 21: items from the hits
    table = load_all(a.showdown)[a.format]
    games = kept_logs(a.logs)
    if a.what == "build":
        book = Book() if a.fresh else load(path)
        added = sum(
            add_game(book, t, log, dex, table, [a.me], calc=calc) for t, log in games
        )
        save(book, path)
        top = sorted(book.players.values(), key=lambda p: -p.games)[:10]
        print(
            f"{path}: {len(book.players)} players, "
            f"{len(book.games)} games ({added} new)"
        )
        for p in top:
            print(f"  {p.name}: {p.games} games")
        return
    from wpa.hidden import SetStore

    store = SetStore("usage_stats")
    got = check(games, store.for_game, dex, table, [a.me])
    print(f"Games against players met before: {got.games}")
    for what, rs in (
        ("moves", got.moves),
        ("items", got.items),
        ("abilities", got.abilities),
        ("Choice Scarfs (outsped a faster Pokemon)", got.speed),
    ):
        print(
            f"  {what} guessed right: with the book {_pct(rs['book'])}; "
            f"the ladder's usage alone {_pct(rs['usage'])}"
        )


if __name__ == "__main__":  # pragma: no cover
    main()
