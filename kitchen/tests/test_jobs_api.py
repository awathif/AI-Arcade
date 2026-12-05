import threading
import time

import pytest
from fastapi.testclient import TestClient

import main
from flow import CookingFlow
from jobs import JobBusy, JobManager
from models import Recipe


HEADERS = {"x-internal-secret": "test-internal-secret", "x-player-id": "player-one"}


def _wait_for_terminal(client, job_id, headers=HEADERS):
    for _ in range(100):
        response = client.get(f"/orders/{job_id}", headers=headers)
        assert response.status_code == 200
        data = response.json()
        if data["status"] in {"completed", "failed"}:
            return data
        time.sleep(0.01)
    raise AssertionError("job did not finish")


def test_gateway_headers_are_required_and_player_cannot_read_another_job(monkeypatch):
    monkeypatch.setenv("INTERNAL_SECRET", "test-internal-secret")
    monkeypatch.setattr(main, "manager", JobManager())
    client = TestClient(main.app)
    assert client.post("/orders", json={"ingredients": ["tomato"]}).status_code == 403
    created = client.post("/orders", json={"ingredients": ["tomato"]}, headers=HEADERS)
    assert created.status_code == 202
    job_id = created.json()["job_id"]
    other = {"x-internal-secret": "test-internal-secret", "x-player-id": "player-two"}
    assert client.get(f"/orders/{job_id}", headers=other).status_code == 404


def test_order_api_runs_background_fake_job_and_never_accepts_browser_score(monkeypatch):
    monkeypatch.setenv("INTERNAL_SECRET", "test-internal-secret")
    monkeypatch.setenv("LLM_PROVIDER", "fake")
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.setattr(main, "manager", JobManager())
    client = TestClient(main.app)
    response = client.post("/orders", json={"ingredients": ["tomato", "bread"], "score": 10}, headers=HEADERS)
    assert response.status_code == 422
    created = client.post("/orders", json={"ingredients": ["tomato", "bread"], "allergies": []}, headers=HEADERS)
    assert created.status_code == 202
    result = _wait_for_terminal(client, created.json()["job_id"])
    assert result["status"] == "completed"
    assert result["result"]["status"] == "served"
    assert result["result"]["score"] == 8
    assert "LLM_API_KEY" not in repr(result)


def test_only_one_job_per_player_can_run_at_a_time():
    entered = threading.Event()
    release = threading.Event()

    def blocked_runner(ingredients, allergies, servings, progress):
        entered.set()
        release.wait(timeout=3)
        return {"status": "served", "served": {"title": "done"}, "score": 8, "redos": 0, "reason": "passed"}

    manager = JobManager(runner=blocked_runner)
    job_id = manager.submit("player-one", ["tomato"], [], 2)
    assert entered.wait(timeout=1)
    with pytest.raises(JobBusy):
        manager.submit("player-one", ["bread"], [], 2)
    release.set()
    for _ in range(100):
        status = manager.get(job_id, "player-one")
        if status["status"] == "completed":
            break
        time.sleep(0.01)
    assert manager.get(job_id, "player-one")["status"] == "completed"
    manager.submit("player-one", ["bread"], [], 2)


def test_order_progress_refusal_and_duplicate_job_status(monkeypatch):
    monkeypatch.setenv("INTERNAL_SECRET", "test-internal-secret")
    monkeypatch.setenv("LLM_PROVIDER", "fake")
    release = threading.Event()

    def paused_order(ingredients, allergies, servings, progress):
        try:
            progress("inspecting_pantry")
            release.wait(timeout=3)
            return CookingFlow(progress=progress).run(ingredients, allergies, servings)
        finally:
            release.set()

    monkeypatch.setattr(main, "manager", JobManager(runner=paused_order))
    client = TestClient(main.app)
    body = {"ingredients": ["mustard"], "allergies": ["dijon"]}
    first = client.post("/orders", headers=HEADERS, json=body)
    assert first.status_code == 202
    job_id = first.json()["job_id"]
    try:
        assert client.post("/orders", headers=HEADERS, json=body).status_code == 409
        assert client.get(f"/orders/{job_id}/progress", headers=HEADERS).status_code == 200
    finally:
        release.set()
    completed = _wait_for_terminal(client, job_id)
    assert completed["result"]["reason"] == "allergy_conflict"
    assert completed["result"]["served"] is None
