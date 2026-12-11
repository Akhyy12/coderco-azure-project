"""Pure logic with no database or Flask, so it is easy to test."""
import csv
import io
import re
from datetime import date, datetime, timedelta, timezone
from statistics import median
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

from db import FIELDS, INTERVIEW_KINDS, LABELS, STATIONS, STATUSES, WORK_MODES

STOCKHOLM = ZoneInfo("Europe/Stockholm")
FOLLOW_UP_AFTER_DAYS = 7

# Suggested next steps on the detail page. On the board you can drag freely.
NEXT_MOVES = {
    "saved": ["applied"],
    "applied": ["interview", "rejected"],
    "interview": ["offer", "rejected"],
    "offer": [],
    "rejected": [],
}

MAX_LENGTH = {
    "company": 120, "role": 120, "location": 80, "salary": 80,
    "link": 500, "contact": 200, "notes": 4000,
}
MAX_TAGS = 8


def now():
    return datetime.now(timezone.utc)


# ---------- Forms ----------

def parse_tags(text):
    """'Azure, devops ,  Azure' -> ['azure', 'devops']"""
    tags = []
    for raw in (text or "").split(","):
        tag = re.sub(r"\s+", " ", raw).strip().lower()[:30]
        if tag and tag not in tags:
            tags.append(tag)
    return tags[:MAX_TAGS]


def _parse_date(value, field, errors):
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        errors[field] = "The date must look like 2026-12-03."
        return None


def clean_form(form):
    """Takes form data and returns (data, errors)."""
    data = {f: (form.get(f) or "").strip() for f in FIELDS}
    errors = {}

    if not data["company"]:
        errors["company"] = "Enter the company."
    if not data["role"]:
        errors["role"] = "Enter the role you are applying for."

    for field, limit in MAX_LENGTH.items():
        if len(data[field]) > limit:
            errors[field] = f"Max {limit} characters."

    if data["link"]:
        parsed = urlparse(data["link"])
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            errors["link"] = "The link must start with https:// or http://"

    if data["work_mode"] not in WORK_MODES:
        data["work_mode"] = None

    data["applied_on"] = _parse_date(data["applied_on"], "applied_on", errors)
    data["deadline"] = _parse_date(data["deadline"], "deadline", errors)
    data["tags"] = parse_tags(data["tags"])

    for field in ("location", "salary", "link", "contact", "notes"):
        data[field] = data[field] or None

    return data, errors


def clean_interview(form):
    errors = {}
    day, time = form.get("day", ""), form.get("time", "")
    starts_at = None
    try:
        local = datetime.fromisoformat(f"{day}T{time}")
        starts_at = local.replace(tzinfo=STOCKHOLM)
    except ValueError:
        errors["when"] = "Choose both a date and a time."
    kind = form.get("kind")
    if kind not in INTERVIEW_KINDS:
        errors["kind"] = "Choose an interview type."
    data = {
        "starts_at": starts_at,
        "kind": kind,
        "with_whom": (form.get("with_whom") or "").strip()[:200] or None,
        "location": (form.get("location") or "").strip()[:300] or None,
        "prep": (form.get("prep") or "").strip()[:4000] or None,
    }
    return data, errors


def valid_status(status):
    return status in STATUSES


def position_between(before, after):
    """New position for a card dropped between two others (None = edge of the column)."""
    if before is None and after is None:
        return 1024.0
    if before is None:
        return after - 1024.0
    if after is None:
        return before + 1024.0
    return (before + after) / 2


# ---------- Board ----------

def needs_follow_up(application, at=None):
    """Applied, but nothing has happened for a week."""
    if application["status"] != "applied":
        return False
    last = application.get("last_activity_at") or application["updated_at"]
    return (at or now()) - last >= timedelta(days=FOLLOW_UP_AFTER_DAYS)


def days_since(moment, at=None):
    return ((at or now()) - moment).days


def deadline_soon(application, today=None):
    today = today or date.today()
    d = application.get("deadline")
    return (
        application["status"] == "saved"
        and d is not None
        and today <= d <= today + timedelta(days=7)
    )


def group_by_status(applications):
    columns = {s: [] for s in STATUSES}
    for a in applications:
        columns[a["status"]].append(a)
    return columns


# ---------- Detail page ----------

def journey_stops(events):
    """Turns status changes into the line's stations: which were passed and when."""
    reached = {}
    for e in sorted(events, key=lambda e: e["created_at"]):
        if e["kind"] == "status":
            reached.setdefault(e["status"], e["created_at"])
    stops = [
        {"status": s, "label": LABELS[s], "at": reached.get(s), "reached": s in reached}
        for s in STATIONS
    ]
    return stops, reached.get("rejected")


