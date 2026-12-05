"""Record individual CrewAI calls, including calls repeated by the framework."""

from datetime import datetime, timezone
from time import perf_counter
from functools import wraps
from threading import Lock

from crewai.events.event_bus import crewai_event_bus
from crewai.events.types.llm_events import (
    LLMCallCompletedEvent,
    LLMCallFailedEvent,
    LLMCallStartedEvent,
)

from harness.guard import current_budget
from shared import report_trace
from shared.model_budget import add_model_tokens, check_model_budget, current_model_player
from shared.recorder import CALLS


_pending = {}
_lock = Lock()


@crewai_event_bus.on(LLMCallStartedEvent)
@crewai_event_bus.on(LLMCallCompletedEvent)
@crewai_event_bus.on(LLMCallFailedEvent)
def record_model_event(_, event):
    if report_trace.enabled():
        return  # Benchmarks record synchronously in the metered call wrapper below.
    # CrewAI can dispatch these handlers on different workers.
    with _lock:
        previous = _pending.pop(event.call_id, None)
        if previous is None:
            _pending[event.call_id] = event
            return
    if isinstance(previous, LLMCallStartedEvent):
        start, end = previous, event
    else:
        start, end = event, previous
    usage = getattr(end, "usage", None) or {}
    CALLS.record(
        "kitchen", None, (start.agent_role or end.agent_role or "crew").lower().replace(" ", "_"),
        usage.get("prompt_tokens", usage.get("input_tokens")),
        usage.get("completion_tokens", usage.get("output_tokens")),
        end.model or start.model or "unknown",
        (end.timestamp - start.timestamp).total_seconds(),
        outcome="error" if isinstance(end, LLMCallFailedEvent) else "ok",
        started_at=start.timestamp, ended_at=end.timestamp,
    )


def meter_crewai_calls(llm, role):
    """The Kitchen uses synchronous Crew.kickoff calls on separate LLM instances."""
    call = llm.call
    budget = current_budget()
    player_at_creation = current_model_player()

    @wraps(call)
    def metered_call(*args, **kwargs):
        player = current_model_player() or player_at_creation
        started_at = datetime.now(timezone.utc)
        if player:
            check_model_budget(player, at=started_at)
        report_trace.before_call()
        if budget is not None:
            budget.take()
        before = llm.get_token_usage_summary()
        started = perf_counter()
        outcome = "ok"
        try:
            return call(*args, **kwargs)
        except Exception:
            outcome = "error"
            raise
        finally:
            after = llm.get_token_usage_summary()
            used = after.total_tokens - before.total_tokens
            if report_trace.enabled():
                prompt = getattr(after, "prompt_tokens", 0) - getattr(before, "prompt_tokens", 0)
                completion = getattr(after, "completion_tokens", 0) - getattr(before, "completion_tokens", 0)
                has_usage = used > 0 and prompt + completion > 0
                CALLS.record(
                    "kitchen", None, role.lower().replace(" ", "_"),
                    prompt if has_usage else None, completion if has_usage else None,
                    llm.model, perf_counter() - started, outcome=outcome, retries=report_trace.retry_number(),
                    started_at=started_at,
                )
            if budget is not None:
                budget.add_tokens(used)
            if player:
                add_model_tokens(player, used, at=started_at)

    # CrewAI's Pydantic model does not expose call as an assignable model field.
    object.__setattr__(llm, "call", metered_call)
    return llm
