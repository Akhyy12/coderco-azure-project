"""Spåret – en jobbsöknings-tracker där varje ansökan åker längs en linje.

Den här filen har routes, inloggning och säkerhet.
Databasen ligger i db.py, ren logik i logic.py, feature flags i flags.py.
"""
import hmac
import logging
import os
import platform
import secrets
import time
from collections import defaultdict, deque
from datetime import date, datetime, timedelta, timezone
from functools import wraps

from flask import (
    Flask, Response, abort, flash, g, jsonify, redirect, render_template,
    request, session, url_for,
)

import db
import demo
import logic
import platsbanken
import storage
from flags import KNOWN_FLAGS, flags
from telemetry import telemetry

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("sparet")

# Måste köras innan Flask-appen skapas, så att varje request spåras automatiskt.
telemetry.init()

app = Flask(__name__)
app.config.update(
    SECRET_KEY=os.environ["SECRET_KEY"],
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    # Lokalt körs appen på http, i Azure alltid https.
    SESSION_COOKIE_SECURE=os.environ.get("COOKIE_SECURE", "true") == "true",
    PERMANENT_SESSION_LIFETIME=timedelta(days=30),
    MAX_CONTENT_LENGTH=6 * 1024 * 1024,  # uppladdade CV:n får vara max 5 MB
)
APP_PASSWORD = os.environ["APP_PASSWORD"]

app.teardown_appcontext(db.close_conn)
flags.init_app(app)

STARTED_AT = datetime.now(timezone.utc)
VERSION = {
    # Sätts av pipelinen när imagen byggs (docker build --build-arg GIT_SHA=...).
    "commit": os.environ.get("GIT_SHA", "lokal"),
    "built_at": os.environ.get("BUILD_TIME"),
    # Sätts automatiskt av Azure Container Apps.
    "revision": os.environ.get("CONTAINER_APP_REVISION"),
    "replica": os.environ.get("CONTAINER_APP_REPLICA_NAME") or platform.node(),
}

# Sidor som får visas utan inloggning.
PUBLIC_ENDPOINTS = {
    "landing", "login", "demo_start", "status", "status_json", "health", "static",
    "calendar_feed", "service_worker", "manifest",
}

_storage = None


def files():
    """Lagringen skapas först när den behövs (Blob-klienten är lite långsam att starta)."""
    global _storage
    if _storage is None:
        _storage = storage.from_env()
    return _storage


# ---------- Säkerhet ----------

def wants_json():
    return request.path.startswith("/api/")


@app.before_request
def require_login():
    # Inloggningar från innan arbetsytor fanns saknar "workspace". Logga ut dem
    # så att de loggar in på nytt, annars hittar inga frågor någon data.
    if session.get("logged_in") and not session.get("workspace"):
        session.clear()
    g.workspace = session.get("workspace") if session.get("logged_in") else None
    if request.endpoint in PUBLIC_ENDPOINTS:
        return None
    if not session.get("logged_in"):
        if wants_json():
            return jsonify(error="Du är utloggad. Ladda om sidan."), 401
        return redirect(url_for("login", next=request.path))
    return None


@app.before_request
def check_csrf():
    """Varje formulär och fetch-anrop skickar med en hemlig token som måste matcha sessionen."""
    if request.method != "POST":
        return None
    sent = request.form.get("csrf") or request.headers.get("X-CSRF-Token", "")
    expected = session.get("csrf", "")
    if not expected or not hmac.compare_digest(sent, expected):
        if wants_json():
            return jsonify(error="Sidan har gått ut. Ladda om och försök igen."), 400
        abort(400, "Formuläret har gått ut. Ladda om sidan och försök igen.")
    return None


@app.before_request
def block_writes_in_maintenance():
    """Kill switch: när maintenance-mode är på går det bara att läsa."""
    if request.method == "POST" and request.endpoint not in ("login", "logout"):
        if flags.on("maintenance-mode"):
            if wants_json():
                return jsonify(error="Underhåll pågår. Ändringar är pausade en stund."), 503
            flash("Underhåll pågår. Ändringar är pausade en stund.", "warning")
            return redirect(request.referrer or url_for("board"))
    return None


