"""Allt som pratar med PostgreSQL ligger här.

Tabeller (se migrations/):
  applications  – en rad per ansökan (ett kort på tavlan)
  events        – tidslinjen: skapad, statusbyten, anteckningar, intervjuer
  interviews    – inbokade intervjuer

Varje ansökan tillhör en arbetsyta: 'owner' (din data) eller 'demo-…' (en demo-besökare).
"""
import os
import time
from pathlib import Path

import psycopg
from flask import g
from psycopg.rows import dict_row

# Stationerna i den ordning de ligger på linjen. "rejected" är ett sidospår.
STATIONS = ["saved", "applied", "interview", "offer"]
STATUSES = STATIONS + ["rejected"]
LABELS = {
    "saved": "Saved",
    "applied": "Applied",
    "interview": "Interview",
    "offer": "Offer",
    "rejected": "Rejected",
}
WORK_MODES = {"onsite": "On-site", "hybrid": "Hybrid", "remote": "Remote"}
INTERVIEW_KINDS = {
    "phone": "Phone",
    "video": "Video",
    "onsite": "On-site",
    "technical": "Technical test",
    "case": "Case",
}

MIGRATIONS_DIR = Path(__file__).parent / "migrations"


def connect():
    """Öppnar en ny anslutning med samma miljövariabler som Unleash använder."""
    return psycopg.connect(
        host=os.environ["DATABASE_HOST"],
        dbname=os.environ.get("DATABASE_NAME", "jobtracker"),
        user=os.environ["DATABASE_USERNAME"],
        password=os.environ["DATABASE_PASSWORD"],
        sslmode="require" if os.environ.get("DATABASE_SSL") == "true" else "prefer",
        connect_timeout=5,
        row_factory=dict_row,
        # autocommit: varje SELECT är klar direkt. När flera ändringar måste
        # hänga ihop använder vi conn.transaction() (allt eller inget).
        autocommit=True,
    )


def get_conn():
    """En anslutning per request, sparad i Flasks g-objekt."""
    if "db" not in g:
        g.db = connect()
    return g.db


def close_conn(_exc=None):
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()


def ws():
    """Arbetsytan för den inloggade: 'owner' för dig, 'demo-…' för en demo-besökare."""
    return g.workspace


def ping():
    with connect() as conn:
        conn.execute("SELECT 1")


# ---------- Migrationer ----------

def migrate(log=print):
    """Kör de SQL-filer i migrations/ som inte har körts än, i nummerordning.

    Varje fil körs i en egen transaktion: går något fel blir ingenting halvgjort.
    Advisory lock gör att två repliker som startar samtidigt inte krockar.
    """
    with connect() as conn:
        conn.execute("SELECT pg_advisory_lock(4242)")
        try:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS schema_migrations ("
                " version TEXT PRIMARY KEY,"
                " applied_at TIMESTAMPTZ NOT NULL DEFAULT now())"
            )
            done = {r["version"] for r in conn.execute("SELECT version FROM schema_migrations").fetchall()}
            for path in sorted(MIGRATIONS_DIR.glob("*.sql")):
                if path.stem in done:
                    continue
                log(f"Running migration {path.name}")
                with conn.transaction():
                    conn.execute(path.read_text(encoding="utf-8"))
                    conn.execute("INSERT INTO schema_migrations (version) VALUES (%s)", [path.stem])
        finally:
            conn.execute("SELECT pg_advisory_unlock(4242)")


# ---------- Ansökningar ----------

BOARD_SQL = """
    SELECT a.*,
           (SELECT max(e.created_at) FROM events e
             WHERE e.application_id = a.id AND e.kind <> 'reminder') AS last_activity_at,
           (SELECT min(i.starts_at) FROM interviews i
             WHERE i.application_id = a.id AND i.starts_at > now()) AS next_interview_at
      FROM applications a
"""


def list_applications():
    return get_conn().execute(
        BOARD_SQL + " WHERE a.workspace = %s ORDER BY a.status, a.position, a.id", [ws()]
    ).fetchall()


def get_application(app_id):
    return get_conn().execute(
        BOARD_SQL + " WHERE a.id = %s AND a.workspace = %s", [app_id, ws()]
    ).fetchone()


def count_by_status():
    rows = get_conn().execute(
        "SELECT status, count(*) AS n FROM applications WHERE workspace = %s GROUP BY status", [ws()]
    ).fetchall()
    counts = {s: 0 for s in STATUSES}
    for row in rows:
        counts[row["status"]] = row["n"]
    return counts


def all_tags():
    rows = get_conn().execute(
        "SELECT DISTINCT unnest(tags) AS tag FROM applications WHERE workspace = %s ORDER BY 1", [ws()]
    ).fetchall()
    return [r["tag"] for r in rows]


FIELDS = [
    "company", "role", "location", "work_mode", "salary", "deadline",
    "applied_on", "link", "contact", "tags", "notes",
]


def _bottom_of(conn, status):
    row = conn.execute(
        "SELECT coalesce(max(position), 0) + 1024 AS pos FROM applications"
        " WHERE status = %s AND workspace = %s",
        [status, ws()],
    ).fetchone()
    return row["pos"]


def create_application(data, status):
    conn = get_conn()
    with conn.transaction():
        row = conn.execute(
            f"""INSERT INTO applications ({", ".join(FIELDS)}, status, position, workspace)
                VALUES ({", ".join(["%s"] * len(FIELDS))}, %s, %s, %s) RETURNING id""",
            [data[f] for f in FIELDS] + [status, _bottom_of(conn, status), ws()],
        ).fetchone()
        app_id = row["id"]
        add_event(app_id, "created", conn=conn)
        add_event(app_id, "status", status=status, conn=conn)
    return app_id


