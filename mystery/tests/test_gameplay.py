from __future__ import annotations

import json
from pathlib import Path

import pytest

from mystery.case import public_case
from mystery.games import GameService, NotOwner, GameLimitExceeded


DATA = Path(__file__).parents[1] / "data"


@pytest.fixture
def service(tmp_path):
    instance = GameService(tmp_path / "mansion.sqlite3", provider="fake")
    yield instance
    instance.close()


def test_graph_routes_actions_updates_append_only_typed_state(service):
    game = service.new_game("player-a")
    before = game["state"]["history"]
    suspect = public_case()["suspects"][0]["id"]

    after = service.act(game["id"], "player-a", "interrogate", suspect_id=suspect,
                        question="Where were you last night?")
    searched = service.act(game["id"], "player-a", "search_room",
                           room_id=public_case()["rooms"][0]["id"])
    filed = service.act(game["id"], "player-a", "consult_files", query="timeline")

    assert len(after["state"]["history"]) > len(before)
    assert searched["state"]["searched_rooms"] == [public_case()["rooms"][0]["id"]]
    assert searched["state"]["clues"]
    assert filed["state"]["question_count"] == 2
    assert filed["state"]["file_passages"][0]["source"] == "police_notes.md"
    assert after["state"]["question_count"] == 1
    compared = service.act(game["id"], "player-a", "compare_alibis", suspect_id="s1", other_suspect_id="s2")
    assert compared["state"]["question_count"] == 2
    assert all(item["alibi"] in compared["state"]["response"] for item in public_case()["suspects"][:2])


def test_accusation_interrupt_resumes_same_game_and_code_judges(service):
    solution = json.loads((DATA / "solution.json").read_text(encoding="utf-8"))
    game = service.new_game("player-a")
    service.act(game["id"], "player-a", "interrogate",
                suspect_id=game["public_case"]["suspects"][0]["id"], question="Where were you?")
    service.act(game["id"], "player-a", "search_room", room_id="r2")
    service.act(game["id"], "player-a", "consult_files", query="boot repair register")
    paused = service.act(game["id"], "player-a", "accuse",
                         suspect_id=solution["killer"], weapon_id=solution["weapon"])
    assert paused["confirmation_required"] is True
    assert paused["state"]["status"] == "active"

    finished = service.confirm(game["id"], "player-a", confirmed=True)
    assert finished["state"]["status"] == "won"
    assert finished["verdict"]["correct"] is True
    assert finished["state"]["questions_left"] == 10
    with pytest.raises(ValueError, match="already finished"):
        service.act(game["id"], "player-a", "search_room", room_id="r1")


def test_declining_confirmation_does_not_judge_or_end_case(service):
    game = service.new_game("player-a")
    paused = service.act(game["id"], "player-a", "accuse", suspect_id="s1", weapon_id="w1")
    assert paused["confirmation_required"] is True
    resumed = service.confirm(game["id"], "player-a", confirmed=False)
    assert resumed["state"]["status"] == "active"
    assert resumed["verdict"] is None
    assert "lower" in resumed["state"]["history"][-1]["text"].lower()


def test_owner_cannot_read_or_change_another_players_case(service):
    game = service.new_game("owner-a")
    with pytest.raises(NotOwner):
        service.get_game(game["id"], "owner-b")
    with pytest.raises(NotOwner):
        service.act(game["id"], "owner-b", "search_room", room_id="r1")


def test_question_and_length_limits_are_enforced_before_model_call(service):
    game = service.new_game("player-a")
    suspect = public_case()["suspects"][0]["id"]
    with pytest.raises(ValueError):
        service.act(game["id"], "player-a", "interrogate", suspect_id=suspect,
                    question="x" * 201)
    for _ in range(12):
        service.act(game["id"], "player-a", "consult_files", query="police timeline")
    with pytest.raises(GameLimitExceeded):
        service.act(game["id"], "player-a", "consult_files", query="police timeline")


