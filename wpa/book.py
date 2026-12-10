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
    species), with what they did (`Facts`). A Pokemon outsped one of the other
    side's when it moved first with an attack of no priority, against an
    attack of no priority, from a Pokemon at least `FASTER_BY` base Speed
    faster, with no Tailwind on its side or Trick Room, no Speed stage up on
    it or down on the other, the other not paralysed, and no ability of its
    that raises Speed (`SPEED_ABILITIES`)."""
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
                if r2 == r or not (plain(mv) and plain(mv2)):
                    continue
                if mine["tailwind"] or theirs["tailwind_other"] or mine["tr"]:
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
        elif kind == "move" and len(p) > 3:
            r, n = _who(p[2])
            if (r, n) not in names or any(x.startswith("[from]") for x in p[4:]):
                continue
            f = out[r][names[(r, n)]]
            mv = to_id(p[3])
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


def _own_abilities(dex: Dex, species: str) -> set[str]:
    return {
        to_id(a) for a in (dex.species.get(species, {}).get("abilities") or {}).values()
    }


def add_game(
    book: Book, tag: str, log: str, dex: Dex, table, ours: Collection[str]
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
    or more (and never several), the Choice item the ladder holds most on its
    set that its moves allow (a Band only with physical moves, Specs only with
    special ones). "" when nothing says so."""
    if sh.items:
        return ""
    clean = sh.many_moves == 0
    if sh.outsped >= 2 or (sh.outsped >= 1 and sh.one_move >= 1 and clean):
        return "choicescarf"
    if not (clean and sh.one_move >= 2):
        return ""
    cats = {dex.moves.get(m, {}).get("category") for m in sh.moves}
    allowed = ["choicescarf"]
    if cats <= {"Physical"}:
        allowed.append("choiceband")
    if cats <= {"Special"}:
        allowed.append("choicespecs")
    items = usage.items if usage is not None else {}
    return max(allowed, key=lambda i: (items.get(i, 0.0), i == "choicescarf"))


def _lifted(
    u: SetUsage | None,
    moves: Mapping[str, int],
    count: float | None = None,
    item: str = "",
    ability: str = "",
) -> SetUsage:
    """A set with the player's own moves (most used first), item and ability
    put first."""
    base = u or SetUsage(1.0, {}, {}, {})
    first = {m: 1.0 for m in sorted(moves, key=lambda m: -moves[m])}
    rest = {m: c for m, c in base.moves.items() if m not in first}
    items = dict(base.items)
    if item:
        items = {item: 1.0, **{k: v for k, v in items.items() if k != item}}
    abilities = dict(base.abilities)
    if ability:
        abilities = {
            ability: 1.0,
            **{k: v for k, v in abilities.items() if k != ability},
        }
    return SetUsage(
        base.count if count is None else count, {**first, **rest}, items, abilities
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
        )
        for mega in stones.values():
            out[mega] = _lifted(
                sets[mega], sh.moves, count=lift if chosen == mega else None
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
    book = getattr(getattr(tools, "hidden", None), "book", None)
    pl = book.players.get(to_id(name)) if isinstance(book, Book) else None
    return dict(pl.against) if pl is not None else {}


class BookStore:
    """The hidden sets (`wpa.hidden.SetStore`) with the book: against a player
    in it, their own sets first (`player_sets`); anyone else, the ladder's."""

    def __init__(self, base, book: Book, dex: Dex, ours: Collection[str] = ()) -> None:
        self.base, self.book, self.dex = base, book, dex
        self.ours = {to_id(x) for x in ours}
        self._cache: dict[tuple, dict[str, SetUsage]] = {}

    def opponent(self, log: str) -> Player | None:
        for name in players(log).values():
            if to_id(name) not in self.ours and to_id(name) in self.book.players:
                return self.book.players[to_id(name)]
        return None

    def for_game(self, tag: str, log: str):
        sets = self.base.for_game(tag, log)
        pl = self.opponent(log)
        if pl is None:
            return sets
        key = (id(sets), to_id(pl.name), len(self.book.games))
        if key not in self._cache:
            self._cache[key] = player_sets(sets, pl, self.dex)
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
        item = ", ".join(sh.items) or (
            choice_item(sh, None, dex) + " (read)" if dex else ""
        )
        extra = []
        if sh.one_move:
            extra.append(f"one move all game in {sh.one_move}")
        if sh.outsped:
            extra.append(f"outsped a faster Pokemon in {sh.outsped}")
        lines.append(
            f"  {sp} ({sh.games} games): {moves or '-'}"
            + (f"; item {item}" if item.strip(" (read)") else "")
            + (f"; ability {', '.join(sh.abilities)}" if sh.abilities else "")
            + (f"; {'; '.join(extra)}" if extra else "")
        )
    return "\n".join(lines)


def _pct(rs: list[int]) -> str:
    return f"{rs[0]} of {rs[1]} ({100 * rs[0] / rs[1]:.0f}%)" if rs[1] else "none shown"


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="python -m wpa.book", description=__doc__)
    p.add_argument("what", choices=["build", "show", "check"])
    p.add_argument("player", nargs="?", default="", help="show: the player's name")
    p.add_argument(
        "--logs", type=Path, nargs="*", default=[Path("reports/pilot_regmc/logs")]
    )
    p.add_argument("--format", default="regmc")
    p.add_argument("--book", type=Path, default=None)
    p.add_argument("--me", default="chasemunk", help="our name on the ladder")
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
    table = load_all(a.showdown)[a.format]
    games = kept_logs(a.logs)
    if a.what == "build":
        book = load(path)
        added = sum(add_game(book, t, log, dex, table, [a.me]) for t, log in games)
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
