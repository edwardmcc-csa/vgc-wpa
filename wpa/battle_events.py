"""Validate the observed battle-event envelope, not inferred battle state."""

import re
from copy import deepcopy
from typing import Any

KINDS = frozenset(
    {
        "preview",
        "turn",
        "switch",
        "move",
        "hp",
        "faint",
        "status",
        "boost",
        "field",
        "item",
        "ability",
        "forme",
        "effect",
        "result",
        "unknown",
    }
)
SOURCES = {"showdown", "switch", "iphone", "manual"}
METHODS = {"protocol", "ocr", "vision", "manual"}
MON = re.compile(r"p[12]:[1-6]\Z")

# What each kind's data must say (payload_problems). A field nobody could read is
# left out or None, and is then named as not known; it is never filled in.
TEXT, WHOLE, FLAG = "text", "a whole number", "true or false"
MUST: dict[str, dict[str, Any]] = {
    "preview": {"details": TEXT},
    "switch": {"details": TEXT},
    "move": {"move": TEXT},
    "status": {"status": TEXT},
    "field": {"field": ("weather", "terrain", "room", "side", "other"), "name": TEXT},
    "item": {"item": TEXT},
    "ability": {"ability": TEXT},
    "effect": {"effect": TEXT},
}
MAY: dict[str, dict[str, Any]] = {
    "switch": {"illusion_possible": FLAG, "mistaken_since": TEXT},
    "status": {"state": ("set", "cured")},
    "boost": {
        "stat": TEXT,
        "change": WHOLE,
        "to": WHOLE,
        "cleared": ("all", "own", "raised", "lowered"),
        "moved": ("copied", "swapped", "inverted"),
    },
    "field": {"side": ("p1", "p2"), "state": ("start", "end", "goes on")},
    "item": {"state": ("shown", "gone")},
    "ability": {"state": ("shown", "gone")},
    "forme": {"forme": TEXT, "stone": TEXT, "lasts": FLAG},
    "result": {"winner": ("p1", "p2"), "tie": FLAG},
}


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def _text(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _unit(value: Any) -> bool:
    return type(value) in (int, float) and 0 <= value <= 1


def _mon(value: Any) -> bool:
    return isinstance(value, str) and MON.fullmatch(value) is not None


def validate_capture(record: dict[str, Any]) -> None:
    """Reject malformed records without filling gaps or altering observations."""
    _require(
        type(record.get("version")) is int and record["version"] == 1,
        "unsupported version",
    )
    _require(_text(record.get("game_id")), "missing game ID")
    _require(_text(record.get("format")), "missing regulation")
    _require(record.get("source") in SOURCES, "unknown source")
    events = record.get("events")
    if not isinstance(events, list):
        raise ValueError("events must be a list")
    ids: set[str] = set()
    active: dict[str, int] = {}
    last_turn = 0
    for event in events:
        if not isinstance(event, dict):
            raise ValueError("event must be an object")
        eid = event.get("id")
        if not isinstance(eid, str) or not eid.strip() or eid in ids:
            raise ValueError("missing or duplicate event ID")
        turn = event.get("turn")
        if type(turn) is not int or turn < 0:
            raise ValueError("invalid or nonchronological turn")
        _require(event.get("kind") in KINDS, "unknown event kind")
        _require(
            "actor" in event and (event["actor"] is None or _mon(event["actor"])),
            "invalid actor",
        )
        targets = event.get("targets")
        _require(
            "targets" in event
            and (
                targets is None
                or (isinstance(targets, list) and all(_mon(t) for t in targets))
            ),
            "invalid targets",
        )
        data = event.get("data")
        evidence = event.get("evidence")
        if not isinstance(data, dict) or not isinstance(evidence, dict):
            raise ValueError("missing data or evidence")
        _require(evidence.get("method") in METHODS, "invalid evidence method")
        _require(_unit(evidence.get("confidence")), "invalid confidence")
        _require(_text(evidence.get("ref")), "missing evidence reference")
        if event["kind"] == "hp":
            lo, hi = data.get("lower"), data.get("upper")
            _require(
                isinstance(lo, (int, float))
                and isinstance(hi, (int, float))
                and _unit(lo)
                and _unit(hi)
                and lo <= hi,
                "invalid HP interval",
            )
        if event["kind"] == "move":
            _require(_text(data.get("move")), "missing move")
        if "supersedes" in event:
            prior = event["supersedes"]
            if not isinstance(prior, str) or prior not in active:
                raise ValueError("correction must cite an active prior event")
            _require(turn == active.pop(prior), "correction changes turn")
            _require(evidence["method"] == "manual", "correction must be manual")
        else:
            _require(turn >= last_turn, "nonchronological turn")
            last_turn = turn
        ids.add(eid)
        active[eid] = turn


def _is(value: Any, want: Any) -> bool:
    if want is TEXT:
        return _text(value)
    if want is WHOLE:
        return type(value) is int
    if want is FLAG:
        return type(value) is bool
    return value in want


def payload_problems(record: dict[str, Any]) -> list[str]:
    """What the events leave out or say wrongly, one line each, empty when there is
    nothing. A capture with problems is still a valid record of what was seen;
    whoever needs a complete game, such as the engine, asks this first."""
    validate_capture(record)
    problems = []
    shown = {e["actor"] for e in record["events"] if e["kind"] == "preview"}
    for event in record["events"]:
        kind, data = event["kind"], event["data"]
        where = f"event {event['id']} ({kind}): "
        for mon in [event["actor"], *(event["targets"] or [])]:
            if shown and mon and mon not in shown:
                problems.append(where + f"{mon} was not in the team preview")
        for name, want in {**MUST.get(kind, {}), **MAY.get(kind, {})}.items():
            value = data.get(name)
            if value is None:
                over = kind == "field" and data.get("state") == "end"
                if name in MUST.get(kind, {}) and not over:
                    problems.append(where + f"{name} is not known")
            elif not _is(value, want):
                want = want if isinstance(want, str) else "one of " + ", ".join(want)
                problems.append(where + f"{name} should be {want}, not {value!r}")
        if kind == "boost" and not (
            {"cleared", "moved"} & data.keys()
            or ("stat" in data and {"change", "to"} & data.keys())
        ):
            problems.append(where + "what changed is not known")
        if kind == "forme" and not {"forme", "stone"} & data.keys():
            problems.append(where + "forme is not known")
    return problems


def project_capture(record: dict[str, Any]) -> dict[str, Any]:
    """Apply manual replacements in original order without mutating the audit log."""
    validate_capture(record)
    view = deepcopy(record)
    slots: dict[str, int] = {}
    current = []
    for event in view["events"]:
        prior = event.pop("supersedes", None)
        if prior is None:
            index = len(current)
            current.append(event)
        else:
            index = slots.pop(prior)
            current[index] = event
        slots[event["id"]] = index
    view["events"] = current
    return view
