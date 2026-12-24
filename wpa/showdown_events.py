"""Convert public Showdown protocol observations into capture events."""

import argparse
import json
import re
from pathlib import Path
from typing import Any

from wpa.battle_events import payload_problems, validate_capture
from wpa.formats import format_of

IDENT = re.compile(r"^(p[12])[ab]?: (.+)$")
HP = re.compile(r"^(\d+)/(\d+)(?:[grby])?(?:\s|$)")
ILLUSION = ("Zorua", "Zoroark")
BEST_OF = re.compile(
    r"<strong>Game (\d+)</strong> of <a href=\"/game-bestof\d+-([^\"]+)\""
)
CLEARED = {
    "-clearallboost": "all",
    "-clearboost": "own",
    "-clearpositiveboost": "raised",
    "-clearnegativeboost": "lowered",
}
MOVED = {"-copyboost": "copied", "-swapboost": "swapped", "-invertboost": "inverted"}
# Lines that say one thing about one Pokemon and leave the board as it is, or change
# it in a way this format has no own kind for.
EFFECT_NAMES = {
    "cant": "cannot move",
    "swap": "changed places",
    "-crit": "critical hit",
    "-supereffective": "super effective",
    "-resisted": "resisted",
    "-immune": "immune",
    "-miss": "miss",
    "-fail": "failed",
    "-block": "blocked",
    "-notarget": "no target",
    "-hitcount": "number of hits",
    "-ohko": "one-hit knockout",
    "-activate": "activated",
    "-fieldactivate": "activated for all",
    "-start": "started",
    "-end": "ended",
    "-singleturn": "for this turn",
    "-singlemove": "until its next move",
    "-prepare": "charging",
    "-mustrecharge": "recharging",
    "-transform": "transformed",
    "-zpower": "Z-power",
    "-zbroken": "hit through protection",
    "-anim": "animation",
    "-hint": "hint",
    "-message": "message",
}
# Every other line of a log (chat, clocks, ratings, team sheets) is not an event.
OTHER_BATTLE_LINES = {
    "poke",
    "turn",
    "switch",
    "drag",
    "replace",
    "swap",
    "move",
    "cant",
    "faint",
    "detailschange",
    "win",
    "tie",
}


def plain(text: str) -> str:
    """'move: Tailwind' and 'ability: Drought' without the word in front."""
    return re.sub(r"^(move|ability|item): ", "", text)


def without_names(command: str, args: list[str], players: dict[str, str]) -> list[str]:
    """A line's parts with p1 and p2 where the log has the players' names."""
    args = list(args)
    if command in ("-sidestart", "-sideend") and args:
        args[0] = args[0][:2]
    elif command == "win":
        args = [side for side, name in players.items() if args == [name]] or args
    elif command in ("-message", "-hint") and args:
        for side, name in players.items():
            if name:
                args[0] = args[0].replace(name, side)
    return args


def battle_lines(log: str) -> list[str]:
    """The public lines of a log that are battle events, without players' names:
    what the events of convert add up to, line for line (protocol_lines)."""
    players: dict[str, str] = {}
    kept = []
    for _, raw in public_lines(log):
        if not raw.startswith("|"):
            continue
        command, *args = raw[1:].split("|")
        if command == "player" and len(args) >= 2:
            players[args[0]] = args[1]
        elif command.startswith("-") or command in OTHER_BATTLE_LINES:
            kept.append("|".join(["", command, *without_names(command, args, players)]))
    return kept


def protocol_lines(capture: dict[str, Any]) -> list[str]:
    """The battle lines a Showdown capture was made from, rebuilt from its events."""
    lines = []
    for e in capture["events"]:
        kind, data = e["kind"], e["data"]
        if "protocol" not in data:
            continue  # said by the line of the event before it
        parts = list(data["args"])
        if kind == "preview":
            parts = [e["actor"][:2], data["details"], *parts]
        elif kind == "switch":
            parts = [data["display_actor"], data["details"], *parts]
        elif kind == "move":
            parts = [data["display_actor"], data["move"], *parts]
        elif kind == "faint":
            parts = [data["display_actor"], *parts]
        elif kind == "turn":
            parts = [str(e["turn"]), *parts]
        lines.append("|".join(["", data["protocol"], *parts]))
    return lines


