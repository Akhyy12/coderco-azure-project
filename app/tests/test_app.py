"""Tester mot riktig PostgreSQL. Hoppas över om ingen databas finns."""
import re

from flags import flags


def create(client, company="Smartoptics", status="saved", **extra):
    data = {"company": company, "role": "IT Ops", "status": status, "csrf": client.csrf}
    data.update(extra)
    r = client.post("/ny", data=data)
    assert r.status_code == 302, r.get_data(as_text=True)
    return int(re.search(r"/ansokan/(\d+)", r.headers["Location"]).group(1))


def test_login_required(client, app_module):
    r = app_module.app.test_client().get("/tavla")
    assert r.status_code == 302
    assert "/logga-in" in r.headers["Location"]


def test_wrong_password(app_module, db_ready):
    c = app_module.app.test_client()
    c.get("/logga-in")
    with c.session_transaction() as s:
        token = s["csrf"]
    r = c.post("/logga-in", data={"password": "fel", "csrf": token})
    assert r.status_code == 401


def test_open_redirect_is_blocked(app_module, db_ready):
    c = app_module.app.test_client()
    c.get("/logga-in")
    with c.session_transaction() as s:
        token = s["csrf"]
    r = c.post("/logga-in?next=//evil.example", data={"password": "test-password", "csrf": token})
    assert r.headers["Location"] == "/tavla"


def test_post_without_csrf_is_rejected(client):
    assert client.post("/ny", data={"company": "X", "role": "Y"}).status_code == 400
    r = client.post("/api/ansokan/1/flytta", json={"status": "applied"})
    assert r.status_code == 400


def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json["status"] == "GOOD"


def test_board_shows_cards_in_columns(client):
    create(client, "Smartoptics", tags="azure, devops")
    create(client, "Volvo", status="applied")
    page = client.get("/tavla").get_data(as_text=True)
    assert "Smartoptics" in page and "Volvo" in page
    assert 'data-filter-tag="azure"' in page


def test_drag_card_to_new_column(client):
    app_id = create(client)
    r = client.post(f"/api/ansokan/{app_id}/flytta", json={"status": "applied", "before": None, "after": None},
                    headers={"X-CSRF-Token": client.csrf})
    assert r.status_code == 200
    assert r.json["moved"] is True
    assert r.json["counts"]["applied"] == 1
    detail = client.get(f"/ansokan/{app_id}").get_data(as_text=True)
    assert "Flyttad till <strong>Sökt</strong>" in detail

    r = client.post(f"/api/ansokan/{app_id}/flytta", json={"status": "månen"},
                    headers={"X-CSRF-Token": client.csrf})
    assert r.status_code == 400


def test_reorder_within_column(client):
    a = create(client, "A")
    b = create(client, "B")
    r = client.post(f"/api/ansokan/{b}/flytta", json={"status": "saved", "before": None, "after": 1024},
                    headers={"X-CSRF-Token": client.csrf})
    assert r.json["moved"] is False
    page = client.get("/tavla").get_data(as_text=True)
    assert page.index('data-id="%s"' % b) < page.index('data-id="%s"' % a)


def test_move_delete_and_timeline(client):
    app_id = create(client)
    client.post(f"/ansokan/{app_id}/flytta", data={"status": "applied", "csrf": client.csrf})
    client.post(f"/ansokan/{app_id}/anteckning", data={"body": "Ringde Stina", "csrf": client.csrf})
    page = client.get(f"/ansokan/{app_id}").get_data(as_text=True)
    assert "Ringde Stina" in page
    assert "Flytta till Intervju" in page

    assert client.post(f"/ansokan/{app_id}/ta-bort", data={"csrf": client.csrf}).status_code == 302
    assert client.get(f"/ansokan/{app_id}").status_code == 404


def test_book_interview_moves_application(client):
    app_id = create(client, status="applied")
    r = client.post(f"/ansokan/{app_id}/intervju", data={
        "day": "2030-01-15", "time": "10:00", "kind": "video", "prep": "Läs på om DWDM", "csrf": client.csrf})
    assert r.status_code == 302
    page = client.get(f"/ansokan/{app_id}").get_data(as_text=True)
    assert "Läs på om DWDM" in page
    assert "badge-interview" in page
    assert "Smartoptics" in client.get("/intervjuer").get_data(as_text=True)

    interview_id = re.search(r"/intervju/(\d+)\.ics", page).group(1)
    ics = client.get(f"/intervju/{interview_id}.ics")
    assert ics.mimetype == "text/calendar"


def test_bad_interview_shows_error(client):
    app_id = create(client)
    r = client.post(f"/ansokan/{app_id}/intervju", data={"day": "", "time": "", "kind": "video", "csrf": client.csrf})
    assert r.status_code == 422
    assert "Välj både datum och tid" in r.get_data(as_text=True)