@app.after_request
def security_headers(response):
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "same-origin"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; "
        "style-src 'self' https://fonts.googleapis.com; "
        "font-src https://fonts.gstatic.com; "
        "img-src 'self' data:; "
        "connect-src 'self'; "
        "form-action 'self'; frame-ancestors 'none'"
    )
    return response


@app.context_processor
def template_globals():
    if "csrf" not in session:
        session["csrf"] = secrets.token_urlsafe(32)
    return {
        "csrf_token": session["csrf"],
        "flag": flags.snapshot() if session.get("logged_in") else {},
        "LABELS": db.LABELS,
        "STATIONS": db.STATIONS,
        "STATUSES": db.STATUSES,
        "WORK_MODES": db.WORK_MODES,
        "INTERVIEW_KINDS": db.INTERVIEW_KINDS,
        "today": date.today(),
        "now_utc": logic.now(),
        "is_demo": session.get("workspace", "").startswith("demo-"),
    }


# ---------- Datum på svenska ----------

MONTHS = ["jan", "feb", "mars", "apr", "maj", "juni", "juli", "aug", "sep", "okt", "nov", "dec"]
WEEKDAYS = ["mån", "tis", "ons", "tor", "fre", "lör", "sön"]


@app.template_filter("datum")
def datum(value, year=False):
    """3 dec, eller 3 dec 2026 – oberoende av serverns språk."""
    if not value:
        return ""
    if hasattr(value, "astimezone"):
        value = value.astimezone(logic.STOCKHOLM)
    text = f"{value.day} {MONTHS[value.month - 1]}"
    return f"{text} {value.year}" if year else text


@app.template_filter("tid")
def tid(value, weekday=True):
    """tor 11 dec 14:00 i svensk tid."""
    local = value.astimezone(logic.STOCKHOLM)
    text = f"{local.day} {MONTHS[local.month - 1]} {local:%H:%M}"
    return f"{WEEKDAYS[local.weekday()]} {text}" if weekday else text


@app.template_filter("relativ")
def relativ(value):
    """idag, igår, för 3 dagar sedan, om 2 dagar."""
    local = value.astimezone(logic.STOCKHOLM).date() if hasattr(value, "astimezone") else value
    diff = (local - date.today()).days
    if diff == 0:
        return "idag"
    if diff == 1:
        return "imorgon"
    if diff == -1:
        return "igår"
    return f"om {diff} dagar" if diff > 0 else f"för {-diff} dagar sedan"


# ---------- Hjälpfunktioner ----------

def find_or_404(app_id):
    application = db.get_application(app_id)
    if application is None:
        abort(404)
    return application


def feature(name):
    """Dekorator: routen finns bara när flaggan är på."""
    def wrap(view):
        @wraps(view)
        def inner(*args, **kwargs):
            if not flags.on(name):
                abort(404)
            return view(*args, **kwargs)
        return inner
    return wrap


def sorted_interviews(app_id):
    """Kommande intervjuer först (närmast överst), sedan tidigare (senast överst)."""
    items = db.interviews_for(app_id)
    now = logic.now()
    upcoming = [i for i in items if i["starts_at"] >= now]
    past = sorted((i for i in items if i["starts_at"] < now), key=lambda i: i["starts_at"], reverse=True)
    return upcoming + past


def detail_extras(app_id):
    linked = db.contacts_for(app_id)
    linked_ids = {c["id"] for c in linked}
    return {
        "contacts": linked,
        "other_contacts": [c for c in db.list_contacts() if c["id"] not in linked_ids],
        "documents": db.documents_for(app_id),
    }


def decorate(applications):
    """Lägger till sånt som tavlan visar men som inte ligger i databasen."""
    follow_up = flags.on("follow-up-reminder")
    for a in applications:
        a["follow_up"] = follow_up and logic.needs_follow_up(a)
        a["waiting_days"] = logic.days_since(a["last_activity_at"] or a["updated_at"])
        a["deadline_soon"] = logic.deadline_soon(a)
    return applications


# ---------- Inloggning ----------

