from __future__ import annotations

import threading
import uuid
from contextvars import copy_context
from datetime import datetime, timezone
from dataclasses import dataclass, field
from typing import Any, Callable

from harness.guard import GameBudget, budget_scope
from flow import CookingFlow
from shared.logs import bind_log_context, log_event
from shared.model_budget import ModelBudgetError, model_player

Runner = Callable[[object, object, int, Callable[[str], None]], dict[str, Any]]


def _default_runner(ingredients: object, allergies: object, servings: int, progress: Callable[[str], None]) -> dict[str, Any]:
    return CookingFlow(progress=progress).run(ingredients, allergies, servings)


class JobBusy(RuntimeError):
    """The player already has a queued or running cooking job."""


@dataclass
class _Job:
    job_id: str
    player_id: str
    status: str = "queued"
    progress: list[str] = field(default_factory=list)
    result: dict[str, Any] | None = None


class JobManager:
    """Single-process job registry; one active order is allowed per player."""

    def __init__(self, runner: Runner | None = None):
        self.runner = runner or _default_runner
        self._jobs: dict[str, _Job] = {}
        self._active_by_player: dict[str, str] = {}
        self._lock = threading.RLock()

    def submit(self, player_id: str, ingredients: object, allergies: object, servings: int) -> str:
        with self._lock:
            active_id = self._active_by_player.get(player_id)
            if active_id and self._jobs[active_id].status in {"queued", "running"}:
                raise JobBusy("A cooking job is already running for this player.")
            job_id = uuid.uuid4().hex
            job = _Job(job_id=job_id, player_id=player_id)
            self._jobs[job_id] = job
            self._active_by_player[player_id] = job_id
            context = copy_context()
            thread = threading.Thread(
                target=context.run,
                args=(self._execute, job_id, ingredients, allergies, servings),
                name=f"fridge-wars-{job_id[:8]}",
                daemon=True,
            )
            try:
                thread.start()
            except RuntimeError:
                del self._active_by_player[player_id]
                del self._jobs[job_id]
                raise
            return job_id

    def _set_progress(self, job_id: str, event: str) -> None:
        with self._lock:
            job = self._jobs.get(job_id)
            if job and (not job.progress or job.progress[-1] != event):
                job.progress.append(event)

    def _execute(self, job_id: str, ingredients: object, allergies: object, servings: int) -> None:
        bind_log_context(game_id=job_id)
        started = datetime.now(timezone.utc)
        with self._lock:
            job = self._jobs[job_id]
            job.status = "running"
        try:
            with model_player(job.player_id), budget_scope(GameBudget(game_ref=job_id)):
                result = self.runner(
                    ingredients, allergies, servings,
                    lambda event: self._set_progress(job_id, event),
                )
            safe_result = result if isinstance(result, dict) else {"status": "failed", "served": None, "score": None, "redos": 0, "reason": "model_failure"}
            status = "failed" if safe_result.get("status") == "failed" else "completed"
        except ModelBudgetError as exc:
            safe_result = {"status": "failed", "served": None, "score": None, "redos": 0,
                           "reason": "model_budget", "message": str(exc), "retry_after": exc.retry_after}
            status = "failed"
        except Exception:
            safe_result = {"status": "failed", "served": None, "score": None, "redos": 0, "reason": "model_failure"}
            status = "failed"
        with self._lock:
            job = self._jobs[job_id]
            job.result = safe_result
            job.status = status
            if self._active_by_player.get(job.player_id) == job_id:
                del self._active_by_player[job.player_id]
        reason = safe_result.get("reason")
        safety = reason in {"allergy_conflict", "unsafe_recipe_content", "unapproved_ingredient"}
        event = "safety_refused" if safety else "job_failed" if status == "failed" else "job_completed"
        known_failure = safety or reason in {"model_failure", "model_budget", "no_usable_ingredients"}
        ended = datetime.now(timezone.utc)
        fields = dict(step="cook", outcome="rejected" if safety else status,
                      reason=reason if known_failure else None,
                      redos=safe_result.get("redos"), latency_ms=round((ended - started).total_seconds() * 1000, 3))
        log_event("WARNING" if status == "failed" or safety else "INFO", event, service="kitchen", **fields)

    def get(self, job_id: str, player_id: str) -> dict[str, Any] | None:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None or job.player_id != player_id:
                return None
            return {
                "job_id": job.job_id,
                "status": job.status,
                "progress": list(job.progress),
                "result": job.result,
            }
