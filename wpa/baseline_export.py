"""Export aggregate ladder evidence without sharing players or raw logs."""

import argparse
import hashlib
import json
from collections import Counter
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from wpa.capture_context import require_showdown
from wpa.ladder import DROPPED_IN_GAME
from wpa.matches import LIMITS

NOT_FROZEN = "not recorded"  # games from before a run could be frozen


def interval(wins: int, games: int) -> list[float] | None:
    """The 95% interval of a win rate (Wilson), taking each game as one draw:
    a little narrow when opponents come back."""
    from wpa.matches import wilson

    return [round(x, 4) for x in wilson(wins, games)] if games else None


def summarize(rows: list[dict[str, Any]], freeze: str | None = None) -> dict[str, Any]:
    """Totals without names. `freeze`: only the games played under that
    manifest (issue 2)."""
    if freeze is not None:
        rows = [r for r in rows if r.get("freeze") == freeze]
        if not rows:
            raise ValueError(f"no games were played under the freeze {freeze}")
    engines = Counter(r.get("freeze") or NOT_FROZEN for r in rows)
    opponents = Counter(str(r["opponent"]) for r in rows if r.get("opponent"))
    tags = set()
    ratings = []
    wins = losses = undecided = 0
    bands: dict[str, dict[str, Any]] = {
        name: {"wins": 0, "losses": 0, "undecided": 0}
        for name in ("<1100", "1100-1299", "1300-1499", "1500+", "unknown")
    }
    drops = invalid = unavailable = late = stops = 0
    for row in rows:
        require_showdown(row)
        drops += int(row.get("crashed") == DROPPED_IN_GAME)
        for error in row.get("errors") or []:
            if "[Invalid choice]" in error:
                invalid += 1
            elif "[Unavailable choice]" in error:
                unavailable += 1
        for decision in row.get("decisions") or []:
            kind = decision.get("kind")
            if kind == "stale":
                continue
            if kind == "turn" and decision.get("stopped"):
                stops += 1
            seconds = decision.get("seconds")
            if seconds is not None and seconds > LIMITS.get(kind, 55):
                late += 1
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
    crashes = sum(bool(r.get("crashed")) for r in rows)
    for b in bands.values():
        b["win_rate_95"] = interval(b["wins"], b["wins"] + b["losses"])
    return {
        "games": len(rows),
        "wins": wins,
        "losses": losses,
        "undecided": undecided,
        "win_rate_decided": wins / (wins + losses) if wins + losses else None,
        "win_rate_95": interval(wins, wins + losses),
        "games_by_freeze": dict(engines),
        "distinct_opponents": len(opponents),
        "most_games_against_one": max(opponents.values(), default=0),
        "peak_rating": max(ratings, default=None),
        "last_rating": ratings[-1] if ratings else None,
        "rated_games": len(ratings),
        "opponent_bands": bands,
        "crashed_games": crashes,
        "disconnect_games": drops,
        "other_crash_games": crashes - drops,
        "illegal_choices": invalid + unavailable,
        "invalid_choices": invalid,
        "unavailable_choices": unavailable,
        "late_decisions": late,
        "search_stops": stops,
        "games_with_decision_logs": sum(
            isinstance(r.get("decisions"), list) for r in rows
        ),
        "opponent_inactivity_games": sum(r.get("inactive") == "opponent" for r in rows),
        "bot_inactivity_games": sum(r.get("inactive") == "bot" for r in rows),
        "games_with_errors": sum(bool(r.get("errors")) for r in rows),
    }


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("games", type=Path)
    parser.add_argument("--format", required=True)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument(
        "--freeze", type=Path, help="only the games played under this manifest"
    )
    args = parser.parse_args(argv)
    freeze = None
    if args.freeze:
        from wpa.baseline_manifest import freeze_id

        freeze = freeze_id(args.freeze)
    raw = args.games.read_bytes()
    rows = [json.loads(line) for line in raw.splitlines() if line.strip()]
    report = {
        "schema_version": 1,
        "platform": "showdown",
        "format": args.format,
        "reporting_revision": args.revision,
        "source_sha256": hashlib.sha256(raw).hexdigest(),
        "freeze": freeze,
        "summary": summarize(rows, freeze),
    }
    args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
