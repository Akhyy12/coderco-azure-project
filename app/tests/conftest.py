import os
import sys

import pytest

# Appen läser de här när den importeras, så de måste sättas först.
os.environ.setdefault("SECRET_KEY", "test-secret")
os.environ.setdefault("APP_PASSWORD", "test-password")
os.environ.setdefault("COOKIE_SECURE", "false")
os.environ.pop("UNLEASH_URL", None)  # inga riktiga flaggor i tester
os.environ.setdefault("UPLOAD_DIR", os.path.join(os.path.dirname(__file__), ".uploads"))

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
        pytest.skip("DATABASE_HOST saknas – kör med en PostgreSQL (CI gör det)")
    import db

    db.migrate(log=lambda *_: None)
    with db.connect() as conn:
        conn.execute("TRUNCATE applications, events, interviews, contacts, documents, settings RESTART IDENTITY CASCADE")
    return db


@pytest.fixture
def client(app_module, db_ready):
    client = app_module.app.test_client()
    client.get("/logga-in")  # ger en CSRF-token i sessionen
    with client.session_transaction() as s:
        token = s["csrf"]
    client.post("/logga-in", data={"password": "test-password", "csrf": token})
    with client.session_transaction() as s:
        client.csrf = s["csrf"]
    return client
