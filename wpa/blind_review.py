"""Postgame puzzles. Send only the prompt to the learner before grading."""

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from wpa.progress_review import Note


@dataclass(frozen=True)
class Puzzle:
    prompt: dict[str, Any]
    scores: dict[str, float]


@dataclass(frozen=True)
class Feedback:
    accepted: bool
    explanation: str
    due: date


def build(
    row: Mapping[str, Any],
    history: Sequence[str],
    cutoff: int,
    values: Mapping[str, float],
    note: Note | None = None,
) -> Puzzle:
    """Use a pre-choice log boundary and ex ante line evaluations only."""
    if note is not None and not note.mistake:
        raise ValueError("Not a confirmed review candidate")
    if type(cutoff) is not int or not 0 <= cutoff <= len(history):
        raise ValueError("Invalid decision boundary")
    if type(row.get("turn")) is not int or row["turn"] < 0:
        raise ValueError("Missing turn")
    invalid = any(not k.strip() or not 0 <= v <= 1 for k, v in values.items())
    if len(values) < 2 or invalid:
        raise ValueError("Need at least two scored legal lines")
    prompt = {
        "turn": row["turn"],
        "history": tuple(history[:cutoff]),
        "options": tuple(sorted(values)),
    }
    return Puzzle(prompt, dict(values))


def grade(
    puzzle: Puzzle, choice: str, today: date, streak: int, tolerance: float = 0.02
) -> Feedback:
    """Use an inclusive WP tolerance and the prior consecutive success count."""
    if choice not in puzzle.scores or streak < 0 or not 0 <= tolerance <= 1:
        raise ValueError("Invalid answer or grading settings")
    best = max(puzzle.scores.values())
    gaps = {name: best - score for name, score in puzzle.scores.items()}
    acceptable = [
        name
        for name, gap in sorted(gaps.items())
        if gap <= tolerance or math.isclose(gap, tolerance, abs_tol=1e-12)
    ]
    accepted = choice in acceptable
    days = min(30, 2 ** min(streak + 1, 5)) if accepted else 1
    explanation = (
        f"{choice} trails the top estimate by {gaps[choice] * 100:.1f} pp. "
        f"Within {tolerance * 100:.1f} pp: {', '.join(acceptable)}."
    )
    return Feedback(accepted, explanation, today + timedelta(days=days))
