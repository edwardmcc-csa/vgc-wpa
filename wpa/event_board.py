"""The board a capture's events add up to, turn by turn.

It follows only what the events say: who stands where, HP as a range, status, forme
and who has fainted. Nothing is worked out from later turns, so the board of a turn is
the same whether the capture stops there or goes on.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

from wpa.battle_events import project_capture


@dataclass(frozen=True)
class Seen:
    """One Pokemon as it has been seen so far."""

    lower: float = 1.0
    upper: float = 1.0
    place: str | None = None  # p1a, p1b, p2a or p2b; None on the bench
    fainted: bool = False
    status: str | None = None
    forme: str | None = None


def boards(capture: dict[str, Any]) -> dict[int, dict[str, Seen]]:
    """The board at the start of each turn, by member (p1:1 to p2:6). Manual
    corrections are applied first."""
    now: dict[str, Seen] = {}
    before: dict[str, dict[str, Seen]] = {}  # switch event -> the board it changed
    at: dict[int, dict[str, Seen]] = {}

    def change(mon: str | None, **fields: Any) -> None:
        if mon is not None:
            now[mon] = replace(now.get(mon, Seen()), **fields)

    def leave(place: str) -> None:
        for mon, seen in now.items():
            if seen.place == place:
                now[mon] = replace(seen, place=None)

    for event in project_capture(capture)["events"]:
        kind, mon, data = event["kind"], event["actor"], event["data"]
        if kind == "preview":
            now[mon] = Seen()
        elif kind == "turn":
            at[event["turn"]] = dict(now)
        elif kind == "switch":
            place = data.get("display_actor", "").split(":")[0] or None
            past = before.get(data.get("mistaken_since") or "")
            if past is not None:
                # Illusion: what happened to the Pokemon it looked like since then
                # happened to this one.
                for other, seen in list(now.items()):
                    if seen.place == place and other != mon:
                        now[other] = replace(past.get(other, Seen()), place=None)
                        change(mon, lower=seen.lower, upper=seen.upper)
                        change(mon, status=seen.status, fainted=seen.fainted)
            else:
                before[event["id"]] = dict(now)
            if place:
                leave(place)
            forme = data.get("details", "").split(",")[0] or None
            change(mon, place=place, forme=forme)
        elif kind == "hp":
            words = data.get("display", "").split(" ")
            change(mon, lower=data["lower"], upper=data["upper"])
            if data["lower"] > 0:
                change(mon, fainted=False)  # Revival Blessing
            if len(words) == 2 and words[1] != "fnt":
                change(mon, status=words[1])
        elif kind == "faint":
            change(mon, lower=0.0, upper=0.0, fainted=True, status=None)
        elif kind == "status":
            gone = data.get("state") == "cured"
            change(mon, status=None if gone else data.get("status"))
        elif kind == "forme" and data.get("forme"):
            change(mon, forme=data["forme"])
        elif data.get("protocol") == "swap" and mon is not None:
            here = now[mon].place
            side, to = data["args"][0][:2], data["args"][1:2]
            there = {"0": side + "a", "1": side + "b"}.get(to[0]) if to else None
            if here and there and here != there:
                for other, seen in list(now.items()):
                    if seen.place == there:
                        now[other] = replace(seen, place=here)
                change(mon, place=there)
    return at
