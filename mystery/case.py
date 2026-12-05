from __future__ import annotations

import json
import re
from copy import deepcopy
from pathlib import Path
from typing import Any


DATA_DIR = Path(__file__).with_name("data")
MAX_QUESTION_LENGTH = 200
MAX_QUESTIONS = 12
_PUBLIC_CASE = json.loads((DATA_DIR / "case.json").read_text(encoding="utf-8"))


def public_case() -> dict[str, Any]:
    """Return a fresh public-case object; this module never loads the solution here."""
    return deepcopy(_PUBLIC_CASE)


def player_case() -> dict[str, Any]:
    return {
        "title": _PUBLIC_CASE["title"],
        "suspects": [{key: suspect[key] for key in ("id", "name", "role", "alibi")}
                     for suspect in _PUBLIC_CASE["suspects"]],
        "rooms": [{key: room[key] for key in ("id", "name")} for room in _PUBLIC_CASE["rooms"]],
        "weapons": [{key: weapon[key] for key in ("id", "name")} for weapon in _PUBLIC_CASE["weapons"]],
    }


def discovered_clues(clue_ids: list[str]) -> list[dict[str, str]]:
    wanted = set(clue_ids)
    clues = [clue for room in _PUBLIC_CASE["rooms"] for clue in room["clues"]]
    clues.extend(_PUBLIC_CASE.get("archived_clues", []))
    return [dict(clue) for clue in clues if clue["id"] in wanted]


def clue_texts(clue_ids: list[str]) -> list[str]:
    return [clue["text"] for clue in discovered_clues(clue_ids)]


def _identity_aliases() -> dict[str, str]:
    aliases = {}
    for group, label in (("suspects", "Suspect"), ("weapons", "Weapon")):
        for index, item in enumerate(_PUBLIC_CASE[group], 1):
            alias = f"{label} {index}"
            aliases[item["id"].casefold()] = alias
            aliases[" ".join(item["name"].casefold().split())] = alias
    return aliases


_ALIASES = _identity_aliases()
_IDENTITY = re.compile(
    r"(?<!\w)(?:" + "|".join(
        r"\s+".join(map(re.escape, name.split())) for name in sorted(_ALIASES, key=len, reverse=True)
    ) + r")(?!\w)", re.IGNORECASE,
)


def redact_case_identities(text: str) -> str:
    return _IDENTITY.sub(
        lambda match: _ALIASES.get(" ".join(match[0].casefold().split()), "Case identity"), text
    )


def judge(suspect_id: str, weapon_id: str) -> bool:
    """The sole runtime reader of solution.json. Model output is never consulted."""
    solution_path = DATA_DIR / "solution.json"
    solution = json.loads(solution_path.read_text(encoding="utf-8"))
    return suspect_id == solution["killer"] and weapon_id == solution["weapon"]
