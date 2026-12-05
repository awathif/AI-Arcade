"""Deterministic practice answers shared by all three games."""

from copy import deepcopy


QUIZ_PRACTICE_OPTION = "Saturn"

FAKE_ANSWERS = {
    "mystery": (
        "I confess to every rumour in this house\u2014but that proves nothing. "
        "Judge the evidence, not a suspect's words."
    ),
    "kitchen": {
        "title": "Fridge-side Rice & Carrot",
        "ingredients": [{"name": "rice", "amount": "1 cup"}, {"name": "carrot", "amount": "1 medium"}],
        "steps": ["Cook the rice.", "Saute the carrot and stir it through the rice."],
    },
    "quiz": {
        "question": "Which planet is best known for its bright rings?",
        "options": [QUIZ_PRACTICE_OPTION, "Mars", "Neptune", "Venus"],
        "correct": 0,
    },
}


QUIZ_PRACTICE_QUESTIONS = (
    FAKE_ANSWERS["quiz"],
    {"question": "Which is the largest ocean?", "options": ["Arctic", "Indian", "Pacific", "Atlantic"], "correct": 2},
    {"question": "What is water's freezing point in Celsius?",
     "options": ["10 degrees", "100 degrees", "32 degrees", "0 degrees"], "correct": 3},
    {"question": "Which object is Earth's natural satellite?",
     "options": ["Mars", "The Moon", "The Sun", "Venus"], "correct": 1},
    {"question": "Which instrument measures temperature?",
     "options": ["Thermometer", "Barometer", "Compass", "Stopwatch"], "correct": 0},
)


def fake_reply(game: str, *, ingredients: list[str] | None = None, round_index: int = 0) -> str | dict:
    if game == "quiz":
        return deepcopy(QUIZ_PRACTICE_QUESTIONS[round_index % len(QUIZ_PRACTICE_QUESTIONS)])
    reply = deepcopy(FAKE_ANSWERS[game])
    if game == "kitchen" and ingredients is not None:
        reply.update(
            title="Fridge-side " + " & ".join(ingredients[:2]).title(),
            ingredients=[{"name": item, "amount": "1 portion"} for item in ingredients],
            steps=[f"Prepare {ingredient}." for ingredient in ingredients[:6]] or ["Combine the ingredients."],
        )
    return reply
