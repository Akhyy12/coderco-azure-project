"""Allt som pratar med PostgreSQL ligger här.

Tabeller (se migrations/):
  applications  – en rad per ansökan (ett kort på tavlan)
  events        – tidslinjen: skapad, statusbyten, anteckningar, intervjuer
  interviews    – inbokade intervjuer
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
    "saved": "Sparad",
    "applied": "Sökt",
    "interview": "Intervju",
    "offer": "Erbjudande",
    "rejected": "Nej",
}
WORK_MODES = {"onsite": "På plats", "hybrid": "Hybrid", "remote": "Distans"}
INTERVIEW_KINDS = {
    "phone": "Telefon",
    "video": "Video",
    "onsite": "På plats",
    "technical": "Tekniskt test",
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
                log(f"Kör migration {path.name}")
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


def create_application(data, status, platsbanken_id=None):
    conn = get_conn()
    with conn.transaction():
        row = conn.execute(
            f"""INSERT INTO applications ({", ".join(FIELDS)}, status, platsbanken_id, position, workspace)
                VALUES ({", ".join(["%s"] * len(FIELDS))}, %s, %s, %s, %s) RETURNING id""",
            [data[f] for f in FIELDS] + [status, platsbanken_id, _bottom_of(conn, status), ws()],
        ).fetchone()
        app_id = row["id"]
        add_event(app_id, "imported" if platsbanken_id else "created", conn=conn)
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


# ---------- Påminnelser (körs av reminders.py, utanför Flask) ----------

def interviews_to_remind(conn):
    return conn.execute(
        INTERVIEW_SQL + """
         WHERE a.workspace = 'owner'
           AND i.reminded_at IS NULL
           AND i.starts_at > now()
           AND i.starts_at < now() + interval '26 hours'
         ORDER BY i.starts_at"""
    ).fetchall()


def follow_ups_to_remind(conn, days):
    return conn.execute(
        """SELECT a.id, a.company, a.role, max(e.created_at) AS last_activity_at
             FROM applications a
             JOIN events e ON e.application_id = a.id AND e.kind <> 'reminder'
            WHERE a.workspace = 'owner'
              AND a.status = 'applied'
              AND (a.followed_up_at IS NULL OR a.followed_up_at < now() - make_interval(days => %s))
            GROUP BY a.id
           HAVING max(e.created_at) < now() - make_interval(days => %s)
            ORDER BY last_activity_at""",
        [days, days],
    ).fetchall()


def mark_interview_reminded(conn, interview_id):
    conn.execute("UPDATE interviews SET reminded_at = now() WHERE id = %s", [interview_id])


def mark_followed_up(conn, app_id):
    conn.execute("UPDATE applications SET followed_up_at = now() WHERE id = %s", [app_id])
    add_event(app_id, "reminder", body="Påminnelse om uppföljning skickad", conn=conn)


# ---------- Kontakter ----------

CONTACT_FIELDS = ["name", "company", "title", "email", "phone", "linkedin", "notes", "last_contacted_on"]


def list_contacts():
    return get_conn().execute(
        """SELECT c.*, count(ac.application_id) AS application_count
             FROM contacts c LEFT JOIN application_contacts ac ON ac.contact_id = c.id
            WHERE c.workspace = %s
            GROUP BY c.id
            ORDER BY c.last_contacted_on DESC NULLS LAST, c.name""",
        [ws()],
    ).fetchall()


def get_contact(contact_id):
    return get_conn().execute(
        "SELECT * FROM contacts WHERE id = %s AND workspace = %s", [contact_id, ws()]
    ).fetchone()


def create_contact(data):
    row = get_conn().execute(
        f"""INSERT INTO contacts ({", ".join(CONTACT_FIELDS)}, workspace)
            VALUES ({", ".join(["%s"] * len(CONTACT_FIELDS))}, %s) RETURNING id""",
        [data[f] for f in CONTACT_FIELDS] + [ws()],
    ).fetchone()
    return row["id"]


def update_contact(contact_id, data):
    sets = ", ".join(f"{f} = %s" for f in CONTACT_FIELDS)
    get_conn().execute(
        f"UPDATE contacts SET {sets} WHERE id = %s AND workspace = %s",
        [data[f] for f in CONTACT_FIELDS] + [contact_id, ws()],
    )


def delete_contact(contact_id):
    get_conn().execute("DELETE FROM contacts WHERE id = %s AND workspace = %s", [contact_id, ws()])


def contacts_for(app_id):
    return get_conn().execute(
        """SELECT c.* FROM contacts c
             JOIN application_contacts ac ON ac.contact_id = c.id
            WHERE ac.application_id = %s ORDER BY c.name""",
        [app_id],
    ).fetchall()


def applications_for_contact(contact_id):
    return get_conn().execute(
        """SELECT a.id, a.company, a.role, a.status FROM applications a
             JOIN application_contacts ac ON ac.application_id = a.id
            WHERE ac.contact_id = %s ORDER BY a.updated_at DESC""",
        [contact_id],
    ).fetchall()


def link_contact(app_id, contact_id):
    """Båda id:na måste redan vara kontrollerade mot arbetsytan."""
    conn = get_conn()
    with conn.transaction():
        conn.execute(
            "INSERT INTO application_contacts (application_id, contact_id) VALUES (%s, %s)"
            " ON CONFLICT DO NOTHING",
            [app_id, contact_id],
        )
        conn.execute(
            "UPDATE contacts SET last_contacted_on = coalesce(last_contacted_on, current_date) WHERE id = %s",
            [contact_id],
        )


def unlink_contact(app_id, contact_id):
    get_conn().execute(
        "DELETE FROM application_contacts WHERE application_id = %s AND contact_id = %s",
        [app_id, contact_id],
    )


# ---------- Dokument ----------

def documents_for(app_id):
    return get_conn().execute(
        "SELECT * FROM documents WHERE application_id = %s ORDER BY uploaded_at DESC", [app_id]
    ).fetchall()


def get_document(document_id):
    return get_conn().execute(
        """SELECT d.* FROM documents d JOIN applications a ON a.id = d.application_id
            WHERE d.id = %s AND a.workspace = %s""",
        [document_id, ws()],
    ).fetchone()


def add_document(app_id, kind, filename, blob_name, content_type, size_bytes):
    conn = get_conn()
    with conn.transaction():
        conn.execute(
            """INSERT INTO documents (application_id, kind, filename, blob_name, content_type, size_bytes)
               VALUES (%s, %s, %s, %s, %s, %s)""",
            [app_id, kind, filename, blob_name, content_type, size_bytes],
        )
        add_event(app_id, "document", body=filename, conn=conn)


def delete_document(document_id):
    get_conn().execute("DELETE FROM documents WHERE id = %s", [document_id])


def blob_names_for_application(app_id):
    rows = get_conn().execute("SELECT blob_name FROM documents WHERE application_id = %s", [app_id]).fetchall()
    return [r["blob_name"] for r in rows]


# ---------- Sök (Ctrl+K) ----------

def search_index():
    """Allt kommandomenyn kan hoppa till, i en enda lätt fråga."""
    apps = get_conn().execute(
        "SELECT id, company, role, status FROM applications WHERE workspace = %s ORDER BY updated_at DESC",
        [ws()],
    ).fetchall()
    contacts = get_conn().execute(
        "SELECT id, name, company FROM contacts WHERE workspace = %s ORDER BY name", [ws()]
    ).fetchall()
    return apps, contacts


# ---------- Demo och drift ----------

def delete_old_demos(conn, hours=24):
    """Tar bort demo-sandlådor äldre än ett dygn. Kontakter och allt som hör till försvinner med dem."""
    conn.execute(
        "DELETE FROM applications WHERE workspace LIKE 'demo-%%' AND created_at < now() - make_interval(hours => %s)",
        [hours],
    )
    conn.execute(
        "DELETE FROM contacts WHERE workspace LIKE 'demo-%%' AND created_at < now() - make_interval(hours => %s)",
        [hours],
    )
    conn.execute(
        "DELETE FROM settings WHERE workspace LIKE 'demo-%%' AND updated_at < now() - make_interval(hours => %s)",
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


# ---------- Inställningar ----------

def get_settings():
    """Inställningarna för arbetsytan. Skapas med standardvärden första gången."""
    conn = get_conn()
    conn.execute("INSERT INTO settings (workspace) VALUES (%s) ON CONFLICT DO NOTHING", [ws()])
    return conn.execute("SELECT * FROM settings WHERE workspace = %s", [ws()]).fetchone()


def set_weekly_goal(goal):
    get_settings()
    get_conn().execute(
        "UPDATE settings SET weekly_goal = %s, updated_at = now() WHERE workspace = %s", [goal, ws()]
    )


def set_calendar_token(token):
    get_settings()
    get_conn().execute(
        "UPDATE settings SET calendar_token = %s, updated_at = now() WHERE workspace = %s", [token, ws()]
    )


def workspace_for_calendar(token):
    row = get_conn().execute(
        "SELECT workspace FROM settings WHERE calendar_token = %s", [token]
    ).fetchone()
    return row["workspace"] if row else None


def calendar_interviews(workspace):
    return get_conn().execute(
        INTERVIEW_SQL + " WHERE a.workspace = %s AND i.starts_at > now() - interval '60 days'"
        " ORDER BY i.starts_at",
        [workspace],
    ).fetchall()
