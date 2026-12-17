"""Postgame tracking of regret versus best likely choice, separate from dice."""

import math
from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

Group = tuple[str, str, str]


@dataclass(frozen=True)
class Note:
    group: Group
    regret: float | None
    luck: float | None
    margin: float

    @property
    def mistake(self) -> bool:
        return self.regret is not None and self.regret > self.margin


def classify(
    row: Mapping[str, Any], skill: str, archetype: str, phase: str, margin: float
) -> Note:
    """Use caller annotations and an explicit uncertainty floor in WP units."""
    key = skill, archetype, phase
    if not all(label.strip() for label in key) or not 0 <= margin <= 1:
        raise ValueError("Invalid review labels or margin")
    delta = row.get("vs_best")
    luck = row.get("dice")
    for value in (delta, luck):
        if value is not None and not math.isfinite(value):
            raise ValueError("Nonfinite attribution")
    regret = None if row.get("skipped") or delta is None else max(0.0, -delta)
    return Note(key, regret, luck, margin)


def summarize(notes: Iterable[Note]) -> dict[Group, dict[str, float | None]]:
    """Compare equal early and late halves in input order, omitting odd midpoint."""
    groups: dict[Group, list[Note]] = defaultdict(list)
    for note in notes:
        groups[note.group].append(note)
    result = {}
    for group, items in groups.items():
        values = [n.regret for n in items if n.regret is not None]
        half = len(values) // 2
        trend = None
        if half:
            trend = (math.fsum(values[:half]) - math.fsum(values[-half:])) / half
        result[group] = {
            "scored": len(values),
            "unscored": len(items) - len(values),
            "mistakes": sum(n.mistake for n in items),
            "improvement": trend,
        }
    return result
