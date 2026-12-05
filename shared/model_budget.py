"""Daily, per-player accounting for provider-reported model tokens."""

from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from math import ceil
from threading import Lock

from shared.arcade import setting


_player: ContextVar[str | None] = ContextVar("model_player", default=None)
_local_day = ""
_local_usage: dict[str, int] = {}
_lock = Lock()

_ADD_USAGE = """
local count = redis.call('INCRBY', KEYS[1], ARGV[1])
redis.call('EXPIREAT', KEYS[1], ARGV[2])
return count
"""


class ModelBudgetError(RuntimeError):
    def __init__(self, message: str, status_code: int, retry_after: int):
        super().__init__(message)
        self.status_code = status_code
        self.retry_after = retry_after


async def model_budget_response(_, error: ModelBudgetError):
    from fastapi.responses import JSONResponse

    return JSONResponse(
        {"message": str(error), "code": error.status_code},
        status_code=error.status_code,
        headers={"Retry-After": str(error.retry_after)},
    )


@contextmanager
def model_player(player_id: str):
    token = _player.set(player_id)
    try:
        yield
    finally:
        _player.reset(token)


def current_model_player() -> str | None:
    return _player.get()


@lru_cache
def _redis_client(url: str):
    from redis import Redis

    return Redis.from_url(url, decode_responses=True, socket_timeout=2)


def _usage(player_id: str, at: datetime, tokens: int = 0) -> int:
    global _local_day
    day = at.date().isoformat()
    midnight = at.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
    key = f"arcade:model-tokens:{day}:{player_id}"
    url = setting("REDIS_URL", "")
    if url:
        from redis import RedisError

        try:
            client = _redis_client(url)
            if tokens:
                return int(client.eval(_ADD_USAGE, 1, key, tokens, int(midnight.timestamp())))
            return int(client.get(key) or 0)
        except RedisError as exc:
            raise ModelBudgetError("Model usage tracking is temporarily unavailable.", 503, 5) from exc

    with _lock:
        if day < _local_day:
            return 0
        if day != _local_day:
            _local_usage.clear()
            _local_day = day
        count = _local_usage.get(player_id, 0) + tokens
        if tokens:
            _local_usage[player_id] = count
        return count


def check_model_budget(player_id: str | None = None, *, at: datetime | None = None) -> None:
    player_id = player_id or _player.get()
    if not player_id:
        return
    at = at or datetime.now(timezone.utc)
    if _usage(player_id, at) >= int(setting("DAILY_MODEL_TOKENS", "50000")):
        midnight = at.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
        raise ModelBudgetError("Daily model token budget reached. Try again after midnight UTC.",
                               429, max(1, ceil((midnight - at).total_seconds())))


def add_model_tokens(player_id: str, tokens: int, *, at: datetime) -> None:
    if tokens > 0:
        _usage(player_id, at, tokens)
