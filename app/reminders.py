"""Skickar påminnelser via mejl. Körs som ett schemalagt jobb, inte av webbappen.

  - Intervjuer inom ett dygn som inte har påmints än
  - Ansökningar som stått på "Sökt" utan svar i en vecka

Lokalt:  docker compose run --rm flask python reminders.py
I Azure: ett Container Apps Job som kör samma kommando varje morgon.
"""
import html
import logging
import os
import sys
import time

import db
import mailer
from flags import flags
from logic import FOLLOW_UP_AFTER_DAYS, STOCKHOLM
from db import INTERVIEW_KINDS

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("reminders")

WEEKDAYS = ["mån", "tis", "ons", "tor", "fre", "lör", "sön"]


def when(moment):
    local = moment.astimezone(STOCKHOLM)
    return f"{WEEKDAYS[local.weekday()]} {local.day}/{local.month} kl {local:%H:%M}"


def build_message(interviews, follow_ups, base_url):
    lines, items = [], []
    if interviews:
        lines.append("Intervjuer det närmaste dygnet:")
        items.append("<h2>Intervjuer det närmaste dygnet</h2><ul>")
        for i in interviews:
            text = f"{when(i['starts_at'])}: {i['company']}, {i['role']} ({INTERVIEW_KINDS[i['kind']]})"
            lines.append(f"  - {text}")
            link = f"{base_url}/ansokan/{i['application_id']}"
            items.append(f'<li><a href="{html.escape(link)}">{html.escape(text)}</a></li>')
        items.append("</ul>")
        lines.append("")
    if follow_ups:
        lines.append(f"Inget svar på {FOLLOW_UP_AFTER_DAYS}+ dagar, dags att följa upp:")
        items.append(f"<h2>Inget svar på {FOLLOW_UP_AFTER_DAYS}+ dagar</h2><ul>")
        for a in follow_ups:
            lines.append(f"  - {a['company']}, {a['role']}")
            link = f"{base_url}/ansokan/{a['id']}"
            items.append(f'<li><a href="{html.escape(link)}">{html.escape(a["company"])}, {html.escape(a["role"])}</a></li>')
        items.append("</ul>")

    count = len(interviews) + len(follow_ups)
    subject = f"Spåret: {count} sak{'er' if count != 1 else ''} att ta tag i"
    return subject, "\n".join(lines), "".join(items)


def run():
    flags.init_app(None)
    time.sleep(2)  # ge Unleash-klienten en chans att hämta flaggorna
    if not flags.on("email-reminders"):
        log.info("Flaggan email-reminders är av, inga mejl skickas")
        return 0

    base_url = os.environ.get("PUBLIC_URL", "http://localhost:3000").rstrip("/")
    with db.connect() as conn:
        interviews = db.interviews_to_remind(conn)
        follow_ups = db.follow_ups_to_remind(conn, FOLLOW_UP_AFTER_DAYS)
        if not interviews and not follow_ups:
            log.info("Inget att påminna om idag")
            return 0

        subject, text, body = build_message(interviews, follow_ups, base_url)
        mailer.send(subject, text, body)
        log.info("Skickade påminnelse: %s intervjuer, %s uppföljningar", len(interviews), len(follow_ups))

        for i in interviews:
            db.mark_interview_reminded(conn, i["id"])
        for a in follow_ups:
            db.mark_followed_up(conn, a["id"])
    return 0


if __name__ == "__main__":
    sys.exit(run())
