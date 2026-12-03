"""Körs innan Gunicorn startar: väntar på databasen och kör nya migrationer."""
import logging
import time

import psycopg

import db

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("migrate")

for attempt in range(1, 31):
    try:
        db.migrate(log=log.info)
        log.info("Databasen är redo")
        break
    except psycopg.OperationalError as exc:  # databasen går inte att nå (än)
        if attempt == 30:
            raise SystemExit(f"Gav upp: {exc}") from exc
        log.warning("Databasen svarar inte än (försök %s/30): %s", attempt, exc)
        time.sleep(5)