@app.route("/logga-in", methods=["GET", "POST"])
def login():
    if request.method == "GET" and session.get("workspace") == "owner":
        return redirect(url_for("board"))
    error = None
    if request.method == "POST":
        password = request.form.get("password", "")
        if hmac.compare_digest(password.encode(), APP_PASSWORD.encode()):
            session.clear()
            session.permanent = True
            session["logged_in"] = True
            session["workspace"] = "owner"
            session["csrf"] = secrets.token_urlsafe(32)
            target = request.args.get("next", "")
            # Bara interna sökvägar, annars kan länken skicka dig till en annan sajt.
            if not target.startswith("/") or target.startswith("//"):
                target = url_for("board")
            return redirect(target)
        telemetry.count("login_failed")
        log.warning("Misslyckad inloggning från %s",
                    request.headers.get("X-Forwarded-For", request.remote_addr))
        time.sleep(1)  # gör det långsamt att gissa lösenord
        error = "Fel lösenord."
    return render_template("login.html", error=error), (401 if error else 200)


@app.post("/logga-ut")
def logout():
    was_demo = session.get("workspace", "").startswith("demo-")
    session.clear()
    return redirect(url_for("landing") if was_demo else url_for("login"))


# ---------- Produktsidan och demo ----------

@app.get("/")
def landing():
    if session.get("logged_in"):
        return redirect(url_for("board"))
    return render_template("landing.html")


# Max antal demo-sandlådor per IP-adress och timme (enkelt skydd mot missbruk).
DEMO_LIMIT = 10
_demo_starts = defaultdict(deque)


def client_ip():
    # Front Door skickar besökarens riktiga adress först i X-Forwarded-For.
    return (request.headers.get("X-Forwarded-For") or request.remote_addr or "").split(",")[0].strip()


@app.post("/demo")
def demo_start():
    ip, now = client_ip(), time.monotonic()
    starts = _demo_starts[ip]
    while starts and now - starts[0] > 3600:
        starts.popleft()
    if len(starts) >= DEMO_LIMIT:
        abort(429)
    starts.append(now)

    workspace = demo.new_workspace()
    conn = db.get_conn()
    with conn.transaction():
        db.delete_old_demos(conn)
        demo.seed(conn, workspace)
    session.clear()
    session["logged_in"] = True
    session["workspace"] = workspace
    session["csrf"] = secrets.token_urlsafe(32)
    log.info("Ny demo-sandlåda %s", workspace)
    telemetry.count("demo_started", description="Antal startade demon")
    return redirect(url_for("board"))


# ---------- Tavlan ----------

@app.get("/tavla")
def board():
    applications = decorate(db.list_applications())
    return render_template(
        "board.html",
        columns=logic.group_by_status(applications),
        tags=db.all_tags(),
        total=len(applications),
    )


@app.post("/api/ansokan/<int:app_id>/flytta")
def api_move(app_id):
    """Anropas av tavlan när ett kort dras till en ny plats."""
    find_or_404(app_id)
    payload = request.get_json(silent=True) or {}
    status = payload.get("status")
    if not logic.valid_status(status):
        return jsonify(error="Okänd kolumn."), 400

    def number(key):
        value = payload.get(key)
        return float(value) if isinstance(value, (int, float)) else None

    position = logic.position_between(number("before"), number("after"))
    moved = db.move_application(app_id, status, position)
    if moved:
        telemetry.count("applications_moved", {"to": status, "via": "board"})
    return jsonify(ok=True, moved=moved, position=position, counts=db.count_by_status())


# ---------- Översikt ----------

@app.get("/oversikt")
def overview():
    applications = decorate(db.list_applications())
    events = db.status_events()
    stats = logic.statistics(events) if flags.on("show-statistics") else None
    return render_template(
        "overview.html",
        goal=logic.weekly_goal(events, db.get_settings()["weekly_goal"]),
        counts=db.count_by_status(),
        stats=stats,
        interviews=db.upcoming_interviews(days=14),
        follow_ups=[a for a in applications if a["follow_up"]],
        deadlines=sorted((a for a in applications if a["deadline_soon"]), key=lambda a: a["deadline"]),
    )


# ---------- Ansökningar ----------

