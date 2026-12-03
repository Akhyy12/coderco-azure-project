"""Skickar mejl via SMTP.

Lokalt går mejlen till Mailpit (http://localhost:8025), så inget skickas på riktigt.
I Azure pekar SMTP_* på en riktig mejltjänst.
"""
import os
import smtplib
from email.message import EmailMessage


def send(subject, text, html=None):
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = os.environ["MAIL_FROM"]
    msg["To"] = os.environ["MAIL_TO"]
    msg.set_content(text)
    if html:
        msg.add_alternative(html, subtype="html")

    host = os.environ["SMTP_HOST"]
    port = int(os.environ.get("SMTP_PORT", "587"))
    with smtplib.SMTP(host, port, timeout=15) as smtp:
        if os.environ.get("SMTP_STARTTLS", "true") == "true":
            smtp.starttls()
        if os.environ.get("SMTP_USERNAME"):
            smtp.login(os.environ["SMTP_USERNAME"], os.environ["SMTP_PASSWORD"])
        smtp.send_message(msg)
