"""Postgame Bayesian updates on complete, correlated hidden-set candidates."""

import math
from collections.abc import Mapping, Set
from dataclasses import dataclass


@dataclass(frozen=True)
class Hypothesis:
    moves: tuple[str, ...]
    item: str
    ability: str
    spread: tuple[int, ...]
    brought: tuple[str, ...]


Weights = Mapping[Hypothesis, float]


def posterior(
    prior: Weights,
    *,
    moves: Set[str] = frozenset(),
    brought: Set[str] = frozenset(),
    item: str | None = None,
    ability: str | None = None,
    damage: Weights | None = None,
    speed: Weights | None = None,
) -> dict[Hypothesis, float]:
    """Supply per-candidate conditional likelihoods, speed conditional on damage.

    Only pass certain original-set reveals. Do not treat copied moves, swapped
    items or an uncertain OCR observation as hard constraints.
    """
    scores = {}
    for candidate, mass in prior.items():
        if not math.isfinite(mass) or mass < 0:
            raise ValueError("Invalid prior")
        score = math.log(mass) if mass else -math.inf
        for evidence in (damage, speed):
            if evidence is None:
                continue
            likelihood = evidence.get(candidate)
            if likelihood is None or not 0 <= likelihood <= 1:
                raise ValueError("Missing or invalid likelihood")
            score += math.log(likelihood) if likelihood else -math.inf
        if (
            math.isfinite(score)
            and moves <= set(candidate.moves)
            and brought <= set(candidate.brought)
            and item in (None, candidate.item)
            and ability in (None, candidate.ability)
        ):
            scores[candidate] = score
    if not scores:
        raise ValueError("No hypothesis explains the evidence")
    peak = max(scores.values())
    weights = {key: math.exp(value - peak) for key, value in scores.items()}
    total = math.fsum(weights.values())
    return {key: value / total for key, value in weights.items()}
