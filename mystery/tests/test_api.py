from __future__ import annotations

import json

from fastapi.testclient import TestClient

from mystery.case import public_case
from mystery.games import GameService
from mystery.main import create_app
from mystery.llm import FAKE_REPLY


HEADERS = {"X-Internal-Secret": "unit-secret", "X-Player-ID": "player-1"}


def test_service_requires_gateway_secret_and_player_identity(tmp_path):
    service = GameService(tmp_path / "api.sqlite3", provider="fake")
    client = TestClient(create_app(service=service, internal_secret="unit-secret"))
    try:
        assert client.post("/games", json={}).status_code == 403
        assert client.post("/games", headers={"X-Internal-Secret": "wrong"}, json={}).status_code == 403
        assert client.post("/games", headers={"X-Internal-Secret": "unit-secret"}, json={}).status_code == 403
        created = client.post("/games", headers=HEADERS, json={})
        assert created.status_code == 201
        assert created.headers["cache-control"] == "no-store"
        assert created.json()["state"]["status"] == "active"
    finally:
        service.close()


def test_owner_header_is_checked_and_stream_endpoint_emits_reply_chunks(tmp_path):
    service = GameService(tmp_path / "api.sqlite3", provider="fake")
    client = TestClient(create_app(service=service, internal_secret="unit-secret"))
    try:
        created = client.post("/games", headers=HEADERS, json={})
        game_id = created.json()["id"]
        suspect = public_case()["suspects"][0]
        streamed = client.post(
            f"/games/{game_id}/actions/interrogate/stream",
            headers=HEADERS,
            json={"suspect_id": suspect["id"], "question": "Will you confess?"},
        )
        assert streamed.status_code == 200
        assert "text/event-stream" in streamed.headers["content-type"]
        chunks = [json.loads(line[6:])["token"] for line in streamed.text.splitlines()
                  if line.startswith('data: {"token"')]
        assert len(chunks) > 1
        assert "".join(chunks) == FAKE_REPLY
        assert "event: done" in streamed.text

        other_player = {"X-Internal-Secret": "unit-secret", "X-Player-ID": "player-2"}
        assert client.get(f"/games/{game_id}", headers=other_player).status_code == 404
        state = client.get(f"/games/{game_id}", headers=HEADERS).json()["state"]
        assert state["question_count"] == 1
        assert state["response"] == FAKE_REPLY
    finally:
        service.close()


def test_actions_use_server_rules_and_confirm_route(tmp_path):
    service = GameService(tmp_path / "api.sqlite3", provider="fake")
    client = TestClient(create_app(service=service, internal_secret="unit-secret"))
    try:
        game = client.post("/games", headers=HEADERS, json={}).json()
        game_id = game["id"]
        invalid = client.post(
            f"/games/{game_id}/actions/interrogate", headers=HEADERS,
            json={"suspect_id": "s1", "question": "x" * 201},
        )
        assert invalid.status_code == 422
        paused = client.post(
            f"/games/{game_id}/actions/accuse", headers=HEADERS,
            json={"suspect_id": "s1", "weapon_id": "w1"},
        )
        assert paused.status_code == 200
        assert paused.json()["confirmation_required"] is True
        resumed = client.post(
            f"/games/{game_id}/confirm", headers=HEADERS, json={"confirmed": False},
        )
        assert resumed.status_code == 200
        assert resumed.json()["confirmation_required"] is False
        assert resumed.json()["state"]["status"] == "active"
    finally:
        service.close()
