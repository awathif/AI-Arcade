from fastapi.testclient import TestClient

from gateway.main import app, Base, engine
from gateway.accounts import validate_password, password_hasher
from gateway.security import create_access, decode_access


def test_password_rules_reject_short_and_identity_values():
    assert not validate_password("short", "a@b.com", "player1")
    assert not validate_password("player1", "a@b.com", "player1")
    assert validate_password("RainyMansion#47", "a@b.com", "player1")


def test_hash_is_salted_and_never_plaintext():
    a = password_hasher.hash("RainyMansion#47")
    b = password_hasher.hash("RainyMansion#47")
    assert a.startswith("$argon2") and "RainyMansion#47" not in a
    assert a != b
    assert password_hasher.verify(a, "RainyMansion#47")


def test_registration_casefold_duplicate_and_generic_login_error():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    client = TestClient(app)
    payload = {"email":"Mystery@Example.org", "username":"detective_1", "password":"RainyMansion#47", "password_again":"RainyMansion#47"}
    assert client.post("/api/auth/register", json=payload).status_code == 201
    duplicate = {**payload, "email":"mystery@example.org", "username":"new_name"}
    assert client.post("/api/auth/register", json=duplicate).status_code == 409
    wrong = client.post("/api/auth/login", json={"email":"mystery@example.org", "password":"WrongPassword#81"})
    missing = client.post("/api/auth/login", json={"email":"nobody@example.org", "password":"WrongPassword#81"})
    assert wrong.status_code == missing.status_code == 401
    assert wrong.json() == missing.json()


def test_game_requires_auth_and_auth_cookie_is_http_only():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    client = TestClient(app)
    assert client.get("/api/games/mystery/games").status_code == 401
    assert client.post("/api/auth/register", json={"email":"p@example.org", "username":"player_x", "password":"RainyMansion#47", "password_again":"RainyMansion#47"}).status_code == 201
    login = client.post("/api/auth/login", json={"email":"p@example.org", "password":"RainyMansion#47"})
    assert login.status_code == 200
    assert "httponly" in login.headers["set-cookie"].lower()
    assert client.get("/api/me").status_code == 200


def test_access_token_rejects_algorithm_none_and_has_required_claims():
    from types import SimpleNamespace
    import jwt
    import pytest
    from fastapi import HTTPException

    token = create_access(SimpleNamespace(id=3, role="player", token_version=0))
    claims = decode_access(token)
    assert set(("sub", "iat", "exp", "jti", "role", "ver")).issubset(claims)
    unsigned = jwt.encode({"sub": "3", "iat": 1, "exp": 9999999999, "jti": "x", "role": "player", "ver": 0},
                          key="", algorithm="none")
    with pytest.raises(HTTPException):
        decode_access(unsigned)


def test_forgot_password_has_generic_response_and_reset_link_is_single_use(monkeypatch):
    from gateway import mailer, security
    from gateway.db import SessionLocal, ResetToken
    from gateway.accounts import digest

    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    client = TestClient(app)
    client.post("/api/auth/register", json={"email":"p@example.org", "username":"player_x", "password":"RainyMansion#47", "password_again":"RainyMansion#47"})
    client.post("/api/auth/login", json={"email":"p@example.org", "password":"RainyMansion#47"})
    other_session = TestClient(app)
    assert other_session.post("/api/auth/login", json={
        "email": "p@example.org", "password": "RainyMansion#47",
    }).status_code == 200
    assert other_session.get("/api/me").status_code == 200
    captured = {}
    monkeypatch.setattr(mailer, "send_reset_email", lambda address, token: captured.update(token=token))
    a = client.post("/api/auth/forgot", json={"email":"p@example.org"})
    b = client.post("/api/auth/forgot", json={"email":"other@example.org"})
    assert a.status_code == b.status_code == 200 and a.json() == b.json()
    assert "token" not in str(a.json()).lower()
    weak = client.post("/api/auth/reset", json={"token": captured["token"], "password": "password123"})
    assert weak.status_code == 400
    reset_client = TestClient(app)
    reset_body = {"token": captured["token"], "password": "NewMansion#82"}

    def fail_to_revoke(db, user):
        raise RuntimeError("Simulated database failure")

    with monkeypatch.context() as temporary:
        temporary.setattr(security, "revoke_all", fail_to_revoke)
        assert reset_client.post("/api/auth/reset", json=reset_body).status_code == 500

    assert client.get("/api/me").status_code == 200
    assert reset_client.post("/api/auth/reset", json=reset_body).status_code == 200
    assert client.post("/api/auth/reset", json={"token":captured["token"], "password":"AgainMansion#83"}).status_code == 400
    for session in (client, other_session):
        assert session.get("/api/me").status_code == 401
        assert session.post("/api/auth/refresh").status_code == 401
    assert client.post("/api/auth/login", json={"email":"p@example.org", "password":"NewMansion#82"}).status_code == 200
    db = SessionLocal()
    try:
        row = db.query(ResetToken).filter_by(token_hash=digest(captured["token"])).one()
        assert row.used_at is not None
        assert captured["token"] not in row.token_hash
    finally:
        db.close()


