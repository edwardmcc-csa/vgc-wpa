"""Summarize resolver-check evidence without treating approximate matches as proof."""

import argparse
import json
from collections import Counter
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any


def assess(rows: Iterable[Mapping[str, Any]], fmt: str) -> dict[str, Any]:
    seen: set[tuple[str, int]] = set()
    counts: Counter[str] = Counter()
    reasons: Counter[str] = Counter()
    for row in rows:
        if row.get("format") != fmt:
            continue
        tag, turn = row.get("tag"), row.get("turn")
        if not isinstance(tag, str) or type(turn) is not int:
            raise ValueError("invalid game or turn identifier")
        key = (tag, turn)
        if key in seen:
            raise ValueError("duplicate game and turn")
        seen.add(key)
        if "skipped" in row:
            counts["skipped"] += 1
            reasons[str(row["skipped"])] += 1
            continue
        partial = row.get("partial")
        if not isinstance(partial, list) or type(row.get("found")) is not bool:
            raise ValueError("invalid resolver evidence")
        if partial:
            counts["partial"] += 1
            reasons.update(set(map(str, partial)))
        if row.get("capped") is not False:
            counts["capped_or_unknown"] += 1
        if not row["found"]:
            counts["missed"] += 1
        if row["found"] and not partial and row.get("capped") is False:
            counts["clean_matches"] += 1
    n = len(seen)
    return {
        "format": fmt,
        "games": len({tag for tag, _ in seen}),
        "eligible_turns": n,
        "clean_matches": counts["clean_matches"],
        "clean_match_rate": counts["clean_matches"] / n if n else None,
        "skipped": counts["skipped"],
        "partial": counts["partial"],
        "capped_or_unknown": counts["capped_or_unknown"],
        "missed": counts["missed"],
        "reasons": dict(reasons.most_common()),
        "certified": False,
        "limitation": "Replay coverage is approximate, not exact rules parity.",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("records", type=Path)
    parser.add_argument("--format", required=True)
    args = parser.parse_args()
    with args.records.open(encoding="utf-8") as stream:
        rows = (json.loads(line) for line in stream if line.strip())
        print(json.dumps(assess(rows, args.format), indent=2))


if __name__ == "__main__":
    main()
