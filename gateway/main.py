from datetime import datetime, timedelta, timezone
from contextlib import contextmanager
import secrets
from threading import Lock
from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from gateway import accounts, config, limits, mailer, proxy, results, security
from gateway.db import (Base, RefreshToken, ResetToken, Result, SessionLocal,
                        User, engine, now)
from shared.logs import bind_log_context, configure_json_logging, game_step, log_event, observe_request

configure_json_logging("gateway")
Base.metadata.create_all(engine)
app = FastAPI(title="AI Arcade Gateway", version="1.0.0")
_board_cache = {}
_board_cache_lock = Lock()


def _invalidate_boards():
    with _board_cache_lock:
        _board_cache.clear()


class RegisterBody(BaseModel):
    email: str
    username: str
    password: str = Field(min_length=1, max_length=256)
    password_again: str = Field(min_length=1, max_length=256)


class LoginBody(BaseModel):
    email: str
    password: str = Field(min_length=1, max_length=256)


class ForgotBody(BaseModel):
    email: str


class ResetBody(BaseModel):
    token: str
    password: str = Field(min_length=1, max_length=256)


class PasswordChangeBody(BaseModel):
    current_password: str
    password: str
    password_again: str


class UsernameChangeBody(BaseModel):
    current_password: str
    username: str


class DeleteBody(BaseModel):
    password: str


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def _public_user(user):
    return {"username": user.username, "game_id": user.game_id, "role": user.role}


def _set_session(response: Response, access: str, refresh: str):
    response.set_cookie(security.ACCESS_COOKIE, access, max_age=config.ACCESS_MINUTES * 60, httponly=True,
                        secure=config.SECURE_COOKIES, samesite=config.COOKIE_SAMESITE,
                        path="/")
    response.set_cookie(security.REFRESH_COOKIE, refresh, max_age=config.REFRESH_DAYS * 86400, httponly=True,
                        secure=config.SECURE_COOKIES, samesite=config.COOKIE_SAMESITE,
                        path="/api/auth")
    response.headers["Cache-Control"] = "no-store"


def _clear_session(response: Response):
    response.delete_cookie(security.ACCESS_COOKIE, path="/", httponly=True,
                           secure=config.SECURE_COOKIES, samesite=config.COOKIE_SAMESITE)
    response.delete_cookie(security.REFRESH_COOKIE, path="/api/auth", httponly=True,
                           secure=config.SECURE_COOKIES, samesite=config.COOKIE_SAMESITE)
    response.headers["Cache-Control"] = "no-store"


def _current(request: Request, db: Session):
    player = security.current_player(request, db)
    bind_log_context(player_id=player.game_id)
    return player


def _client_ip(request: Request) -> str:
    # Do not trust X-Forwarded-For unless an explicitly configured proxy is added.
    return request.client.host if request.client else "unknown"


def _normalize_time(value):
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def _capture_result(db, player, game: str, data: dict):
    if game == "mystery":
        state = data.get("state")
        if not isinstance(state, dict) or state.get("status") not in {"won", "lost"}:
            return
        ref = data.get("id")
        won = state["status"] == "won"
        outcome, points, effort = ("win" if won else "loss"), int(won), state.get("question_count")
    elif game == "kitchen":
        result = data.get("result")
        if (data.get("status") != "completed" or not isinstance(result, dict)
                or result.get("status") not in {"served", "refused"}):
            return
        ref = data.get("job_id")
        outcome, points, effort = result["status"], result.get("score"), result.get("redos")
        if outcome == "refused":
            points = 0
    elif game == "quiz":
        if data.get("status") != "finished" or not data.get("rounds_completed") == data.get("rounds_total") == 5:
            return
        ref = data.get("id")
        outcome, points, effort = "finished", data.get("player_score"), data["rounds_completed"]
    else:
        return
    if not isinstance(ref, str) or not ref or type(points) is not int or type(effort) is not int:
        return
    if results.record_result(db, player.id, game, ref, outcome, points, effort):
        _invalidate_boards()


@app.middleware("http")
async def secure_response_headers(request: Request, call_next):
    response = await observe_request(request, call_next, "gateway")
    response.headers.setdefault("Cache-Control", "no-store")
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    response.headers.setdefault("X-Request-ID", request.state.request_id)
    return response


@app.exception_handler(HTTPException)
async def http_error(request: Request, exc: HTTPException):
    headers = dict(exc.headers or {})
    return JSONResponse({"message": str(exc.detail), "code": exc.status_code},
                        status_code=exc.status_code, headers=headers)


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError):
    if request.url.path.startswith("/api/auth/"):
        return JSONResponse(
            {"message": "Check the submitted account details and try again.", "code": 422},
            status_code=422,
        )
    return await request_validation_exception_handler(request, exc)


@app.exception_handler(accounts.AccountError)
async def account_error(request: Request, exc: accounts.AccountError):
    return JSONResponse({"message": exc.message, "code": exc.status}, status_code=exc.status)


