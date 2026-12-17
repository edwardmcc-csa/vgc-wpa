"""Private BO3 analysis. Never export participant identifiers or raw records."""

import math
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class SetResult:
    token: str
    opponent: str  # stable private pseudonym
    archetype: str
    games: str
    freeze: str  # precommitted manifest digest
    verified: bool
    failure: str = ""  # controlled code, not a log


def report(rows: Sequence[SetResult], freeze: str) -> dict[str, Any]:
    """Conservative one-sided 95% bound with independent opponent clusters.

    Condition on fixed cluster sizes. Within-opponent dependence is unrestricted.
    Verification and manifest provenance require independent external review.
    """
    if not freeze.strip() or not rows:
        raise ValueError("Need a frozen manifest and completed sets")
    seen = set()
    opponents: Counter[str] = Counter()
    archetypes: Counter[str] = Counter()
    failures: Counter[str] = Counter()
    wins = 0
    for row in rows:
        if row.freeze != freeze or row.verified is not True:
            raise ValueError("Mixed freeze or unverified opponent")
        if row.games not in {"WW", "LL", "WLW", "LWW", "WLL", "LWL"}:
            raise ValueError("Expected a complete best of three")
        if not all(x.strip() for x in (row.token, row.opponent, row.archetype)):
            raise ValueError("Missing set metadata")
        if row.token in seen:
            raise ValueError("Duplicate set")
        seen.add(row.token)
        opponents[row.opponent] += 1
        archetypes[row.archetype] += 1
        wins += int(row.games.endswith("W"))
        if row.failure:
            if row.failure not in {"timeout", "disconnect", "illegal", "other"}:
                raise ValueError("Invalid failure code")
            failures[row.failure] += 1
    n = len(rows)
    concentration = sum((count / n) ** 2 for count in opponents.values())
    penalty = math.sqrt(math.log(20) * concentration / 2)
    return {
        "sets": n,
        "sample_target_met": n >= 100,
        "set_rate": wins / n,
        "lower_95": max(0.0, wins / n - penalty),
        "opponents": len(opponents),
        "largest_cluster": max(opponents.values()),
        "archetypes": dict(archetypes),
        "failures": dict(failures),
    }
