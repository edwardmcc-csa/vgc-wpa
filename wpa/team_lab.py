"""Paired offline evaluation of proposed team changes by matchup."""

import math
import statistics
from collections.abc import Callable, Sequence
from copy import deepcopy
from dataclasses import dataclass
from typing import Any

Team = list[dict[str, Any]]


@dataclass(frozen=True)
class Comparison:
    baseline: float
    variant: float
    delta: float
    standard_error: float
    pairs: int


def compare(
    original: Team,
    proposed: Team,
    matchups: Sequence[str],
    seeds: Sequence[int],
    evaluate: Callable[[Team, str, int], float],
) -> dict[str, Comparison]:
    """Use a fresh roster per trial and common seeds for both team versions.

    The evaluator must use a frozen engine, legal teams, a fixed search budget
    and independent seeds. Standard errors describe within-matchup variation.
    """
    if not original or len(original) != len(proposed):
        raise ValueError("Expected equal nonempty team sizes")
    if len(seeds) < 2 or len(set(seeds)) != len(seeds):
        raise ValueError("Need at least two distinct seeds")
    if not matchups or len(set(matchups)) != len(matchups):
        raise ValueError("Expected distinct matchup labels")
    report = {}
    for matchup in matchups:
        before = []
        after = []
        for seed in seeds:
            a = evaluate(deepcopy(original), matchup, seed)
            b = evaluate(deepcopy(proposed), matchup, seed)
            if not (0 <= a <= 1 and 0 <= b <= 1):
                raise ValueError("Expected bounded outcomes")
            before.append(a)
            after.append(b)
        changes = [b - a for a, b in zip(before, after)]
        report[matchup] = Comparison(
            statistics.fmean(before),
            statistics.fmean(after),
            statistics.fmean(changes),
            statistics.stdev(changes) / math.sqrt(len(changes)),
            len(changes),
        )
    return report
