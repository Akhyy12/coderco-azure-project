"""Tester av ren logik – behöver ingen databas."""
import io
import json
from datetime import date, datetime, timedelta, timezone

import pytest

import logic
import platsbanken

NOW = datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc)


def form(**overrides):
    base = {"company": "Smartoptics", "role": "IT Operations Engineer", "location": "",
            "work_mode": "", "salary": "", "deadline": "", "applied_on": "",
            "link": "", "contact": "", "tags": "", "notes": ""}
    base.update(overrides)
    return base


def test_valid_form_is_cleaned():
    data, errors = logic.clean_form(form(company="  Volvo  ", applied_on="2026-12-01",
                                         work_mode="hybrid", tags="Azure, devops, azure"))
    assert errors == {}
    assert data["company"] == "Volvo"
    assert data["applied_on"] == date(2026, 12, 1)
    assert data["work_mode"] == "hybrid"
    assert data["tags"] == ["azure", "devops"]
    assert data["link"] is None


def test_company_and_role_are_required():
    _, errors = logic.clean_form(form(company="", role=" "))
    assert set(errors) == {"company", "role"}


def test_link_must_be_http():
    _, errors = logic.clean_form(form(link="javascript:alert(1)"))
    assert "link" in errors


def test_unknown_work_mode_is_ignored():
    data, errors = logic.clean_form(form(work_mode="månen"))
    assert errors == {} and data["work_mode"] is None


def test_bad_date_gives_error():
    _, errors = logic.clean_form(form(deadline="imorgon"))
    assert "deadline" in errors


def test_interview_form():
    data, errors = logic.clean_interview({"day": "2026-12-11", "time": "14:00", "kind": "video"})
    assert errors == {}
    assert data["starts_at"].astimezone(timezone.utc).hour == 13  # vintertid: UTC+1
    _, errors = logic.clean_interview({"day": "", "time": "", "kind": "dans"})
    assert set(errors) == {"when", "kind"}


def test_position_between():
    assert logic.position_between(None, None) == 1024
    assert logic.position_between(1024, 2048) == 1536
    assert logic.position_between(None, 1024) < 1024
    assert logic.position_between(2048, None) > 2048


def test_follow_up_after_seven_days():
    waited = {"status": "applied", "last_activity_at": NOW - timedelta(days=8), "updated_at": NOW}
    fresh = {"status": "applied", "last_activity_at": NOW - timedelta(days=2), "updated_at": NOW}
    interview = {"status": "interview", "last_activity_at": NOW - timedelta(days=30), "updated_at": NOW}
    assert logic.needs_follow_up(waited, NOW)
    assert not logic.needs_follow_up(fresh, NOW)
    assert not logic.needs_follow_up(interview, NOW)


def test_deadline_soon():
    today = date(2026, 12, 3)
    assert logic.deadline_soon({"status": "saved", "deadline": date(2026, 12, 6)}, today)
    assert not logic.deadline_soon({"status": "saved", "deadline": date(2026, 12, 30)}, today)
    assert not logic.deadline_soon({"status": "applied", "deadline": date(2026, 12, 6)}, today)


def test_statistics():
    t = lambda d: NOW - timedelta(days=d)  # noqa: E731
    events = [
        {"application_id": 1, "status": "saved", "changed_at": t(20)},
        {"application_id": 1, "status": "applied", "changed_at": t(18)},
        {"application_id": 1, "status": "interview", "changed_at": t(10)},
        {"application_id": 2, "status": "applied", "changed_at": t(9)},
        {"application_id": 2, "status": "rejected", "changed_at": t(5)},
        {"application_id": 3, "status": "applied", "changed_at": t(1)},
        {"application_id": 4, "status": "saved", "changed_at": t(1)},
    ]
    s = logic.statistics(events, today=NOW.date())
    assert s["applied"] == 3
    assert s["reached"]["interview"] == 1
    assert s["interview_rate"] == 33
    assert s["answer_rate"] == 67
    assert s["median_answer_days"] == 6  # median av 8 och 4
    assert sum(w["n"] for w in s["per_week"]) == 3


def test_csv_blocks_formulas():
    rows = [{"company": "=HYPERLINK(\"x\")", "role": "DevOps", "status": "applied",
             "applied_on": date(2026, 12, 1), "deadline": None, "contact": None,
             "link": None, "notes": None, "tags": ["azure"], "location": None,
             "work_mode": "remote", "salary": None}]
    out = logic.to_csv(rows)
    assert "'=HYPERLINK" in out
    assert "Distans" in out


def test_ics_file():
    interview = {"id": 7, "kind": "video", "company": "Smartoptics", "role": "IT Ops",
                 "starts_at": datetime(2026, 12, 11, 13, 0, tzinfo=timezone.utc),
                 "location": "Teams", "prep": "Fråga om, och om; teamet"}
    ics = logic.to_ics(interview, "tm.omertiftikci.com")
    assert "DTSTART:20261211T130000Z" in ics
    assert r"Fråga om\, och om\; teamet" in ics
    assert ics.endswith("END:VCALENDAR\r\n")


# ---------- Platsbanken ----------

def test_parse_platsbanken_links():
    assert platsbanken.parse_ad_id("https://arbetsformedlingen.se/platsbanken/annonser/31060227") == "31060227"
    assert platsbanken.parse_ad_id("31060227") == "31060227"
    with pytest.raises(platsbanken.PlatsbankenError):
        platsbanken.parse_ad_id("https://evil.example/31060227")


def test_platsbanken_ad_to_form():
    ad = {
        "headline": "DevOps Engineer",
        "employer": {"name": "Trafikverket"},
        "workplace_address": {"municipality": "Solna"},
        "application_deadline": "2026-12-20T23:59:59",
        "salary_description": "Individuell lönesättning",
    }

    def fake_open(request, timeout):
        assert request.full_url.endswith("/ad/31060227")
        return io.BytesIO(json.dumps(ad).encode())

    data = platsbanken.to_form(platsbanken.fetch_ad("31060227", opener=fake_open), "31060227")
    assert data["company"] == "Trafikverket"
    assert data["role"] == "DevOps Engineer"
    assert data["location"] == "Solna"
    assert data["deadline"] == date(2026, 12, 20)
    assert data["link"].endswith("/annonser/31060227")


def test_weekly_goal_and_streak():
    today = date(2026, 12, 3)  # torsdag
    def sent(app_id, days_ago):
        return {"application_id": app_id, "status": "applied",
                "changed_at": datetime(2026, 12, 3, 10, tzinfo=timezone.utc) - timedelta(days=days_ago)}
    events = [sent(1, 0), sent(2, 1)]                      # den här veckan: 2
    events += [sent(10 + i, 7) for i in range(3)]          # förra veckan: 3
    events += [sent(20 + i, 14) for i in range(3)]         # veckan före: 3
    g = logic.weekly_goal(events, goal=3, today=today)
    assert g["done"] == 2 and g["left"] == 1
    assert g["streak"] == 2
    assert g["days_left"] == 3
    assert logic.weekly_goal(events, goal=2, today=today)["streak"] == 3


def test_calendar_feed_has_all_interviews():
    rows = [{"id": i, "kind": "phone", "company": f"F{i}", "role": "R", "location": None, "prep": None,
             "starts_at": datetime(2026, 12, 10 + i, 9, tzinfo=timezone.utc)} for i in range(3)]
    cal = logic.to_calendar(rows, "tm.example")
    assert cal.count("BEGIN:VEVENT") == 3
    assert "X-WR-CALNAME" in cal
