import datetime
import json
import re
import urllib.parse
from pathlib import Path

import pdfplumber
import requests
from bs4 import BeautifulSoup

BASE_URL = "https://www.slujbeortodoxe.com/"
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; SlujbaSync/1.0)"}

MONTHS_RO = {
    1: "ianuarie", 2: "februarie", 3: "martie", 4: "aprilie",
    5: "mai", 6: "iunie", 7: "iulie", 8: "august",
    9: "septembrie", 10: "octombrie", 11: "noiembrie", 12: "decembrie",
}


def date_tokens(dt: datetime.date) -> list[str]:
    month_name = MONTHS_RO[dt.month]
    return [
        f"{dt.day:02d}.{dt.month:02d}.{dt.year}",
        f"{dt.day}.{dt.month}.{dt.year}",
        f"{dt.day:02d}-{dt.month:02d}-{dt.year}",
        f"{dt.day:02d} {month_name}",
        f"{dt.day} {month_name}",
    ]


def find_best_file_url(html: str, dt: datetime.date) -> str | None:
    soup = BeautifulSoup(html, "html.parser")
    tokens = [t.lower() for t in date_tokens(dt)]
    candidates = []

    for a in soup.find_all("a", href=True):
        href = urllib.parse.urljoin(BASE_URL, a["href"])
        text = " ".join(a.get_text(" ", strip=True).split()).lower()
        combined = f"{href.lower()} {text}"

        if not any(ext in combined for ext in (".docx", ".doc", ".pdf", "export", "download", "drive.google.com")):
            continue

        score = 0
        if any(tok in combined for tok in tokens):
            score += 10
        if ".pdf" in href.lower():
            score += 4
        elif ".docx" in href.lower():
            score += 3
        elif ".doc" in href.lower():
            score += 2
        candidates.append((score, href))

    if not candidates:
        return None
    candidates.sort(key=lambda x: x[0], reverse=True)
    return candidates[0][1]


def extract_pdf_lines(path: Path) -> list[str]:
    lines = []
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages:
            txt = page.extract_text() or ""
            for raw in txt.splitlines():
                line = " ".join(raw.split())
                if line and not re.fullmatch(r"\d{1,3}", line):
                    lines.append(line)
    return lines


def split_services(lines: list[str], dt: datetime.date) -> dict:
    vecernia, utrenia, liturghia = [], [], []
    mode = "utrenia"

    for line in lines:
        up = line.upper()
        if "VECERNIA" in up and len(line) < 90:
            mode = "vecernia"
        elif ("SFÂNTA ȘI DUMNEZEIASCA LITURGHIE" in up or "SFÂNTA LITURGHIE" in up) and len(line) < 110:
            mode = "liturghia"
        elif "UTRENIA" in up and len(line) < 110 and mode != "liturghia":
            mode = "utrenia"

        if mode == "vecernia":
            vecernia.append(line)
        elif mode == "liturghia":
            liturghia.append(line)
        else:
            utrenia.append(line)

    return {
        "data": dt.strftime("%d.%m.%Y"),
        "titlu": lines[0] if lines else "Slujba zilei",
        "vecernia": vecernia,
        "utrenia": utrenia,
        "liturghia": liturghia,
    }


def main():
    today = datetime.date.today()
    resp = requests.get(BASE_URL, headers=HEADERS, timeout=30)
    resp.raise_for_status()

    file_url = find_best_file_url(resp.text, today)
    if not file_url:
        raise RuntimeError("Nu am găsit fișier pentru data de azi.")

    file_resp = requests.get(file_url, headers=HEADERS, timeout=60)
    file_resp.raise_for_status()

    tmp_pdf = Path("slujba_azi.pdf")
    tmp_pdf.write_bytes(file_resp.content)

    lines = extract_pdf_lines(tmp_pdf)
    payload = split_services(lines, today)
    Path("slujba.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
