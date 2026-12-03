"""Ren logik utan databas eller Flask – lätt att testa."""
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

# Förslag på nästa steg på detaljsidan. På tavlan kan man dra fritt.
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


# ---------- Formulär ----------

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
        errors[field] = "Datumet måste se ut som 2026-12-03."
        return None


def clean_form(form):
    """Tar emot formulärdata och returnerar (data, fel)."""
    data = {f: (form.get(f) or "").strip() for f in FIELDS}
    errors = {}

    if not data["company"]:
        errors["company"] = "Skriv vilket företag det gäller."
    if not data["role"]:
        errors["role"] = "Skriv vilken roll du söker."

    for field, limit in MAX_LENGTH.items():
        if len(data[field]) > limit:
            errors[field] = f"Max {limit} tecken."

    if data["link"]:
        parsed = urlparse(data["link"])
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            errors["link"] = "Länken måste börja med https:// eller http://"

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
        errors["when"] = "Välj både datum och tid."
    kind = form.get("kind")
    if kind not in INTERVIEW_KINDS:
        errors["kind"] = "Välj typ av intervju."
    data = {
        "starts_at": starts_at,
        "kind": kind,
        "with_whom": (form.get("with_whom") or "").strip()[:200] or None,
        "location": (form.get("location") or "").strip()[:300] or None,
        "prep": (form.get("prep") or "").strip()[:4000] or None,
    }
    return data, errors


def clean_contact(form):
    from db import CONTACT_FIELDS

    data = {f: (form.get(f) or "").strip() for f in CONTACT_FIELDS}
    errors = {}
    if not data["name"]:
        errors["name"] = "Skriv namnet."
    for field in ("name", "company", "title", "email", "phone"):
        if len(data[field]) > 120:
            errors[field] = "Max 120 tecken."
    if data["email"] and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", data["email"]):
        errors["email"] = "Det ser inte ut som en e-postadress."
    if data["linkedin"]:
        parsed = urlparse(data["linkedin"])
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            errors["linkedin"] = "Länken måste börja med https://"
    if len(data["notes"]) > 4000:
        errors["notes"] = "Max 4000 tecken."
    data["last_contacted_on"] = _parse_date(data["last_contacted_on"], "last_contacted_on", errors)
    for field in CONTACT_FIELDS:
        if data[field] == "":
            data[field] = None
    return data, errors


def valid_status(status):
    return status in STATUSES


def position_between(before, after):
    """Ny plats för ett kort som släpps mellan två andra (None = kolumnens kant)."""
    if before is None and after is None:
        return 1024.0
    if before is None:
        return after - 1024.0
    if after is None:
        return before + 1024.0
    return (before + after) / 2


# ---------- Tavlan ----------

def needs_follow_up(application, at=None):
    """Sökt, men ingenting har hänt på en vecka."""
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


# ---------- Detaljsidan ----------

def journey_stops(events):
    """Gör om statusbyten till linjens stationer: vilka är passerade och när."""
    reached = {}
    for e in sorted(events, key=lambda e: e["created_at"]):
        if e["kind"] == "status":
            reached.setdefault(e["status"], e["created_at"])
    stops = [
        {"status": s, "label": LABELS[s], "at": reached.get(s), "reached": s in reached}
        for s in STATIONS
    ]
    return stops, reached.get("rejected")


# ---------- Statistik ----------

def statistics(status_events, today=None):
    """Siffrorna till översikten. Bygger på statusbytena i tidslinjen."""
    today = today or date.today()
    by_app = {}
    for row in status_events:
        by_app.setdefault(row["application_id"], {}).setdefault(row["status"], row["changed_at"])

    # Hur långt varje ansökan har kommit längs linjen. En ansökan som nått
    # Intervju har också passerat Sparad och Sökt, även om de stegen hoppades över.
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
    """Skyddar mot CSV-injektion: en cell som börjar med = + - @ körs annars som formel i Excel."""
    value = value or ""
    return "'" + value if value[:1] in ("=", "+", "-", "@") else value


def to_csv(applications):
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["Företag", "Roll", "Status", "Ort", "Arbetssätt", "Lön",
                     "Sökt", "Sista dag", "Kontakt", "Taggar", "Länk", "Anteckningar"])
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
    # BOM gör att Excel visar å, ä och ö rätt.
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
        "DESCRIPTION:Intervju om en timme",
        "END:VALARM",
        "END:VEVENT",
    ]


def to_ics(interview, host):
    """En kalenderfil (.ics) för en intervju. Öppnas i Outlook, Google eller Apple Kalender."""
    return to_calendar([interview], host, name=None)


def to_calendar(interviews, host, name="Spåret – intervjuer"):
    """Ett helt kalenderflöde. Kalenderappen hämtar det på nytt med jämna mellanrum."""
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Sparet//SV", "CALSCALE:GREGORIAN"]
    if name:
        lines += [f"X-WR-CALNAME:{_ics_text(name)}", "REFRESH-INTERVAL;VALUE=DURATION:PT1H", "X-PUBLISHED-TTL:PT1H"]
    for interview in interviews:
        lines += _event_lines(interview, host)
    lines.append("END:VCALENDAR")
    return "\r\n".join(lines) + "\r\n"


# ---------- Veckomål ----------

def weekly_goal(status_events, goal, today=None):
    """Hur många ansökningar som skickats i veckan, och hur många veckor i rad målet nåtts."""
    today = today or date.today()
    sent = {}
    for row in status_events:
        sent.setdefault(row["application_id"], {}).setdefault(row["status"], row["changed_at"])
    per_week = {}
    for first in sent.values():
        moment = first.get("applied") or first.get("interview") or first.get("offer")
        if moment:
            d = moment.astimezone(STOCKHOLM).date()
            monday = d - timedelta(days=d.weekday())
            per_week[monday] = per_week.get(monday, 0) + 1

    this_monday = today - timedelta(days=today.weekday())
    done = per_week.get(this_monday, 0)
    streak = 1 if done >= goal else 0
    week = this_monday - timedelta(weeks=1)
    while per_week.get(week, 0) >= goal:
        streak += 1
        week -= timedelta(weeks=1)
    return {
        "goal": goal,
        "done": done,
        "left": max(0, goal - done),
        "percent": min(100, round(100 * done / goal)),
        "streak": streak,
        "days_left": 6 - today.weekday(),
    }


assert set(NEXT_MOVES) == set(STATUSES)
