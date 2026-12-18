"""Aggregate opening outcomes from a local ladder recording directory."""

import argparse
import json
from collections import Counter
from pathlib import Path

from wpa.capture_context import require_showdown
from wpa.showdown_events import public_lines


def opening(log: str, opponent: str) -> int:
    """Opponent faints minus our faints during turn one."""
    players = {}
    turn = 0
    fainted: Counter[str] = Counter()
    for _, raw in public_lines(log):
        parts = raw.split("|")
        if raw.startswith("|player|") and len(parts) >= 4 and parts[3]:
            players[parts[2]] = parts[3]
        elif raw.startswith("|turn|"):
            turn = int(parts[2])
            if turn > 1:
                break
        elif turn == 1 and raw.startswith("|faint|"):
            fainted[parts[2][:2]] += 1
    if (
        not turn
        or set(players) != {"p1", "p2"}
        or list(players.values()).count(opponent) != 1
    ):
        raise ValueError("missing opening or ambiguous player")
    return sum(n if players[side] == opponent else -n for side, n in fainted.items())


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    folder = parser.parse_args().folder
    counts: dict[str, Counter[str]] = {}
    seen = set()
    for line in (folder / "games.jsonl").read_text(encoding="utf8").splitlines():
        game = json.loads(line)
        require_showdown(game)
        tag = game["tag"]
        if tag in seen or Path(tag).name != tag:
            raise ValueError("duplicate or invalid tag")
        seen.add(tag)
        if game["won"] is None or game.get("opp_rating") is None:
            continue
        path = folder / "logs" / f"{game['n']:05d}-{tag}.log"
        diff = opening(path.read_text(encoding="utf8"), game["opponent"])
        band = "1500+" if game["opp_rating"] >= 1500 else "<1500"
        outcome = "win" if game["won"] else "loss"
        group = counts.setdefault(f"{band} {outcome}", Counter())
        group["games"] += 1
        group["ahead" if diff > 0 else "behind" if diff < 0 else "even"] += 1
        decisions = game["decisions"]
        group["stopped_turn_one"] += any(
            d["turn"] == 1 and d.get("stopped") for d in decisions
        )
        group["wp_above_70"] += any((d.get("wp") or 0) > 0.7 for d in decisions)
    print(json.dumps(counts, indent=2))


if __name__ == "__main__":
    main()