@app.get("/api/health")
async def health():
    import asyncio
    import httpx

    async def ping(name, url, client):
        try:
            response = await client.get(f"{url}/health")
            return name, "up" if response.status_code < 400 else "down"
        except httpx.HTTPError:
            return name, "down"

    async with httpx.AsyncClient(timeout=1.5, trust_env=False) as client:
        statuses = await asyncio.gather(*(ping(name, url, client) for name, url in proxy.SERVICES.items()))
    return {"ok": True, "services": dict(statuses), "password_reset": config.SMTP_ENABLED}


@app.post("/api/auth/register", status_code=201)
def register(body: RegisterBody, request: Request, db: Session = Depends(get_db)):
    limits.take("register", _client_ip(request))
    user = accounts.register(db, body.email, body.username, body.password, body.password_again)
    bind_log_context(player_id=user.game_id)
    log_event("INFO", "account_created", request.state.request_id, player_id=user.game_id)
    return _public_user(user)


@app.post("/api/auth/login")
def login(body: LoginBody, request: Request, response: Response, db: Session = Depends(get_db)):
    try:
        email = accounts.clean_email(body.email)
    except accounts.AccountError:
        email = body.email.strip().lower()[:254]
    key = f"{_client_ip(request)}:{email}"
    limits.take("login", key)
    try:
        user = accounts.login(db, body.email, body.password)
    except accounts.AccountError:
        log_event("WARN", "login_rejected", request.state.request_id, outcome="rejected")
        raise
    access = security.create_access(user)
    refresh = security.create_refresh(db, user)
    _set_session(response, access, refresh)
    bind_log_context(player_id=user.game_id)
    log_event("INFO", "login_ok", request.state.request_id, player_id=user.game_id)
    return _public_user(user)


@app.post("/api/auth/refresh")
def refresh_session(request: Request, response: Response, db: Session = Depends(get_db)):
    user, refreshed = security.rotate_refresh(db, request.cookies.get(security.REFRESH_COOKIE, ""))
    _set_session(response, security.create_access(user), refreshed)
    return _public_user(user)


@app.post("/api/auth/logout")
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    security.revoke_access(db, request)
    _clear_session(response)
    return {"ok": True}


@app.post("/api/auth/logout-everywhere")
def logout_everywhere(request: Request, response: Response, db: Session = Depends(get_db)):
    user = _current(request, db)
    security.revoke_all(db, user)
    _clear_session(response)
    return {"ok": True}


@app.post("/api/auth/forgot")
def forgot(body: ForgotBody, request: Request, db: Session = Depends(get_db)):
    if not config.SMTP_ENABLED:
        return {"message": "Password reset is off."}
    limits.take("forgot", _client_ip(request))
    generic = {"message": "If that email has an account, a link is on its way."}
    try:
        email = accounts.clean_email(body.email)
    except accounts.AccountError:
        email = ""
    user = db.scalar(select(User).where(User.email == email)) if email else None
    if user:
        token = secrets.token_urlsafe(32)
        db.add(ResetToken(token_hash=accounts.digest(token), user_id=user.id,
                          expires_at=now() + timedelta(minutes=30)))
        db.commit()
        try:
            mailer.send_reset_email(user.email, token)
        except Exception:
            # Mail delivery failures do not reveal whether the account exists.
            log_event("ERROR", "reset_mail_unavailable", request.state.request_id)
    return generic


@app.post("/api/auth/reset")
def reset_password(body: ResetBody, response: Response, db: Session = Depends(get_db)):
    row = db.get(ResetToken, accounts.digest(body.token))
    if not row or row.used_at or _normalize_time(row.expires_at) <= now():
        raise HTTPException(400, "That reset link is invalid or expired.")
    user = db.get(User, row.user_id)
    if not user:
        raise HTTPException(400, "That reset link is invalid or expired.")
    accounts.check_password(body.password, user.email, user.username)
    password_hash = accounts.password_hasher.hash(body.password)
    claimed_at = now()
    claim = db.execute(
        update(ResetToken)
        .where(ResetToken.token_hash == row.token_hash,
               ResetToken.used_at.is_(None), ResetToken.expires_at > claimed_at)
        .values(used_at=claimed_at)
        .execution_options(synchronize_session=False)
    )
    if claim.rowcount != 1:
        raise HTTPException(400, "That reset link is invalid or expired.")
    user.password_hash = password_hash
    security.revoke_all(db, user)
    _clear_session(response)
    return {"message": "Password updated. Sign in again."}


@app.post("/api/auth/change-password")
def change_password(body: PasswordChangeBody, request: Request,
                    response: Response, db: Session = Depends(get_db)):
    user = _current(request, db)
    try:
        accounts.password_hasher.verify(user.password_hash, body.current_password)
    except Exception:
        raise HTTPException(401, "Current password is wrong.")
    accounts.check_password(body.password, user.email, user.username)
    if body.password != body.password_again:
        raise HTTPException(400, "The passwords do not match.")
    user.password_hash = accounts.password_hasher.hash(body.password)
    security.revoke_all(db, user)
    _clear_session(response)
    return {"message": "Password changed. Sign in again."}