@app.route("/ny", methods=["GET", "POST"])
def new():
    data, errors = {"tags": []}, {}
    status = request.values.get("status", "saved")
    if status not in ("saved", "applied"):
        status = "saved"
    if request.method == "POST":
        data, errors = logic.clean_form(request.form)
        if status == "applied" and not data.get("applied_on") and not errors:
            data["applied_on"] = date.today()
        if not errors:
            app_id = db.create_application(data, status, request.form.get("platsbanken_id") or None)
            telemetry.count("applications_created", {"source": "platsbanken" if request.form.get("platsbanken_id") else "manual"})
            flash(f"{data['company']} ligger nu på linjen.", "ok")
            return redirect(url_for("detail", app_id=app_id))
    return render_template("form.html", data=data, errors=errors, application=None, status=status), (
        422 if errors else 200
    )


@app.post("/importera")
@feature("platsbanken-import")
def import_ad():
    """Hämtar en annons från Platsbanken och fyller i formuläret."""
    try:
        ad_id = platsbanken.parse_ad_id(request.form.get("url"))
        data = platsbanken.to_form(platsbanken.fetch_ad(ad_id), ad_id)
    except platsbanken.PlatsbankenError as err:
        return render_template(
            "form.html", data={"tags": []}, errors={}, application=None,
            status="saved", import_error=str(err), import_url=request.form.get("url", ""),
        ), 422
    flash("Annonsen är hämtad. Kolla uppgifterna och spara.", "ok")
    return render_template(
        "form.html", data=data, errors={}, application=None, status="saved", platsbanken_id=ad_id,
    )


@app.get("/ansokan/<int:app_id>")
def detail(app_id):
    application = decorate([find_or_404(app_id)])[0]
    events = db.events_for(app_id)
    stops, rejected_at = logic.journey_stops(events)
    return render_template(
        "detail.html",
        a=application,
        stops=stops,
        rejected_at=rejected_at,
        events=events,
        interviews=sorted_interviews(app_id),
        moves=logic.NEXT_MOVES[application["status"]],
        moved_from=request.args.get("fran"),
        interview_errors={},
        **detail_extras(app_id),
    )


@app.route("/ansokan/<int:app_id>/redigera", methods=["GET", "POST"])
def edit(app_id):
    application = find_or_404(app_id)
    data, errors = application, {}
    if request.method == "POST":
        data, errors = logic.clean_form(request.form)
        if not errors:
            db.update_application(app_id, data)
            flash("Ändringarna är sparade.", "ok")
            return redirect(url_for("detail", app_id=app_id))
    return render_template("form.html", data=data, errors=errors, application=application, status=None), (
        422 if errors else 200
    )


@app.post("/ansokan/<int:app_id>/flytta")
def move(app_id):
    application = find_or_404(app_id)
    target = request.form.get("status")
    if not logic.valid_status(target):
        abort(400, "Den ansökan kan inte flyttas dit.")
    db.move_application(app_id, target)
    telemetry.count("applications_moved", {"to": target, "via": "detail"})
    flash(f"Flyttad till {db.LABELS[target]}.", "ok")
    return redirect(url_for("detail", app_id=app_id, fran=application["status"]))


@app.post("/ansokan/<int:app_id>/anteckning")
def add_note(app_id):
    find_or_404(app_id)
    body = (request.form.get("body") or "").strip()[:2000]
    if body:
        db.add_event(app_id, "note", body=body)
    return redirect(url_for("detail", app_id=app_id) + "#tidslinje")


@app.post("/ansokan/<int:app_id>/ta-bort")
def delete(app_id):
    application = find_or_404(app_id)
    blobs = db.blob_names_for_application(app_id)
    db.delete_application(app_id)
    for name in blobs:
        try:
            files().delete(name)
        except Exception:  # noqa: BLE001 – raden i databasen är redan borta
            log.exception("Kunde inte ta bort filen %s", name)
    flash(f"{application['company']} är borttagen.", "ok")
    return redirect(url_for("board"))


# ---------- Intervjuer ----------

@app.get("/intervjuer")
def interviews():
    return render_template(
        "interviews.html",
        upcoming=db.upcoming_interviews(),
        past=db.past_interviews(),
    )