def same_species(species: str, roster: list[str]) -> list[int]:
    """Places in a team that a species name could be: itself, one of its formes
    (Froslass-Mega), or another forme of the same Pokemon (Floette-Mega for
    Floette-Eternal)."""
    named = [mon.removesuffix("-*") for mon in roster]
    for fits in (
        [mon == species for mon in named],
        [species.startswith(mon + "-") for mon in named],
        [species.split("-")[0] == mon.split("-")[0] for mon in named],
    ):
        if any(fits):
            return [i for i, fit in enumerate(fits, 1) if fit]
    return []


def described(command: str, args: list[str]) -> tuple[str, dict[str, Any]]:
    """The kind of a line that starts with "-" (and of cant and detailschange), and
    what it says in named fields. Anything it can't name is unknown."""
    a = [*args, "", "", ""]
    silent = "[upkeep]" in args
    if command in ("-status", "-curestatus"):
        return "status", {
            "status": a[1],
            "state": "set" if command == "-status" else "cured",
        }
    if command in ("-boost", "-unboost", "-setboost"):
        if not a[2].lstrip("-").isdigit():
            return "unknown", {}
        if command == "-setboost":
            return "boost", {"stat": a[1], "to": int(a[2])}
        sign = 1 if command == "-boost" else -1
        return "boost", {"stat": a[1], "change": sign * int(a[2])}
    if command in CLEARED:
        return "boost", {"cleared": CLEARED[command]}
    if command in MOVED:
        return "boost", {"moved": MOVED[command]}
    if command == "-weather":
        none = a[0] in ("none", "")
        return "field", {
            "field": "weather",
            "name": None if none else a[0],
            "state": "end" if none else "goes on" if silent else "start",
        }
    if command in ("-fieldstart", "-fieldend"):
        name = plain(a[0])
        last = name.split(" ")[-1]
        return "field", {
            "field": {"Terrain": "terrain", "Room": "room"}.get(last, "other"),
            "name": name,
            "state": "start" if command == "-fieldstart" else "end",
        }
    if command in ("-sidestart", "-sideend"):
        return "field", {
            "field": "side",
            "side": a[0][:2],
            "name": plain(a[1]),
            "state": "start" if command == "-sidestart" else "end",
        }
    if command in ("-item", "-enditem"):
        state = "shown" if command == "-item" else "gone"
        return "item", {"item": a[1], "state": state}
    if command in ("-ability", "-endability"):
        state = "shown" if command == "-ability" else "gone"
        return "ability", {"ability": a[1] or None, "state": state}
    if command == "-mega":
        return "forme", {"stone": a[2]}
    if command in ("detailschange", "-formechange"):
        return "forme", {
            "forme": a[1].split(",")[0],
            "lasts": command == "detailschange",
        }
    if command in EFFECT_NAMES:
        return "effect", {"effect": EFFECT_NAMES[command]}
    return "unknown", {}


def public_lines(log: str):
    """Discard the private half of split protocol messages, even mid-stream."""
    lines = log.splitlines()
    index = 0
    while index < len(lines):
        line = lines[index]
        if line.startswith("|split|"):
            if index + 2 >= len(lines):
                return
            index += 2
            line = lines[index]
        yield index + 1, line
        index += 1


def hp_bounds(text: str) -> dict[str, Any] | None:
    if text == "0 fnt":
        return {"lower": 0.0, "upper": 0.0, "display": text}
    match = HP.match(text)
    if match is None:
        return None
    hp, maximum = map(int, match.groups())
    if maximum <= 0 or not 0 <= hp <= maximum:
        return None
    # Public fractions may be rounded. Do not pretend to know exact stat HP.
    return {
        "lower": max(0.0, (hp - 1) / maximum),
        "upper": min(1.0, (hp + 1) / maximum),
        "display": text,
    }


