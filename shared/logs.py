from __future__ import annotations

import json
import logging
import os
import re
import sys
import uuid
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from logging.handlers import TimedRotatingFileHandler
from pathlib import Path
from time import perf_counter

from shared.traces import append_trace

SERVICE_NAME = "arcade"
NEVER_LOG = {"password", "token", "api_key", "secret", "authorization", "cookie",
             "prompt", "reply", "email", "killer", "answer"}
MAX_FIELD_LENGTH = 300
_FIELDS = {"game", "game_id", "player_id", "step", "outcome", "status_code",
           "latency_ms", "model", "input_tokens", "output_tokens", "cost_usd",
           "retries", "round", "reason", "redos"}
_COUNTS = {"input_tokens", "output_tokens"}
_REQUEST = re.compile(r"req_[0-9a-f]{32}")
_SPAN = re.compile(r"[0-9a-f]{16}")
_GAME_ID = re.compile(r"[0-9a-f]{32}|[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")
_PLAYER = re.compile(r"[A-Z0-9]{2}-[A-Z0-9]{8}")
_ACTIONS = {"interrogate", "search", "consult", "compare", "accuse", "confirm",
            "stream", "answer", "finish", "next", "round", "result", "status", "progress",
            "ask", "files", "search_room", "consult_files", "compare_alibis", "finish-round", "health"}
_LOG = logging.getLogger("arcade")


@dataclass
class RequestLog:
    service: str
    request_id: str
    span_id: str
    parent_span: str = ""
    game: str = ""
    game_id: str = ""
    player_id: str = ""
    step: str = ""


_current: ContextVar[RequestLog | None] = ContextVar("arcade_request_log", default=None)


def new_request_id() -> str:
    return "req_" + uuid.uuid4().hex


def new_span_id() -> str:
    return uuid.uuid4().hex[:16]


def current_log() -> RequestLog | None:
    return _current.get()


def bind_log_context(*, game="", game_id="", player_id="", step="") -> None:
    ctx = current_log()
    if ctx is None:
        return
    if game in {"mystery", "kitchen", "quiz"}:
        ctx.game = game
    if isinstance(game_id, str) and _GAME_ID.fullmatch(game_id):
        ctx.game_id = game_id
    if isinstance(player_id, str) and _PLAYER.fullmatch(player_id):
        ctx.player_id = player_id
    if step:
        ctx.step = step


def game_step(method: str, path: str) -> str:
    parts = path.rstrip("/").split("/")
    for part in reversed(parts):
        if part in _ACTIONS:
            return part
    return "create" if method == "POST" and parts[-1] in {"games", "orders"} else "view"


def clean_fields(fields: dict) -> dict:
    cleaned = {}
    for key, value in fields.items():
        if key not in _COUNTS and any(word in key.lower() for word in NEVER_LOG):
            continue
        if isinstance(value, str):
            if "@" in value or any(secret in value for secret in configured_secrets()):
                value = "[redacted]"
            value = value[:MAX_FIELD_LENGTH]
        elif value is not None and not isinstance(value, (int, float, bool)):
            continue
        cleaned[key] = value
    return cleaned


def configured_secrets() -> set[str]:
    names = {"INTERNAL_SECRET", "JWT_SECRET", "GOOGLE_API_KEY", "ARCADE_TRACE_API_KEY", "LLM_API_KEY", "SMTP_PASSWORD"}
    names.update(name for name in os.environ if name.endswith("_LLM_API_KEY"))
    return {os.environ.get(name, "").strip() for name in names} - {""}


def log_event(level: str, event: str, request_id: str | None = None, **fields) -> None:
    ctx = current_log()
    if ctx:
        context = {key: getattr(ctx, key) for key in ("game", "game_id", "player_id", "step")}
        fields = {**{key: value for key, value in context.items() if value}, **fields}
    level = "WARNING" if level == "WARN" else level
    row = {
        "time": datetime.now(timezone.utc).isoformat(),
        "service": ctx.service if ctx else fields.pop("service", SERVICE_NAME),
        "level": level,
        "event": event,
        "request_id": ctx.request_id if ctx else request_id,
        **clean_fields({key: value for key, value in fields.items() if key in _FIELDS}),
    }
    _LOG.log(getattr(logging, level, logging.INFO), json.dumps(row, separators=(",", ":")))
    if ctx:
        is_request = "status_code" in row
        append_trace(ctx.service, {
            **row,
            "span_id": ctx.span_id if is_request else new_span_id(),
            "parent_span_id": (ctx.parent_span or None) if is_request else ctx.span_id,
        })


def _cost(game: str, input_tokens: int | None, output_tokens: int | None) -> float | None:
    if input_tokens is None or output_tokens is None:
        return None
    if input_tokens == output_tokens == 0:
        return 0.0
    prices = []
    for side in ("INPUT", "OUTPUT"):
        price = (os.getenv(f"ARCADE_REPORT_{side}_PRICE") or os.getenv(f"{game.upper()}_PRICE_{side}_PER_M")
                 or os.getenv(f"PRICE_{side}_PER_M"))
        try:
            rate = Decimal(price or "NaN")
            if not rate.is_finite() or rate < 0:
                return None
            prices.append(rate)
        except InvalidOperation:
            return None
    return float((prices[0] * input_tokens + prices[1] * output_tokens) / 1_000_000)


