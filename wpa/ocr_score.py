"""Local scoring of uncorrected postgame OCR against timed actor/move labels."""

import argparse
import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

Label = tuple[int, str, str]


def _ordered(rows: Sequence[Label]) -> None:
    last = 0
    for ms, actor, move in rows:
        if type(ms) is not int or ms < last or not actor.strip() or not move.strip():
            raise ValueError("Invalid timestamp or label")
        last = ms


def score(
    record: dict[str, Any], truth: Sequence[Label], window_ms: int
) -> dict[str, int | float | None]:
    """Maximum ordered one-to-one matches within a prespecified tolerance."""
    if type(window_ms) is not int or window_ms < 0 or not truth:
        raise ValueError("Need a nonnegative window and nonempty reference")
    predictions: list[Label] = []
    unknown = 0
    for event in record["events"]:
        evidence = event["evidence"]
        if evidence["method"] != "ocr" or not evidence["ref"].startswith("ms:"):
            raise ValueError("Expected raw OCR samples")
        if event["kind"] != "move":
            unknown += 1
            continue
        ms = int(evidence["ref"][3:])
        data = event["data"]
        predictions.append((ms, data["actor_text"], data["move"]))
    _ordered(truth)
    _ordered(predictions)
    previous = [0] * (len(truth) + 1)
    for timestamp, actor, move in predictions:
        current = [0]
        for i, (target, who, what) in enumerate(truth):
            best = max(previous[i + 1], current[i])
            if abs(timestamp - target) <= window_ms and (actor, move) == (who, what):
                best = max(best, previous[i] + 1)
            current.append(best)
        previous = current
    hits = previous[-1]
    return {
        "window_ms": window_ms,
        "matches": hits,
        "missed": len(truth) - hits,
        "false_positives": len(predictions) - hits,
        "unknown": unknown,
        "recall": hits / len(truth),
        "precision": hits / len(predictions) if predictions else None,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    parser.add_argument("labels", type=Path)
    parser.add_argument("--window-ms", type=int, required=True)
    args = parser.parse_args()
    raw = json.loads(args.capture.read_text(encoding="utf-8"))
    reference = json.loads(args.labels.read_text(encoding="utf-8"))
    print(json.dumps(score(raw, reference, args.window_ms)))
