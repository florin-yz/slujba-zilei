import datetime
import json
import re
import subprocess
import urllib.parse
import zipfile
import xml.etree.ElementTree as ET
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


def find_best_file_url(html: str, dt: datetime.date) -> tuple[str | None, str]:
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
        if ".docx" in href.lower():
            score += 6
        elif ".doc" in href.lower():
            score += 5
        elif ".pdf" in href.lower():
            score += 2
        candidates.append((score, href))

    if not candidates:
        return None, ""
    candidates.sort(key=lambda x: x[0], reverse=True)
    best_url = candidates[0][1]
    low = best_url.lower()
    kind = "docx" if ".docx" in low else ("doc" if ".doc" in low else "pdf")
    return best_url, kind


def extract_docx_lines(path: Path) -> list[str]:
    lines = []
    with zipfile.ZipFile(path) as zf:
        xml_data = zf.read("word/document.xml")
    root = ET.fromstring(xml_data)
    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    for p in root.findall(".//w:p", ns):
        texts = [t.text for t in p.findall(".//w:t", ns) if t.text]
        line = " ".join("".join(texts).split()).strip()
        if line:
            lines.append(line)
    return lines


def extract_doc_lines(path: Path) -> list[str]:
    # 1) Încearcă LibreOffice dacă e instalat (convertește .doc -> .docx)
    try:
        out_dir = Path("doc_tmp")
        out_dir.mkdir(exist_ok=True)
        subprocess.run(
            ["libreoffice", "--headless", "--convert-to", "docx", str(path), "--outdir", str(out_dir)],
            check=True,
            timeout=60,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        converted = out_dir / (path.stem + ".docx")
        if converted.exists():
            return extract_docx_lines(converted)
    except Exception:
        pass

    # 2) Fallback: extrage șiruri ASCII/UTF-16 lizibile din binar
    raw = path.read_bytes()
    text = raw.decode("latin-1", errors="ignore")
    chunks = re.findall(r"[A-Za-zĂÂÎȘȚăâîșț0-9 ,.;:!?()\"'„”\-]{6,}", text)
    return [" ".join(c.split()) for c in chunks]


def extract_pdf_lines(path: Path) -> list[str]:
    lines = []
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages:
            txt = page.extract_text() or ""
            for raw in txt.splitlines():
                line = " ".join(raw.split()).strip()
                if line and not re.fullmatch(r"\d{1,3}", line):
                    lines.append(line)
    return lines


def clean_lines(raw_lines: list[str]) -> list[str]:
    cleaned = []
    skip_single = {"c", "v", "m", "s", "p", "d"}
    for raw in raw_lines:
        line = " ".join(raw.split()).strip()
        if not line or re.fullmatch(r"\d{1,3}", line):
            continue
        if line.lower() in skip_single:
            continue
        cleaned.append(line)
    return cleaned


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

    file_url, kind = find_best_file_url(resp.text, today)
    if not file_url:
        raise RuntimeError("Nu am găsit fișier pentru data de azi.")

    file_resp = requests.get(file_url, headers=HEADERS, timeout=60)
    file_resp.raise_for_status()

    tmp_file = Path(f"slujba_azi.{kind or 'bin'}")
    tmp_file.write_bytes(file_resp.content)

    if kind == "docx":
        raw_lines = extract_docx_lines(tmp_file)
    elif kind == "doc":
        raw_lines = extract_doc_lines(tmp_file)
    else:
        raw_lines = extract_pdf_lines(tmp_file)

    lines = clean_lines(raw_lines)
    payload = split_services(lines, today)
    Path("slujba.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
