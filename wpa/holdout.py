"""Lock pre-play benchmark assignments. Input identifiers stay local."""

import argparse
import hashlib
import json
from collections import Counter
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from wpa.freeze_run import write_once

GROUPS = ("development", "bo3", "closed")
FIELDS = {"set", "opponent", "teams", "archetype", "split"}


def _key(value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Expected a nonempty pseudonymous identifier")
    return value.strip().casefold()


def lock_plan(rows: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """One row per planned set. Both team versions must be cohort-exclusive."""
    owners: dict[tuple[str, str], str] = {}
    counts: dict[str, Counter[str]] = {group: Counter() for group in GROUPS}
    schedule = {}
    for row in rows:
        if set(row) != FIELDS:
            raise ValueError("Only pre-play assignment fields are permitted")
        split = _key(row["split"])
        token = _key(row["set"])
        opponent = _key(row["opponent"])
        style = _key(row["archetype"])
        teams = row["teams"]
        if split not in GROUPS or token in schedule:
            raise ValueError("Invalid cohort or duplicate set")
        if not isinstance(teams, list) or len(teams) != 2:
            raise ValueError("Expected two team version IDs")
        ours, theirs = map(_key, teams)
        for kind, key in (("player", opponent), ("team", ours), ("team", theirs)):
            if owners.setdefault((kind, key), split) != split:
                raise ValueError(f"Cross-cohort {kind} leakage")
        schedule[token] = (split, opponent, ours, theirs, style)
        counts[split][style] += 1
    if not all(counts.values()):
        raise ValueError("Need development, bo3 and closed cohorts")
    payload = json.dumps(schedule, sort_keys=True, separators=(",", ":"))
    return {
        "schema": 1,
        "assignment_sha256": hashlib.sha256(payload.encode()).hexdigest(),
        "sets": {k: sum(v.values()) for k, v in counts.items()},
        "archetype_counts": {k: len(v) for k, v in counts.items()},
        "opponents": {
            group: sum(k == "player" and v == group for (k, _), v in owners.items())
            for group in GROUPS
        },
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    assignments = json.loads(args.plan.read_text(encoding="utf-8"))
    write_once(args.output, lock_plan(assignments))
