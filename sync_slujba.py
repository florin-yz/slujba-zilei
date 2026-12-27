import datetime
import json
import re
import urllib.parse
from pathlib import Path

import requests
from bs4 import BeautifulSoup

BASE_URL = "https://www.slujbeortodoxe.com/"
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; SlujbaSync/2.0)"}

MONTHS_RO = {
    "ianuarie": 1, "februarie": 2, "martie": 3, "aprilie": 4,
    "mai": 5, "iunie": 6, "iulie": 7, "august": 8,
    "septembrie": 9, "octombrie": 10, "noiembrie": 11, "decembrie": 12,
}
MONTH_NAMES = {v: k for k, v in MONTHS_RO.items()}


def parse_date_from_text(text: str, fallback_year: int) -> datetime.date | None:
    t = text.lower()

    m = re.search(r"\b(\d{1,2})[./-](\d{1,2})(?:[./-](\d{4}))?\b", t)
    if m:
        day, month = int(m.group(1)), int(m.group(2))
        year = int(m.group(3)) if m.group(3) else fallback_year
        try:
            return datetime.date(year, month, day)
        except ValueError:
            pass

    for name, month in MONTHS_RO.items():
        m = re.search(rf"\b(\d{{1,2}})\s+{name}(?:\s+(\d{{4}}))?\b", t)
        if m:
            day = int(m.group(1))
            year = int(m.group(2)) if m.group(2) else fallback_year
            try:
                return datetime.date(year, month, day)
            except ValueError:
                pass

    return None


def classify_service(text: str) -> str:
    t = text.lower()
    if "vecern" in t:
        return "vecernia"
    return "utrenia_liturghia"


def collect_links_from_page(url: str, depth: int = 0, visited: set[str] | None = None) -> list[tuple[str, str]]:
    if visited is None:
        visited = set()
    if url in visited or depth > 1:
        return []
    visited.add(url)

    resp = requests.get(url, headers=HEADERS, timeout=30)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "html.parser")

    results = []
    subpages = []

    for a in soup.find_all("a", href=True):
        href = urllib.parse.urljoin(url, a["href"].strip())
        label = " ".join(a.get_text(" ", strip=True).split())
        combined = f"{label} {href}".lower()

        if ".pdf" in combined or "export=download" in combined or "drive.google.com" in combined:
            results.append((href, label or href))
        elif depth == 0 and urllib.parse.urlparse(href).netloc == urllib.parse.urlparse(BASE_URL).netloc:
            if any(k in combined for k in ("slujb", "arhiv", "duminic", "ziua", "calendar", "2026", "2027")):
                if not any(ext in combined for ext in (".jpg", ".png", ".jpeg", ".gif", ".css", ".js", ".doc", ".docx")):
                    subpages.append(href)

    for sub in subpages[:6]:
        try:
            results.extend(collect_links_from_page(sub, depth=depth + 1, visited=visited))
        except Exception:
            continue

    return results


def main():
    today = datetime.date.today()
    raw_links = collect_links_from_page(BASE_URL, depth=0)

    days_map: dict[str, dict] = {}

    for href, label in raw_links:
        dt = parse_date_from_text(f"{label} {href}", today.year)
        if not dt:
            continue

        kind = classify_service(f"{label} {href}")
        # Ziua liturgică: Vecernia de sâmbătă seara aparține duminicii următoare
        liturgical_dt = dt + datetime.timedelta(days=1) if (kind == "vecernia" and dt.weekday() == 5) else dt
        key = liturgical_dt.isoformat()

        entry = days_map.setdefault(
            key,
            {
                "data_iso": key,
                "data_ro": liturgical_dt.strftime("%d.%m.%Y"),
                "zi_saptamana": liturgical_dt.strftime("%A"),
                "vecernia_url": None,
                "vecernia_titlu": None,
                "utrenia_liturghia_url": None,
                "utrenia_liturghia_titlu": None,
            },
        )

        if kind == "vecernia" and not entry["vecernia_url"]:
            entry["vecernia_url"] = href
            entry["vecernia_titlu"] = label or f"Vecernia — {dt.strftime('%d.%m.%Y')}"
        elif kind == "utrenia_liturghia" and not entry["utrenia_liturghia_url"]:
            entry["utrenia_liturghia_url"] = href
            entry["utrenia_liturghia_titlu"] = label or f"Utrenia și Sfânta Liturghie — {dt.strftime('%d.%m.%Y')}"

    # Asigură prezența zilei de azi chiar dacă site-ul are alt format de link
    today_key = today.isoformat()
    if today_key not in days_map:
        days_map[today_key] = {
            "data_iso": today_key,
            "data_ro": today.strftime("%d.%m.%Y"),
            "zi_saptamana": today.strftime("%A"),
            "vecernia_url": None,
            "vecernia_titlu": None,
            "utrenia_liturghia_url": None,
            "utrenia_liturghia_titlu": None,
        }

    ordered_days = [days_map[k] for k in sorted(days_map.keys())]

    payload = {
        "actualizat_la": datetime.datetime.now().strftime("%d.%m.%Y %H:%M"),
        "azi_iso": today_key,
        "sursa": BASE_URL,
        "zile": ordered_days,
    }

    Path("slujbe.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