def update_application(app_id, data):
    conn = get_conn()
    sets = ", ".join(f"{f} = %s" for f in FIELDS)
    conn.execute(
        f"UPDATE applications SET {sets}, updated_at = now() WHERE id = %s AND workspace = %s",
        [data[f] for f in FIELDS] + [app_id, ws()],
    )


def move_application(app_id, status, position=None):
    """Flyttar ett kort: ny kolumn och/eller ny plats i kolumnen."""
    conn = get_conn()
    with conn.transaction():
        current = conn.execute(
            "SELECT status FROM applications WHERE id = %s AND workspace = %s FOR UPDATE",
            [app_id, ws()],
        ).fetchone()
        if position is None:
            position = _bottom_of(conn, status)
        conn.execute(
            "UPDATE applications SET status = %s, position = %s, updated_at = now() WHERE id = %s",
            [status, position, app_id],
        )
        if current["status"] != status:
            if status == "applied":
                conn.execute(
                    "UPDATE applications SET applied_on = current_date"
                    " WHERE id = %s AND applied_on IS NULL",
                    [app_id],
                )
            add_event(app_id, "status", status=status, conn=conn)
    return current["status"] != status


def delete_application(app_id):
    get_conn().execute("DELETE FROM applications WHERE id = %s AND workspace = %s", [app_id, ws()])


# ---------- Tidslinje ----------

def add_event(app_id, kind, status=None, body=None, conn=None):
    (conn or get_conn()).execute(
        "INSERT INTO events (application_id, kind, status, body) VALUES (%s, %s, %s, %s)",
        [app_id, kind, status, body],
    )


def events_for(app_id):
    return get_conn().execute(
        "SELECT kind, status, body, created_at FROM events"
        " WHERE application_id = %s ORDER BY created_at DESC, id DESC",
        [app_id],
    ).fetchall()


def status_events():
    """Alla statusbyten, används av statistiken."""
    return get_conn().execute(
        "SELECT e.application_id, e.status, e.created_at AS changed_at"
        "  FROM events e JOIN applications a ON a.id = e.application_id"
        " WHERE e.kind = 'status' AND a.workspace = %s"
        " ORDER BY e.application_id, e.created_at, e.id",
        [ws()],
    ).fetchall()


# ---------- Intervjuer ----------

INTERVIEW_SQL = """
    SELECT i.*, a.company, a.role, a.status AS application_status
      FROM interviews i JOIN applications a ON a.id = i.application_id
"""


def create_interview(app_id, data):
    conn = get_conn()
    with conn.transaction():
        conn.execute(
            """INSERT INTO interviews (application_id, starts_at, kind, with_whom, location, prep)
               VALUES (%s, %s, %s, %s, %s, %s)""",
            [app_id, data["starts_at"], data["kind"], data["with_whom"], data["location"], data["prep"]],
        )
        add_event(app_id, "interview", body=INTERVIEW_KINDS[data["kind"]], conn=conn)


def interviews_for(app_id):
    return get_conn().execute(
        INTERVIEW_SQL + " WHERE i.application_id = %s ORDER BY i.starts_at", [app_id]
    ).fetchall()


def upcoming_interviews(days=None):
    sql = INTERVIEW_SQL + " WHERE a.workspace = %s AND i.starts_at > now() - interval '2 hours'"
    if days:
        sql += f" AND i.starts_at < now() + interval '{int(days)} days'"
    return get_conn().execute(sql + " ORDER BY i.starts_at", [ws()]).fetchall()


def past_interviews():
    return get_conn().execute(
        INTERVIEW_SQL + " WHERE a.workspace = %s AND i.starts_at <= now() - interval '2 hours'"
        " ORDER BY i.starts_at DESC",
        [ws()],
    ).fetchall()


def get_interview(interview_id):
    return get_conn().execute(
        INTERVIEW_SQL + " WHERE i.id = %s AND a.workspace = %s", [interview_id, ws()]
    ).fetchone()


def save_outcome(interview_id, outcome):
    # get_interview() har redan kollat att intervjun tillhör rätt arbetsyta.
    get_conn().execute("UPDATE interviews SET outcome = %s WHERE id = %s", [outcome, interview_id])


def delete_interview(interview_id):
    get_conn().execute("DELETE FROM interviews WHERE id = %s", [interview_id])


# ---------- Demo och drift ----------

def delete_old_demos(conn, hours=24):
    """Tar bort demo-sandlådor äldre än ett dygn. Intervjuer och tidslinje försvinner med dem."""
    conn.execute(
        "DELETE FROM applications WHERE workspace LIKE 'demo-%%' AND created_at < now() - make_interval(hours => %s)",
        [hours],
    )


def status_info():
    """Siffror till /status. Inga personuppgifter, bara driftdata."""
    conn = get_conn()
    started = time.perf_counter()
    conn.execute("SELECT 1")
    latency_ms = (time.perf_counter() - started) * 1000
    row = conn.execute(
        """SELECT current_setting('server_version') AS version,
                  (SELECT count(*) FROM applications WHERE workspace LIKE 'demo-%%') AS demo_rows,
                  (SELECT count(DISTINCT workspace) FROM applications WHERE workspace LIKE 'demo-%%') AS demos"""
    ).fetchone()
    migrations = conn.execute(
        "SELECT version, applied_at FROM schema_migrations ORDER BY version"
    ).fetchall()
    return {"latency_ms": latency_ms, **row, "migrations": migrations}
