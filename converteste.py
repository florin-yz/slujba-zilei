"""Folosire: python converteste.py slujba.docx pagina.html"""
import html, re, sys
import docx

MARE = re.compile(r"^(SFÂNTA (ȘI|ŞI|LITURGHIE)|Cântarea (întâi|a \d)|Laudele$|Luminândele|Antifonul|Vohodul|Citirea|Canoanele)", re.I)
MIC = re.compile(r"^(Psalmul|Ectenia|Canonul|Sedealna|Tropar|Condac|Luminânda|Icos|Sinaxar|Stihir|Axion|Simbolul|Răspunsurile|Rugăciunea)")
CINE = re.compile(r"^(PREOTUL|STRANA|CÂNTĂREȚUL|CÂNTĂREŢUL|DIACONUL)([^:]{0,60}):\s*")

def rosu(run):
    c = run.font.color
    return c is not None and c.type == 1 and str(c.rgb) in ("C00000", "FF0000", "EE0000")

def bucati(p):
    out = []
    for r in p.runs:
        t = html.escape(r.text)
        out.append(f"<b>{t}</b>" if rosu(r) and t.strip() else t)
    return "".join(out).replace("</b><b>", "").strip()

def converteste(sursa, dest):
    corp, cuprins, titlu = [], [], []
    in_titlu = True
    for p in docx.Document(sursa).paragraphs:
        text = " ".join(p.text.split())
        if not text:
            continue
        m = CINE.match(text)
        if m or len(titlu) >= 12:
            in_titlu = False
        if in_titlu:
            titlu.append(html.escape(text))
            continue
        scurt = len(text) < 90
        if scurt and (MARE.match(text) or MIC.match(text)):
            tag = "h2" if MARE.match(text) else "h3"
            ident = f"s{len(cuprins)}"
            if tag == "h2":
                cuprins.append(f'<option value="{ident}">{html.escape(text)}</option>')
                corp.append(f'<h2 id="{ident}">{html.escape(text)}</h2>')
            else:
                corp.append(f"<h3>{html.escape(text)}</h3>")
        elif m:
            cine = m.group(1).capitalize()
            extra = html.escape(m.group(2))
            corp.append(f'<p class="{m.group(1)[:3]}"><strong>{cine}{extra}</strong>{html.escape(text[m.end():])}</p>')
        else:
            indicatie = all(r.italic for r in p.runs if r.text.strip()) and any(rosu(r) for r in p.runs)
            clasa = ' class="ind"' if indicatie or text.startswith("(") else ""
            corp.append(f"<p{clasa}>{bucati(p)}</p>")
    pagina = f"""<!doctype html><html lang="ro"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Slujba</title><style>
:root{{--bg:#fbfaf7;--ink:#1b1b1f;--red:#9b1c1c;--soft:#eef0f5}}
@media(prefers-color-scheme:dark){{:root{{color-scheme:dark;--bg:#111318;--ink:#e8e6e1;--red:#ff8f85;--soft:#1d212b}}}}
body{{margin:0;background:var(--bg);color:var(--ink);font:20px/1.6 Georgia,serif}}
nav{{position:sticky;top:0;display:flex;gap:8px;padding:8px;background:var(--soft)}}
select,button{{font-size:16px;min-height:44px;min-width:44px}}select{{flex:1;min-width:0}}
main{{max-width:34em;margin:auto;padding:16px}}
header{{text-align:center;color:var(--red);font-weight:bold}}header p{{margin:2px}}
h2,h3{{text-align:center;color:var(--red);line-height:1.3;scroll-margin-top:70px}}h2{{margin-top:2em;font-size:1.35em}}h3{{font-size:1.05em}}
p{{margin:.55em 0}}b,strong{{color:var(--red)}}b{{font-weight:normal}}
strong{{display:block;font-size:.75em;font-family:system-ui,sans-serif}}
.PRE{{background:var(--soft);padding:8px 12px;border-radius:8px}}
.ind{{color:var(--red);font-style:italic;font-size:.85em}}
</style></head><body>
<nav><a href="../index.html" aria-label="Înapoi" style="font-size:28px;padding:0 10px;text-decoration:none;color:var(--red)">‹</a><select aria-label="Cuprins" onchange="document.getElementById(this.value)?.scrollIntoView()"><option>Cuprins</option>{''.join(cuprins)}</select>
<button onclick="m(-2)" aria-label="Litere mai mici">A−</button><button onclick="m(2)" aria-label="Litere mai mari">A+</button></nav>
<main><header>{''.join(f'<p>{t}</p>' for t in titlu)}</header>{''.join(corp)}</main>
<script>let s=20;function m(d){{s=Math.min(34,Math.max(14,s+d));document.body.style.fontSize=s+"px"}}</script></body></html>"""
    open(dest, "w", encoding="utf-8").write(pagina)
    print(len(corp), "paragrafe,", len(cuprins), "în cuprins,", len(titlu), "în titlu")

if __name__ == "__main__":
    converteste(sys.argv[1], sys.argv[2])
