"""Reviewed roster evidence and platform-specific rating histories."""

import json
import math
import re
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any


def require_showdown(row: Mapping[str, Any]) -> None:
    # Untagged historical ladder files predate the platform field.
    if (
        row.get("platform", "showdown") != "showdown"
        or row.get("source", "showdown") != "showdown"
    ):
        raise ValueError("Only Showdown records belong in this benchmark")


def histories(rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Input order is chronological. No rating conversion or implied percentile."""
    groups: dict[tuple[str, ...], dict[str, Any]] = {}
    for row in rows:
        key = tuple(
            row.get(k) for k in ("platform", "season", "format", "match_format")
        )
        if key[0] not in ("champions", "showdown") or not all(
            isinstance(v, str) and v.strip() for v in key
        ):
            raise ValueError("Provide platform, season, regulation and match format")
        if key[0] == "showdown":
            require_showdown(row)
        elif row.get("source") == "showdown":
            raise ValueError("Conflicting platform")
        key_strings = tuple(str(v) for v in key)
        group = groups.setdefault(
            key_strings,
            dict(zip(("platform", "season", "format", "match_format"), key)),
        )
        group["games"] = group.get("games", 0) + 1
        value = row.get("rating")
        if value is not None:
            if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
                raise ValueError("Invalid rating")
            group["last_rating"] = value
            group["peak_rating"] = max(value, group.get("peak_rating", value))
    return list(groups.values())


def reconcile(
    record: dict[str, Any], preview: dict[str, Any], corrections: dict[str, str]
) -> None:
    """Attach a reviewed preview by slot. Preserve raw OCR and all uncertainty."""
    aliases: dict[str, set[str]] = {}
    for slot, mon in preview.items():
        if not re.fullmatch(r"p[12]:[1-6]", slot) or not isinstance(mon, dict):
            raise ValueError("Invalid preview slot")
        if type(mon.get("shiny")) not in (bool, type(None)):
            raise ValueError("Invalid shiny flag")
        for name in [
            mon.get("species"),
            *(mon[k] for k in ("nickname", "form") if k in mon),
        ]:
            if not isinstance(name, str) or not name.strip():
                raise ValueError("Invalid preview name")
            aliases.setdefault(name.strip().casefold(), set()).add(slot)
    remaining = set(corrections)
    for event in record["events"]:
        data = event["data"]
        if "actor_text" not in data:
            continue
        name = data["actor_text"].casefold()
        opposing = name.startswith("the opposing ")
        candidates = aliases.get(name.removeprefix("the opposing "), set())
        if opposing:
            candidates = {s for s in candidates if s.startswith("p2:")}
        if event["id"] in corrections:
            slot = corrections[event["id"]]
            if slot not in preview or (opposing and not slot.startswith("p2:")):
                raise ValueError("Correction conflicts with preview")
            remaining.remove(event["id"])
            data["identity_source"] = "manual"
        elif len(candidates) == 1:
            slot = next(iter(candidates))
            data["identity_source"] = "preview"
        else:
            data["identity_source"] = "unresolved"
            continue
        event["actor"] = slot
        data["identity"] = dict(preview[slot])
    if remaining:
        raise ValueError("Correction must reference a move event")
    record["preview"] = preview


if __name__ == "__main__":
    import sys

    print(
        json.dumps(
            histories(
                [
                    json.loads(line)
                    for line in Path(sys.argv[1])
                    .read_text(encoding="utf8")
                    .splitlines()
                    if line.strip()
                ]
            ),
            indent=2,
        )
    )
