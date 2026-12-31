"""VGC-101 offline evaluation: fit on training reviews, score on validation.

No model artifacts are written or loaded and no engine switch is changed.
Run separately for each format and open/closed model, using the same baseline
checkpoint for both review exports. Never use the protected test split.
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Sequence
from pathlib import Path

import numpy as np

from wpa.evaluate import difference_ci


def _arrays(rows: Sequence[dict]):
    if not rows:
        raise ValueError("no annotated turn rows")
    if len({(r["format"], r.get("sheets", "open")) for r in rows}) != 1:
        raise ValueError("evaluate one format and sheet mode at a time")
    keys = [(r["tag"], r["turn"], r["role"]) for r in rows]
    if len(set(keys)) != len(keys):
        raise ValueError("duplicate decision rows")
    if any(
        not r.get("plan_set")
        or r.get("role") not in ("p1", "p2")
        or r.get("result") not in (0, 1)
        or not isinstance(r.get("plan_disruptors"), str)
        or not 0 <= r["before"] <= 1
        for r in rows
    ):
        raise ValueError("missing set id, outcome, annotation, or valid WP")
    p = np.array([r["before"] for r in rows], dtype=float)
    y = np.array([r["result"] if r["role"] == "p1" else 1 - r["result"] for r in rows])
    x = np.array([bool(r["plan_disruptors"]) for r in rows])
    units = np.array([r["plan_set"] for r in rows])
    return p, y, x, units


def _adjust(p: np.ndarray, x: np.ndarray, offset: float) -> np.ndarray:
    # Log-odds offset only when a disruptor is named. Zero gives baseline;
    # exact 0/1 probabilities stay exact and unflagged rows are unchanged.
    factor = np.exp(offset)
    return np.where(x, p * factor / (1 - p + p * factor), p)


def evaluate(
    train: Sequence[dict], validation: Sequence[dict], draws: int = 1000
) -> dict:
    p, y, x, tr_units = _arrays(train)
    q, z, v, va_units = _arrays(validation)
    if (train[0]["format"], train[0].get("sheets", "open")) != (
        validation[0]["format"],
        validation[0].get("sheets", "open"),
    ):
        raise ValueError(
            "training and validation must be the same format and sheet mode"
        )
    if set(tr_units) & set(va_units) or {r["tag"] for r in train} & {
        r["tag"] for r in validation
    }:
        raise ValueError("training and validation overlap by game or best-of-three set")
    if not x.any() or not v.any():
        raise ValueError("no known disruptors in training or validation")
    # Predefined grid, chosen by training Brier only; zero is an allowed fit.
    grid = np.linspace(-2, 2, 81)
    offset = min(
        (float(b) for b in grid),
        key=lambda b: (float(np.mean((_adjust(p, x, b) - y) ** 2)), abs(b)),
    )
    adjusted = _adjust(q, v, offset)
    delta, lo, hi = difference_ci(adjusted, q, z, va_units, draws=draws)
    return {
        "train_rows": len(train),
        "train_sets": len(set(tr_units)),
        "validation_rows": len(validation),
        "validation_sets": len(set(va_units)),
        "validation_flagged_rows": int(v.sum()),
        "fitted_log_odds_offset": offset,
        "baseline_brier": float(np.mean((q - z) ** 2)),
        "augmented_brier": float(np.mean((adjusted - z) ** 2)),
        "delta_brier": delta,
        "delta_95pct_set_bootstrap": [lo, hi],
        "exploratory_improvement": hi < 0 and len(set(va_units)) >= 500,
        "note": "Exploratory only; no engine promotion. At least 500 validation sets "
        "and an interval below zero are required before proposing a model change.",
    }


def _read(path: Path, required: str, splits: dict) -> list[dict]:
    rows = [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    # Old unannotated turns must not silently count as negatives.
    turns = [r for r in rows if r.get("kind") == "turn" and not r.get("skipped")]
    if any(splits.get(r["tag"]) != required for r in turns):
        raise ValueError(f"{path} contains a game outside the {required} split")
    return turns


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--train", type=Path, required=True)
    parser.add_argument("--validation", type=Path, required=True)
    parser.add_argument("--splits", type=Path, default=Path("splits.json"))
    a = parser.parse_args()
    splits = json.loads(a.splits.read_text(encoding="utf-8"))["games"]
    print(
        json.dumps(
            evaluate(
                _read(a.train, "train", splits),
                _read(a.validation, "validation", splits),
            ),
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