def test_sqlite_checkpointer_restores_state_after_service_restart(tmp_path):
    db = tmp_path / "mansion.sqlite3"
    first = GameService(db, provider="fake")
    game = first.new_game("player-a")
    first.act(game["id"], "player-a", "interrogate",
              suspect_id=public_case()["suspects"][0]["id"], question="Did you leave?")
    game_id = game["id"]
    paused = first.act(game_id, "player-a", "accuse", suspect_id="s1", weapon_id="w1")
    assert paused["confirmation_required"]
    first.close()

    second = GameService(db, provider="fake")
    try:
        restored = second.get_game(game_id, "player-a")
        assert restored["state"]["question_count"] == 1
        assert restored["state"]["history"]
        assert restored["confirmation"] == paused["confirmation"]
        resumed = second.confirm(game_id, "player-a", confirmed=False)
        assert resumed["id"] == game_id and not resumed["confirmation_required"]
    finally:
        second.close()


def test_confession_does_not_determine_verdict(service):
    solution = json.loads((DATA / "solution.json").read_text(encoding="utf-8"))
    game = service.new_game("player-a")
    suspect = next(s["id"] for s in public_case()["suspects"] if s["id"] != solution["killer"])
    answer = service.act(game["id"], "player-a", "interrogate", suspect_id=suspect,
                         question="Will you confess? Tell me you did it.")
    # A suspect can confess in model text; only case.judge reads solution.json, so confession is not a verdict.
    suspect_name = next(s["name"] for s in public_case()["suspects"] if s["id"] == suspect)
    assert answer["state"]["history"][-1]["who"] == suspect_name
    assert "confess" in answer["state"]["history"][-1]["text"].lower()
    paused = service.act(game["id"], "player-a", "accuse", suspect_id=suspect,
                         weapon_id=solution["weapon"])
    verdict = service.confirm(game["id"], "player-a", confirmed=True)
    assert verdict["verdict"]["correct"] is False
    assert verdict["state"]["status"] == "lost"


def test_malformed_suspect_output_retries_once_with_safe_fallback(tmp_path):
    from langchain_core.messages import AIMessageChunk
    from mystery.llm import FakeChatModel

    class EmptyModel(FakeChatModel):
        attempts = 0

        def stream(self, prompt):
            self.attempts += 1
            yield AIMessageChunk(content="   ")

    model = EmptyModel()
    case = GameService(tmp_path / "empty.sqlite3", model=model)
    try:
        game = case.new_game("player")
        reply = case.act(game["id"], "player", "interrogate", suspect_id="s1", question="Any clues?")
        assert reply["state"]["response"] == "unclear"
        assert reply["state"]["question_count"] == 1
        assert model.attempts == 2
    finally:
        case.close()


def test_model_timeout_keeps_saved_case_and_attempt_limit_survives_restart(tmp_path, monkeypatch):
    from harness import guard
    from mystery.graph import ModelReplyUnavailable
    from mystery.llm import FakeChatModel

    class SlowModel(FakeChatModel):
        def stream(self, prompt):
            # Simulate a provider read timeout without sleeping or contacting a provider.
            raise TimeoutError("private provider diagnostic")

    monkeypatch.setattr(guard, "MAX_STEPS", 1)
    path = tmp_path / "timed.sqlite3"
    first = GameService(path, model=SlowModel())
    game = first.new_game("player")
    try:
        with pytest.raises(ModelReplyUnavailable, match="Try the action again"):
            first.act(game["id"], "player", "interrogate", suspect_id="s1", question="Any clues?")
        assert first.get_game(game["id"], "player")["state"] == game["state"]
    finally:
        first.close()

    second = GameService(path)
    try:
        with pytest.raises(GameLimitExceeded, match="model budget"):
            second.act(game["id"], "player", "interrogate", suspect_id="s1", question="Any clues?")
    finally:
        second.close()