def convert(log: str, game_id: str) -> dict[str, Any]:
    fmt = format_of(game_id)
    roster: dict[str, list[str]] = {"p1": [], "p2": []}
    aliases: dict[tuple[str, str], str] = {}  # (slot, name) on the field -> member
    called: dict[tuple[str, str], set[str]] = {}  # (side, name) -> members so named
    entered: dict[str, str] = {}  # slot -> the switch event that filled it
    players: dict[str, str] = {}
    events: list[dict[str, Any]] = []
    set_context = None
    turn = 0

    def member(ident: str) -> str | None:
        match = IDENT.fullmatch(ident)
        if match is None:
            return None
        slot = ident.split(":")[0]
        if len(slot) == 3:
            return aliases.get((slot, match[2]))
        named = called.get((slot, match[2]), set())  # on the bench: by its name
        return next(iter(named)) if len(named) == 1 else None

    def clear_slot(slot: str) -> None:
        for key in list(aliases):
            if key[0] == slot:
                del aliases[key]

    def emit(
        line: int,
        kind: str,
        actor: str | None,
        targets: list[str] | None,
        data: dict[str, Any],
    ) -> str:
        eid = f"line:{line}:{len(events)}"
        events.append(
            {
                "id": eid,
                "turn": turn,
                "kind": kind,
                "actor": actor,
                "targets": targets,
                "data": data,
                "evidence": {
                    "method": "protocol",
                    "confidence": 1.0,
                    "ref": f"line:{line}",
                },
            }
        )
        return eid

    def observed_hp(
        line: int, actor: str | None, text: str, source: dict[str, Any]
    ) -> None:
        bounds = hp_bounds(text)
        if bounds is None:
            emit(line, "unknown", actor, [], {"hp_display": text, **source})
        else:
            emit(line, "hp", actor, [], {**bounds, **source})

    for line, raw in public_lines(log):
        if not raw.startswith("|"):
            continue
        command, *args = raw[1:].split("|")
        if command == "player" and len(args) >= 2:
            players[args[0]] = args[1]
            continue
        args = without_names(command, args, players)
        source = {"protocol": command, "args": args}
        if command == "uhtml":
            found = BEST_OF.search(raw)
            if found:
                set_context = {
                    "set_id": found[2],
                    "game": int(found[1]),
                    # only the set's earlier games say this; nothing is worked
                    # out from how this one or a later one ends
                    "score_entering": [0, 0] if found[1] == "1" else None,
                }
        elif command == "clearpoke":
            roster = {"p1": [], "p2": []}
            aliases.clear()
            called.clear()
        elif command == "poke" and len(args) >= 2 and args[0] in roster:
            side, details = args[:2]
            members = roster[side]
            if len(members) >= 6:
                raise ValueError("more than six preview members")
            members.append(details.split(",")[0])
            data = {"details": details, "protocol": command, "args": args[2:]}
            emit(line, "preview", f"{side}:{len(members)}", [], data)
        elif command == "turn" and args:
            turn = int(args[0])
            emit(line, "turn", None, [], {"protocol": command, "args": args[1:]})
        elif command in {"switch", "drag", "replace"} and len(args) >= 2:
            ident, details = args[:2]
            match = IDENT.fullmatch(ident)
            actor = None
            slot = ident.split(":")[0]
            data = {
                "details": details,
                "protocol": command,
                "display_actor": ident,
                "args": args[2:],
            }
            if match:
                side, name = match.groups()
                species = details.split(",")[0]
                candidates = same_species(species, roster[side])
                clear_slot(slot)
                # A name that fits none or two of the team is nobody's.
                if len(candidates) == 1:
                    actor = f"{side}:{candidates[0]}"
                    aliases[slot, name] = actor
                    called.setdefault((side, name), set()).add(actor)
                if command == "replace":
                    # An Illusion ended: this Pokemon stood there since that switch.
                    # What was seen under the other name is left as it was seen.
                    data["mistaken_since"] = entered.get(slot)
                else:
                    data["illusion_possible"] = not species.startswith(
                        ILLUSION
                    ) and any(mon.startswith(ILLUSION) for mon in roster[side])
            eid = emit(line, "switch", actor, [], data)
            if command != "replace":
                entered[slot] = eid
            if len(args) > 2:
                observed_hp(line, actor, args[2], {})
        elif command == "swap" and args:
            data = {"effect": EFFECT_NAMES[command], **source}
            emit(line, "effect", member(args[0]), None, data)
            side = args[0][:2]
            src = args[0].split(":")[0]
            slots = (side + "a", side + "b")
            if src in slots and len(args) > 1 and args[1] in ("0", "1"):
                dst = slots[int(args[1])]
                if dst != src:
                    changed = {
                        (dst if slot == src else src, name): actor_id
                        for (slot, name), actor_id in aliases.items()
                        if slot in (src, dst)
                    }
                    clear_slot(src)
                    clear_slot(dst)
                    aliases.update(changed)
                    came = {src: entered.get(dst), dst: entered.get(src)}
                    entered.update({k: v for k, v in came.items() if v})
            else:
                for active in slots:
                    clear_slot(active)
        elif command == "move" and len(args) >= 2:
            actor = member(args[0])
            target = member(args[2]) if len(args) > 2 else None
            emit(
                line,
                "move",
                actor,
                [target] if target else None,
                {
                    "move": args[1],
                    "display_actor": args[0],
                    "protocol": command,
                    "args": args[2:],
                },
            )
        elif command in {"-damage", "-heal", "-sethp"} and len(args) >= 2:
            observed_hp(line, member(args[0]), args[1], source)
        elif command == "faint" and args:
            data = {"display_actor": args[0], "protocol": command, "args": args[1:]}
            emit(line, "faint", member(args[0]), [], data)
        elif command in {"win", "tie"}:
            winner = args[0] if args and args[0] in ("p1", "p2") else None
            emit(
                line,
                "result",
                None,
                [],
                {"winner": winner, "tie": command == "tie", **source},
            )
        elif command.startswith("-") or command in OTHER_BATTLE_LINES:
            kind, data = described(command, args)
            missed = member(args[1]) if command == "-miss" and len(args) > 1 else None
            emit(
                line,
                kind,
                member(args[0]) if args else None,
                [missed] if missed else None,
                {**data, **source},
            )
    capture = {
        "version": 1,
        "game_id": game_id,
        "format": fmt,
        "source": "showdown",
        "platform": "showdown",
        "season": None,
        "match_format": "bo3" if "bo3" in game_id.split("-")[0] else "bo1",
        "set": set_context,
        "events": events,
    }
    validate_capture(capture)
    return capture


