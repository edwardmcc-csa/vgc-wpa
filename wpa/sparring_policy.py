"""Synthetic practice opponents. Inputs are legal joint actions and board deltas."""

import math
from collections.abc import Mapping

STYLES = {
    "weather": {"weather": 2.0, "speed": 1.0, "damage": 0.8},
    "room": {"room": 2.0, "slow_pressure": 1.5, "protect": 0.5},
    "balance": {"balance": 2.0, "position": 1.4, "chip": 0.8},
    "offense": {"offense": 2.0, "damage": 1.5, "speed": 0.5},
    "perish": {"perish": 2.0, "trap": 1.5, "stall": 1.0},
    "setup": {"setup": 2.0, "redirection": 1.0, "protect": 0.5},
}


def distribution(
    style: str, actions: Mapping[str, Mapping[str, float]], temperature: float = 0.7
) -> dict[str, float]:
    """Return a softmax over legal pairs. Supply signed, normalized feature gains.

    For example, renewing Trick Room when it helps the rival has negative room
    gain. Exposure measures the risk of losing a key resource during the play.
    """
    if not actions or not math.isfinite(temperature) or temperature <= 0:
        raise ValueError("Need legal actions and positive temperature")
    weights = STYLES[style]
    scores = {}
    for pair, features in actions.items():
        score = math.fsum(w * features.get(k, 0.0) for k, w in weights.items())
        score += 3 * features.get("ko", 0.0) - 2 * features.get("exposure", 0.0)
        if not math.isfinite(score):
            raise ValueError("Nonfinite action score")
        scores[pair] = score
    best = max(scores.values())
    mass = {k: math.exp((v - best) / temperature) for k, v in scores.items()}
    total = math.fsum(mass.values())
    return {k: v / total for k, v in mass.items()}
