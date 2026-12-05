from __future__ import annotations

import unicodedata

from harness.guard import clean_input

from .case import MAX_QUESTION_LENGTH, MAX_QUESTIONS


class InputRejected(ValueError):
    """Player input failed a server-owned validation rule."""


def clean_question(text: str) -> str:
    if not isinstance(text, str):
        raise InputRejected("Question must be text.")
    if any(unicodedata.category(char) == "Cc" for char in text):
        raise InputRejected("Control characters are not allowed.")
    cleaned = " ".join(text.split())
    if not cleaned:
        raise InputRejected("Type a question first.")
    if len(cleaned) > MAX_QUESTION_LENGTH:
        raise InputRejected(f"Question must be {MAX_QUESTION_LENGTH} characters or fewer.")
    try:
        return clean_input(cleaned, MAX_QUESTION_LENGTH)
    except ValueError as exc:
        raise InputRejected("Type a question first.") from exc
