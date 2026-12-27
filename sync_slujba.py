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


def extract_page_columns_text(page) -> list[str]:
    words = page.extract_words(use_text_flow=False) or []
    if not words:
        txt = page.extract_text() or ""
        return [ln.strip() for ln in txt.splitlines() if ln.strip()]

    width = page.width or 600
    mid = width / 2.0

    left_words = [w for w in words if (w["x0"] + w["x1"]) / 2.0 < mid * 0.96]
    right_words = [w for w in words if (w["x0"] + w["x1"]) / 2.0 >= mid * 0.96]

    # Dacă nu e clar pe 2 coloane, păstrează ordinea normală
    if len(left_words) < 15 or len(right_words) < 15:
        ordered = [words]
    else:
        ordered = [left_words, right_words]

    out_lines = []
    for col in ordered:
        col_sorted = sorted(col, key=lambda w: (round(w["top"] / 6.0), w["x0"]))
        rows = []
        cur_y = None
        cur_row = []
        for w in col_sorted:
            y = round(w["top"] / 6.0)
            if cur_y is None or abs(y - cur_y) <= 1:
                cur_row.append(w)
                cur_y = y if cur_y is None else cur_y
            else:
                rows.append(" ".join(x["text"] for x in sorted(cur_row, key=lambda z: z["x0"])))
                cur_row = [w]
                cur_y = y
        if cur_row:
            rows.append(" ".join(x["text"] for x in sorted(cur_row, key=lambda z: z["x0"])))
        out_lines.extend(rows)
    return out_lines


def clean_lines(raw_lines: list[str]) -> list[str]:
    merged = []
    skip_single = {"c", "v", "m", "s", "p", "d"}

    for raw in raw_lines:
        line = " ".join(raw.split()).strip()
        if not line:
            continue
        if re.fullmatch(r"\d{1,3}", line):
            continue
        if line.lower() in skip_single:
            continue

        # Lipește cuvintele rupte cu cratimă la final de rând
        if merged and merged[-1].endswith("-") and re.match(r"^[a-zăâîșț]", line, re.I):
            merged[-1] = merged[-1][:-1] + line
            continue

        # Lipește continuările evidente (încep cu literă mică sau cifră de verset după număr)
        if merged and not re.match(r"^(PREOTUL|DIACONUL|STRANA|CORUL)\s*:", line, re.I):
            prev = merged[-1]
            prev_ends_sentence = re.search(r"[.!?:;…»”\"]\s*$", prev) is not None
            starts_lowercase = re.match(r"^[a-zăâîșț]", line) is not None
            is_short_heading = len(line) < 55 and line.isupper()

            if (not prev_ends_sentence and starts_lowercase) or (
                re.match(r"^\d+\.\s+[a-zăâîșț]", line) and len(prev) < 25
            ):
                merged[-1] = f"{prev} {line}"
                continue
            if is_short_heading:
                merged.append(line)
                continue

        merged.append(line)

    return merged


def detect_section(line: str, current: str) -> str:
    up = re.sub(r"\s+", " ", line.upper()).strip()
    if len(up) > 140:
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
    seen_marker = False

    for line in lines:
        new_mode = detect_section(line, mode)
        if new_mode != mode or re.search(r"\b(VECERNIA|UTRENIA|LITURGHIE)\b", line.upper()):
            seen_marker = True
        mode = new_mode

        if mode == "vecernia":
            vecernia.append(line)
        elif mode == "liturghia":
            liturghia.append(line)
        else:
            utrenia.append(line)

    # Dacă nu s-a detectat nicio delimitare clară, nu lăsa totul gol pe o rubrică
    if not seen_marker and lines and not liturghia and not vecernia:
        utrenia = lines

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

    raw_lines = []
    with pdfplumber.open(tmp_pdf) as pdf:
        for page in pdf.pages:
            raw_lines.extend(extract_page_columns_text(page))

    lines = clean_lines(raw_lines)
    payload = split_services(lines, today)
    Path("slujba.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
