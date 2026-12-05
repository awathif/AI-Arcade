"""Record individual CrewAI calls, including calls repeated by the framework."""

from datetime import datetime, timezone
from time import perf_counter
from functools import wraps
from harness.guard import current_budget
from shared import report_trace
from shared.model_budget import add_model_tokens, check_model_budget, current_model_player
from shared.recorder import CALLS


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
        except Exception as exc:
            outcome = "timeout" if "timeout" in type(exc).__name__.lower() else "error"
            raise
        finally:
            after = llm.get_token_usage_summary()
            used = after.total_tokens - before.total_tokens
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