@app.post("/ansokan/<int:app_id>/intervju")
def add_interview(app_id):
    application = find_or_404(app_id)
    data, errors = logic.clean_interview(request.form)
    if errors:
        events = db.events_for(app_id)
        stops, rejected_at = logic.journey_stops(events)
        return render_template(
            "detail.html", a=decorate([application])[0], stops=stops, rejected_at=rejected_at,
            events=events, interviews=sorted_interviews(app_id),
            moves=logic.NEXT_MOVES[application["status"]], moved_from=None,
            interview_errors=errors, interview_form=request.form, **detail_extras(app_id),
        ), 422
    db.create_interview(app_id, data)
    # En inbokad intervju betyder att ansökan har kommit till stationen Intervju.
    if application["status"] in ("saved", "applied"):
        db.move_application(app_id, "interview")
        flash("Intervjun är inbokad och ansökan flyttad till Intervju.", "ok")
        return redirect(url_for("detail", app_id=app_id, fran=application["status"]))
    flash("Intervjun är inbokad.", "ok")
    return redirect(url_for("detail", app_id=app_id))


@app.post("/intervju/<int:interview_id>/resultat")
def interview_outcome(interview_id):
    interview = db.get_interview(interview_id) or abort(404)
    db.save_outcome(interview_id, (request.form.get("outcome") or "").strip()[:2000] or None)
    flash("Anteckningen från intervjun är sparad.", "ok")
    return redirect(url_for("detail", app_id=interview["application_id"]))


@app.post("/intervju/<int:interview_id>/ta-bort")
def delete_interview(interview_id):
    interview = db.get_interview(interview_id) or abort(404)
    db.delete_interview(interview_id)
    flash("Intervjun är borttagen.", "ok")
    return redirect(url_for("detail", app_id=interview["application_id"]))


@app.get("/intervju/<int:interview_id>.ics")
def interview_ics(interview_id):
    interview = db.get_interview(interview_id) or abort(404)
    return Response(
        logic.to_ics(interview, request.host),
        mimetype="text/calendar",
        headers={"Content-Disposition": f'attachment; filename="intervju-{interview_id}.ics"'},
    )


# ---------- Kontakter ----------

@app.get("/kontakter")
def contacts():
    return render_template("contacts.html", contacts=db.list_contacts())


@app.route("/kontakter/ny", methods=["GET", "POST"])
def new_contact():
    data, errors = {}, {}
    if request.method == "POST":
        data, errors = logic.clean_contact(request.form)
        if not errors:
            contact_id = db.create_contact(data)
            flash(f"{data['name']} är sparad.", "ok")
            return redirect(url_for("contact", contact_id=contact_id))
    return render_template("contact_form.html", data=data, errors=errors, contact=None), (422 if errors else 200)


@app.get("/kontakter/<int:contact_id>")
def contact(contact_id):
    person = db.get_contact(contact_id) or abort(404)
    return render_template("contact.html", c=person, applications=db.applications_for_contact(contact_id))


@app.route("/kontakter/<int:contact_id>/redigera", methods=["GET", "POST"])
def edit_contact(contact_id):
    person = db.get_contact(contact_id) or abort(404)
    data, errors = person, {}
    if request.method == "POST":
        data, errors = logic.clean_contact(request.form)
        if not errors:
            db.update_contact(contact_id, data)
            flash("Kontakten är uppdaterad.", "ok")
            return redirect(url_for("contact", contact_id=contact_id))
    return render_template("contact_form.html", data=data, errors=errors, contact=person), (422 if errors else 200)


@app.post("/kontakter/<int:contact_id>/ta-bort")
def delete_contact(contact_id):
    person = db.get_contact(contact_id) or abort(404)
    db.delete_contact(contact_id)
    flash(f"{person['name']} är borttagen.", "ok")
    return redirect(url_for("contacts"))


