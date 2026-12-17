"""Local postgame review of existing attribution records. Caller owns the executor."""

from collections.abc import Sequence
from concurrent.futures import Executor, Future
from copy import deepcopy
from dataclasses import dataclass

from wpa import replay


@dataclass(frozen=True)
class ReviewJob:
    model_version: str
    future: Future[dict]

    @property
    def status(self) -> str:
        if self.future.cancelled():
            return "cancelled"
        if self.future.done():
            return "failed" if self.future.exception() is not None else "complete"
        return "running" if self.future.running() else "queued"


def _review(rows: list[dict], role: str) -> dict:
    return {
        "totals": replay.totals(rows, role),
        "biggest": replay.biggest(rows, role),
        "costliest": replay.costliest(rows, role),
    }


def submit_review(
    executor: Executor, records: Sequence[dict], role: str, model_version: str
) -> ReviewJob:
    """Reject invalid requests synchronously. Worker errors propagate via future.result()."""
    if role not in ("p1", "p2") or not model_version.strip():
        raise ValueError("Expected a player side and model version")
    rows = deepcopy([row for row in records if row.get("role") == role])
    if not rows:
        raise ValueError("No decisions for requested player")
    for row in rows:
        for key in ("before", "after"):
            value = row.get(key)
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ValueError(f"Invalid probability for {key}")
            if not 0 <= value <= 1:
                raise ValueError(f"Invalid probability for {key}")
    return ReviewJob(model_version, executor.submit(_review, rows, role))
