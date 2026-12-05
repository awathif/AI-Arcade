import pytest
from fastapi import HTTPException
from gateway.main import Base, engine
from gateway.db import SessionLocal, User
from gateway.accounts import password_hasher
from gateway.security import create_refresh, rotate_refresh


def test_refresh_rotation_rejects_reuse_and_revokes_the_family():
    Base.metadata.drop_all(engine); Base.metadata.create_all(engine)
    db=SessionLocal()
    try:
        user=User(email="refresh@example.org",username="refresh_player",game_id="AA-REFRESH1",password_hash=password_hasher.hash("SomeLongPassword#234"),role="player",token_version=0)
        db.add(user);db.commit();db.refresh(user)
        old=create_refresh(db,user)
        rotated_user,new_token=rotate_refresh(db,old)
        assert rotated_user.id==user.id and new_token!=old
        with pytest.raises(HTTPException) as reused:
            rotate_refresh(db,old)
        assert reused.value.status_code==401
        assert user.token_version==1
        with pytest.raises(HTTPException):
            rotate_refresh(db,new_token)
    finally: db.close()


def test_access_requires_valid_signature_and_expiry(monkeypatch):
    from datetime import datetime, timedelta
    from types import SimpleNamespace

    import jwt
    from gateway import config, security

    user = SimpleNamespace(id=1, role="player", token_version=0)
    issued = security.create_access(user)
    claims = security.decode_access(issued)
    other_signer = jwt.encode(claims, "separate-test-signing-key-for-verification",
                              algorithm=config.JWT_ALGORITHM)
    with pytest.raises(HTTPException) as invalid:
        security.decode_access(other_signer)
    assert invalid.value.status_code == 401

    class EarlierClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime.now(tz) - timedelta(minutes=config.ACCESS_MINUTES + 5)

    monkeypatch.setattr(security, "datetime", EarlierClock)
    with pytest.raises(HTTPException) as expired:
        security.decode_access(security.create_access(user))
    assert expired.value.status_code == 401


def test_signout_revokes_access_and_games_require_signin():
    from fastapi.testclient import TestClient
    from gateway import security
    from gateway.main import app

    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    client = TestClient(app)
    for path in ("mystery/games", "kitchen/orders", "quiz/games"):
        assert client.post(f"/api/games/{path}", json={}).status_code == 401

    player = {"email": "cancel-session@example.org", "password": "CancelSession#31"}
    assert client.post("/api/auth/register", json={
        **player, "username": "cancel_session", "password_again": player["password"],
    }).status_code == 201
    assert client.post("/api/auth/login", json=player).status_code == 200
    access = client.cookies[security.ACCESS_COOKIE]
    assert client.post("/api/auth/logout").status_code == 200
    client.cookies.set(security.ACCESS_COOKIE, access)
    assert client.get("/api/me").status_code == 401
