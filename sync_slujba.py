import datetime, json, re, subprocess, tempfile, urllib.parse
from pathlib import Path
from zoneinfo import ZoneInfo
import requests
from bs4 import BeautifulSoup
from converteste import converteste

SITE = "https://www.slujbeortodoxe.com/"
UA = {"User-Agent": "Mozilla/5.0 (compatible; SlujbaSync/5.0)"}
# slujbe fără dată, care rămân mereu în aplicație
PERMANENTE = r"^(tedeum|slujba|sfestania|randuiala|rinduiala|priveghi|trisaghi|acatist|paraclis|sf\.liturghie)"

def simplu(t):
    return t.lower().translate(str.maketrans("ăâîșşțţ", "aaisstt"))

def tip(nume, data):
    n = nume.lower()
    baza = nume.rsplit(".", 1)[0]
    if not data:
        baza = re.sub(r"-\d+$", "", baza)
        v = "cu partituri" if "partituri" in n else ""
        return baza.split(" cu partituri")[0], v, True
    if "utrenia" in n:
        v = "cu canoane" if "cu canoane" in n else "fără canoane" if "fără canoane" in n else ""
        return "Utrenia și Sfânta Liturghie", v, False
    if n.startswith("vecernia"):
        v = "cu Litie" if "cu litie" in n else ""
        return "Vecernia", v, False
    return baza.split(",")[0], "", True

def main():
    azi = datetime.datetime.now(ZoneInfo("Europe/Bucharest")).date()
    pagina = requests.get(SITE, headers=UA, timeout=60)
    pagina.raise_for_status()
    gasite = {}
    for a in BeautifulSoup(pagina.content, "html.parser").find_all("a", href=True):
        url = urllib.parse.urljoin(SITE, a["href"])
        nume = urllib.parse.unquote(urllib.parse.urlparse(url).path.split("/")[-1])
        if not nume.lower().endswith((".doc", ".docx")):
            continue
        d = re.search(r"(\d{2})\.(\d{2})\.(\d{4})", nume)
        data = ""
        if d:
            try:
                zi = datetime.date(int(d[3]), int(d[2]), int(d[1]))
            except ValueError:
                continue
            if not -2 <= (zi - azi).days <= 14:
                continue
            data = str(zi)
        elif not re.match(PERMANENTE, simplu(nume)):
            continue
        gasite[url] = (data, nume)
    if not gasite:
        raise SystemExit("Nu am găsit nicio slujbă; păstrez datele vechi.")

    iesire = Path("slujbe"); iesire.mkdir(exist_ok=True)
    lista = []
    with tempfile.TemporaryDirectory() as tmp:
        for url, (data, nume) in sorted(gasite.items(), key=lambda x: x[1]):
            cod = url.split("?")[0].split("/")[-2].split("-")[0]
            ext = nume.rsplit(".", 1)[1].lower()
            sursa = Path(tmp, f"{cod}.{ext}")
            fisier = iesire / f"{data or 'special'}-{cod}.html"
            try:
                r = requests.get(url, headers=UA, timeout=60); r.raise_for_status()
                sursa.write_bytes(r.content)
                if ext == "doc":
                    subprocess.run(["soffice", "--headless", "--convert-to", "docx", "--outdir", tmp, str(sursa)], check=True, timeout=180)
                converteste(Path(tmp, f"{cod}.docx"), fisier)
            except Exception as e:
                print("EROARE", nume, e)
                continue
            titlu, varianta, speciala = tip(nume, data)
            lista.append({"data": data, "titlu": titlu, "varianta": varianta,
                          "speciala": speciala, "fisier": fisier.as_posix()})
    if not lista:
        raise SystemExit("Nicio conversie reușită.")
    folosite = {x["fisier"] for x in lista}
    for f in iesire.glob("*.html"):
        if f.as_posix() not in folosite:
            f.unlink()
    Path("slujbe.json").write_text(json.dumps({"slujbe": lista}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(len(lista), "slujbe pregătite")

if __name__ == "__main__":
    main()
