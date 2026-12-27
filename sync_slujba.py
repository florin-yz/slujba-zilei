import datetime
import json
import re
import urllib.parse
from pathlib import Path

import requests
from bs4 import BeautifulSoup

BASE_URL = "https://www.slujbeortodoxe.com/"
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; SlujbaSync/3.0)"}

MONTHS_RO = {
    "ianuarie": 1, "februarie": 2, "martie": 3, "aprilie": 4,
    "mai": 5, "iunie": 6, "iulie": 7, "august": 8,
    "septembrie": 9, "octombrie": 10, "noiembrie": 11, "decembrie": 12,
}


def normalize_text(s: str) -> str:
    return " ".join(s.split()).strip()


def extract_dates(text: str, default_year: int) -> list[datetime.date]:
    t = text.lower()
    dates: list[datetime.date] = []

    # dd.mm.yyyy / dd-mm-yyyy / dd/mm/yyyy
    for m in re.finditer(r"\b(\d{1,2})[./-](\d{1,2})[./-](\d{4})\b", t):
        d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        try:
            dates.append(datetime.date(y, mo, d))
        except ValueError:
            pass

    # "23/24 decembrie 2026" sau "27 decembrie 2026"
    for name, mo in MONTHS_RO.items():
        for m in re.finditer(rf"\b(\d{{1,2}})(?:\s*/\s*(\d{{1,2}}))?\s+{name}(?:\s+(\d{{4}}))?\b", t):
            d1 = int(m.group(1))
            y = int(m.group(3)) if m.group(3) else default_year
            try:
                dates.append(datetime.date(y, mo, d1))
            except ValueError:
                pass
            if m.group(2):
                d2 = int(m.group(2))
                try:
                    dates.append(datetime.date(y, mo, d2))
                except ValueError:
                    pass

    return dates


def find_context_title(a_tag) -> str:
    # Caută cel mai apropiat titlu/paragraf dinaintea butonului de descărcare
    curr = a_tag
    for _ in range(5):
        parent = curr.parent
        if not parent:
            break
        prev = parent.find_previous_sibling(["h1", "h2", "h3", "h4", "p", "div"])
        while prev:
            txt = normalize_text(prev.get_text(" ", strip=True))
            if txt and len(txt) > 12 and not txt.lower().startswith("descărcați"):
                return txt
            prev = prev.find_previous_sibling(["h1", "h2", "h3", "h4", "p", "div"])
        curr = parent
    return normalize_text(a_tag.get_text(" ", strip=True))


def classify_entry(title: str, href: str) -> tuple[str, int]:
    low = f"{title} {href}".lower()

    # Slujbe speciale
    is_special = any(
        k in low
        for k in (
            "ceasurilor",
            "obednița",
            "pavecernița",
            "tedeum",
            "colinde",
            "acatist",
            "paraclis",
            "sfințirea",
            "rânduiala",
        )
    )
    if is_special:
        return "special", 1

    # Vecernia (exclusiv fără litie)
    if "vecern" in low and "liturghie" not in low:
        has_litie = ("cu litie" in low) or ("urmată de litie" in low) or ("litie" in low and "fără litie" not in low)
        if has_litie:
            return "skip_vecernia_litie", 0
        if "fără litie" in low:
            return "vecernia", 3
        return "vecernia", 2

    # Utrenia + Sfânta Liturghie (preferă fără canoane)
    if "utrenia" in low or "liturghie" in low:
        if "fără canoane" in low:
            return "utrenia_liturghia", 3
        if "cu canoane" in low:
            return "utrenia_liturghia", 1
        return "utrenia_liturghia", 2

    return "special", 1


def main():
    today = datetime.date.today()
    resp = requests.get(BASE_URL, headers=HEADERS, timeout=30)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "html.parser")

    days_map: dict[str, dict] = {}
    special_items: list[dict] = []
    seen_special_urls: set[str] = set()

    for a in soup.find_all("a", href=True):
        href = urllib.parse.urljoin(BASE_URL, a["href"].strip())
        low_href = href.lower()
        btn_text = normalize_text(a.get_text(" ", strip=True)).lower()

        is_pdf = ".pdf" in low_href or ("pdf" in btn_text and "descărcați" in btn_text)
        if not is_pdf:
            continue

        title = find_context_title(a)
        kind, score = classify_entry(title, href)
        if kind == "skip_vecernia_litie":
            continue

        dates = extract_dates(f"{title} {href}", today.year)
        in_window_dates = [d for d in dates if abs((d - today).days) <= 10]

        if kind == "special":
            if in_window_dates and href not in seen_special_urls:
                seen_special_urls.add(href)
                special_items.append({
                    "titlu": title,
                    "url": href,
                    "data_iso": min(in_window_dates).isoformat(),
                })
            continue

        if not in_window_dates:
            continue

        # Ziua liturgică: vecernia de sâmbătă se leagă de duminică
        target_dates = []
        for d in in_window_dates:
            if kind == "vecernia" and d.weekday() == 5:
                target_dates.append(d + datetime.timedelta(days=1))
            else:
                target_dates.append(d)

        for dt in target_dates:
            if abs((dt - today).days) > 10:
                continue
            key = dt.isoformat()
            entry = days_map.setdefault(
                key,
                {
                    "data_iso": key,
                    "data_ro": dt.strftime("%d.%m.%Y"),
                    "zi_saptamana": dt.strftime("%A"),
                    "vecernia_url": None,
                    "vecernia_titlu": None,
                    "vecernia_score": 0,
                    "utrenia_liturghia_url": None,
                    "utrenia_liturghia_titlu": None,
                    "utrenia_liturghia_score": 0,
                },
            )

            if kind == "vecernia" and score > entry["vecernia_score"]:
                entry["vecernia_url"] = href
                entry["vecernia_titlu"] = title
                entry["vecernia_score"] = score
            elif kind == "utrenia_liturghia" and score > entry["utrenia_liturghia_score"]:
                entry["utrenia_liturghia_url"] = href
                entry["utrenia_liturghia_titlu"] = title
                entry["utrenia_liturghia_score"] = score

    # Asigură prezența zilei de azi chiar dacă lipsește din extragere
    today_key = today.isoformat()
    if today_key not in days_map:
        days_map[today_key] = {
            "data_iso": today_key,
            "data_ro": today.strftime("%d.%m.%Y"),
            "zi_saptamana": today.strftime("%A"),
            "vecernia_url": None,
            "vecernia_titlu": None,
            "vecernia_score": 0,
            "utrenia_liturghia_url": None,
            "utrenia_liturghia_titlu": None,
            "utrenia_liturghia_score": 0,
        }

    ordered_days = []
    for k in sorted(days_map.keys()):
        item = days_map[k]
        item.pop("vecernia_score", None)
        item.pop("utrenia_liturghia_score", None)
        ordered_days.append(item)

    payload = {
        "actualizat_la": datetime.datetime.now().strftime("%d.%m.%Y %H:%M"),
        "azi_iso": today_key,
        "sursa": BASE_URL,
        "zile": ordered_days,
        "slujbe_speciale": special_items,
    }

    Path("slujbe.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
