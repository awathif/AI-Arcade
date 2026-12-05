import secrets
import uuid
from datetime import datetime, timedelta, timezone
import jwt
from fastapi import HTTPException, Request
from sqlalchemy import update

from gateway import config
from gateway.accounts import digest
from gateway.db import RefreshToken, RevokedToken, User, now

ACCESS_COOKIE = "arcade_access"
REFRESH_COOKIE = "arcade_refresh"


def create_access(user) -> str:
    issued = datetime.now(timezone.utc)
    claims = {
        "sub": str(user.id), "iat": issued,
        "exp": issued + timedelta(minutes=config.ACCESS_MINUTES), "jti": str(uuid.uuid4()),
        "role": user.role, "ver": user.token_version,
    }
    return jwt.encode(claims, config.JWT_SECRET, algorithm=config.JWT_ALGORITHM)


def decode_access(token: str) -> dict:
    try:
        return jwt.decode(token, config.JWT_SECRET, algorithms=[config.JWT_ALGORITHM],
                          options={"require": ["sub", "iat", "exp", "jti", "role", "ver"]})
    except jwt.InvalidTokenError as exc:
        raise HTTPException(status_code=401, detail="Sign in to continue.") from exc


def _add_refresh(db, user_id: int, family: str | None = None) -> str:
    raw = secrets.token_urlsafe(48)
    db.add(RefreshToken(token_hash=digest(raw), user_id=user_id,
                        family=family or str(uuid.uuid4()),
                        expires_at=now() + timedelta(days=config.REFRESH_DAYS)))
    return raw


def create_refresh(db, user, family: str | None = None) -> str:
    raw = _add_refresh(db, user.id, family)
    db.commit()
    return raw


def rotate_refresh(db, raw: str):
    if not raw:
        raise HTTPException(401, "Sign in to continue.")
    record = db.get(RefreshToken, digest(raw))
    if not record or record.revoked_at:
        raise HTTPException(401, "Sign in to continue.")
    user = db.get(User, record.user_id)
    if not user:
        raise HTTPException(401, "Sign in to continue.")
    claimed_at = now()
    claim = db.execute(
        update(RefreshToken)
        .where(RefreshToken.token_hash == record.token_hash,
               RefreshToken.used_at.is_(None), RefreshToken.revoked_at.is_(None),
               RefreshToken.expires_at > claimed_at)
        .values(used_at=claimed_at)
        .execution_options(synchronize_session=False)
    )
    if claim.rowcount != 1:
        current = db.get(RefreshToken, record.token_hash, populate_existing=True)
        if current and current.used_at and current.revoked_at is None:
            _increment_token_version(db, user.id)
            db.execute(update(RefreshToken).where(
                RefreshToken.family == record.family, RefreshToken.revoked_at.is_(None)
            ).values(revoked_at=now()))
            db.commit()
        raise HTTPException(401, "Session expired. Sign in again.")
    replacement = _add_refresh(db, user.id, record.family)
    db.commit()
    return user, replacement


def current_player(request: Request, db):
    token = request.cookies.get(ACCESS_COOKIE)
    if not token:
        raise HTTPException(status_code=401, detail="Sign in to continue.")
    claims = decode_access(token)
    try:
        player_id = int(claims["sub"])
    except (TypeError, ValueError) as exc:
        raise HTTPException(401, "Sign in to continue.") from exc
    user = db.get(User, player_id)
    revoked = db.get(RevokedToken, claims["jti"])
    if not user or revoked or claims.get("ver") != user.token_version:
        raise HTTPException(status_code=401, detail="Sign in to continue.")
    return user


def revoke_access(db, request: Request) -> None:
    token = request.cookies.get(ACCESS_COOKIE)
    if token:
        try:
            claims = decode_access(token)
            exp = datetime.fromtimestamp(claims["exp"], timezone.utc)
            db.merge(RevokedToken(jti=claims["jti"], expires_at=exp))
        except HTTPException:
            pass
    refresh = request.cookies.get(REFRESH_COOKIE)
    if refresh:
        row = db.get(RefreshToken, digest(refresh))
        if row:
            db.execute(update(RefreshToken).where(
                RefreshToken.family == row.family, RefreshToken.revoked_at.is_(None)
            ).values(revoked_at=now()))
    db.commit()


def _increment_token_version(db, user_id: int) -> None:
    db.execute(update(User).where(User.id == user_id).values(token_version=User.token_version + 1))


def revoke_all(db, user) -> None:
    _increment_token_version(db, user.id)
    db.execute(update(RefreshToken).where(RefreshToken.user_id == user.id,
                                          RefreshToken.revoked_at.is_(None)).values(revoked_at=now()))
    db.commit()
