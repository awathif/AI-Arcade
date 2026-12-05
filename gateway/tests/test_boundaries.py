import asyncio
from types import SimpleNamespace

import httpx
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from gateway.main import app, Base, engine
from gateway.db import SessionLocal, User
from gateway.accounts import password_hasher
from gateway.results import record_result, board


def create_player(db, email, username, game_id):
    user = User(email=email, username=username, game_id=game_id,
                password_hash=password_hasher.hash("SomeLongPassword#234"), role="player", token_version=0)
    db.add(user); db.commit(); db.refresh(user)
    return user


def test_result_is_idempotent_and_boards_are_game_specific():
    Base.metadata.drop_all(engine); Base.metadata.create_all(engine)
    db=SessionLocal()
    try:
        player=create_player(db,"player@example.org","player_one","AA-AAAA0001")
        assert record_result(db,player.id,"mystery","m-1","win",1,4)
        assert not record_result(db,player.id,"mystery","m-1","win",1,4)
        assert record_result(db,player.id,"quiz","q-1","finished",30,5)
        mystery=board(db,"mystery",player.id)
        quiz=board(db,"quiz",player.id)
        assert mystery["entries"][0]["score"] == 1
        assert quiz["entries"][0]["score"] == 30
        assert mystery["my_rank"]["game_id"] == player.game_id
        assert "email" not in str(mystery).lower()
    finally: db.close()


def test_page_cannot_post_a_score_or_read_a_board_signed_out():
    Base.metadata.drop_all(engine); Base.metadata.create_all(engine)
    client=TestClient(app)
    assert client.post("/api/results",json={"game":"quiz","points":9999}).status_code == 404
    assert client.get("/api/leaderboard/quiz").status_code == 401


def test_health_does_not_disclose_internal_service_addresses():
    client=TestClient(app)
    body=client.get("/api/health").text
    assert "127.0.0.1:830" not in body
    assert "internal-secret" not in body.lower()


def test_player_response_never_contains_email_or_password_hash():
    Base.metadata.drop_all(engine); Base.metadata.create_all(engine)
    client=TestClient(app)
    response=client.post("/api/auth/register",json={"email":"private@example.org","username":"safe_player","password":"SomeLongPassword#234","password_again":"SomeLongPassword#234"})
    assert response.status_code == 201
    assert "private@example.org" not in response.text
    assert "$argon2" not in response.text
    assert "password_hash" not in response.text


def test_finished_mystery_state_updates_board_once():
    from gateway.main import _capture_result
    from gateway.db import Result
    from sqlalchemy import select

    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        player = create_player(db, "mansion@example.org", "mansion_player", "AA-MANSION1")
        payload = {"id": "finished-case", "state": {"status": "won", "question_count": 4}}
        _capture_result(db, player, "mystery", payload)
        _capture_result(db, player, "mystery", payload)
        saved = db.scalars(select(Result).where(Result.game_ref == "finished-case")).all()
        assert [(item.outcome, item.effort) for item in saved] == [("win", 4)]
        assert board(db, "mystery", player.id)["my_rank"]["score"] == 1


def test_kitchen_board_records_a_served_job_only_once_and_skips_refused_dishes():
    from gateway.main import _capture_result

    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        player = create_player(db, "chef@example.org", "chef_test", "AA-CHEF0001")
        refused = create_player(db, "other-chef@example.org", "other_chef", "AA-CHEF0002")
        payload = {"job_id": "job-one", "status": "completed",
                   "result": {"status": "served", "score": 8, "redos": 1}}
        _capture_result(db, player, "kitchen", payload)
        _capture_result(db, player, "kitchen", payload)
        _capture_result(db, refused, "kitchen", {"job_id": "job-two", "status": "completed",
                                               "result": {"status": "refused", "score": None, "redos": 2}})
        entries = board(db, "kitchen", player.id)["entries"]
        assert [(row["username"], row["score"]) for row in entries] == [("chef_test", 8)]


def test_gateway_rejects_unlisted_methods_before_forwarding(monkeypatch):
    from gateway import proxy

    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    client = TestClient(app)
    credentials = {"email": "method@example.org", "password": "SomeLongPassword#234"}
    assert client.post("/api/auth/register", json={
        **credentials, "username": "method_player", "password_again": credentials["password"],
    }).status_code == 201
    assert client.post("/api/auth/login", json=credentials).status_code == 200

    async def unexpected_forward(*args, **kwargs):
        raise AssertionError("A private route or unsupported method reached the upstream")

    monkeypatch.setattr(proxy, "forward", unexpected_forward)
    for method, path in [("GET", "quiz/games"), ("PUT", "quiz/games"),
                         ("GET", "mystery/games/case1/actions/accuse"),
                         ("POST", "kitchen/orders/order1/status"),
                         ("GET", "quiz/internal/results")]:
        result = client.request(method, "/api/games/" + path)
        assert result.status_code == 404
        assert result.json()["code"] == 404


def test_deleted_player_disappears_from_a_cached_board():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    owner, reader = TestClient(app), TestClient(app)
    password = "SomeLongPassword#234"
    for client, username in [(owner, "board_owner"), (reader, "board_reader")]:
        credentials = {"email": f"{username}@example.org", "password": password}
        assert client.post("/api/auth/register", json={
            **credentials, "username": username, "password_again": password,
        }).status_code == 201
        assert client.post("/api/auth/login", json=credentials).status_code == 200

    with SessionLocal() as db:
        from sqlalchemy import select

        player_id = db.scalar(select(User.id).where(User.username == "board_owner"))
        assert record_result(db, player_id, "quiz", "delete-board-entry", "finished", 50, 5)
    board_url = "/api/leaderboard/quiz"
    assert reader.get(board_url).json()["entries"][0]["username"] == "board_owner"
    assert owner.request("DELETE", "/api/auth/account", json={"password": password}).status_code == 200
    assert reader.get(board_url).json()["entries"] == []


def test_proxy_timeout_and_validation_errors_hide_upstream_details(monkeypatch):
    from gateway import proxy

    player = SimpleNamespace(id=17)
    real_client = httpx.AsyncClient

    async def slow_game(request):
        assert request.headers["x-player-id"] == str(player.id)
        assert request.extensions["timeout"]["read"] == 2
        raise httpx.ReadTimeout("private upstream address", request=request)

    async def invalid_action(request):
        return httpx.Response(422, json={
            "detail": [{"loc": ["body"], "msg": "Invalid", "input": "private input fixture"}],
        })

    monkeypatch.setattr(proxy, "TIMEOUT_SECONDS", 2)
    for handler, status, message in (
        (slow_game, 504, "The game is taking too long. Please try again."),
        (invalid_action, 422, "The game rejected that action."),
    ):
        monkeypatch.setattr(proxy.httpx, "AsyncClient", lambda **options: real_client(
            transport=httpx.MockTransport(handler), **options
        ))
        with pytest.raises(HTTPException) as error:
            asyncio.run(proxy.forward("quiz", "games", "POST", player, {}, "test-request"))
        assert (error.value.status_code, error.value.detail) == (status, message)
