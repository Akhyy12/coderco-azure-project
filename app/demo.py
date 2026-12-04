"""Demo-sandlådan: exempeldata för den som klickar på "Prova demot".

Varje besökare får en egen arbetsyta. Ingen ser någon annans demo,
och ingen demo kan se din riktiga data ('owner').
"""
import secrets
from datetime import date, timedelta

DEMO_APPLICATIONS = [
    # företag, roll, status, ort, arbetssätt, taggar, dagar sedan [skapad, sökt, intervju, svar]
    ("Nordlink Energi", "Cloud Engineer", "saved", "Västerås", "hybrid", ["azure", "terraform"], [2], 5),
    ("Kvarnby Logistik", "DevOps Engineer", "saved", "Malmö", "onsite", ["kubernetes"], [4], None),
    ("Fjällsjö Bank", "Platform Engineer", "applied", "Stockholm", "hybrid", ["azure", "devops"], [14, 12], None),
    ("Sundsvik Spel", "Site Reliability Engineer", "applied", "Göteborg", "remote", ["sre", "linux"], [5, 4], None),
    ("Ekholm & Co", "Operations Technician", "applied", "Uppsala", "onsite", ["operations"], [20, 18], None),
    ("Läntrafiken Data", "DevOps Engineer", "interview", "Solna", "hybrid", ["azure", "ci/cd"], [16, 15, 4], None),
    ("Tallgren Medtech", "Infrastructure Engineer", "offer", "Lund", "hybrid", ["terraform"], [40, 38, 28, 7], None),
    ("Brofors Telecom", "Cloud Operations", "rejected", "Kista", "onsite", ["networking"], [33, 31, 19], None),
]


def new_workspace():
    return "demo-" + secrets.token_hex(8)


def seed(conn, workspace):
    """Fyller en ny arbetsyta med exempeldata. Körs i en transaktion av anroparen."""
    today = date.today()
    ids = {}
    for pos, (company, role, status, location, mode, tags, days, deadline_in) in enumerate(DEMO_APPLICATIONS):
        steps = ["saved", "applied", "interview", "offer"][: len(days)] if status != "rejected" else ["applied", "interview", "rejected"]
        if status == "rejected":
            applied_on = today - timedelta(days=days[0])
        else:
            applied_on = today - timedelta(days=days[1]) if len(days) > 1 else None
        row = conn.execute(
            """INSERT INTO applications (workspace, company, role, status, location, work_mode, tags,
                                         applied_on, deadline, position, created_at, updated_at)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                       now() - make_interval(days => %s), now() - make_interval(days => %s))
               RETURNING id""",
            [workspace, company, role, status, location, mode, tags, applied_on,
             today + timedelta(days=deadline_in) if deadline_in else None,
             (pos + 1) * 1024, days[0], days[-1]],
        ).fetchone()
        app_id = row["id"]
        ids[company] = app_id
        conn.execute(
            "INSERT INTO events (application_id, kind, created_at) VALUES (%s, 'created', now() - make_interval(days => %s))",
            [app_id, days[0]],
        )
        for step, ago in zip(steps, days):
            conn.execute(
                "INSERT INTO events (application_id, kind, status, created_at)"
                " VALUES (%s, 'status', %s, now() - make_interval(days => %s))",
                [app_id, step, ago],
            )

    lantrafiken = ids["Läntrafiken Data"]
    conn.execute(
        """UPDATE applications SET contact = 'Maria Ek, recruiter',
                  notes = 'Team of eight running the ticketing platform. Azure, Terraform and GitHub Actions.',
                  salary = 'Individual salary',
                  link = 'https://example.com/jobs/devops-engineer'
            WHERE id = %s""",
        [lantrafiken],
    )
    conn.execute(
        """INSERT INTO interviews (application_id, starts_at, kind, with_whom, location, prep)
           VALUES (%s, date_trunc('day', now()) + interval '2 days 10 hours', 'technical',
                   'The team lead and a developer', 'Teams',
                   'Walk through the CI/CD pipeline in my project. Prepare an incident I solved and what I learned.')""",
        [lantrafiken],
    )
    conn.execute(
        """INSERT INTO interviews (application_id, starts_at, kind, with_whom, outcome)
           VALUES (%s, now() - interval '4 days', 'phone', 'Maria Ek',
                   'Short call, about 20 min. They liked that I built the whole chain myself.')""",
        [lantrafiken],
    )
    conn.execute(
        "INSERT INTO events (application_id, kind, body, created_at) VALUES (%s, 'note', %s, now() - interval '3 days')",
        [lantrafiken, "Maria called back, they want to move on with a technical interview."],
    )