def log_model_call(row: dict) -> dict:
    fields = {key: row[key] for key in (
        "game", "step", "model", "outcome", "retries", "input_tokens", "output_tokens"
    )}
    fields.update(latency_ms=round(row["latency_s"] * 1000, 3),
                  cost_usd=_cost(row["game"], row["input_tokens"], row["output_tokens"]))
    if row.get("round") is not None:
        fields["round"] = row["round"]
    if _GAME_ID.fullmatch(row.get("game_ref", "")):
        fields["game_id"] = row["game_ref"]
    elif current_log() and current_log().game_id:
        fields["game_id"] = current_log().game_id
    if not current_log():
        fields["service"] = row["game"]
    log_event("INFO" if row["outcome"] == "ok" else "WARNING", "model_call", **fields)
    return fields


async def observe_request(request, call_next, service: str, *, internal_env=None):
    from starlette.responses import JSONResponse

    from shared.arcade import require_internal

    trust_forwarded = False
    if service != "gateway":
        try:
            require_internal(request.headers, env=internal_env)
            trust_forwarded = True
        except PermissionError:
            pass
    forwarded = request.headers.get("x-request-id", "") if trust_forwarded else ""
    parent = request.headers.get("x-arcade-parent-span", "") if trust_forwarded else ""
    ctx = RequestLog(
        service, forwarded if _REQUEST.fullmatch(forwarded) else new_request_id(), new_span_id(),
        parent if _REQUEST.fullmatch(forwarded) and _SPAN.fullmatch(parent) else "",
        game=service if service != "gateway" else "",
    )
    request.state.request_id = ctx.request_id
    if ctx.game:
        ctx.step = game_step(request.method, request.url.path)
        if trust_forwarded:
            public_id = request.headers.get("x-player-game-id", "")
            if _PLAYER.fullmatch(public_id):
                ctx.player_id = public_id
            candidate = request.url.path.split("/")[2:3]
            if candidate and _GAME_ID.fullmatch(candidate[0]):
                ctx.game_id = candidate[0]
    token = _current.set(ctx)
    started = perf_counter()
    try:
        try:
            response = await call_next(request)
        except Exception:
            response = JSONResponse({"message": "Something went wrong. Please try again.", "code": 500},
                                    status_code=500)
        params = request.scope.get("path_params", {})
        bind_log_context(game_id=params.get("game_id") or params.get("job_id"))
        route = getattr(request.scope.get("route"), "path", "")
        if not ctx.step:
            ctx.step = route or "unmatched"
        status = response.status_code
        event = ("request_error" if status >= 500 else "rate_limited" if status == 429
                 else "access_denied" if status in {401, 403} else "input_rejected" if status >= 400
                 else "request_completed")
        outcome = "error" if status >= 500 else "rejected" if status >= 400 else "ok"
        metrics = dict(status_code=status, outcome=outcome,
                       latency_ms=round((perf_counter() - started) * 1000, 3))
        log_event("ERROR" if status >= 500 else "WARNING" if status >= 400 else "INFO", event, **metrics)
        response.headers.setdefault("X-Request-ID", ctx.request_id)
        return response
    finally:
        _current.reset(token)


class _DailyHandler(TimedRotatingFileHandler):
    def __init__(self, filename: Path):
        super().__init__(filename, when="midnight", backupCount=14, utc=True, encoding="utf-8")
        self._delete_expired()

    def _delete_expired(self) -> None:
        today = datetime.now(timezone.utc).date()
        for path in Path(self.baseFilename).parent.glob(Path(self.baseFilename).name + ".*"):
            try:
                day = datetime.strptime(path.suffix[1:], "%Y-%m-%d").date()
            except ValueError:
                continue
            if (today - day).days > self.backupCount:
                path.unlink(missing_ok=True)

    def doRollover(self) -> None:
        super().doRollover()
        self._delete_expired()


def configure_json_logging(service: str = SERVICE_NAME) -> None:
    _LOG.setLevel(logging.INFO)
    _LOG.propagate = False
    if not any(type(handler) is logging.StreamHandler for handler in _LOG.handlers):
        _LOG.addHandler(logging.StreamHandler(sys.stdout))
    directory = os.getenv("ARCADE_LOG_DIR", "").strip()
    if directory:
        filename = Path(directory).resolve() / f"{service}.log"
        filename.parent.mkdir(parents=True, exist_ok=True)
        if not any(getattr(handler, "baseFilename", None) == str(filename) for handler in _LOG.handlers):
            _LOG.addHandler(_DailyHandler(filename))
    # Access logs contain raw URLs. SDK debug streams can include request bodies.
    for name in ("uvicorn.access", "httpx", "httpcore", "openai", "google.genai", "google.adk",
                 "LiteLLM", "litellm", "crewai", "langchain", "langsmith"):
        logger = logging.getLogger(name)
        logger.handlers.clear()
        logger.addHandler(logging.NullHandler())
        logger.propagate = False
