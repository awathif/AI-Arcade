from collections import deque
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from math import ceil
from threading import Lock
from time import time
from uuid import uuid4

from fastapi import HTTPException
from redis import Redis, RedisError

from gateway import config


_windows: dict[str, deque[float]] = {}
_daily_actions: dict[str, int] = {}
_daily_date = ""
_lock = Lock()
_redis = Redis.from_url(config.REDIS_URL, decode_responses=True, socket_timeout=2) if config.REDIS_URL else None

_SLIDING_WINDOW = """
local clock = redis.call('TIME')
local now = clock[1] * 1000 + math.floor(clock[2] / 1000)
local duration = tonumber(ARGV[1])
redis.call('ZREMRANGEBYSCORE', KEYS[1], '-inf', now - duration)
if redis.call('ZCARD', KEYS[1]) >= tonumber(ARGV[2]) then
    local oldest = redis.call('ZRANGE', KEYS[1], 0, 0, 'WITHSCORES')
    return math.ceil((tonumber(oldest[2]) + duration - now) / 1000)
end
redis.call('ZADD', KEYS[1], now, ARGV[3])
redis.call('PEXPIRE', KEYS[1], duration)
return 0
"""

_DAILY_ACTION = """
local count = tonumber(redis.call('GET', KEYS[1]) or '0')
if count >= tonumber(ARGV[1]) then return 0 end
redis.call('INCR', KEYS[1])
redis.call('EXPIREAT', KEYS[1], ARGV[2])
return 1
"""


def too_many(wait: int, message="Too many requests."):
    return HTTPException(429, message, headers={"Retry-After": str(max(1, wait))})


def _redis_eval(script: str, key: str, *args) -> int:
    try:
        return int(_redis.eval(script, 1, key, *args))
    except RedisError as exc:
        raise HTTPException(503, "Rate limiting is temporarily unavailable. Try again shortly.") from exc


def take(rule: str, who: str, now_ts: float | None = None) -> None:
    limit, seconds = config.LIMITS[rule]
    key = f"arcade:window:{rule}:{sha256(who.encode()).hexdigest()}"
    if _redis is not None:
        wait = _redis_eval(_SLIDING_WINDOW, key, seconds * 1000, limit, uuid4().hex)
        if wait:
            raise too_many(wait)
        return

    with _lock:
        timestamp = time() if now_ts is None else now_ts
        # The local fallback is designed for a single development process.
        stale = [name for name, hits in _windows.items()
                 if hits[-1] <= timestamp - config.LIMITS[name.split(":")[2]][1]]
        for name in stale:
            del _windows[name]
        hits = _windows.setdefault(key, deque())
        while hits and hits[0] <= timestamp - seconds:
            hits.popleft()
        if len(hits) >= limit:
            raise too_many(ceil(seconds - (timestamp - hits[0])))
        hits.append(timestamp)


def take_daily_model_action(player_id: str, now_at: datetime | None = None) -> None:
    global _daily_date
    at = now_at or datetime.now(timezone.utc)
    day = at.date().isoformat()
    next_day = at.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
    wait = ceil((next_day - at).total_seconds())
    if _redis is not None:
        key = f"arcade:model-actions:{day}:{player_id}"
        allowed = _redis_eval(_DAILY_ACTION, key, config.DAILY_MODEL_ACTIONS, int(next_day.timestamp()))
    else:
        with _lock:
            if day != _daily_date:
                _daily_actions.clear()
                _daily_date = day
            count = _daily_actions.get(player_id, 0)
            allowed = count < config.DAILY_MODEL_ACTIONS
            if allowed:
                _daily_actions[player_id] = count + 1
    if not allowed:
        raise too_many(wait, "Daily model action limit reached. Try again after midnight UTC.")
