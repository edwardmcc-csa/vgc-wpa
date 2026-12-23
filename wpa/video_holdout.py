"""Run a private, independent video through the uncorrected Windows importer."""

import argparse
import hashlib
import json
from pathlib import Path
from time import monotonic

from wpa.windows_benchmark import benchmark
from wpa.windows_import import extract, messages


def fingerprint(path):
    if not path.is_file() or path.suffix.lower() not in {".mp4", ".mov"}:
        raise ValueError("Select a local MOV or MP4 file")
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.digest()


def evaluate(development, holdout, labels, development_id, reader=messages):
    game = labels["game_id"].strip()
    if (
        not game
        or not development_id.strip()
        or game.casefold() == development_id.strip().casefold()
    ):
        raise ValueError("Use a different game ID")
    if fingerprint(development) == fingerprint(holdout):
        raise ValueError("Duplicate recording")
    start = monotonic()
    raw, stats = extract(reader(holdout.resolve()), game, "unknown")
    stats["runtime_seconds"] = round(monotonic() - start, 3)
    stats["container"] = holdout.suffix.lower()
    scores = benchmark(raw, labels["events"], 2000)
    return dict(stats=stats, **scores)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("development", type=Path)
    parser.add_argument("holdout", type=Path)
    parser.add_argument("labels", type=Path)
    parser.add_argument("--development-id", required=True)
    args = parser.parse_args()
    data = json.loads(args.labels.read_text(encoding="utf-8-sig"))
    print(
        json.dumps(
            evaluate(args.development, args.holdout, data, args.development_id),
            indent=2,
        )
    )
