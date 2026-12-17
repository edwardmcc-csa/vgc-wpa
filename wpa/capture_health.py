"""Practice-only telemetry. No frames, audio, identities or network access."""

import math
from collections.abc import Sequence


def assess_stream(
    samples: Sequence[tuple[int, int, int]], budget_ms: int
) -> dict[str, int | bool | None]:
    """Input sequence number, source and ready times on one monotonic ms clock."""
    if budget_ms <= 0:
        raise ValueError("Expected a positive latency budget")
    previous = None
    last_time = -1
    missing = 0
    delays = []
    for number, source, ready in samples:
        if number < 0 or source < 0 or source < last_time or ready < source:
            raise ValueError("Invalid capture timestamp or sequence")
        if previous is not None:
            if number <= previous:
                raise ValueError("Repeated or out-of-order sample")
            missing += number - previous - 1
        delays.append(ready - source)
        previous = number
        last_time = source
    p95 = sorted(delays)[math.ceil(0.95 * len(delays)) - 1] if delays else None
    return {
        "received": len(delays),
        "missing": missing,
        "p95_ms": p95,
        "use_recording": p95 is None or p95 > budget_ms or missing > 0,
    }
