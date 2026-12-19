"""Score unedited Windows capture evidence against a separate timed reference."""

import argparse
import json
from pathlib import Path

from wpa.ocr_score import score


def benchmark(raw, truth, window_ms=2000):
    """Project one field at a time, leaving the original OCR evidence untouched."""
    results = {}
    for field in ("actor", "move", "both"):

        def project(actor, move):
            return (
                "*" if field == "move" else actor,
                "*" if field == "actor" else move,
            )

        events = []
        for event in raw["events"]:
            if event["kind"] != "move":
                events.append(event)
                continue
            data = event["data"]
            actor, move = project(data["actor_text"], data["move"])
            events.append({**event, "data": {"actor_text": actor, "move": move}})
        reference = [(ms, *project(actor, move)) for ms, actor, move in truth]
        results[field] = score({"events": events}, reference, window_ms)
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("labels", type=Path)
    parser.add_argument("--window-ms", type=int, default=2000)
    args = parser.parse_args()
    report = json.loads(args.report.read_text(encoding="utf-8-sig"))
    labels = json.loads(args.labels.read_text(encoding="utf-8-sig"))
    if labels["game_id"] != report["capture"]["game_id"]:
        parser.error("Wrong game for this reference")
    print(
        json.dumps(
            {
                "stats": report["stats"],
                "raw": benchmark(report["capture"], labels["events"], args.window_ms),
            },
            indent=2,
        )
    )
