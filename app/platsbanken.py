"""Hämtar en annons från Platsbanken via Arbetsförmedlingens öppna JobSearch-API.

API:et är öppet (ingen nyckel) och datan är CC0.
https://jobsearch.api.jobtechdev.se
"""
import json
import logging
import re
import urllib.error
import urllib.request
from datetime import date

log = logging.getLogger(__name__)

API = "https://jobsearch.api.jobtechdev.se/ad/{id}"
AD_URL = "https://arbetsformedlingen.se/platsbanken/annonser/{id}"


class PlatsbankenError(Exception):
    """Fel som visas för användaren."""


def parse_ad_id(text):
    """Tar en länk eller ett annons-id och returnerar id:t."""
    text = (text or "").strip()
    if re.fullmatch(r"\d{5,12}", text):
        return text
    match = re.search(r"arbetsformedlingen\.se/platsbanken/annonser/(\d{5,12})", text)
    if match:
        return match.group(1)
    raise PlatsbankenError("Klistra in en länk från Platsbanken, t.ex. arbetsformedlingen.se/platsbanken/annonser/31060227")


def fetch_ad(ad_id, opener=urllib.request.urlopen):
    request = urllib.request.Request(
        API.format(id=ad_id),
        headers={"Accept": "application/json", "User-Agent": "Sparet/1.0"},
    )
    try:
        with opener(request, timeout=8) as response:
            return json.load(response)
    except urllib.error.HTTPError as err:
        if err.code == 404:
            raise PlatsbankenError("Annonsen finns inte längre i Platsbanken.") from err
        log.warning("Platsbanken svarade %s för annons %s", err.code, ad_id)
        raise PlatsbankenError("Platsbanken svarar inte just nu. Försök igen om en stund.") from err
    except (urllib.error.URLError, TimeoutError, ValueError) as err:
        log.warning("Kunde inte hämta annons %s: %s", ad_id, err)
        raise PlatsbankenError("Platsbanken svarar inte just nu. Försök igen om en stund.") from err


def _get(data, *path):
    for key in path:
        if not isinstance(data, dict):
            return None
        data = data.get(key)
    return data


def to_form(ad, ad_id):
    """Gör om API-svaret till samma fält som formuläret använder."""
    address = _get(ad, "workplace_address") or {}
    location = address.get("municipality") or address.get("city") or address.get("region")

    deadline = None
    raw_deadline = _get(ad, "application_deadline")
    if raw_deadline:
        try:
            deadline = date.fromisoformat(raw_deadline[:10])
        except ValueError:
            deadline = None

    salary = _get(ad, "salary_description") or _get(ad, "salary_type", "label")

    return {
        "company": (_get(ad, "employer", "name") or _get(ad, "employer", "workplace") or "")[:120],
        "role": (_get(ad, "headline") or "")[:120],
        "location": location,
        "work_mode": None,
        "salary": salary[:80] if salary else None,
        "deadline": deadline,
        "applied_on": None,
        "link": AD_URL.format(id=ad_id),
        "contact": None,
        "tags": [],
        "notes": None,
    }