@app.post("/api/auth/change-username")
def change_username(body: UsernameChangeBody, request: Request, db: Session = Depends(get_db)):
    user = _current(request, db)
    try:
        accounts.password_hasher.verify(user.password_hash, body.current_password)
    except Exception:
        raise HTTPException(401, "Current password is wrong.")
    user.username = accounts.check_username(body.username)
    try:
        db.commit()
    except Exception:
        db.rollback()
        raise HTTPException(409, "That email or username is taken.")
    _invalidate_boards()
    return _public_user(user)


@app.delete("/api/auth/account")
def delete_account(body: DeleteBody, request: Request, response: Response,
                   db: Session = Depends(get_db)):
    user = _current(request, db)
    try:
        accounts.password_hasher.verify(user.password_hash, body.password)
    except Exception:
        raise HTTPException(401, "Password is wrong.")
    db.execute(delete(Result).where(Result.user_id == user.id))
    db.execute(delete(ResetToken).where(ResetToken.user_id == user.id))
    db.execute(delete(RefreshToken).where(RefreshToken.user_id == user.id))
    db.delete(user)
    db.commit()
    _invalidate_boards()
    _clear_session(response)
    return {"ok": True}


@app.get("/api/me")
def me(request: Request, db: Session = Depends(get_db)):
    return _public_user(_current(request, db))


@app.api_route("/api/games/{game}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
@app.api_route("/api/games/{game}/{path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
async def game_proxy(game: str, request: Request, path: str = "", db: Session = Depends(get_db)):
    player = _current(request, db)
    if game not in proxy.SERVICES:
        raise HTTPException(404, "Game not found.")
    relative = path.strip("/") or ("orders" if game == "kitchen" else "games")
    bind_log_context(game=game, step=game_step(request.method, relative))
    parts = relative.split("/")
    if len(parts) > 1:
        bind_log_context(game_id=parts[1])
    if not proxy.allowed(game, relative, request.method):
        raise HTTPException(404, "That game action is not available.")
    is_new = request.method == "POST" and relative in {"games", "orders"}
    limits.take("new_game" if is_new else "action", str(player.id))
    if proxy.is_model_action(game, request.method, relative):
        limits.take_daily_model_action(str(player.id))
    try:
        body = await request.json() if request.method not in {"GET", "HEAD"} else None
    except Exception:
        body = None
    data = await proxy.forward(game, relative, request.method, player, body,
                               request.state.request_id)
    if isinstance(data, dict):
        bind_log_context(game_id=data.get("id") or data.get("job_id"))
        _capture_result(db, player, game, data)
    return data


@app.get("/api/leaderboard/{game}")
def leaderboard(game: str, request: Request, db: Session = Depends(get_db)):
    player = _current(request, db)
    if game not in results.GAMES:
        raise HTTPException(404, "Leaderboard not found.")
    limits.take("leaderboard", str(player.id))
    # With shared rate limiting, query live so account changes apply across workers.
    if config.REDIS_URL:
        return results.board(db, game, player.id)
    cache_key = (game, player.id)
    with _board_cache_lock:
        timestamp = datetime.now(timezone.utc)
        cached = _board_cache.get(cache_key)
        if cached and cached[0] > timestamp:
            return cached[1]
        for key in [key for key, (expires, _) in _board_cache.items() if expires <= timestamp]:
            del _board_cache[key]
        data = results.board(db, game, player.id)
        _board_cache[cache_key] = (timestamp + timedelta(seconds=results.CACHE_SECONDS), data)
        return data


@app.get("/internal/health")
def internal_health():
    return {"ok": True}


def _check_internal(request: Request):
    import hmac
    if not hmac.compare_digest(request.headers.get("x-internal-secret", "").encode(), config.INTERNAL_SECRET.encode()):
        raise HTTPException(403, "Only game services may call this endpoint.")


@app.post("/internal/results/{game}")
def internal_result(game: str, body: dict, request: Request, db: Session = Depends(get_db)):
    _check_internal(request)
    user_id = request.headers.get("x-player-id", "")
    try:
        user_id = int(user_id)
    except ValueError:
        raise HTTPException(400, "Missing player context.")
    if db.get(User, user_id) is None:
        raise HTTPException(404, "Player not found.")
    if game not in results.GAMES:
        raise HTTPException(404, "Game not found.")
    ok = results.record_result(db, user_id, game, str(body.get("game_ref", "")),
                               str(body.get("outcome", "finished")),
                               int(body.get("points", 0)), int(body.get("effort", 0)))
    if ok:
        _invalidate_boards()
    return {"recorded": ok}
