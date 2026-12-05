"""Opt-in benchmark event sink and spend gate for one service process."""

from contextlib import contextmanager
from contextvars import ContextVar
from decimal import Decimal
import json
import os
from pathlib import Path
from threading import Lock

from shared.model_budget import ModelBudgetError


_retry = ContextVar("benchmark_retry_number", default=0)
_lock = Lock()
_spend = Decimal(0)
_stop = None


def enabled() -> bool:
    return bool(os.environ.get("ARCADE_REPORT_TRACE"))


def retry_number() -> int:
    return _retry.get()


@contextmanager
def retrying(attempt: int):
    token = _retry.set(attempt)
    try:
        yield
    finally:
        _retry.reset(token)


def before_call() -> None:
    if enabled():
        with _lock:
            if _stop:
                raise ModelBudgetError(_stop, 429, 1)


def append(row: dict) -> None:
    if not enabled():
        return
    global _spend, _stop
    path = Path(os.environ["ARCADE_REPORT_TRACE"])
    with _lock, path.open("a", encoding="utf-8") as trace:
        trace.write(json.dumps(row, ensure_ascii=False) + "\n")
        if os.environ.get("ARCADE_REPORT_MODE") != "live":
            return
        tokens_in, tokens_out = row["input_tokens"], row["output_tokens"]
        if tokens_in is None or tokens_out is None:
            _stop = "A live model call did not report both token counts."
            return
        prices = [Decimal(os.environ[key]) for key in ("ARCADE_REPORT_INPUT_PRICE", "ARCADE_REPORT_OUTPUT_PRICE")]
        _spend += (tokens_in * prices[0] + tokens_out * prices[1]) / 1_000_000
        if _spend >= Decimal(os.environ["ARCADE_REPORT_REMAINING"]):
            _stop = "The benchmark spending limit has been reached."