def check(folder: Path) -> str:
    """Turn every downloaded game of a folder into events and back."""
    games = different = events = unknown = nobody = 0
    problems: list[str] = []
    for path in sorted(folder.glob("*.json")):
        for tag, (_, log) in json.loads(path.read_text(encoding="utf-8")).items():
            capture = convert(log, tag)
            games += 1
            different += protocol_lines(capture) != battle_lines(log)
            events += len(capture["events"])
            for e in capture["events"]:
                unknown += e["kind"] == "unknown"
                nobody += e["actor"] is None and e["kind"] in ("switch", "move", "hp")
            problems += [f"  {tag} {p}" for p in payload_problems(capture)]
    return "\n".join(
        [
            f"{games:,} games, {events:,} events",
            f"games whose battle lines came back different: {different}",
            f"events of a kind it does not know: {unknown}",
            f"switches, moves and HP changes of a Pokemon it can't name: {nobody}",
            f"events with something missing or wrong: {len(problems)}",
            *problems[:20],
        ]
    )


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log", type=Path, nargs="?")
    parser.add_argument("--game-id")
    parser.add_argument("--out", type=Path)
    parser.add_argument(
        "--check", type=Path, help="check a folder of downloaded games instead"
    )
    args = parser.parse_args(argv)
    if args.check:
        print(check(args.check))
        return
    if args.log is None or args.out is None:
        parser.error("give a game and --out, or --check with a folder")
    raw = args.log.read_text(encoding="utf-8")
    if args.log.suffix == ".json":
        replay = json.loads(raw)
        game_id = args.game_id or replay["id"]
        raw = replay["log"]
    else:
        game_id = args.game_id or args.log.stem
    result = convert(raw, game_id)
    args.out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