def test_validation_error_keeps_input(client):
    r = client.post("/ny", data={"company": "", "role": "DevOps", "csrf": client.csrf})
    assert r.status_code == 422
    assert "Skriv vilket företag" in r.get_data(as_text=True)


def test_overview_with_and_without_statistics(client):
    create(client, status="applied")
    assert "Kommande intervjuer" in client.get("/oversikt").get_data(as_text=True)
    flags.overrides["show-statistics"] = True
    page = client.get("/oversikt").get_data(as_text=True)
    assert "Skickade ansökningar per vecka" in page


def test_maintenance_mode_blocks_writes(client):
    flags.overrides["maintenance-mode"] = True
    client.post("/ny", data={"company": "Spärrad", "role": "Y", "csrf": client.csrf})
    page = client.get("/tavla").get_data(as_text=True)
    assert "Underhåll pågår" in page
    assert "Spärrad" not in page
    r = client.post("/api/ansokan/1/flytta", json={"status": "applied"}, headers={"X-CSRF-Token": client.csrf})
    assert r.status_code == 503


def test_csv_export_follows_flag(client):
    assert client.get("/export.csv").status_code == 404
    flags.overrides["csv-export"] = True
    r = client.get("/export.csv")
    assert r.status_code == 200
    assert r.mimetype == "text/csv"


def test_platsbanken_import_follows_flag(client):
    assert client.post("/importera", data={"url": "x", "csrf": client.csrf}).status_code == 404
    flags.overrides["platsbanken-import"] = True
    r = client.post("/importera", data={"url": "inte en länk", "csrf": client.csrf})
    assert r.status_code == 422
    assert "Klistra in en länk" in r.get_data(as_text=True)


def test_reminders_find_interviews_and_follow_ups(client, db_ready):
    import reminders

    app_id = create(client, status="applied")
    client.post(f"/ansokan/{app_id}/intervju", data={
        "day": "2030-01-15", "time": "10:00", "kind": "phone", "csrf": client.csrf})
    with db_ready.connect() as conn:
        conn.execute("UPDATE interviews SET starts_at = now() + interval '20 hours'")
        old = create(client, "Gammal", status="applied")
        conn.execute("UPDATE events SET created_at = now() - interval '10 days' WHERE application_id = %s", [old])
        interviews = db_ready.interviews_to_remind(conn)
        follow_ups = db_ready.follow_ups_to_remind(conn, 7)
    assert [i["application_id"] for i in interviews] == [app_id]
    assert [a["id"] for a in follow_ups] == [old]
    subject, text, html = reminders.build_message(interviews, follow_ups, "https://tm.example")
    assert "2 saker" in subject
    assert "Gammal" in text and f"https://tm.example/ansokan/{old}" in html


# ---------- v3: produktsida, demo, kontakter, dokument, status ----------

def anon(app_module):
    c = app_module.app.test_client()
    c.get("/")
    with c.session_transaction() as s:
        c.csrf = s["csrf"]
    return c


def test_landing_is_public_and_logged_in_goes_to_board(client, app_module):
    page = anon(app_module).get("/")
    assert page.status_code == 200
    assert "Prova demot" in page.get_data(as_text=True)
    assert client.get("/").headers["Location"] == "/tavla"


def test_demo_gets_its_own_sandbox(client, app_module):
    create(client, "Min hemliga ansökan")
    visitor = anon(app_module)
    r = visitor.post("/demo", data={"csrf": visitor.csrf})
    assert r.headers["Location"] == "/tavla"
    board = visitor.get("/tavla").get_data(as_text=True)
    assert "Läntrafiken Data" in board
    assert "Min hemliga ansökan" not in board
    assert "Du testar ett demo" in board
    # Ägaren ser inte demodatan
    assert "Läntrafiken Data" not in client.get("/tavla").get_data(as_text=True)


def test_demo_cannot_open_owner_data(client, app_module):
    secret_id = create(client, "Hemlig")
    visitor = anon(app_module)
    visitor.post("/demo", data={"csrf": visitor.csrf})
    with visitor.session_transaction() as s:
        token = s["csrf"]
    assert visitor.get(f"/ansokan/{secret_id}").status_code == 404
    r = visitor.post(f"/api/ansokan/{secret_id}/flytta", json={"status": "offer"}, headers={"X-CSRF-Token": token})
    assert r.status_code == 404
    assert visitor.post(f"/ansokan/{secret_id}/ta-bort", data={"csrf": token}).status_code == 404


def test_demo_rate_limit(app_module, db_ready):
    app_module._demo_starts.clear()
    visitor = anon(app_module)
    for _ in range(app_module.DEMO_LIMIT):
        visitor.post("/demo", data={"csrf": visitor.csrf})
        with visitor.session_transaction() as s:
            visitor.csrf = s["csrf"]
    assert visitor.post("/demo", data={"csrf": visitor.csrf}).status_code == 429
    app_module._demo_starts.clear()


