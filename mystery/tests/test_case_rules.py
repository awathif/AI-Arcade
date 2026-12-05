from __future__ import annotations

import json
from pathlib import Path

import pytest

from mystery.case import MAX_QUESTION_LENGTH, clue_texts, judge, player_case, public_case
from mystery.input_rules import clean_question, MAX_QUESTIONS, InputRejected


DATA = Path(__file__).parents[1] / "data"


def test_public_case_contains_suspects_rooms_and_clues_only():
    case = public_case()
    assert len(case["suspects"]) == 5
    assert len(case["rooms"]) == 4
    assert sum(len(room["clues"]) for room in case["rooms"]) == 6
    view = player_case()
    assert all("knows" not in suspect and "hides" not in suspect for suspect in view["suspects"])
    assert all("clues" not in room for room in view["rooms"])
    assert "archived_clues" not in view
    assert all("killer" not in suspect and "weapon" not in suspect for suspect in case["suspects"])


def test_clue_lookup_returns_only_matching_public_clues():
    case = public_case()
    clue = case["rooms"][0]["clues"][0]
    assert clue_texts([clue["id"]]) == [clue["text"]]
    assert clue_texts(["not-a-real-clue"]) == []


def test_judge_reads_separate_solution_and_requires_both_ids():
    solution = json.loads((DATA / "solution.json").read_text(encoding="utf-8"))
    assert judge(solution["killer"], solution["weapon"]) is True
    assert judge("not-a-suspect", solution["weapon"]) is False
    assert judge(solution["killer"], "not-a-weapon") is False


def test_question_cleaning_rejects_control_characters_empty_and_oversize():
    assert clean_question("  Where were you?  ") == "Where were you?"
    with pytest.raises(InputRejected):
        clean_question("   ")
    with pytest.raises(InputRejected):
        clean_question("x" * (MAX_QUESTION_LENGTH + 1))
    with pytest.raises(InputRejected):
        clean_question("Who\x00 did it?")
    assert 1 <= MAX_QUESTIONS <= 20
