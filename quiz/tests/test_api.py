import pytest
from fastapi.testclient import TestClient

from main import GAMES, app
from shared.fake_model import fake_reply
from shared.recorder import CALLS


client = TestClient(app)
HEADERS = {"x-internal-secret": "local-development-secret", "x-player-id": "player-api"}


@pytest.fixture(autouse=True)
def configured_secret(monkeypatch):
    monkeypatch.setenv("INTERNAL_SECRET", HEADERS["x-internal-secret"])
    monkeypatch.setenv("LLM_PROVIDER", "fake")


def test_gateway_secret_is_required():
    response = client.post("/games", json={"topic": "space"})

    assert response.status_code == 403


def test_api_roundtrip_never_returns_answer_key():
    created = client.post("/games", headers=HEADERS, json={"topic": "space"})

    assert created.status_code == 201
    game_id = created.json()["id"]
    view = client.get(f"/games/{game_id}", headers=HEADERS)
    assert view.status_code == 200
    assert "answer_key" not in view.text.lower()
    assert '"correct"' not in view.text.lower()
    assert view.json()["rounds_total"] == 5

    question = view.json()["round"]
    practice = fake_reply("quiz")
    chosen = question["options"].index(practice["options"][practice["correct"]])
    answered = client.post(
        f"/games/{game_id}/answer", headers=HEADERS,
        json={"choice": chosen, "round_number": question["number"]}
    )
    assert answered.status_code == 200


def test_stale_api_answer_is_not_applied_to_following_round():
    created = client.post("/games", headers=HEADERS, json={"topic": "oceans"})
    game_id = created.json()["id"]
    old_round = created.json()["round"]["number"]
    advanced = client.post(f"/games/{game_id}/finish-round", headers=HEADERS)
    assert advanced.json()["round"]["number"] == old_round + 1

    late = client.post(
        f"/games/{game_id}/answer",
        headers=HEADERS,
        json={"choice": 0, "round_number": old_round},
    )

    assert late.status_code == 400
    assert "round is no longer active" in late.json()["detail"]


def test_practice_mode_creates_game_without_api_key(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "")
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)

    before = len(CALLS.rows)
    response = client.post("/games", headers=HEADERS, json={"topic": "oceans"})

    assert response.status_code == 201
    assert response.json()["round"]["options"]
    call = CALLS.rows[before]
    assert (call["game"], call["step"], call["input_tokens"], call["outcome"]) == (
        "quiz", "question_writer", 0, "ok"
    )


def test_full_practice_game_scores_only_once_per_round():
    state = client.post("/games", headers=HEADERS, json={"topic": "science"}).json()
    url = f"/games/{state['id']}"
    questions = set()

    for index in range(5):
        current = state["round"]
        assert current["number"] == index + 1
        assert 0 < current["remaining_ms"] <= 32_000
        assert set(current) == {
            "number", "question", "options", "answer_seconds", "grace_seconds",
            "answered_players", "remaining_ms",
        }
        questions.add(current["question"])
        practice = fake_reply("quiz", round_index=index)
        answer = practice["options"][practice["correct"]]
        body = {"round_number": index + 1, "choice": current["options"].index(answer)}
        accepted = client.post(url + "/answer", headers=HEADERS, json=body)
        assert accepted.json()["player_answered"] is True
        assert accepted.json()["player_score"] == index * 10
        assert client.post(url + "/answer", headers=HEADERS, json=body).status_code == 400

        finish = {"round_number": index + 1}
        result = client.post(url + "/finish-round", headers=HEADERS, json=finish)
        assert result.status_code == 200
        state = result.json()
        assert state["player_score"] == (index + 1) * 10
        assert len(state["last_panel"]) == 5
        replay = client.post(url + "/finish-round", headers=HEADERS, json=finish)
        if state["status"] == "active":
            assert replay.status_code == 400
        else:
            assert replay.json() == state

    assert len(questions) == 5
    assert state["status"] == "finished"
    assert state["round"] is None
    assert state["rounds_completed"] == 5


def test_refresh_preserves_server_time_and_expired_answer_scores_zero():
    state = client.post("/games", headers=HEADERS, json={"topic": "science"}).json()
    url = f"/games/{state['id']}"
    game = GAMES[state["id"]]
    asked_at = game._asked_at
    game._clock = lambda: asked_at + 31
    assert client.get(url, headers=HEADERS).json()["round"]["remaining_ms"] == 1000

    game._clock = lambda: asked_at + 33
    assert client.get(url, headers=HEADERS).json()["round"]["remaining_ms"] == 0
    rejected = client.post(url + "/answer", headers=HEADERS, json={"round_number": 1, "choice": 0})
    assert rejected.status_code == 400
    assert "time limit" in rejected.json()["detail"]
    advanced = client.post(url + "/finish-round", headers=HEADERS, json={"round_number": 1})
    assert advanced.json()["player_score"] == 0
    assert advanced.json()["round"]["remaining_ms"] == 32_000


def test_practice_rounds_are_traced_and_model_budget_stops_before_next_question(monkeypatch):
    from harness import guard

    state = client.post("/games", headers=HEADERS, json={"topic": "science"}).json()
    game_id = state["id"]
    trace = [row for row in CALLS.rows if row.get("game_ref") == game_id]
    assert [(row["step"], row["round"], row["input_tokens"]) for row in trace] == [
        ("question_writer", 1, 0)
    ]
    monkeypatch.setattr(guard, "MAX_TOKENS_PER_GAME", 1)
    GAMES[game_id]._model_budget.add_tokens(1)
    settled = client.post(f"/games/{game_id}/finish-round", headers=HEADERS, json={"round_number": 1})
    assert settled.status_code == 200
    result = settled.json()
    assert result["status"] == "finished" and result["rounds_completed"] == 1
    assert result["player_score"] == 0 and result["round"] is None
