import datetime
import json
import re
import subprocess
import urllib.parse
from pathlib import Path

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


def find_best_pdf_url(html: str, dt: datetime.date) -> str | None:
    soup = BeautifulSoup(html, "html.parser")
    tokens = [t.lower() for t in date_tokens(dt)]
    candidates = []

    for a in soup.find_all("a", href=True):
        href = urllib.parse.urljoin(BASE_URL, a["href"])
        text = " ".join(a.get_text(" ", strip=True).split()).lower()
        combined = f"{href.lower()} {text}"

        if ".pdf" not in combined and "pdf" not in combined:
            continue

        score = 0
        if any(tok in combined for tok in tokens):
            score += 10
        if ".pdf" in href.lower():
            score += 5
        candidates.append((score, href))

    if not candidates:
        return None
    candidates.sort(key=lambda x: x[0], reverse=True)
    return candidates[0][1]


def extract_pdf_text_pdftotext(path: Path) -> list[str]:
    res = subprocess.run(
        ["pdftotext", "-layout", str(path), "-"],
        check=True,
        capture_output=True,
        text=True,
        errors="ignore",
    )
    lines = []
    for raw in res.stdout.splitlines():
        line = re.sub(r"\s{2,}", " ", raw).strip()
        if not line:
            continue
        if re.fullmatch(r"\d{1,3}", line):
            continue
        if re.fullmatch(r"[CVMSPDcvmsdp]", line):
            continue
        lines.append(line)
    return lines


def detect_section(line: str, current: str) -> str:
    up = re.sub(r"\s+", " ", line.upper()).strip()
    if len(up) > 150:
        return current
    if re.search(r"\b(SF[ÂA]NTA\s+(ȘI\s+DUMNEZEIASCA\s+)?LITURGHIE|LITURGHIA\s+SF[ÂA]NTULUI|DUMNEZEIASCA\s+LITURGHIE)\b", up):
        return "liturghia"
    if re.search(r"\bVECERNIA\b", up) and "DUPĂ LITURGHIE" not in up:
        return "vecernia"
    if re.search(r"\bUTRENIA\b", up):
        return "utrenia"
    return current


def split_services(lines: list[str], dt: datetime.date) -> dict:
    vecernia, utrenia, liturghia = [], [], []
    mode = "utrenia"
    for line in lines:
        mode = detect_section(line, mode)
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

    pdf_url = find_best_pdf_url(resp.text, today)
    if not pdf_url:
        raise RuntimeError("Nu am găsit PDF pentru data de azi.")

    pdf_resp = requests.get(pdf_url, headers=HEADERS, timeout=60)
    pdf_resp.raise_for_status()

    tmp_pdf = Path("slujba_azi.pdf")
    tmp_pdf.write_bytes(pdf_resp.content)

    lines = extract_pdf_text_pdftotext(tmp_pdf)
    payload = split_services(lines, today)
    Path("slujba.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