@app.post("/ansokan/<int:app_id>/kontakt")
def link_contact(app_id):
    application = find_or_404(app_id)
    contact_id = request.form.get("contact_id", type=int)
    name = (request.form.get("name") or "").strip()
    if contact_id:
        db.get_contact(contact_id) or abort(404)
    elif name:
        data, errors = logic.clean_contact({"name": name, "company": application["company"]})
        if errors:
            abort(400, errors.get("name") or "Kontrollera namnet.")
        contact_id = db.create_contact(data)
    else:
        abort(400, "Välj en kontakt eller skriv ett namn.")
    db.link_contact(app_id, contact_id)
    return redirect(url_for("detail", app_id=app_id) + "#kontakter")


@app.post("/ansokan/<int:app_id>/kontakt/<int:contact_id>/ta-bort")
def unlink_contact(app_id, contact_id):
    find_or_404(app_id)
    db.unlink_contact(app_id, contact_id)
    return redirect(url_for("detail", app_id=app_id) + "#kontakter")


# ---------- Dokument ----------

DOCUMENT_KINDS = {"cv": "CV", "letter": "Personligt brev", "other": "Annat"}


@app.post("/ansokan/<int:app_id>/dokument")
@feature("document-uploads")
def upload_document(app_id):
    find_or_404(app_id)
    if session.get("workspace") != "owner":
        flash("Uppladdning är avstängd i demot.", "warning")
        return redirect(url_for("detail", app_id=app_id) + "#dokument")
    upload = request.files.get("file")
    kind = request.form.get("kind") if request.form.get("kind") in DOCUMENT_KINDS else "other"
    try:
        data = upload.read() if upload else b""
        ext, content_type = storage.check(upload.filename if upload else "", data)
    except storage.UploadError as err:
        flash(str(err), "warning")
        return redirect(url_for("detail", app_id=app_id) + "#dokument")
    name = storage.new_blob_name(ext)
    files().save(name, data, content_type)
    filename = os.path.basename(upload.filename)[:150]
    db.add_document(app_id, kind, filename, name, content_type, len(data))
    flash(f"{filename} är uppladdad.", "ok")
    return redirect(url_for("detail", app_id=app_id) + "#dokument")


@app.get("/dokument/<int:document_id>")
def download_document(document_id):
    doc = db.get_document(document_id) or abort(404)
    return Response(
        files().load(doc["blob_name"]),
        mimetype=doc["content_type"],
        headers={
            "Content-Disposition": f'attachment; filename="{doc["filename"].replace(chr(34), "")}"',
            "Cache-Control": "private, no-store",
        },
    )


@app.post("/dokument/<int:document_id>/ta-bort")
def delete_document(document_id):
    doc = db.get_document(document_id) or abort(404)
    db.delete_document(document_id)
    try:
        files().delete(doc["blob_name"])
    except Exception:  # noqa: BLE001
        log.exception("Kunde inte ta bort filen %s", doc["blob_name"])
    flash(f"{doc['filename']} är borttagen.", "ok")
    return redirect(url_for("detail", app_id=doc["application_id"]) + "#dokument")


# ---------- Kommandomenyn (Ctrl+K) ----------

@app.get("/api/sok")
def search_index():
    apps, people = db.search_index()
    items = [
        {"title": a["company"], "subtitle": f"{a['role']}, {db.LABELS[a['status']]}",
         "url": url_for("detail", app_id=a["id"]), "group": "Ansökningar"}
        for a in apps
    ] + [
        {"title": c["name"], "subtitle": c["company"] or "Kontakt",
         "url": url_for("contact", contact_id=c["id"]), "group": "Kontakter"}
        for c in people
    ]
    return jsonify(items=items)


# ---------- Status ----------

