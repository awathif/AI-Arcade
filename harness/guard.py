"""Model input, validation, and per-game limits shared by the arcade."""

from collections.abc import Iterable
from contextlib import contextmanager
from contextvars import ContextVar, copy_context
from dataclasses import dataclass, field
import json
import re
from queue import Empty, Full, Queue
from threading import BoundedSemaphore, Event, Lock, Thread
from time import monotonic
from typing import Any
import unicodedata


MAX_INPUT = 200
CONTROL_CHARACTERS = re.compile(r"[\x00-\x1f\x7f-\x9f]")
MAX_STEPS = 12
MAX_TOKENS_PER_GAME = 20_000
MODEL_TIMEOUT_SECONDS = 30
SAFE_FALLBACKS = {"mystery": "unclear", "kitchen": None, "quiz": None}


def clean_input(text: str, limit: int = MAX_INPUT) -> str:
    """Collapse whitespace, remove invisible controls, and cap plain-text data."""
    if not isinstance(text, str) or type(limit) is not int or limit < 1:
        raise ValueError("Enter text with a valid length limit.")
    visible = CONTROL_CHARACTERS.sub(" ", text)
    visible = "".join(char for char in visible if unicodedata.category(char) != "Cf")
    cleaned = " ".join(visible.split())[:limit].rstrip()
    if not cleaned:
        raise ValueError("Enter at least one visible character.")
    return cleaned


def validate(reply: Any, shape: type, game: str) -> Any:
    """Validate a Pydantic model or a game model with a from_mapping constructor."""
    try:
        if hasattr(shape, "model_validate"):
            if isinstance(reply, str) and not getattr(shape, "__pydantic_root_model__", False):
                return shape.model_validate_json(reply)
            return shape.model_validate(reply)
        if isinstance(reply, str):
            reply = json.loads(reply)
        return shape.from_mapping(reply)
    except (KeyError, TypeError, ValueError):
        return SAFE_FALLBACKS[game]


def within_budget(
    steps: int, tokens: int, *, max_steps: int | None = None, max_tokens: int | None = None
) -> bool:
    step_cap = MAX_STEPS if max_steps is None else max_steps
    token_cap = MAX_TOKENS_PER_GAME if max_tokens is None else max_tokens
    return 0 <= steps < step_cap and 0 <= tokens < token_cap


def never_in(prompt: str, secrets: Iterable[str]) -> None:
    """Assert prompt isolation without putting the private value in the error."""
    text = prompt.casefold()
    if any(secret and secret.casefold() in text for secret in secrets):
        raise AssertionError("Private data appeared in a model prompt.")


class BudgetExhausted(RuntimeError):
    pass


_model_workers = BoundedSemaphore(8)


@contextmanager
def bounded_stream(make_stream):
    """Bound synchronous model reads while preserving incremental text delivery."""
    if not _model_workers.acquire(blocking=False):
        raise TimeoutError("Model workers are busy.")
    events = Queue(maxsize=8)
    cancelled = Event()
    deadline = monotonic() + MODEL_TIMEOUT_SECONDS

    def send(kind, value):
        while not cancelled.is_set():
            try:
                events.put((kind, value), timeout=0.05)
                return True
            except Full:
                continue
        return False

    def produce():
        try:
            stream = iter(make_stream())
            try:
                for part in stream:
                    if not send("part", part):
                        break
            finally:
                if hasattr(stream, "close"):
                    stream.close()
        except Exception as exc:
            send("error", exc)
        finally:
            _model_workers.release()
            send("done", None)

    def read():
        while True:
            remaining = deadline - monotonic()
            if remaining <= 0:
                raise TimeoutError("The model request timed out.")
            try:
                kind, value = events.get(timeout=remaining)
            except Empty as exc:
                raise TimeoutError("The model request timed out.") from exc
            if kind == "done":
                return
            if kind == "error":
                raise value
            yield value

    context = copy_context()
    try:
        Thread(target=context.run, args=(produce,), daemon=True).start()
    except RuntimeError:
        _model_workers.release()
        raise
    try:
        yield read()
    finally:
        cancelled.set()


@dataclass
class GameBudget:
    steps: int = 0
    tokens: int = 0
    max_steps: int | None = None
    game_ref: str | None = None
    _lock: Any = field(default_factory=Lock, init=False, repr=False)

    def take(self) -> None:
        with self._lock:
            if not within_budget(self.steps, self.tokens, max_steps=self.max_steps):
                raise BudgetExhausted("The model budget for this game has been reached.")
            self.steps += 1

    def add_tokens(self, tokens: int) -> None:
        with self._lock:
            self.tokens += max(0, tokens)


_current_budget: ContextVar[GameBudget | None] = ContextVar("game_model_budget", default=None)
_current_round: ContextVar[int | None] = ContextVar("model_round", default=None)


def current_budget() -> GameBudget | None:
    return _current_budget.get()


def current_round() -> int | None:
    return _current_round.get()


@contextmanager
def budget_scope(budget: GameBudget, *, round_number: int | None = None):
    token = _current_budget.set(budget)
    round_token = _current_round.set(round_number)
    try:
        yield
    finally:
        _current_round.reset(round_token)
        _current_budget.reset(token)