# ---------- Statistics ----------

def statistics(status_events, today=None):
    """The numbers for the overview, based on the status changes in the timeline."""
    today = today or date.today()
    by_app = {}
    for row in status_events:
        by_app.setdefault(row["application_id"], {}).setdefault(row["status"], row["changed_at"])

    # How far each application has got along the line. An application that reached
    # Interview has also passed Saved and Applied, even if those steps were skipped.
    reached = {s: 0 for s in STATUSES}
    answer_days = []
    for first in by_app.values():
        furthest = max((STATIONS.index(s) for s in first if s in STATIONS), default=0)
        for station in STATIONS[: furthest + 1]:
            reached[station] += 1
        if "rejected" in first:
            reached["rejected"] += 1
        sent = first.get("applied") or first.get("interview") or first.get("offer")
        if sent:
            reply = min(
                (first[s] for s in ("interview", "offer", "rejected") if s in first and first[s] >= sent),
                default=None,
            )
            if reply:
                answer_days.append((reply - sent).days)

    applied = reached["applied"]
    answered = len(answer_days)

    def pct(part, whole):
        return round(100 * part / whole) if whole else None

    this_monday = today - timedelta(days=today.weekday())
    weeks = [this_monday - timedelta(weeks=i) for i in range(7, -1, -1)]
    per_week = {w: 0 for w in weeks}
    for first in by_app.values():
        sent = first.get("applied") or first.get("interview") or first.get("offer")
        if sent:
            d = sent.astimezone(STOCKHOLM).date()
            monday = d - timedelta(days=d.weekday())
            if monday in per_week:
                per_week[monday] += 1

    return {
        "reached": reached,
        "applied": applied,
        "interview_rate": pct(reached["interview"], applied),
        "offer_rate": pct(reached["offer"], applied),
        "answer_rate": pct(answered, applied),
        "median_answer_days": median(answer_days) if answer_days else None,
        "per_week": [{"week": w.isocalendar().week, "n": per_week[w]} for w in weeks],
        "week_max": max(per_week.values()) or 1,
        "this_week": per_week[this_monday],
    }


# ---------- Export ----------

def _cell(value):
    """Protects against CSV injection: a cell starting with = + - @ would otherwise run as a formula in Excel."""
    value = value or ""
    return "'" + value if value[:1] in ("=", "+", "-", "@") else value


def to_csv(applications):
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["Company", "Role", "Status", "Location", "Work mode", "Salary",
                     "Applied", "Deadline", "Contact", "Tags", "Link", "Notes"])
    for a in applications:
        writer.writerow([
            _cell(a["company"]),
            _cell(a["role"]),
            LABELS[a["status"]],
            _cell(a.get("location")),
            WORK_MODES.get(a.get("work_mode"), ""),
            _cell(a.get("salary")),
            a["applied_on"].isoformat() if a.get("applied_on") else "",
            a["deadline"].isoformat() if a.get("deadline") else "",
            _cell(a.get("contact")),
            ", ".join(a.get("tags") or []),
            _cell(a.get("link")),
            _cell(a.get("notes")),
        ])
    # The BOM makes Excel show å, ä and ö correctly.
    return "﻿" + out.getvalue()


def _ics_text(value):
    return (value or "").replace("\\", "\\\\").replace(";", r"\;").replace(",", r"\,").replace("\n", r"\n")


def _event_lines(interview, host):
    start = interview["starts_at"].astimezone(timezone.utc)
    end = start + timedelta(hours=1)
    fmt = "%Y%m%dT%H%M%SZ"
    return [
        "BEGIN:VEVENT",
        f"UID:interview-{interview['id']}@{host}",
        f"DTSTAMP:{now().strftime(fmt)}",
        f"DTSTART:{start.strftime(fmt)}",
        f"DTEND:{end.strftime(fmt)}",
        f"SUMMARY:{_ics_text(INTERVIEW_KINDS[interview['kind']] + ' – ' + interview['company'])}",
        f"DESCRIPTION:{_ics_text(interview['role'] + chr(10) + (interview.get('prep') or ''))}",
        f"LOCATION:{_ics_text(interview.get('location'))}",
        "BEGIN:VALARM",
        "TRIGGER:-PT1H",
        "ACTION:DISPLAY",
        "DESCRIPTION:Interview in one hour",
        "END:VALARM",
        "END:VEVENT",
    ]


def to_ics(interview, host):
    """A calendar file (.ics) for an interview. Opens in Outlook, Google or Apple Calendar."""
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Sparet//SV"]
    lines += _event_lines(interview, host)
    lines.append("END:VCALENDAR")
    return "\r\n".join(lines) + "\r\n"


assert set(NEXT_MOVES) == set(STATUSES)
