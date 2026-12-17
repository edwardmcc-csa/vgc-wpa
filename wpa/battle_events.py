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
