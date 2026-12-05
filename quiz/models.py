from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class GeneratedQuestion:
    question: str
    options: list[str]
    correct: int

    def __post_init__(self) -> None:
        if not isinstance(self.question, str) or not self.question.strip() or len(self.question) > 500:
            raise ValueError("Question must be non-empty text up to 500 characters.")
        if not isinstance(self.options, list) or len(self.options) != 4 or any(
            not isinstance(item, str) or not item.strip() or len(item) > 200 for item in self.options
        ):
            raise ValueError("A question must have four non-empty options up to 200 characters.")
        if len({item.strip().casefold() for item in self.options}) != 4:
            raise ValueError("Question options must be distinct.")
        if isinstance(self.correct, bool) or not isinstance(self.correct, int) or not 0 <= self.correct <= 3:
            raise ValueError("Correct option index must be between 0 and 3.")

    @classmethod
    def from_mapping(cls, value: Any) -> "GeneratedQuestion":
        if isinstance(value, cls):
            return value
        return cls(question=value["question"], options=value["options"], correct=value["correct"])


@dataclass(frozen=True)
class PanelAnswer:
    choice: int
    reason: str = ""

    @classmethod
    def from_mapping(cls, value: Any) -> "PanelAnswer":
        if isinstance(value, cls):
            result = value
        else:
            result = cls(choice=value["choice"], reason=value.get("reason", ""))
        if isinstance(result.choice, bool) or not isinstance(result.choice, int) or not 0 <= result.choice <= 3:
            raise ValueError("Panel choice must be between 0 and 3.")
        if not isinstance(result.reason, str) or len(result.reason) > 240:
            raise ValueError("Panel reason must be text up to 240 characters.")
        return result


PANEL_NAMES = ("fact_checker", "host", "rookie", "professor", "joker")
PERSONAS = {
    "fact_checker": "Carefully verify what can be inferred from the question.",
    "host": "You are the upbeat quiz-show host making a thoughtful pick.",
    "rookie": "You are a well-meaning but somewhat careless first-time contestant.",
    "professor": "You are a careful, analytical professor contestant.",
    "joker": "You are a playful contestant, but still try to select the best answer.",
}


def public_question(question: GeneratedQuestion) -> dict[str, Any]:
    """The sole panel input shape; never add writer-only fields here."""
    return {"question": question.question, "options": list(question.options)}
