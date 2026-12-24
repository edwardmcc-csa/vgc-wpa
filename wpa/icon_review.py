"""Match aligned preview and active icon crops, abstaining on weak evidence."""

import argparse
import json
from pathlib import Path

from wpa.battle_events import MON


def signature(path):
    from PIL import Image

    with Image.open(path) as img:
        return list(img.convert("RGB").resize((12, 12)).tobytes())


def distance(a, b):
    if (
        not a
        or len(a) != len(b)
        or any(type(x) is not int or not 0 <= x <= 255 for x in a + b)
    ):
        raise ValueError("Invalid icon samples")
    return sum(abs(x - y) for x, y in zip(a, b, strict=True)) / len(a)


def identify(team, observed):
    side = observed.get("side", "p2")
    if side not in ("p1", "p2") or any(not MON.fullmatch(k) for k in team):
        raise ValueError("Invalid roster")
    pool = {s: m for s, m in team.items() if s.startswith(side + ":")}
    evidence = False
    if observed.get("icon") is not None:
        if not pool or any(not m.get("icon") for m in pool.values()):
            return None
        scores = sorted(
            (distance(m["icon"], observed["icon"]), slot) for slot, m in pool.items()
        )
        # Conservative pixel thresholds, not calibrated probabilities.
        if scores[0][0] > 12 or (len(scores) > 1 and scores[1][0] - scores[0][0] < 6):
            return None
        slot = scores[0][1]
        pool = {slot: pool[slot]}
        evidence = True
    for key in ("species", "form", "nickname", "shiny"):
        value = observed.get(key)
        if value is None:
            continue
        if key == "shiny" and type(value) is not bool:
            raise ValueError("Invalid shiny flag")
        evidence |= key != "shiny"
        pool = {
            s: m
            for s, m in pool.items()
            if m.get(key) is not None
            and str(m[key]).strip().casefold() == str(value).strip().casefold()
        }
    return next(iter(pool)) if evidence and len(pool) == 1 else None


def evaluate(team, examples):
    if not examples:
        raise ValueError("Supply labeled observations")
    results = {"raw": [], "reviewed": []}
    for sample in examples:
        observed = sample["observed"]
        raw = identify(team, observed)
        reviewed = sample.get("correction", raw)
        for slot in (sample["truth"], reviewed):
            if slot is not None and (
                slot not in team
                or not slot.startswith(observed.get("side", "p2") + ":")
            ):
                raise ValueError("Invalid roster link")
        for key, choice in (("raw", raw), ("reviewed", reviewed)):
            results[key].append(
                "abstained"
                if choice is None
                else "correct"
                if choice == sample["truth"]
                else "false_matches"
            )
    return {
        key: dict(
            accuracy=items.count("correct") / len(items),
            abstained=items.count("abstained"),
            false_matches=items.count("false_matches"),
            samples=len(items),
        )
        for key, items in results.items()
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    args = parser.parse_args()
    data = json.loads(args.manifest.read_text(encoding="utf-8-sig"))
    team = data["preview"]
    examples = data["examples"]
    for entry in [*team.values(), *(x["observed"] for x in examples)]:
        if "crop" in entry:
            entry["icon"] = signature(args.manifest.parent / entry["crop"])
    print(
        json.dumps(
            dict(
                scores=evaluate(team, examples),
                slots=[identify(team, x["observed"]) for x in examples],
            ),
            indent=2,
        )
    )
