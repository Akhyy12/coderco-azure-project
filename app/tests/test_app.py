"""Tests against a real PostgreSQL. Skipped if no database is available."""
import re

from flags import flags


def create(client, company="Smartoptics", status="saved", **extra):
    data = {"company": company, "role": "IT Ops", "status": status, "csrf": client.csrf}
    data.update(extra)
    r = client.post("/new", data=data)
    assert r.status_code == 302, r.get_data(as_text=True)
    return int(re.search(r"/applications/(\d+)", r.headers["Location"]).group(1))


def test_login_required(client, app_module):
    r = app_module.app.test_client().get("/board")
    assert r.status_code == 302
    assert "/login" in r.headers["Location"]


def test_wrong_password(app_module, db_ready):
    c = app_module.app.test_client()
    c.get("/login")
    with c.session_transaction() as s:
        token = s["csrf"]
    r = c.post("/login", data={"password": "fel", "csrf": token})
    assert r.status_code == 401


def test_open_redirect_is_blocked(app_module, db_ready):
    c = app_module.app.test_client()
    c.get("/login")
    with c.session_transaction() as s:
        token = s["csrf"]
    r = c.post("/login?next=//evil.example", data={"password": "test-password", "csrf": token})
    assert r.headers["Location"] == "/board"


def test_post_without_csrf_is_rejected(client):
    assert client.post("/new", data={"company": "X", "role": "Y"}).status_code == 400
    r = client.post("/api/applications/1/move", json={"status": "applied"})
    assert r.status_code == 400


def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json["status"] == "GOOD"


def test_board_shows_cards_in_columns(client):
    create(client, "Smartoptics", tags="azure, devops")
    create(client, "Volvo", status="applied")
    page = client.get("/board").get_data(as_text=True)
    assert "Smartoptics" in page and "Volvo" in page
    assert 'data-filter-tag="azure"' in page


def test_drag_card_to_new_column(client):
    app_id = create(client)
    r = client.post(f"/api/applications/{app_id}/move", json={"status": "applied", "before": None, "after": None},
                    headers={"X-CSRF-Token": client.csrf})
    assert r.status_code == 200
    assert r.json["moved"] is True
    assert r.json["counts"]["applied"] == 1
    detail = client.get(f"/applications/{app_id}").get_data(as_text=True)
    assert "Moved to <strong>Applied</strong>" in detail

    r = client.post(f"/api/applications/{app_id}/move", json={"status": "månen"},
                    headers={"X-CSRF-Token": client.csrf})
    assert r.status_code == 400


def test_reorder_within_column(client):
    a = create(client, "A")
    b = create(client, "B")
    r = client.post(f"/api/applications/{b}/move", json={"status": "saved", "before": None, "after": 1024},
                    headers={"X-CSRF-Token": client.csrf})
    assert r.json["moved"] is False
    page = client.get("/board").get_data(as_text=True)
    assert page.index('data-id="%s"' % b) < page.index('data-id="%s"' % a)


def test_move_delete_and_timeline(client):
    app_id = create(client)
    client.post(f"/applications/{app_id}/move", data={"status": "applied", "csrf": client.csrf})
    client.post(f"/applications/{app_id}/notes", data={"body": "Ringde Stina", "csrf": client.csrf})
    page = client.get(f"/applications/{app_id}").get_data(as_text=True)
    assert "Ringde Stina" in page
    assert "Move to Interview" in page

    assert client.post(f"/applications/{app_id}/delete", data={"csrf": client.csrf}).status_code == 302
    assert client.get(f"/applications/{app_id}").status_code == 404


def test_book_interview_moves_application(client):
    app_id = create(client, status="applied")
    r = client.post(f"/applications/{app_id}/interviews", data={
        "day": "2030-01-15", "time": "10:00", "kind": "video", "prep": "Läs på om DWDM", "csrf": client.csrf})
    assert r.status_code == 302
    page = client.get(f"/applications/{app_id}").get_data(as_text=True)
    assert "Läs på om DWDM" in page
    assert "badge-interview" in page
    assert "Smartoptics" in client.get("/interviews").get_data(as_text=True)

    interview_id = re.search(r"/interviews/(\d+)\.ics", page).group(1)
    ics = client.get(f"/interviews/{interview_id}.ics")
    assert ics.mimetype == "text/calendar"


def test_bad_interview_shows_error(client):
    app_id = create(client)
    r = client.post(f"/applications/{app_id}/interviews", data={"day": "", "time": "", "kind": "video", "csrf": client.csrf})
    assert r.status_code == 422
    assert "Choose both a date and a time" in r.get_data(as_text=True)


