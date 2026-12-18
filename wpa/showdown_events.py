"""Convert public Showdown protocol observations into capture events."""

import argparse
import json
import re
from pathlib import Path
from typing import Any

from wpa.battle_events import validate_capture
from wpa.formats import format_of

IDENT = re.compile(r"^(p[12])[ab]?: (.+)$")
HP = re.compile(r"^(\d+)/(\d+)(?:[grby])?(?:\s|$)")
EFFECTS = {
    "-status": "status",
    "-curestatus": "status",
    "-boost": "boost",
    "-unboost": "boost",
    "-setboost": "boost",
    "-weather": "field",
    "-fieldstart": "field",
    "-fieldend": "field",
    "-sidestart": "field",
    "-sideend": "field",
    "-item": "item",
    "-enditem": "item",
    "-ability": "ability",
    "-endability": "ability",
    "-mega": "forme",
    "-formechange": "forme",
    "detailschange": "forme",
}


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
    aliases: dict[tuple[str, str], str] = {}
    players: dict[str, str] = {}
    events: list[dict[str, Any]] = []
    turn = 0

    def member(ident: str) -> str | None:
        match = IDENT.fullmatch(ident)
        return aliases.get((ident.split(":")[0], match[2])) if match else None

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
    ) -> None:
        events.append(
            {
                "id": f"line:{line}:{len(events)}",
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

    def observed_hp(line: int, actor: str | None, text: str) -> None:
        bounds = hp_bounds(text)
        if bounds is None:
            emit(line, "unknown", actor, [], {"hp_display": text})
        else:
            emit(line, "hp", actor, [], bounds)

    for line, raw in public_lines(log):
        if not raw.startswith("|"):
            continue
        command, *args = raw[1:].split("|")
        if command == "player" and len(args) >= 2:
            players[args[0]] = args[1]
        elif command == "clearpoke":
            roster = {"p1": [], "p2": []}
            aliases.clear()
        elif command == "poke" and len(args) >= 2 and args[0] in roster:
            side, details = args[:2]
            members = roster[side]
            if len(members) >= 6:
                raise ValueError("more than six preview members")
            members.append(details.split(",")[0])
            emit(line, "preview", f"{side}:{len(members)}", [], {"details": details})
        elif command == "turn" and args:
            turn = int(args[0])
            emit(line, "turn", None, [], {})
        elif command in {"switch", "drag", "replace"} and len(args) >= 3:
            ident, details, hp = args[:3]
            match = IDENT.fullmatch(ident)
            actor = None
            if match:
                side, name = match.groups()
                species = details.split(",")[0]
                candidates = [
                    f"{side}:{i}"
                    for i, mon in enumerate(roster[side], 1)
                    if mon == species
                ]
                # Illusion and unrecognized forms must not invent identities.
                slot = ident.split(":")[0]
                clear_slot(slot)
                if len(candidates) == 1 and command != "replace":
                    actor = candidates[0]
                    aliases[slot, name] = actor
            emit(
                line,
                "switch",
                actor,
                [],
                {"details": details, "protocol": command, "display_actor": ident},
            )
            observed_hp(line, actor, hp)
        elif command == "swap" and args:
            emit(
                line,
                "effect",
                member(args[0]),
                None,
                {"protocol": command, "args": args},
            )
            side = args[0][:2]
            src = args[0].split(":")[0]
            slots = (side + "a", side + "b")
            if src in slots and len(args) > 1 and args[1] in ("0", "1"):
                dst = slots[int(args[1])]
                changed = {
                    (dst if slot == src else src, name): actor_id
                    for (slot, name), actor_id in aliases.items()
                    if slot in (src, dst)
                }
                clear_slot(src)
                clear_slot(dst)
                aliases.update(changed)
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
                {"move": args[1], "display_actor": args[0], "args": args[2:]},
            )
        elif command in {"-damage", "-heal"} and len(args) >= 2:
            observed_hp(line, member(args[0]), args[1])
        elif command == "faint" and args:
            emit(line, "faint", member(args[0]), [], {"display_actor": args[0]})
        elif command in EFFECTS and args:
            emit(
                line,
                EFFECTS[command],
                member(args[0]),
                None,
                {"protocol": command, "args": args},
            )
        elif command in {"win", "tie"}:
            winners = [side for side, name in players.items() if args == [name]]
            emit(
                line,
                "result",
                None,
                [],
                {
                    "winner": winners[0] if len(winners) == 1 else None,
                    "tie": command == "tie",
                },
            )
        elif command.startswith("-") or command == "cant":
            emit(
                line,
                "unknown",
                member(args[0]) if args else None,
                None,
                {"protocol": command, "args": args},
            )
    capture = {
        "version": 1,
        "game_id": game_id,
        "format": fmt,
        "source": "showdown",
        "platform": "showdown",
        "season": None,
        "match_format": "bo3" if "bo3" in game_id.split("-")[0] else "bo1",
        "events": events,
    }
    validate_capture(capture)
    return capture


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log", type=Path)
    parser.add_argument("--game-id")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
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
