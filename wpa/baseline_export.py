"""Export aggregate ladder evidence without sharing players or raw logs."""

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    tags = set()
    ratings = []
    wins = losses = undecided = 0
    bands = {
        name: {"wins": 0, "losses": 0, "undecided": 0}
        for name in ("<1100", "1100-1299", "1300-1499", "1500+", "unknown")
    }
    for row in rows:
        tag = row.get("tag")
        if not isinstance(tag, str) or not tag:
            raise ValueError("missing game tag")
        if tag in tags:
            raise ValueError("duplicate game tag")
        tags.add(tag)
        won = row.get("won")
        if won is True:
            wins += 1
            outcome = "wins"
        elif won is False:
            losses += 1
            outcome = "losses"
        elif won is None:
            undecided += 1
            outcome = "undecided"
        else:
            raise ValueError("invalid game outcome")
        rating = row.get("rating")
        if isinstance(rating, int):
            ratings.append(rating)
        opp = row.get("opp_rating")
        band = "unknown"
        if isinstance(opp, int):
            if opp < 1100:
                band = "<1100"
            elif opp < 1300:
                band = "1100-1299"
            elif opp < 1500:
                band = "1300-1499"
            else:
                band = "1500+"
        bands[band][outcome] += 1
    return {
        "games": len(rows),
        "wins": wins,
        "losses": losses,
        "undecided": undecided,
        "win_rate_decided": wins / (wins + losses) if wins + losses else None,
        "peak_rating": max(ratings, default=None),
        "last_rating": ratings[-1] if ratings else None,
        "rated_games": len(ratings),
        "opponent_bands": bands,
        "crashed_games": sum(bool(r.get("crashed")) for r in rows),
        "bot_inactivity_games": sum(r.get("inactive") == "bot" for r in rows),
        "games_with_errors": sum(bool(r.get("errors")) for r in rows),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("games", type=Path)
    parser.add_argument("--format", required=True)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    raw = args.games.read_bytes()
    rows = [json.loads(line) for line in raw.splitlines() if line.strip()]
    report = {
        "schema_version": 1,
        "format": args.format,
        "reporting_revision": args.revision,
        "source_sha256": hashlib.sha256(raw).hexdigest(),
        "summary": summarize(rows),
    }
    args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