def test_contacts_crud_and_link(client):
    app_id = create(client)
    r = client.post("/kontakter/ny", data={"name": "Stina Bengtsson", "company": "Wrknest",
                                            "email": "stina@example.com", "csrf": client.csrf})
    contact_id = int(r.headers["Location"].rsplit("/", 1)[1])
    assert "Stina Bengtsson" in client.get("/kontakter").get_data(as_text=True)

    client.post(f"/ansokan/{app_id}/kontakt", data={"contact_id": contact_id, "csrf": client.csrf})
    assert "Stina Bengtsson" in client.get(f"/ansokan/{app_id}").get_data(as_text=True)
    assert "Smartoptics" in client.get(f"/kontakter/{contact_id}").get_data(as_text=True)

    client.post(f"/ansokan/{app_id}/kontakt", data={"name": "Ny Person", "csrf": client.csrf})
    assert "Ny Person" in client.get(f"/ansokan/{app_id}").get_data(as_text=True)

    bad = client.post("/kontakter/ny", data={"name": "", "email": "inte-mejl", "csrf": client.csrf})
    assert bad.status_code == 422


def test_upload_download_and_delete_document(client):
    import io

    flags.overrides["document-uploads"] = True
    app_id = create(client)
    pdf = b"%PDF-1.4 test"
    r = client.post(f"/ansokan/{app_id}/dokument", data={
        "kind": "cv", "csrf": client.csrf, "file": (io.BytesIO(pdf), "Mitt CV.pdf")},
        content_type="multipart/form-data")
    assert r.status_code == 302
    page = client.get(f"/ansokan/{app_id}").get_data(as_text=True)
    assert "Mitt CV.pdf" in page
    doc_id = re.search(r"/dokument/(\d+)\"", page).group(1)
    download = client.get(f"/dokument/{doc_id}")
    assert download.data == pdf
    assert "attachment" in download.headers["Content-Disposition"]

    # En exe som låtsas vara pdf stoppas
    client.post(f"/ansokan/{app_id}/dokument", data={
        "kind": "cv", "csrf": client.csrf, "file": (io.BytesIO(b"MZ\x90\x00"), "virus.pdf")},
        content_type="multipart/form-data")
    assert "virus.pdf" not in client.get(f"/ansokan/{app_id}").get_data(as_text=True)

    client.post(f"/dokument/{doc_id}/ta-bort", data={"csrf": client.csrf})
    assert client.get(f"/dokument/{doc_id}").status_code == 404


def test_search_index(client):
    create(client, "Volvo")
    items = client.get("/api/sok").json["items"]
    assert any(i["title"] == "Volvo" for i in items)


def test_status_page_is_public(app_module, db_ready):
    c = app_module.app.test_client()
    page = c.get("/status")
    assert page.status_code == 200
    assert "Allt fungerar" in page.get_data(as_text=True)
    data = c.get("/status.json").json
    assert data["checks"]["database"]["ok"] is True
    assert "003_workspaces_contacts_documents" in data["migrations"]
    assert "maintenance-mode" in data["flags"]


def test_weekly_goal_on_overview(client):
    client.post("/installningar", data={"action": "goal", "weekly_goal": "2", "csrf": client.csrf})
    create(client, "A", status="applied")
    page = client.get("/oversikt").get_data(as_text=True)
    assert "<strong>1</strong> av 2" in page


def test_calendar_subscription(client, app_module):
    app_id = create(client, status="applied")
    client.post(f"/ansokan/{app_id}/intervju", data={"day": "2030-01-15", "time": "10:00", "kind": "video", "csrf": client.csrf})
    assert "Skapa kalenderlänk" in client.get("/installningar").get_data(as_text=True)
    client.post("/installningar", data={"action": "calendar", "csrf": client.csrf})
    page = client.get("/installningar").get_data(as_text=True)
    url = re.search(r'value="(http[^"]+/kalender/[^"]+\.ics)"', page).group(1)
    path = url.split("://", 1)[1].split("/", 1)[1]
    feed = app_module.app.test_client().get("/" + path)  # utan inloggning
    assert feed.status_code == 200
    assert "Smartoptics" in feed.get_data(as_text=True)
    assert app_module.app.test_client().get("/kalender/" + "x" * 32 + ".ics").status_code == 404
    client.post("/installningar", data={"action": "calendar_off", "csrf": client.csrf})
    assert app_module.app.test_client().get("/" + path).status_code == 404


def test_pwa_files(app_module, db_ready):
    c = app_module.app.test_client()
    sw = c.get("/sw.js")
    assert sw.status_code == 200 and sw.headers["Service-Worker-Allowed"] == "/"
    assert c.get("/manifest.webmanifest").json["start_url"] == "/tavla"


def test_old_session_without_workspace_must_log_in_again(app_module, db_ready):
    c = app_module.app.test_client()
    with c.session_transaction() as s:
        s["logged_in"] = True  # som en cookie från en äldre version
    r = c.get("/installningar")
    assert r.status_code == 302 and "/logga-in" in r.headers["Location"]
