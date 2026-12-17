"""Postgame BO3 preview comparison under uncertain opponent plans."""

import math
from collections.abc import Mapping, Sequence, Set
from dataclasses import dataclass, replace
from itertools import combinations

from wpa.endgame_plan import Answer, Threat, assess


@dataclass(frozen=True)
class Scenario:
    weight: float
    facts: Set[str]
    threats: tuple[Threat, ...]


@dataclass(frozen=True)
class Preview:
    lead: tuple[str, str]
    back: tuple[str, str]
    score: float
    worst_loss: float


def rank(
    team: Sequence[str],
    scenarios: Sequence[Scenario],
    answers: Sequence[Answer],
    synergy: Mapping[tuple[str, str], float],
    revealed: Set[str] = frozenset(),
) -> list[Preview]:
    """Filter by prior games' certain facts. Reserve answers cost one switch turn."""
    if len(team) != 6 or len(set(team)) != 6:
        raise ValueError("Expected six unique slot IDs")
    if any(not math.isfinite(s.weight) or s.weight < 0 for s in scenarios):
        raise ValueError("Invalid scenario weight")
    viable = [s for s in scenarios if revealed <= s.facts and s.weight > 0]
    mass = math.fsum(s.weight for s in viable)
    if not mass:
        raise ValueError("No scenario explains previous games")
    result = []
    for lead in combinations(sorted(team), 2):
        bonus = synergy.get(lead, 0.0)
        if not math.isfinite(bonus):
            raise ValueError("Invalid lead synergy")
        for back in combinations(sorted(set(team) - set(lead)), 2):
            available = [
                replace(a, ready=a.ready + int(a.resource in back))
                for a in answers
                if a.resource in lead + back
            ]
            losses = [assess(s.threats, available).risk for s in viable]
            mean = math.fsum(s.weight / mass * x for s, x in zip(viable, losses))
            result.append(Preview(lead, back, bonus - mean, max(losses)))
    return sorted(result, key=lambda p: (-p.score, p.worst_loss, p.lead, p.back))
