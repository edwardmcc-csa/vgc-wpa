"""Postgame Bayesian updates on complete, correlated hidden-set candidates."""

import math
from collections.abc import Mapping, Sequence, Set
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


def update_from_rolls(
    prior: Weights,
    rolls: Mapping[Hypothesis, Sequence[int]],
    observed: tuple[int, int | None],
    speeds: Mapping[Hypothesis, int] | None = None,
    reference: int | None = None,
    *,
    reverse: bool = False,
) -> dict[Hypothesis, float]:
    """Condition on an HP loss interval and optionally moving before a reference.

    Keep repetitions in equally likely calculator rolls. For a knockout supply
    remaining HP and None. Supply effective speeds only for comparable priority
    with no forced order. Reverse for Trick Room. Rolls must be conditional on
    the observed move order if it affects damage.
    """
    low, high = observed
    if low < 0 or (high is not None and high < low):
        raise ValueError("Invalid HP loss interval")
    if (speeds is None) != (reference is None):
        raise ValueError("Need both speed estimates and a reference")
    damage = {}
    order = {}
    for candidate in prior:
        values = rolls.get(candidate)
        if not values or any(type(x) is not int or x < 0 for x in values):
            raise ValueError("Missing or invalid damage rolls")
        hits = sum(x >= low and (high is None or x <= high) for x in values)
        damage[candidate] = hits / len(values)
        if speeds is not None and reference is not None:
            speed = speeds.get(candidate)
            if speed is None or speed < 1 or reference < 1:
                raise ValueError("Missing or invalid effective speed")
            earlier = speed < reference if reverse else speed > reference
            order[candidate] = 0.5 if speed == reference else float(earlier)
    return posterior(prior, damage=damage, speed=order or None)