def test_validation_error_keeps_input(client):
    r = client.post("/new", data={"company": "", "role": "DevOps", "csrf": client.csrf})
    assert r.status_code == 422
    assert "Enter the company" in r.get_data(as_text=True)


def test_overview_with_and_without_statistics(client):
    create(client, status="applied")
    assert "Upcoming interviews" in client.get("/overview").get_data(as_text=True)
    flags.overrides["show-statistics"] = True
    page = client.get("/overview").get_data(as_text=True)
    assert "Applications sent per week" in page


def test_maintenance_mode_blocks_writes(client):
    flags.overrides["maintenance-mode"] = True
    client.post("/new", data={"company": "Spärrad", "role": "Y", "csrf": client.csrf})
    page = client.get("/board").get_data(as_text=True)
    assert "Maintenance in progress" in page
    assert "Spärrad" not in page
    r = client.post("/api/applications/1/move", json={"status": "applied"}, headers={"X-CSRF-Token": client.csrf})
    assert r.status_code == 503


def test_csv_export_follows_flag(client):
    assert client.get("/export.csv").status_code == 404
    flags.overrides["csv-export"] = True
    r = client.get("/export.csv")
    assert r.status_code == 200
    assert r.mimetype == "text/csv"


# ---------- landing page, demo and status ----------

def anon(app_module):
    c = app_module.app.test_client()
    c.get("/")
    with c.session_transaction() as s:
        c.csrf = s["csrf"]
    return c


def test_demo_shows_exit_instead_of_log_out(app_module, db_ready):
    visitor = anon(app_module)
    visitor.post("/demo", data={"csrf": visitor.csrf})
    page = visitor.get("/board").get_data(as_text=True)
    assert "Exit demo" in page and "Log out" not in page
    with visitor.session_transaction() as s:
        token = s["csrf"]
    assert visitor.post("/logout", data={"csrf": token}).headers["Location"] == "/"


def test_landing_is_public_and_logged_in_goes_to_board(client, app_module):
    page = anon(app_module).get("/")
    assert page.status_code == 200
    assert "Try the demo" in page.get_data(as_text=True)
    assert client.get("/").headers["Location"] == "/board"


def test_demo_gets_its_own_sandbox(client, app_module):
    create(client, "Min hemliga ansökan")
    visitor = anon(app_module)
    r = visitor.post("/demo", data={"csrf": visitor.csrf})
    assert r.headers["Location"] == "/board"
    board = visitor.get("/board").get_data(as_text=True)
    assert "Läntrafiken Data" in board
    assert "Min hemliga ansökan" not in board
    assert "You are trying a demo" in board
    # The owner does not see the demo data
    assert "Läntrafiken Data" not in client.get("/board").get_data(as_text=True)


def test_demo_cannot_open_owner_data(client, app_module):
    secret_id = create(client, "Hemlig")
    visitor = anon(app_module)
    visitor.post("/demo", data={"csrf": visitor.csrf})
    with visitor.session_transaction() as s:
        token = s["csrf"]
    assert visitor.get(f"/applications/{secret_id}").status_code == 404
    r = visitor.post(f"/api/applications/{secret_id}/move", json={"status": "offer"}, headers={"X-CSRF-Token": token})
    assert r.status_code == 404
    assert visitor.post(f"/applications/{secret_id}/delete", data={"csrf": token}).status_code == 404


def test_demo_rate_limit(app_module, db_ready):
    app_module._demo_starts.clear()
    visitor = anon(app_module)
    for _ in range(app_module.DEMO_LIMIT):
        visitor.post("/demo", data={"csrf": visitor.csrf})
        with visitor.session_transaction() as s:
            visitor.csrf = s["csrf"]
    assert visitor.post("/demo", data={"csrf": visitor.csrf}).status_code == 429
    app_module._demo_starts.clear()


def test_status_page_is_public(app_module, db_ready):
    c = app_module.app.test_client()
    page = c.get("/status")
    assert page.status_code == 200
    assert "All systems operational" in page.get_data(as_text=True)
    data = c.get("/status.json").json
    assert data["checks"]["database"]["ok"] is True
    assert "005_simplify" in data["migrations"]
    assert "maintenance-mode" in data["flags"]


def test_old_session_without_workspace_must_log_in_again(app_module, db_ready):
    c = app_module.app.test_client()
    with c.session_transaction() as s:
        s["logged_in"] = True  # like a cookie from an older version
    r = c.get("/overview")
    assert r.status_code == 302 and "/login" in r.headers["Location"]
