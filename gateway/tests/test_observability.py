import json

import httpx
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from gateway import config, proxy
from gateway.db import Base, engine
from gateway.main import app
from shared.game_auth import from_gateway
from shared.logs import bind_log_context, observe_request
from shared.recorder import CALLS


def test_request_and_model_spans_correlate_without_credentials(monkeypatch, tmp_path):
    monkeypatch.setenv("ARCADE_TRACE_DIR", str(tmp_path))
    marker = "trace-fixture-credential-9264"
    monkeypatch.setenv("LLM_API_KEY", marker)
    monkeypatch.setenv("PRICE_INPUT_PER_M", "1")
    monkeypatch.setenv("PRICE_OUTPUT_PER_M", "2")
    Base.metadata.create_all(engine)
    upstream = FastAPI()

    @upstream.middleware("http")
    async def log_game(request: Request, call_next):
        return await observe_request(request, call_next, "quiz")

    @upstream.post("/games")
    async def model_action(request: Request):
        from_gateway(request)
        body = await request.json()
        assert body["topic"] == marker
        game_id = "a" * 32
        bind_log_context(game_id=game_id)
        with CALLS.track("quiz", "question_writer", "test-model") as metrics:
            metrics.update(input_tokens=100, output_tokens=50)
        return {"id": game_id}

    async_client = httpx.AsyncClient
    monkeypatch.setattr(proxy.httpx, "AsyncClient", lambda **kwargs: async_client(
        transport=httpx.ASGITransport(app=upstream), **kwargs
    ))

    user = {"email": "trace-evidence@example.org", "password": "Trace-Fixture-Signin-743"}
    with TestClient(app) as browser:
        register = browser.post("/api/auth/register", json={
            **user, "username": "trace_evidence", "password_again": user["password"],
        })
        assert register.status_code == 201
        assert browser.post("/api/auth/login", json=user).status_code == 200
        result = browser.post("/api/games/quiz/games", json={"topic": marker})
        assert result.status_code < 300
        assert browser.get("/api/games/quiz/unavailable").status_code == 404

    files = list(tmp_path.glob("*-trace-*.jsonl"))
    evidence = "\n".join(path.read_text(encoding="utf-8") for path in files)
    for private in (marker, config.INTERNAL_SECRET, config.JWT_SECRET, user["password"], user["email"]):
        assert private not in evidence
    rows = [json.loads(line) for line in evidence.splitlines() if line]
    assert any(row["event"] == "input_rejected" for row in rows)
    spans = [row for row in rows if row["request_id"] == result.headers["x-request-id"]]
    gateway = next(row for row in spans if row["service"] == "gateway")
    quiz = next(row for row in spans if row["service"] == "quiz" and row["event"] == "request_completed")
    model = next(row for row in spans if row["event"] == "model_call")
    assert quiz["parent_span_id"] == gateway["span_id"]
    assert model["parent_span_id"] == quiz["span_id"]
    assert model["game_id"] == "a" * 32
    assert model["player_id"].startswith("AA-")
    assert model["input_tokens"] == 100 and model["output_tokens"] == 50
    assert model["cost_usd"] == 0.0002