def test_account_validation_does_not_echo_passwords_or_reset_tokens():
    client = TestClient(app)
    overlong_password = "synthetic-password-" + "x" * 256
    reset_token = "synthetic-reset-token"
    responses = [
        client.post("/api/auth/login", json={
            "email": "player@example.org", "password": overlong_password,
        }),
        client.post("/api/auth/reset", json={
            "token": reset_token, "password": overlong_password,
        }),
        client.post("/api/auth/reset", content='{"token": "' + reset_token,
                    headers={"content-type": "application/json"}),
    ]
    for response in responses:
        assert response.status_code == 422
        assert response.json() == {"message": "Check the submitted account details and try again.", "code": 422}
        assert overlong_password not in response.text
        assert reset_token not in response.text


def test_sixth_failed_login_is_rate_limited_with_retry_after(monkeypatch):
    from gateway import accounts, config, limits

    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    clock = [1000.0]
    monkeypatch.setattr(limits, "time", lambda: clock[0])
    monkeypatch.setitem(config.LIMITS, "login", (5, 2))
    client = TestClient(app)
    body = {"email": "not-a-real-user@example.org", "password": "WrongPassword#81"}
    for _ in range(5):
        assert client.post("/api/auth/login", json=body).status_code == 401

    def unexpected_verification(*_):
        raise AssertionError("A rate-limited request must not reach password verification")

    with monkeypatch.context() as blocked:
        blocked.setattr(accounts, "login", unexpected_verification)
        response = client.post("/api/auth/login", json=body)
        assert response.status_code == 429
        assert response.headers["retry-after"] == "2"

    clock[0] += 2
    assert client.post("/api/auth/login", json=body).status_code == 401


def test_forgot_limit_uses_peer_ip_across_email_addresses(monkeypatch):
    from gateway import config

    monkeypatch.setitem(config.LIMITS, "forgot", (1, 60))
    client = TestClient(app)
    first = client.post("/api/auth/forgot", json={"email": "first-missing@example.org"})
    again = client.post("/api/auth/forgot", json={"email": "second-missing@example.org"},
                        headers={"X-Forwarded-For": "192.0.2.10"})
    assert first.status_code == 200
    assert again.status_code == 429
    assert int(again.headers["retry-after"]) > 0


def test_expired_reset_token_is_rejected():
    from gateway.db import SessionLocal, ResetToken, User, now
    from gateway.accounts import digest
    from datetime import timedelta

    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    client = TestClient(app)
    client.post("/api/auth/register", json={"email":"p@example.org", "username":"player_x", "password":"RainyMansion#47", "password_again":"RainyMansion#47"})
    db = SessionLocal()
    try:
        user = db.query(User).filter_by(email="p@example.org").one()
        db.add(ResetToken(token_hash=digest("expired-token"), user_id=user.id, expires_at=now() - timedelta(minutes=31)))
        db.commit()
    finally:
        db.close()
    assert client.post("/api/auth/reset", json={"token":"expired-token", "password":"NewMansion#82"}).status_code == 400
