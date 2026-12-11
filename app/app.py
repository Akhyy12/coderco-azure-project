"""Spåret: a job application tracker where every application travels along a line.

This file holds the routes, login and security.
Database code is in db.py, pure logic in logic.py, feature flags in flags.py.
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
from flags import KNOWN_FLAGS, flags
from telemetry import telemetry

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("sparet")

# Must run before the Flask app is created, so every request is traced automatically.
telemetry.init()

app = Flask(__name__)
app.config.update(
    SECRET_KEY=os.environ["SECRET_KEY"],
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    # Locally the app runs on http, in Azure always on https.
    SESSION_COOKIE_SECURE=os.environ.get("COOKIE_SECURE", "true") == "true",
    PERMANENT_SESSION_LIFETIME=timedelta(days=30),
    MAX_CONTENT_LENGTH=64 * 1024,
)
APP_PASSWORD = os.environ["APP_PASSWORD"]

app.teardown_appcontext(db.close_conn)
flags.init_app(app)

STARTED_AT = datetime.now(timezone.utc)
VERSION = {
    # Set by the pipeline when the image is built (docker build --build-arg GIT_SHA=...).
    "commit": os.environ.get("GIT_SHA", "local"),
    "built_at": os.environ.get("BUILD_TIME"),
    # Set automatically by Azure Container Apps.
    "revision": os.environ.get("CONTAINER_APP_REVISION"),
    "replica": os.environ.get("CONTAINER_APP_REPLICA_NAME") or platform.node(),
}

# Pages that can be shown without logging in.
PUBLIC_ENDPOINTS = {"landing", "login", "demo_start", "status", "status_json", "health", "static"}


# ---------- Security ----------

def wants_json():
    return request.path.startswith("/api/")


@app.before_request
def require_login():
    # Sessions from before workspaces existed have no "workspace". Log them out
    # so they log in again, otherwise no query finds any data.
    if session.get("logged_in") and not session.get("workspace"):
        session.clear()
    g.workspace = session.get("workspace") if session.get("logged_in") else None
    if request.endpoint in PUBLIC_ENDPOINTS:
        return None
    if not session.get("logged_in"):
        if wants_json():
            return jsonify(error="You are logged out. Reload the page."), 401
        return redirect(url_for("login", next=request.path))
    return None


@app.before_request
def check_csrf():
    """Every form and fetch call sends a secret token that must match the session."""
    if request.method != "POST":
        return None
    sent = request.form.get("csrf") or request.headers.get("X-CSRF-Token", "")
    expected = session.get("csrf", "")
    if not expected or not hmac.compare_digest(sent, expected):
        if wants_json():
            return jsonify(error="The page has expired. Reload and try again."), 400
        abort(400, "The form has expired. Reload the page and try again.")
    return None


@app.before_request
def block_writes_in_maintenance():
    """Kill switch: when maintenance-mode is on, the app is read-only."""
    if request.method == "POST" and request.endpoint not in ("login", "logout"):
        if flags.on("maintenance-mode"):
            if wants_json():
                return jsonify(error="Maintenance in progress. Changes are paused for a moment."), 503
            flash("Maintenance in progress. Changes are paused for a moment.", "warning")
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


# ---------- Dates in English (Swedish time) ----------

MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


@app.template_filter("short_date")
def short_date(value, year=False):
    """Dec 3, or Dec 3, 2026, whatever the server locale is."""
    if not value:
        return ""
    if hasattr(value, "astimezone"):
        value = value.astimezone(logic.STOCKHOLM)
    text = f"{MONTHS[value.month - 1]} {value.day}"
    return f"{text}, {value.year}" if year else text


@app.template_filter("when")
def when(value, weekday=True):
    """Thu Dec 11, 14:00 in Swedish time."""
    local = value.astimezone(logic.STOCKHOLM)
    text = f"{MONTHS[local.month - 1]} {local.day}, {local:%H:%M}"
    return f"{WEEKDAYS[local.weekday()]} {text}" if weekday else text


@app.template_filter("relative")
def relative(value):
    """today, tomorrow, yesterday, in 2 days, 3 days ago."""
    local = value.astimezone(logic.STOCKHOLM).date() if hasattr(value, "astimezone") else value
    diff = (local - date.today()).days
    if diff == 0:
        return "today"
    if diff == 1:
        return "tomorrow"
    if diff == -1:
        return "yesterday"
    return f"in {diff} days" if diff > 0 else f"{-diff} days ago"


# ---------- Helpers ----------

def find_or_404(app_id):
    application = db.get_application(app_id)
    if application is None:
        abort(404)
    return application


def feature(name):
    """Decorator: the route only exists while the flag is on."""
    def wrap(view):
        @wraps(view)
        def inner(*args, **kwargs):
            if not flags.on(name):
                abort(404)
            return view(*args, **kwargs)
        return inner
    return wrap


def sorted_interviews(app_id):
    """Upcoming interviews first (soonest on top), then past ones (latest on top)."""
    items = db.interviews_for(app_id)
    now = logic.now()
    upcoming = [i for i in items if i["starts_at"] >= now]
    past = sorted((i for i in items if i["starts_at"] < now), key=lambda i: i["starts_at"], reverse=True)
    return upcoming + past


def decorate(applications):
    """Adds what the board shows but the database does not store."""
    follow_up = flags.on("follow-up-reminder")
    for a in applications:
        a["follow_up"] = follow_up and logic.needs_follow_up(a)
        a["waiting_days"] = logic.days_since(a["last_activity_at"] or a["updated_at"])
        a["deadline_soon"] = logic.deadline_soon(a)
    return applications


# ---------- Login ----------

@app.route("/login", methods=["GET", "POST"])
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
            # Internal paths only, otherwise the link could send you to another site.
            if not target.startswith("/") or target.startswith("//"):
                target = url_for("board")
            return redirect(target)
        telemetry.count("login_failed")
        log.warning("Failed login from %s",
                    request.headers.get("X-Forwarded-For", request.remote_addr))
        time.sleep(1)  # makes guessing passwords slow
        error = "Wrong password."
    return render_template("login.html", error=error), (401 if error else 200)


@app.post("/logout")
def logout():
    was_demo = session.get("workspace", "").startswith("demo-")
    session.clear()
    return redirect(url_for("landing") if was_demo else url_for("login"))


# ---------- Landing page and demo ----------

@app.get("/")
def landing():
    if session.get("logged_in"):
        return redirect(url_for("board"))
    return render_template("landing.html")


# Max demo sandboxes per IP address per hour (simple protection against abuse).
DEMO_LIMIT = 10
_demo_starts = defaultdict(deque)


def client_ip():
    # Front Door puts the visitor's real address first in X-Forwarded-For.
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
    log.info("New demo sandbox %s", workspace)
    telemetry.count("demo_started", description="Antal startade demon")
    return redirect(url_for("board"))


# ---------- Board ----------

@app.get("/board")
def board():
    applications = decorate(db.list_applications())
    return render_template(
        "board.html",
        columns=logic.group_by_status(applications),
        tags=db.all_tags(),
        total=len(applications),
    )


@app.post("/api/applications/<int:app_id>/move")
def api_move(app_id):
    """Called by the board when a card is dragged to a new place."""
    find_or_404(app_id)
    payload = request.get_json(silent=True) or {}
    status = payload.get("status")
    if not logic.valid_status(status):
        return jsonify(error="Unknown column."), 400

    def number(key):
        value = payload.get(key)
        return float(value) if isinstance(value, (int, float)) else None

    position = logic.position_between(number("before"), number("after"))
    moved = db.move_application(app_id, status, position)
    if moved:
        telemetry.count("applications_moved", {"to": status, "via": "board"})
    return jsonify(ok=True, moved=moved, position=position, counts=db.count_by_status())


# ---------- Overview ----------

@app.get("/overview")
def overview():
    applications = decorate(db.list_applications())
    events = db.status_events()
    stats = logic.statistics(events) if flags.on("show-statistics") else None
    return render_template(
        "overview.html",
        counts=db.count_by_status(),
        stats=stats,
        interviews=db.upcoming_interviews(days=14),
        follow_ups=[a for a in applications if a["follow_up"]],
        deadlines=sorted((a for a in applications if a["deadline_soon"]), key=lambda a: a["deadline"]),
    )


# ---------- Applications ----------

@app.route("/new", methods=["GET", "POST"])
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
            app_id = db.create_application(data, status)
            telemetry.count("applications_created")
            flash(f"{data['company']} is now on the line.", "ok")
            return redirect(url_for("detail", app_id=app_id))
    return render_template("form.html", data=data, errors=errors, application=None, status=status), (
        422 if errors else 200
    )


@app.get("/applications/<int:app_id>")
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
        moved_from=request.args.get("from"),
        interview_errors={},
    )


@app.route("/applications/<int:app_id>/edit", methods=["GET", "POST"])
def edit(app_id):
    application = find_or_404(app_id)
    data, errors = application, {}
    if request.method == "POST":
        data, errors = logic.clean_form(request.form)
        if not errors:
            db.update_application(app_id, data)
            flash("Your changes are saved.", "ok")
            return redirect(url_for("detail", app_id=app_id))
    return render_template("form.html", data=data, errors=errors, application=application, status=None), (
        422 if errors else 200
    )


@app.post("/applications/<int:app_id>/move")
def move(app_id):
    application = find_or_404(app_id)
    target = request.form.get("status")
    if not logic.valid_status(target):
        abort(400, "That application cannot be moved there.")
    db.move_application(app_id, target)
    telemetry.count("applications_moved", {"to": target, "via": "detail"})
    flash(f"Moved to {db.LABELS[target]}.", "ok")
    return redirect(url_for("detail", app_id=app_id, **{"from": application["status"]}))


@app.post("/applications/<int:app_id>/notes")
def add_note(app_id):
    find_or_404(app_id)
    body = (request.form.get("body") or "").strip()[:2000]
    if body:
        db.add_event(app_id, "note", body=body)
    return redirect(url_for("detail", app_id=app_id) + "#timeline")


@app.post("/applications/<int:app_id>/delete")
def delete(app_id):
    application = find_or_404(app_id)
    db.delete_application(app_id)
    flash(f"{application['company']} has been deleted.", "ok")
    return redirect(url_for("board"))


# ---------- Interviews ----------

@app.get("/interviews")
def interviews():
    return render_template(
        "interviews.html",
        upcoming=db.upcoming_interviews(),
        past=db.past_interviews(),
    )


@app.post("/applications/<int:app_id>/interviews")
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
            interview_errors=errors, interview_form=request.form,
        ), 422
    db.create_interview(app_id, data)
    # A booked interview means the application has reached the Interview station.
    if application["status"] in ("saved", "applied"):
        db.move_application(app_id, "interview")
        flash("Interview scheduled and the application moved to Interview.", "ok")
        return redirect(url_for("detail", app_id=app_id, **{"from": application["status"]}))
    flash("Interview scheduled.", "ok")
    return redirect(url_for("detail", app_id=app_id))


@app.post("/interviews/<int:interview_id>/outcome")
def interview_outcome(interview_id):
    interview = db.get_interview(interview_id) or abort(404)
    db.save_outcome(interview_id, (request.form.get("outcome") or "").strip()[:2000] or None)
    flash("Your interview notes are saved.", "ok")
    return redirect(url_for("detail", app_id=interview["application_id"]))


@app.post("/interviews/<int:interview_id>/delete")
def delete_interview(interview_id):
    interview = db.get_interview(interview_id) or abort(404)
    db.delete_interview(interview_id)
    flash("The interview has been deleted.", "ok")
    return redirect(url_for("detail", app_id=interview["application_id"]))


@app.get("/interviews/<int:interview_id>.ics")
def interview_ics(interview_id):
    interview = db.get_interview(interview_id) or abort(404)
    return Response(
        logic.to_ics(interview, request.host),
        mimetype="text/calendar",
        headers={"Content-Disposition": f'attachment; filename="interview-{interview_id}.ics"'},
    )


# ---------- Status ----------

def collect_status():
    checks = {}
    try:
        info = db.status_info()
        checks["database"] = {"ok": True, "detail": f"PostgreSQL {info['version'].split()[0]}, responds in {info['latency_ms']:.0f} ms"}
    except Exception:  # noqa: BLE001
        log.exception("Status: the database is not responding")
        info = None
        checks["database"] = {"ok": False, "detail": "Not responding"}

    if flags.client is None:
        checks["unleash"] = {"ok": False, "detail": "Not configured, all flags are off"}
    else:
        ready = bool(getattr(flags.client, "is_initialized", True))
        checks["unleash"] = {"ok": ready, "detail": "Connected, flags are refreshed every 15 seconds" if ready else "Starting"}

    uptime = datetime.now(timezone.utc) - STARTED_AT
    return {
        "ok": checks["database"]["ok"],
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


# ---------- Export and operations ----------

@app.get("/export.csv")
@feature("csv-export")
def export_csv():
    body = logic.to_csv(db.list_applications())
    filename = f"applications-{date.today().isoformat()}.csv"
    return Response(
        body,
        mimetype="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.get("/health")
def health():
    """Used by Container Apps and Front Door. Checks that the database responds."""
    try:
        db.ping()
    except Exception:  # noqa: BLE001
        log.exception("Health check: the database is not responding")
        return {"status": "BAD", "database": "down"}, 503
    return {"status": "GOOD", "database": "up"}


@app.errorhandler(400)
@app.errorhandler(404)
@app.errorhandler(429)
def client_error(err):
    if wants_json():
        return jsonify(error=err.description), err.code
    return render_template("error.html", code=err.code, message=err.description), err.code


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=3000, debug=False)
