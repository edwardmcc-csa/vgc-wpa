"""Bounded offline expectimax over a supplied model of opponent responses."""

import math
import random
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import TypeVar

State = TypeVar("State")


@dataclass(frozen=True)
class Result:
    action: str
    value: float
    depth: int
    nodes: int
    coverage: float
    seconds: float


class _Limit(Exception):
    pass


def search(
    root: State,
    expand: Callable[[State], Mapping[str, Sequence[tuple[float, State]]]],
    score: Callable[[State], float],
    depth: int,
    budget: int,
    seconds: float = math.inf,
    *,
    seed: int | None = None,
) -> Result:
    """Widen probable replies by depth. Coverage is minimum retained local mass.

    With a seed, reserve the last expansion for a probability-weighted
    sample from the remaining replies. Weight that child by the entire tail
    but count only the sampled reply toward observed coverage.

    Model callbacks must be bounded separately. An interrupted iteration never
    promotes a partially evaluated action. No complete root raises TimeoutError.
    """
    rng = random.Random(seed) if seed is not None else None
    start = time.monotonic()
    nodes = 0
    complete = None

    def check() -> None:
        if time.monotonic() - start >= seconds:
            raise _Limit

    def visit(board: State, remaining: int, width: int) -> tuple[float, str, float]:
        nonlocal nodes
        check()
        actions = expand(board) if remaining else {}
        if not actions:
            return score(board), "", 1.0
        values = []
        coverage = 1.0
        for action, replies in actions.items():
            if not action or any(not 0 <= p <= 1 for p, _ in replies):
                raise ValueError("Invalid action or probability")
            if not math.isclose(math.fsum(p for p, _ in replies), 1.0):
                raise ValueError("Reply probabilities must sum to one")
            ranked = sorted(replies, key=lambda pair: -pair[0])
            selected = ranked[:width]
            mass = math.fsum(p for p, _ in selected)
            observed = mass
            if rng is not None and len(ranked) > width:
                head = ranked[: width - 1]
                tail = ranked[width - 1 :]
                weights = [p for p, _ in tail]
                tail_mass = math.fsum(weights)
                if tail_mass:
                    sampled, reply = rng.choices(tail, weights=weights, k=1)[0]
                    selected = [*head, (tail_mass, reply)]
                    exact_mass = math.fsum(p for p, _ in head)
                    observed = exact_mass + sampled
                    mass = exact_mass + tail_mass
            coverage = min(coverage, observed)
            value = 0.0
            for probability, child in selected:
                if not probability:
                    continue
                if nodes >= budget:
                    raise _Limit
                nodes += 1
                estimate, _, retained = visit(child, remaining - 1, width)
                if not math.isfinite(estimate):
                    raise ValueError("Nonfinite evaluation")
                coverage = min(coverage, retained)
                value += probability * estimate / mass
            values.append((value, action))
        best, choice = max(values)
        return best, choice, coverage

    for horizon in range(1, depth + 1):
        try:
            value, choice, retained = visit(root, horizon, horizon + 1)
            check()
        except _Limit:
            break
        if not choice:
            raise ValueError("No root actions")
        complete = choice, value, horizon, retained
    if complete is None:
        raise TimeoutError("No iteration completed")
    action, value, horizon, retained = complete
    return Result(action, value, horizon, nodes, retained, time.monotonic() - start)