def collect_status():
    checks = {}
    try:
        info = db.status_info()
        checks["database"] = {"ok": True, "detail": f"PostgreSQL {info['version'].split()[0]}, svarar på {info['latency_ms']:.0f} ms"}
    except Exception:  # noqa: BLE001
        log.exception("Status: databasen svarar inte")
        info = None
        checks["database"] = {"ok": False, "detail": "Svarar inte"}

    if flags.client is None:
        checks["unleash"] = {"ok": False, "detail": "Inte konfigurerad, alla flaggor är av"}
    else:
        ready = bool(getattr(flags.client, "is_initialized", True))
        checks["unleash"] = {"ok": ready, "detail": "Ansluten, flaggorna läses var 15:e sekund" if ready else "Startar"}

    try:
        store = files()
        kind = "Azure Blob Storage" if isinstance(store, storage.BlobStorage) else "Lokal disk"
        checks["storage"] = {"ok": bool(store.healthy()), "detail": kind}
    except Exception:  # noqa: BLE001
        log.exception("Status: lagringen svarar inte")
        checks["storage"] = {"ok": False, "detail": "Svarar inte"}

    uptime = datetime.now(timezone.utc) - STARTED_AT
    return {
        "ok": all(c["ok"] for c in (checks["database"], checks["storage"])),
        "checks": checks,
        "version": VERSION,
        "uptime_minutes": int(uptime.total_seconds() // 60),
        "flags": {name: flags.on(name) for name in KNOWN_FLAGS},
        "migrations": [m["version"] for m in info["migrations"]] if info else [],
        "demos": info["demos"] if info else None,
    }


@app.get("/status")
def status():
    return render_template("status.html", s=collect_status())


@app.get("/status.json")
def status_json():
    data = collect_status()
    return jsonify(data), (200 if data["ok"] else 503)


# ---------- Inställningar och kalender ----------

@app.route("/installningar", methods=["GET", "POST"])
def settings():
    if request.method == "POST":
        action = request.form.get("action")
        if action == "goal":
            goal = request.form.get("weekly_goal", type=int)
            if not goal or not 1 <= goal <= 50:
                flash("Välj ett veckomål mellan 1 och 50.", "warning")
            else:
                db.set_weekly_goal(goal)
                flash(f"Veckomålet är {goal} ansökningar.", "ok")
        elif action == "calendar":
            db.set_calendar_token(secrets.token_urlsafe(24))
            flash("Ny kalenderlänk skapad. Den gamla slutar fungera.", "ok")
        elif action == "calendar_off":
            db.set_calendar_token(None)
            flash("Kalenderlänken är avstängd.", "ok")
        return redirect(url_for("settings"))
    current = db.get_settings()
    feed_url = None
    if current["calendar_token"]:
        # Bakom Front Door är PUBLIC_URL den riktiga adressen (tm.omertiftikci.com).
        base = os.environ.get("PUBLIC_URL", request.host_url).rstrip("/")
        feed_url = base + url_for("calendar_feed", token=current["calendar_token"])
    return render_template("settings.html", s=current, feed_url=feed_url)


@app.get("/kalender/<token>.ics")
def calendar_feed(token):
    """Kalenderprenumeration. Den hemliga token i länken är inloggningen."""
    workspace = db.workspace_for_calendar(token) if len(token) >= 20 else None
    if workspace is None:
        abort(404)
    body = logic.to_calendar(db.calendar_interviews(workspace), request.host)
    return Response(body, mimetype="text/calendar", headers={"Cache-Control": "private, max-age=900"})


# ---------- Mobilapp (PWA) ----------

@app.get("/sw.js")
def service_worker():
    # Måste ligga i roten för att få styra hela sajten.
    response = app.send_static_file("sw.js")
    response.headers["Cache-Control"] = "no-cache"
    response.headers["Service-Worker-Allowed"] = "/"
    return response


@app.get("/manifest.webmanifest")
def manifest():
    response = app.send_static_file("manifest.webmanifest")
    response.mimetype = "application/manifest+json"
    return response


# ---------- Export och drift ----------

@app.get("/export.csv")
@feature("csv-export")
def export_csv():
    body = logic.to_csv(db.list_applications())
    filename = f"ansokningar-{date.today().isoformat()}.csv"
    return Response(
        body,
        mimetype="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.get("/health")
def health():
    """Används av Container Apps och Front Door. Kollar att databasen svarar."""
    try:
        db.ping()
    except Exception:  # noqa: BLE001
        log.exception("Health check: databasen svarar inte")
        return {"status": "BAD", "database": "down"}, 503
    return {"status": "GOOD", "database": "up"}


@app.errorhandler(400)
@app.errorhandler(404)
@app.errorhandler(413)
@app.errorhandler(429)
def client_error(err):
    if wants_json():
        return jsonify(error=err.description), err.code
    return render_template("error.html", code=err.code, message=err.description), err.code


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=3000, debug=False)
