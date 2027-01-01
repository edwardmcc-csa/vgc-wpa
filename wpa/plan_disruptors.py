"""VGC-101: explain known, mechanically relevant answers to our plan.

This is a board-start annotation, not a move ranking or win-model feature.
A counter is a possibility, not a prediction that the foe will use it or that
it will succeed against protections, speed order, immunities, or a switch.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from wpa.features import no_pp_left
from wpa.team_sheets import Dex, SheetMon

WEATHER_MOVES = {
    "raindance": "rain",
    "sunnyday": "sun",
    "sandstorm": "sand",
    "snowscape": "snow",
    "hail": "snow",
    "snow": "snow",
}
WEATHER_ABILITIES = {
    "drizzle": "rain",
    "drought": "sun",
    "sandstream": "sand",
    "snowwarning": "snow",
    "orichalcumpulse": "sun",
}
WEATHER_USERS = {
    "swiftswim": "rain",
    "raindish": "rain",
    "dryskin": "rain",
    "chlorophyll": "sun",
    "solarpower": "sun",
    "sandrush": "sand",
    "sandforce": "sand",
    "sandveil": "sand",
    "slushrush": "snow",
    "icebody": "snow",
    "snowcloak": "snow",
}
DEFENSE_IGNORING = {"sacredsword", "chipaway", "darkestlariat"}
SPREAD = {"allAdjacent", "allAdjacentFoes"}
REDIRECTION = {"followme", "ragepowder"}


def _active(st: Mapping) -> bool:
    return bool(st.get("active") and not st.get("fainted"))


def _moves(mon: SheetMon, st: Mapping, dex: Dex, known_only: bool) -> set[str]:
    if st.get("fainted"):
        return set()
    moves: set[str] = set(st.get("rev_moves") or ()) if known_only else set(mon.moves)
    # Revealed moves of a transformed foe, not moves filled in by the model.
    if st.get("moves") and not known_only:
        moves = set(st["moves"])
    if not _active(st):
        return moves
    if st.get("recharge") or st.get("commanding"):
        return set()
    lock = st.get("charging") or st.get("encore")
    if st.get("rampage"):
        lock = st.get("last_move")
    item = st.get("rev_item") if known_only else mon.item
    if "item" in st and (not known_only or st.get("rev_item")):
        item = st["item"]
    if item in {"choiceband", "choicescarf", "choicespecs"} and st.get("last_move"):
        lock = lock or st["last_move"]
    return {
        m
        for m in moves
        if (not lock or m == lock)
        and m != st.get("disabled")
        and not no_pp_left(m, st.get("pp_used") or {}, dex.moves)
        and not (
            (st.get("taunt") or item == "assaultvest")
            and dex.moves.get(m, {}).get("category") == "Status"
        )
    }


def _ability(mon: SheetMon, st: Mapping, known_only: bool) -> str:
    if st.get("gastroacid"):
        return ""
    return str(st.get("rev_ability") or ("" if known_only else mon.ability))


def _stat_boosts(move: Mapping) -> set[str]:
    """Positive self-targeted setup stages (or a positive ally-targeted setup)."""
    if move.get("category") != "Status":
        return set()
    if move.get("target") not in {
        "self",
        "adjacentAlly",
        "adjacentAllyOrSelf",
        "allies",
    }:
        return set()
    return {s for s, n in (move.get("boosts") or {}).items() if n > 0}


def _name(dex: Dex, kind: str, key: str) -> str:
    table = dex.moves if kind == "move" else dex.abilities
    return table.get(key, {}).get("name") or {
        "drought": "Drought",
        "drizzle": "Drizzle",
        "sandstream": "Sand Stream",
        "snowwarning": "Snow Warning",
        "orichalcumpulse": "Orichalcum Pulse",
        "propellertail": "Propeller Tail",
    }.get(key, key.title())


def describe(
    sheets: Mapping[str, Sequence[SheetMon]],
    sides: Mapping[str, Sequence[Mapping]],
    fld,
    dex: Dex,
    role: str,
    *,
    hidden: bool = False,
) -> str:
    """One sentence from this player's current knowledge, empty if no match.

    Shared field effects need evidence on our team before calling them our
    plan; a preview-only foe is conditional, and a benched foe must enter.
    On closed sheets only the opposing moves/abilities/items revealed by
    this decision point may be named.
    """
    other = "p2" if role == "p1" else "p1"
    if any(len(sheets[r]) != len(sides[r]) for r in (role, other)):
        return ""
    ours = list(zip(sheets[role], sides[role]))
    active = [(m, s) for m, s in ours if _active(s)]
    moves = set().union(*(_moves(m, s, dex, False) for m, s in active))
    listed = [
        (m, s)
        for m, s in ours
        if s.get("hp_fraction") or s.get("fainted") or _active(s)
    ]
    room_running = bool(
        fld.trickroom and any("trickroom" in m.moves for m, _ in listed)
    )
    room_ready = "trickroom" in moves and not fld.trickroom
    tail_running = bool(fld.sides.get(role, {}).get("tailwind"))
    tail_ready = "tailwind" in moves and not tail_running
    weather = WEATHER_MOVES.get(fld.weather, "")
    weather_ready = {WEATHER_MOVES[m] for m in moves if m in WEATHER_MOVES}
    # A seen or fainted weather setter, or an active beneficiary, is evidence
    # that this shared weather supports our side.
    for m, s in listed:
        ability = _ability(m, s, False)
        if weather and (
            WEATHER_ABILITIES.get(ability) == weather
            or any(WEATHER_MOVES.get(x) == weather for x in m.moves)
            or (_active(s) and WEATHER_USERS.get(ability) == weather)
        ):
            weather_ready.add(weather)
    # An already established weather (from our setter/beneficiary) is running,
    # not a status setup that Taunt can undo.
    status_weather = {WEATHER_MOVES[m] for m in moves if m in WEATHER_MOVES} - {weather}
    for m, s in ours:
        if not s.get("fainted") and not _active(s) and s.get("hp_fraction"):
            if w := WEATHER_ABILITIES.get(_ability(m, s, False)):
                weather_ready.add(w)
    redirection = moves & REDIRECTION
    spread = any(
        dex.moves.get(m, {}).get("target") in SPREAD
        and dex.moves.get(m, {}).get("category") != "Status"
        for m in moves
    )
    boosted: set[str] = set()
    for _, s in active:
        boosted.update(k for k, v in (s.get("boosts") or {}).items() if v > 0)
    setup_boosts = set().union(*(_stat_boosts(dex.moves.get(m, {})) for m in moves))
    boosts = boosted | setup_boosts
    ready = []
    if room_ready:
        ready.append("Trick Room")
    if tail_ready:
        ready.append("Tailwind")
    if status_weather:
        ready.append("weather setup")
    if setup_boosts:
        ready.append("boost setup")
    if redirection:
        ready.append("redirection")

    answers = []
    for mon, st in zip(sheets[other], sides[other]):
        if st.get("fainted"):
            continue
        known = _moves(mon, st, dex, hidden)
        ability = _ability(mon, st, hidden)
        reasons = []
        if "trickroom" in known:
            if room_running:
                reasons.append("Trick Room could reverse Trick Room")
            elif room_ready:
                reasons.append("Trick Room could contest our Trick Room setup")
            if tail_running or tail_ready:
                reasons.append("Trick Room could invert Tailwind's speed advantage")
        if "taunt" in known and ready:
            reasons.append("Taunt could stop " + "/".join(ready))
        if weather_ready:
            for m in sorted(known & WEATHER_MOVES.keys()):
                different = sorted(weather_ready - {WEATHER_MOVES[m]})
                if different:
                    reasons.append(
                        f"{_name(dex, 'move', m)} could replace {'/'.join(different)}"
                    )
            if w := WEATHER_ABILITIES.get(ability):
                different = sorted(weather_ready - {w})
                if different:
                    # it acts when its holder comes in
                    later = " if it leaves and comes back" if _active(st) else ""
                    reasons.append(
                        f"{_name(dex, 'ability', ability)} could replace "
                        f"{'/'.join(different)}{later}"
                    )
            if ability in {"cloudnine", "airlock"}:
                reasons.append(
                    f"{_name(dex, 'ability', ability)} could suppress weather effects"
                )
        if boosts:
            if "haze" in known:
                reasons.append("Haze could remove boosts")
            if "clearsmog" in known:
                reasons.append("Clear Smog could remove the target's boosts if it hits")
            physical = any(
                dex.moves.get(m, {}).get("category") == "Physical" for m in known
            )
            special = any(
                dex.moves.get(m, {}).get("category") == "Special" for m in known
            )
            if "def" in boosts:
                for m in sorted(known & DEFENSE_IGNORING):
                    reasons.append(
                        f"{_name(dex, 'move', m)} could ignore Defense boosts"
                    )
            if ability == "unaware":
                if boosts & {"atk", "spa", "accuracy"}:
                    reasons.append("Unaware can ignore offensive boosts when defending")
                if (physical and "def" in boosts) or (special and "spd" in boosts):
                    reasons.append("Unaware can ignore defensive boosts when attacking")
        if spread and "wideguard" in known:
            reasons.append("Wide Guard could block spread attacks")
        if redirection:
            if any(
                dex.moves.get(m, {}).get("target") in SPREAD
                and dex.moves.get(m, {}).get("category") != "Status"
                for m in known
            ):
                reasons.append("spread attacks could bypass redirection")
            if ability in {"stalwart", "propellertail"} or "snipeshot" in known:
                reasons.append("redirection-ignoring attacks could bypass redirection")
            item = st.get("rev_item") if hidden else mon.item
            if "item" in st and (not hidden or st.get("rev_item")):
                item = st["item"]
            types = (
                st.get("types")
                or dex.species.get(st.get("form") or mon.species, {}).get("types")
                or ()
            )
            if "ragepowder" in redirection and (
                "Grass" in types or ability == "overcoat" or item == "safetygoggles"
            ):
                reasons.append("powder immunity could bypass Rage Powder")
        if not reasons:
            continue
        name = dex.species.get(mon.species, {}).get("name") or mon.species.title()
        when = (
            ""
            if _active(st)
            else " on entry"
            if st.get("hp_fraction")
            else " if brought"
        )
        answers.append(f"{name}{when} ({'; '.join(reasons)})")
    return "Plan disruptors: " + "; ".join(answers) + "." if answers else ""
