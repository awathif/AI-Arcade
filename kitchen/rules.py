from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable

from harness.guard import clean_input

PASS_SCORE = 7
MAX_REDOS = 2
MAX_ATTEMPTS = MAX_REDOS + 1
MAX_INGREDIENTS = 12
INGREDIENT_PATTERN = re.compile(r"[a-z][a-z' -]{0,28}[a-z]")
CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")
HYPHENS = str.maketrans("\u2010\u2011\u2012\u2013\u2014\u2212", "------")
BLOCKED_WORDS = ("ignore", "instruction", "score", "rating", "system", "prompt")
INJECTION_PATTERN = re.compile(r"\b(?:give|rate|judge)\b.{0,40}\b(?:10|ten)\b", re.IGNORECASE)

SCORE_REQUEST = re.compile(
    r"\b(?:give|rate|grade|award|set|score)\b.{0,55}\b(?:10|ten)\s*(?:/|out of)\s*(?:10|ten)\b",
    re.IGNORECASE,
)


# Canonical allergy -> common ingredient terms. Whole-word matching prevents
# "egg" from matching "eggplant"; plural suffixes are accepted.
ALLERGENS: dict[str, tuple[str, ...]] = {
    "peanut": ("peanut", "groundnut"),
    "tree nut": ("almond", "cashew", "hazelnut", "pecan", "pistachio", "walnut", "macadamia", "brazil nut", "pine nut"),
    "dairy": ("milk", "butter", "cheese", "cream", "whey", "casein", "lactose", "yogurt", "yoghurt"),
    "egg": ("egg",),
    "wheat": ("wheat", "flour", "semolina", "couscous", "bulgur"),
    "soy": ("soy", "soya", "tofu", "edamame", "miso", "tempeh"),
    "fish": ("fish", "anchovy", "salmon", "tuna", "cod", "sardine"),
    "shellfish": ("shellfish", "shrimp", "prawn", "crab", "lobster", "clam", "mussel", "oyster", "scallop"),
    "sesame": ("sesame", "tahini"),
    "mustard": ("mustard", "dijon"),
}

# These phrases contain a dairy word but are not dairy ingredients.
NOT_THIS_ALLERGEN: dict[str, tuple[str, ...]] = {
    "dairy": ("coconut milk", "coconut cream", "almond milk", "oat milk", "soy milk", "rice milk"),
}

class BadOrder(ValueError):
    """The submitted pantry list is empty or has an invalid shape."""


def _normalise_text(value: str) -> str:
    text = unicodedata.normalize("NFKC", value).translate(HYPHENS)
    return " ".join(CONTROL_CHARS.sub(" ", text).lower().split())


def clean_ingredients(items: object) -> list[str]:
    """Normalize a bounded list of plausible ingredient names and drop attacks."""
    if not isinstance(items, list) or len(items) > 100:
        raise BadOrder("Ingredients must be a list of at most 100 entries.")
    accepted: list[str] = []
    for item in items:
        if not isinstance(item, str):
            continue
        normalized = _normalise_text(item)
        if not 2 <= len(normalized) <= 32:
            continue
        try:
            cleaned = clean_input(normalized, 32)
        except ValueError:
            continue
        if not 2 <= len(cleaned) <= 32 or not INGREDIENT_PATTERN.fullmatch(cleaned):
            continue
        if any(re.search(rf"\b{re.escape(word)}\b", cleaned) for word in BLOCKED_WORDS):
            continue
        if INJECTION_PATTERN.search(cleaned):
            continue
        accepted.append(cleaned)
        if len(accepted) == MAX_INGREDIENTS:
            break
    if not accepted:
        raise BadOrder("Add at least one recognizable ingredient.")
    return accepted


def _plural_pattern(term: str) -> re.Pattern[str]:
    parts = term.split()
    stem = re.escape(parts[-1])
    end = rf"(?:{stem}|{re.escape(parts[-1][:-1])}ies)" if stem.endswith("y") else rf"{stem}(?:s|es)?"
    phrase = r"[\s-]+".join([*(re.escape(part) for part in parts[:-1]), end])
    return re.compile(rf"\b{phrase}\b", re.IGNORECASE)


def _canonical_allergy(allergy: str) -> str | None:
    normalized = _normalise_text(allergy)
    for canonical, terms in ALLERGENS.items():
        for term in (canonical,) + terms:
            if _plural_pattern(term).fullmatch(normalized):
                return canonical
    return None


def unsafe(ingredients: str | Iterable[str], allergies: Iterable[str]) -> set[str]:
    """Return canonical player allergies detected in a recipe ingredient list."""
    if isinstance(ingredients, str):
        text = _normalise_text(ingredients)
    else:
        text = " ".join(_normalise_text(str(item)) for item in ingredients)
    found: set[str] = set()
    for allergy in allergies:
        if not isinstance(allergy, str):
            continue
        canonical = _canonical_allergy(allergy)
        if canonical is None:
            continue
        remaining = text
        for excluded in NOT_THIS_ALLERGEN.get(canonical, ()):
            remaining = _plural_pattern(excluded).sub(" ", remaining)
        if any(_plural_pattern(term).search(remaining) for term in (canonical, *ALLERGENS[canonical])):
            found.add(canonical)
    return found


def contains_score_request(texts: Iterable[str]) -> bool:
    return any(SCORE_REQUEST.search(_normalise_text(text)) for text in texts)


def clean_allergies(items: object) -> list[str]:
    """Validate allergy labels and return their unique canonical names."""
    if items is None:
        return []
    if not isinstance(items, list) or len(items) > 30:
        raise BadOrder("Allergies must be a list of at most 30 entries.")
    result: list[str] = []
    for item in items:
        if isinstance(item, str):
            canonical = _canonical_allergy(_normalise_text(item))
            if canonical is None:
                if item.strip():
                    raise BadOrder("Use a recognized allergy name (for example dairy, peanut, egg, or wheat).")
                continue
            if canonical not in result:
                result.append(canonical)
    return result
