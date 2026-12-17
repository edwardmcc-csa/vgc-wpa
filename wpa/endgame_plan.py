"""Postgame comparison of scarce, single-use answers to concurrent threats."""

from collections.abc import Sequence
from dataclasses import dataclass
from functools import lru_cache


@dataclass(frozen=True)
class Threat:
    key: str
    deadline: int
    loss: float


@dataclass(frozen=True)
class Answer:
    resource: str
    threat: str
    ready: int  # include switching and setup turns


@dataclass(frozen=True)
class Plan:
    risk: float
    uncovered: tuple[str, ...]
    essential: tuple[str, ...]


def assess(threats: Sequence[Threat], answers: Sequence[Answer]) -> Plan:
    """Minimize additive uncovered loss, then test each possible sacrifice.

    Supply legal responses for the particular board. Risk is a comparative
    score, not a win probability. Resources cannot be used twice.
    """
    if len({t.key for t in threats}) != len(threats):
        raise ValueError("Duplicate threat")
    if any(t.deadline < 0 or not 0 <= t.loss <= 1 for t in threats):
        raise ValueError("Invalid threat")
    if any(a.ready < 0 for a in answers):
        raise ValueError("Negative setup time")
    resources = frozenset(a.resource for a in answers)

    @lru_cache(None)
    def solve(i: int, left: frozenset[str]) -> tuple[float, tuple[str, ...]]:
        if i == len(threats):
            return 0.0, ()
        threat = threats[i]
        loss, missed = solve(i + 1, left)
        best = (loss + threat.loss, (threat.key, *missed))
        for a in answers:
            if (
                a.resource in left
                and a.threat == threat.key
                and a.ready <= threat.deadline
            ):
                best = min(best, solve(i + 1, left - {a.resource}))
        return best

    risk, missed = solve(0, resources)
    essential = tuple(
        r for r in sorted(resources) if solve(0, resources - {r})[0] > risk + 1e-12
    )
    return Plan(risk, missed, essential)


@dataclass(frozen=True)
class ReplyScore:
    action: str
    expected: float
    worst: float
    unresolved: float


def rank_replies(
    matrix: dict[str, dict[str, tuple[float, float]]], weights: dict[str, float]
) -> list[ReplyScore]:
    """Rank complete joint actions by wins within a fixed horizon.

    Each reply supplies (win, unresolved) probabilities after forced entries.
    Preserve even zero-weight legal replies in the worst-case comparison.
    """
    from math import isfinite

    total = sum(weights.values())
    if not matrix or not isfinite(total) or total <= 0 or min(weights.values()) < 0:
        raise ValueError("Invalid reply weights")
    scores = []
    for action, responses in matrix.items():
        if responses.keys() != weights.keys():
            raise ValueError("Incomplete reply coverage")
        wins = pending = 0.0
        for reply, (win, unresolved) in responses.items():
            if not (0 <= win <= 1 and 0 <= unresolved <= 1 - win + 1e-12):
                raise ValueError("Invalid outcome mass")
            wins += weights[reply] / total * win
            pending += weights[reply] / total * unresolved
        floor = min(win for win, _ in responses.values())
        scores.append(ReplyScore(action, wins, floor, pending))
    return sorted(scores, key=lambda s: (-s.expected, -s.worst, s.action))
