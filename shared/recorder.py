from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from threading import Lock
from time import perf_counter

from harness.guard import current_budget, current_round
from shared import report_trace
from shared.logs import log_model_call
from shared.model_budget import add_model_tokens, check_model_budget, current_model_player


class CallRecorder:
    def __init__(self):
        self.rows: list[dict] = []
        self._lock = Lock()

    def record(self, game: str, run: int | None, step: str, input_tokens: int | None,
               output_tokens: int | None, model: str, latency_s: float,
               outcome: str = "ok", retries: int = 0, *,
               started_at: datetime | None = None, ended_at: datetime | None = None,
               prompt_chars: int | None = None) -> dict:
        ended_at = ended_at or datetime.now(timezone.utc)
        started_at = started_at or ended_at - timedelta(seconds=latency_s)
        row = {
            "game": game, "run": run, "step": step,
            "started_at": started_at.isoformat(),
            "ended_at": ended_at.isoformat(),
            "latency_s": latency_s, "input_tokens": input_tokens,
            "output_tokens": output_tokens, "model": model,
            "outcome": outcome, "retries": retries,
        }
        if prompt_chars is not None:
            row["prompt_chars"] = prompt_chars
        budget = current_budget()
        if budget is not None and budget.game_ref:
            row["game_ref"] = budget.game_ref
        round_number = current_round()
        if round_number is not None:
            row["round"] = round_number
        with self._lock:
            self.rows.append(row)
            report_trace.append(row)
        log_model_call(row)
        return row

    @contextmanager
    def track(self, game: str, step: str, model: str, *, is_practice: bool = False,
              player_id: str | None = None):
        started_at = datetime.now(timezone.utc)
        player = None if is_practice else player_id or current_model_player()
        if player:
            check_model_budget(player, at=started_at)
        report_trace.before_call()
        budget = current_budget()
        if budget is not None:
            budget.take()
        started = perf_counter()
        empty_count = 0 if is_practice else None
        details = {"input_tokens": empty_count, "output_tokens": empty_count, "outcome": "ok",
                   "retries": report_trace.retry_number()}
        try:
            yield details
        except GeneratorExit:
            details["outcome"] = "cancelled"
            raise
        except BaseException as exc:
            details["outcome"] = "timeout" if "timeout" in type(exc).__name__.lower() else "error"
            raise
        finally:
            self.record(game, None, step, model=model, latency_s=perf_counter() - started,
                        started_at=started_at, ended_at=datetime.now(timezone.utc), **details)
            tokens = (details["input_tokens"] or 0) + (details["output_tokens"] or 0)
            if budget is not None:
                budget.add_tokens(tokens)
            if player:
                add_model_tokens(player, tokens, at=started_at)


CALLS = CallRecorder()


def record(game: str, step: str, started: float, input_tokens: int | None,
           output_tokens: int | None, model: str, outcome: str = "ok", retries: int = 0) -> dict:
    """Record a completed call whose start was captured with time.time()."""
    started_at = datetime.fromtimestamp(started, timezone.utc)
    ended_at = datetime.now(timezone.utc)
    return CALLS.record(
        game, None, step, input_tokens, output_tokens, model,
        (ended_at - started_at).total_seconds(), outcome, retries,
        started_at=started_at, ended_at=ended_at,
    )
