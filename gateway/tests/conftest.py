import os
import secrets
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest


# Gateway tests reset database tables. Use a disposable database even when .env exists.
_test_database = TemporaryDirectory(prefix="ai-arcade-tests-")
os.environ["DATABASE_URL"] = f"sqlite:///{Path(_test_database.name, 'arcade.db').as_posix()}"
os.environ["JWT_SECRET"] = secrets.token_urlsafe(48)
os.environ["INTERNAL_SECRET"] = secrets.token_urlsafe(48)
os.environ["REDIS_URL"] = ""


@pytest.fixture(autouse=True)
def isolate_local_rate_limits(monkeypatch):
    from gateway import limits

    monkeypatch.setattr(limits, "_windows", {})
    monkeypatch.setattr(limits, "_daily_actions", {})
    monkeypatch.setattr(limits, "_daily_date", "")


def pytest_sessionfinish():
    database = sys.modules.get("gateway.db")
    if database is not None:
        database.engine.dispose()
    _test_database.cleanup()
