"""Runs before Gunicorn starts: waits for the database and runs new migrations."""
import logging
import time

import psycopg

import db

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("migrate")

for attempt in range(1, 31):
    try:
        db.migrate(log=log.info)
        log.info("The database is ready")
        break
    except psycopg.OperationalError as exc:  # the database is not reachable (yet)
        if attempt == 30:
            raise SystemExit(f"Gave up: {exc}") from exc
        log.warning("The database is not responding yet (attempt %s/30): %s", attempt, exc)
        time.sleep(5)
