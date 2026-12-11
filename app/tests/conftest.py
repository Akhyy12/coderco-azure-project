import os
import sys

import pytest

# The app reads these on import, so they must be set first.
os.environ.setdefault("SECRET_KEY", "test-secret")
os.environ.setdefault("APP_PASSWORD", "test-password")
os.environ.setdefault("COOKIE_SECURE", "false")
os.environ.pop("UNLEASH_URL", None)  # no real flags in tests

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

HAS_DB = bool(os.environ.get("DATABASE_HOST"))


@pytest.fixture
def app_module():
    import app as app_module
    from flags import flags

    flags.overrides.clear()
    yield app_module
    flags.overrides.clear()


@pytest.fixture
def db_ready(app_module):
    if not HAS_DB:
        pytest.skip("DATABASE_HOST is not set, run with a PostgreSQL (CI does)")
    import db

    db.migrate(log=lambda *_: None)
    with db.connect() as conn:
        conn.execute("TRUNCATE applications, events, interviews RESTART IDENTITY CASCADE")
    return db


@pytest.fixture
def client(app_module, db_ready):
    client = app_module.app.test_client()
    client.get("/login")  # puts a CSRF token in the session
    with client.session_transaction() as s:
        token = s["csrf"]
    client.post("/login", data={"password": "test-password", "csrf": token})
    with client.session_transaction() as s:
        client.csrf = s["csrf"]
    return client
