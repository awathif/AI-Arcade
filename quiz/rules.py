from __future__ import annotations

import random
from math import ceil
import re
from dataclasses import replace
from typing import Any

from harness.guard import clean_input

ROUNDS = 5
ANSWER_SECONDS = 30
GRACE_SECONDS = 2
POINTS = 10
QUESTION_TRIES = 2
TOPIC_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9 &'\-]{0,38}[A-Za-z0-9]")


class BadMove(ValueError):
    """Raised when a topic or player action is outside the game rules."""


def clean_topic(topic: str) -> str:
    if not isinstance(topic, str):
        raise BadMove("Choose a topic using letters, numbers, spaces, apostrophes, or hyphens.")
    normalized = " ".join(topic.split())
    if not TOPIC_PATTERN.fullmatch(normalized):
        raise BadMove("Choose a topic of 2–40 letters, numbers, spaces, apostrophes, or hyphens.")
    return clean_input(normalized, 40)


def shuffled(question: Any, rng: Any = None) -> Any:
    """Return a copy with its correct index remapped to the shuffled options."""
    options = list(question.options)
    correct_text = options[question.correct]
    (rng or random.SystemRandom()).shuffle(options)
    return replace(question, options=options, correct=options.index(correct_text))


def in_time(asked_at: float, now: float) -> bool:
    return now - asked_at <= ANSWER_SECONDS + GRACE_SECONDS


def remaining_ms(asked_at: float, now: float) -> int:
    return max(0, ceil((ANSWER_SECONDS + GRACE_SECONDS - (now - asked_at)) * 1000))


def score(scores: dict[str, int], correct: int, choices: dict[str, int | None]) -> dict[str, int]:
    updated = dict(scores)
    for player, choice in choices.items():
        if choice == correct:
            updated[player] = updated.get(player, 0) + POINTS
    return updated
