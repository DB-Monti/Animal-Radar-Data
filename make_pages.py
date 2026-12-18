#!/usr/bin/env python3
"""
Animal Radar – soortpagina's maken

Maakt uit de gegevens in data/ voor elke diersoort een eigen pagina
(soorten/<naam>.html), een overzicht van alle soorten (soorten/index.html),
een sitemap.xml en een robots.txt. Zo vinden zoekmachines Animal Radar
als iemand zoekt op bijvoorbeeld "wolf in Nederland".

Draait in een paar seconden. Nodig: Python 3, geen extra pakketten.
"""
import ast
import collections
import glob
import html
import json
import os
import re
import unicodedata
import urllib.request
from datetime import date, datetime, timezone

SITE = "https://animalradar.nl"
DATA = "data"
OUT = "soorten"
MIN_WAARNEMINGEN = 1          # soorten met minder waarnemingen krijgen geen pagina
LAATSTE_N = 12                # aantal recente waarnemingen op een soortpagina
MAANDEN = ["jan", "feb", "mrt", "apr", "mei", "jun", "jul", "aug", "sep", "okt", "nov", "dec"]
MAANDEN_LANG = ["januari", "februari", "maart", "april", "mei", "juni", "juli",
                "augustus", "september", "oktober", "november", "december"]

GROEPEN = [  # (sleutel, titel, emoji)
    ("vogels", "Vogels", "🐦"),
    ("zoogdieren", "Zoogdieren", "🦊"),
    ("zeezoogdieren", "Walvissen, dolfijnen en zeehonden", "🐋"),
    ("vleermuizen", "Vleermuizen", "🦇"),
    ("reptielen-amfibieen", "Reptielen en amfibieën", "🐸"),
    ("vissen", "Vissen, haaien en roggen", "🐟"),
]

WOLVENMELDPUNT = "https://www.wolveninnederland.nl/"
WAARNEMING = "https://waarneming.nl/"

esc = html.escape


def slugify(naam):
    s = unicodedata.normalize("NFKD", naam).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return s or "soort"


def groep_van(rec):
    e, size, label = rec.get("emoji", ""), rec.get("size", ""), rec.get("label", "")
    if e in ("🐋", "🐬", "🦭") or label == "Zeezoogdier":
        return "zeezoogdieren"
    if size == "birds":
        return "vogels"
    if label == "Vleermuis" or e == "🦇":
        return "vleermuizen"
    if size == "herps" or e in ("🐍", "🦎", "🐢", "🐸"):
        return "reptielen-amfibieen"
    if size == "fish" or e in ("🐟", "🦈"):
        return "vissen"
    return "zoogdieren"


def lees_weetjes():
    """Haalt de kinderweetjes uit kids.html, zodat ze ook op de soortpagina's staan."""
    try:
        s = open("kids.html", encoding="utf-8").read()
        a = s.index("const WEETJES = {") + len("const WEETJES = ")
        b = s.index("\n        };", a) + len("\n        }")
        return ast.literal_eval(s[a:b])
    except Exception as e:
        print(f"Weetjes niet gevonden ({e}); pagina's worden zonder weetjes gemaakt.")
        return {}


def nette_plek(p):
    """'3417 MR Montfoort, Netherlands' -> 'Montfoort'"""
    p = re.sub(r"\b\d{4}\s?[A-Za-z]{2}\b", "", str(p or ""))
    landen = {"netherlands", "the netherlands", "nederland", "países bajos", "paises bajos", "pays-bas", "niederlande", "paesi bassi", "holanda", "holland", "nl", "nld", "países baixos", "nizozemsko", "holandia", "alankomaat", "nederländerna", "nederlandene", "hollandia", "olanda"}
    delen = [d.strip() for d in p.split(",") if d.strip() and d.strip().lower() not in landen]
    return ", ".join(delen) or "Nederland"


def datum_nl(iso):
    try:
        d = date.fromisoformat(iso[:10])
        return f"{d.day} {MAANDEN_LANG[d.month - 1]} {d.year}"
    except Exception:
        return iso


def laad():
    recs = []
    for f in sorted(glob.glob(os.path.join(DATA, "tile_*.json"))):
        try:
            d = json.load(open(f, encoding="utf-8"))
        except Exception:
            continue
        d = d.get("records", d) if isinstance(d, dict) else d
        recs.extend(r for r in d if isinstance(r, dict) and r.get("sci"))
    fotos = {}
    try:
        fotos = json.load(open(os.path.join(DATA, "photos.json"), encoding="utf-8"))
    except Exception:
        pass
    gegenereerd = None
    try:
        gegenereerd = json.load(open(os.path.join(DATA, "index.json"), encoding="utf-8")).get("generated")
    except Exception:
        pass
    return recs, fotos, gegenereerd


CSS = """
:root{color-scheme:dark;--g:#34d399;--a:#fbbf24;--s:#38bdf8}
*{box-sizing:border-box}
body{margin:0;background:#020617;color:#cbd5e1;font:16px/1.6 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
a{color:var(--g)}
.wrap{max-width:900px;margin:0 auto;padding:0 18px}
header{border-bottom:1px solid #1e293b}
header .wrap{display:flex;justify-content:space-between;align-items:center;padding-top:12px;padding-bottom:12px;gap:10px}
.logo{color:#fff;font-weight:800;text-decoration:none;display:flex;align-items:center;gap:8px;letter-spacing:-.01em}
.logo span{color:var(--g)}
.dot{width:10px;height:10px;border-radius:50%;background:var(--g)}
.knop{display:inline-block;background:var(--g);color:#020617;font-weight:800;text-decoration:none;padding:10px 16px;border-radius:10px;font-size:14px}
.knop.licht{background:transparent;color:#e2e8f0;border:1px solid #334155}
.knop.amber{background:var(--a)}
.knop.klein{padding:7px 12px;font-size:13px}
.kruimel{font-size:13px;color:#64748b;margin:18px 0 6px}
.kruimel a{color:#94a3b8;text-decoration:none}
h1{color:#fff;font-size:clamp(28px,5vw,42px);line-height:1.1;margin:4px 0 2px;letter-spacing:-.02em}
.sci{font-style:italic;color:#94a3b8;margin:0 0 18px}
h2{color:#fff;font-size:21px;margin:34px 0 10px}
.top{display:grid;grid-template-columns:1fr;gap:18px}
@media(min-width:720px){.top{grid-template-columns:1.1fr 1fr;align-items:start}}
figure{margin:0}
figure img{width:100%;aspect-ratio:4/3;object-fit:cover;border-radius:16px;background:#0f172a;display:block}
figcaption{font-size:11px;color:#64748b;margin-top:6px}
.geenfoto{aspect-ratio:4/3;border-radius:16px;background:#0f172a;display:grid;place-items:center;font-size:80px}
.cijfers{display:grid;grid-template-columns:1fr 1fr;gap:10px}
.cijfer{background:#0f172a;border:1px solid #1e293b;border-radius:14px;padding:12px 14px}
.cijfer b{display:block;color:#fff;font-size:22px;line-height:1.2}
.cijfer span{font-size:12px;color:#94a3b8}
.intro{margin:14px 0 0}
.knoppen{display:flex;flex-wrap:wrap;gap:8px;margin-top:16px}
.grafiek{display:grid;grid-template-columns:repeat(12,1fr);gap:6px;align-items:end;height:150px;background:#0f172a;border:1px solid #1e293b;border-radius:14px;padding:14px 12px 8px}
.balk{display:flex;flex-direction:column;align-items:center;justify-content:flex-end;height:100%;gap:4px}
.balk i{display:block;width:100%;background:linear-gradient(var(--g),#059669);border-radius:5px 5px 2px 2px;min-height:2px}
.balk small{font-size:10px;color:#94a3b8}
.balk em{font-style:normal;font-size:10px;color:#64748b}
.weetjes{list-style:none;padding:0;margin:0;display:grid;gap:8px}
.weetjes li{background:rgba(251,191,36,.07);border:1px solid rgba(251,191,36,.25);border-radius:12px;padding:10px 14px}
table{width:100%;border-collapse:collapse;font-size:14px}
td{padding:9px 6px;border-bottom:1px solid #1e293b;vertical-align:top}
td:first-child{white-space:nowrap;color:#94a3b8;width:1%}
.let{font-size:13px;color:#64748b}
.verwant{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:8px}
.verwant a,.lijst a{display:flex;align-items:center;gap:8px;background:#0f172a;border:1px solid #1e293b;border-radius:12px;padding:9px 12px;text-decoration:none;color:#e2e8f0;font-size:14px}
.verwant a:hover,.lijst a:hover{border-color:var(--g)}
.lijst{display:grid;grid-template-columns:repeat(auto-fill,minmax(210px,1fr));gap:8px}
.lijst a span.n{margin-left:auto;color:#64748b;font-size:12px}
.zoek{width:100%;background:#0f172a;border:1px solid #334155;border-radius:12px;padding:12px 14px;color:#fff;font-size:16px;margin:6px 0 4px}
.rang{display:grid;gap:8px}
.rij{display:flex;gap:12px;align-items:flex-start;background:#0f172a;border:1px solid #1e293b;border-radius:12px;padding:10px 14px}
.rij .nr{min-width:26px;height:26px;border-radius:50%;background:rgba(52,211,153,.15);color:var(--g);font-weight:800;font-size:13px;display:grid;place-items:center}
.rij .info{flex:1;min-width:0}
.rij b{color:#fff}
.rij small{display:block;color:#94a3b8;font-size:12.5px;margin-top:3px;line-height:1.5}
.rij small a{color:#cbd5e1;text-decoration:none}
.balkje{height:7px;background:#1e293b;border-radius:4px;margin:6px 0 2px;overflow:hidden}
.balkje i{display:block;height:100%;background:linear-gradient(90deg,#059669,var(--g))}
footer{border-top:1px solid #1e293b;margin-top:44px;padding:20px 0;font-size:13px;color:#64748b}
footer .wrap{display:flex;flex-wrap:wrap;gap:12px;justify-content:space-between}
"""


def kop(titel, beschrijving, pad, foto=None, prefix="../"):
    og_img = (f'\n    <meta property="og:image" content="{esc(foto or SITE + "/og-image.png")}">'
              '\n    <meta name="twitter:card" content="summary_large_image">'
              '\n    <meta property="og:site_name" content="Animal Radar">')
    return f"""<!DOCTYPE html>
<html lang="nl">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{esc(titel)}</title>
    <meta name="description" content="{esc(beschrijving)}">
    <link rel="canonical" href="{SITE}/{pad}">
    <meta property="og:type" content="website">
    <meta property="og:title" content="{esc(titel)}">
    <meta property="og:description" content="{esc(beschrijving)}">
    <meta property="og:url" content="{SITE}/{pad}">{og_img}
    <meta name="theme-color" content="#020617">
    <link rel="icon" type="image/svg+xml" href="{prefix}favicon.svg">
    <link rel="apple-touch-icon" href="{prefix}apple-touch-icon.png">
    <link rel="manifest" href="{prefix}manifest.webmanifest">
    <style>{CSS}</style>
</head>
<body>
    <header><div class="wrap">
        <a class="logo" href="{prefix}index.html"><i class="dot"></i><b>ANIMAL<span>RADAR</span></b></a>
        <a class="knop klein" href="{prefix}index.html">🗺️ Naar de kaart</a>
    </div></header>
    <main class="wrap">
"""


def voet(bijgewerkt, prefix="../"):
    return f"""    </main>
    <footer><div class="wrap">
        <span>© {date.today().year} AnimalRadar.nl · Wat je kent, daar zorg je voor.{(' · Bijgewerkt ' + esc(bijgewerkt)) if bijgewerkt else ''}</span>
        <span><a href="{prefix}index.html">Kaart</a> · <a href="{prefix}soorten/">Alle soorten</a> · <a href="{prefix}kids.html">Voor kids</a> · <a href="{prefix}over.html">Over</a> · <a href="{prefix}privacy.html">Privacy</a> · <a href="https://www.instagram.com/animalradar.nl/" target="_blank" rel="noopener">📸 Instagram</a></span>
    </div></footer>
    <script data-goatcounter="https://animalradar.goatcounter.com/count" async src="https://gc.zgo.at/count.js"></script>
</body>
</html>
"""


def soortpagina(sp, alle, fotos, weetjes, bijgewerkt, vandaag):
    recs = sorted(sp["recs"], key=lambda r: r.get("seenAt", ""), reverse=True)
    naam, sci, emoji = sp["name"], sp["sci"], sp["emoji"]
    n = len(recs)
    def dagen_geleden(r):
        try:
            return (vandaag - date.fromisoformat(r["seenAt"][:10])).days
        except Exception:
            return 99999
    jaar = [r for r in recs if dagen_geleden(r) <= 365]
    laatste = recs[0] if recs else None
    per_maand = collections.Counter(int(r["seenAt"][5:7]) for r in recs if len(r.get("seenAt", "")) >= 7)
    top_maand = per_maand.most_common(1)[0][0] if per_maand else None
    plekken = collections.Counter(nette_plek(r.get("place")) for r in recs if r.get("place")).most_common(3)
    foto = fotos.get(sci) or {}
    is_wolf = sci == "Canis lupus"
    beschermd = any(r.get("protected") for r in recs)
    groep_titel = dict((k, t) for k, t, _ in GROEPEN)[sp["groep"]]

    # Inleidende tekst
    zin = [f"Op Animal Radar staan {n} recente waarneming{'en' if n != 1 else ''} van de {naam.lower()} in Nederland"]
    if jaar:
        zin[0] += f", waarvan {len(jaar)} in het afgelopen jaar"
    zin[0] += "."
    if laatste:
        zin.append(f"De laatste waarneming in onze gegevens is van {datum_nl(laatste['seenAt'])}"
                   f"{' in ' + nette_plek(laatste['place']) if laatste.get('place') else ''}.")
    if top_maand and n >= 5:
        zin.append(f"De {naam.lower()} wordt het vaakst gezien in {MAANDEN_LANG[top_maand - 1]}.")
    if plekken and n >= 3:
        zin.append("Plekken met de meeste waarnemingen: " + ", ".join(p for p, _ in plekken) + ".")
    intro = " ".join(zin)

    beschrijving = (f"Waar is de {naam.lower()} ({sci}) gezien in Nederland? Recente waarnemingen, "
                    f"de beste maand om hem te zien" + (", weetjes" if sci in weetjes else "") + " en een kaart.")
    titel = f"{naam} in Nederland – waarnemingen | Animal Radar"
    pad = f"soorten/{sp['slug']}.html"

    out = [kop(titel, beschrijving, pad, foto.get("url"))]
    out.append(f'        <p class="kruimel"><a href="./">Soorten</a> › <a href="./#{sp["groep"]}">{esc(groep_titel)}</a> › {esc(naam)}</p>\n')
    out.append(f'        <h1>{emoji} {esc(naam)} in Nederland</h1>\n        <p class="sci">{esc(sci)}</p>\n')
    out.append('        <div class="top">\n')
    if foto.get("url"):
        out.append(f'            <figure><img src="{esc(foto["url"])}" alt="{esc(naam)}" loading="lazy">'
                   f'<figcaption>Foto: {esc(foto.get("credit", ""))} · via iNaturalist</figcaption></figure>\n')
    else:
        out.append(f'            <div class="geenfoto">{emoji}</div>\n')
    out.append('            <div>\n                <div class="cijfers">\n')
    out.append(f'                    <div class="cijfer"><b>{len(jaar)}</b><span>waarnemingen afgelopen jaar</span></div>\n')
    out.append(f'                    <div class="cijfer"><b>{esc(datum_nl(laatste["seenAt"])) if laatste else "–"}</b><span>laatst gezien</span></div>\n')
    out.append(f'                    <div class="cijfer"><b>{MAANDEN_LANG[top_maand - 1] if top_maand and n >= 5 else "–"}</b><span>beste maand</span></div>\n')
    out.append(f'                    <div class="cijfer"><b>{n}</b><span>waarnemingen in totaal</span></div>\n')
    out.append('                </div>\n')
    out.append(f'                <p class="intro">{esc(intro)}</p>\n')
    meld = WOLVENMELDPUNT if is_wolf else WAARNEMING
    meld_tekst = "Wolf gezien? Meld bij het Wolvenmeldpunt" if is_wolf else "Zelf gezien? Meld op Waarneming.nl"
    out.append('                <div class="knoppen">\n')
    out.append(f'                    <a class="knop" href="../index.html?soort={esc(sci.replace(" ", "+"))}">🗺️ Bekijk op de kaart</a>\n')
    out.append(f'                    <a class="knop amber" href="{meld}" target="_blank" rel="noopener">📣 {meld_tekst}</a>\n')
    out.append('                </div>\n            </div>\n        </div>\n')

    if sci in weetjes:
        out.append(f'        <h2>Wist je dat?</h2>\n        <ul class="weetjes">\n')
        out.extend(f'            <li>💡 {esc(w)}</li>\n' for w in weetjes[sci])
        out.append('        </ul>\n')

    if n >= 3:
        hoogste = max(per_maand.values()) if per_maand else 1
        out.append(f'        <h2>Wanneer zie je de {esc(naam.lower())}?</h2>\n')
        out.append('        <div class="grafiek" role="img" aria-label="Aantal waarnemingen per maand">\n')
        for m in range(1, 13):
            v = per_maand.get(m, 0)
            out.append(f'            <div class="balk" title="{MAANDEN_LANG[m-1]}: {v}"><em>{v or ""}</em>'
                       f'<i style="height:{max(2, round(100 * v / hoogste))}%"></i><small>{MAANDEN[m-1]}</small></div>\n')
        out.append('        </div>\n        <p class="let">Aantal waarnemingen per maand in onze gegevens.</p>\n')

    out.append(f'        <h2>Laatste waarnemingen</h2>\n        <table>\n')
    for r in recs[:LAATSTE_N]:
        bron = r.get("src", "")
        link = f' · <a href="{esc(r["url"])}" target="_blank" rel="noopener">{esc(bron)}</a>' if r.get("url") else (f" · {esc(bron)}" if bron else "")
        out.append(f'            <tr><td>{esc(datum_nl(r.get("seenAt", "")))}</td><td>{esc(nette_plek(r.get("place")))}{link}</td></tr>\n')
    out.append('        </table>\n')
    if beschermd:
        out.append('        <p class="let">🔒 Om de dieren te beschermen tonen we van deze soort geen exacte locaties.</p>\n')
    out.append('        <p class="let">⏳ Waarnemingen komen via openbare natuurdatabanken (GBIF en iNaturalist) binnen, '
               'vaak met een paar dagen tot weken vertraging.</p>\n')

    verwant = [s for s in alle if s["groep"] == sp["groep"] and s["sci"] != sci][:12]
    if verwant:
        out.append(f'        <h2>Meer {esc(groep_titel.lower())}</h2>\n        <div class="verwant">\n')
        out.extend(f'            <a href="{s["slug"]}.html">{s["emoji"]} {esc(s["name"])}</a>\n' for s in verwant)
        out.append('        </div>\n')
    out.append(voet(bijgewerkt))
    return pad, "".join(out)


def overzicht(alle, bijgewerkt, totaal):
    titel = "Alle diersoorten op Animal Radar | Bijzondere dieren in Nederland"
    beschrijving = (f"{len(alle)} bijzondere diersoorten in Nederland: vogels, zoogdieren, zeezoogdieren, "
                    "vleermuizen, reptielen, amfibieën en vissen. Met waarnemingen, foto's en weetjes.")
    out = [kop(titel, beschrijving, "soorten/")]
    out.append(f'        <p class="kruimel"><a href="../index.html">Animal Radar</a> › Soorten</p>\n')
    totaal_nl = f"{totaal:,}".replace(",", ".")
    out.append(f'        <h1>Alle soorten</h1>\n        <p class="sci" style="font-style:normal">{len(alle)} bijzondere diersoorten, '
               f'{totaal_nl} waarnemingen in heel Nederland.</p>\n')
    out.append('        <p><a class="knop klein" href="ranglijst.html">🏆 Waar zie je de meeste bijzondere dieren? Bekijk de ranglijst</a></p>\n')
    out.append('        <input id="zoek" class="zoek" type="search" placeholder="🔎 Zoek een dier, bijvoorbeeld otter of zeearend" autocomplete="off">\n')
    for k, t, e in GROEPEN:
        lid = sorted([s for s in alle if s["groep"] == k], key=lambda s: -len(s["recs"]))
        if not lid:
            continue
        out.append(f'        <h2 id="{k}">{e} {esc(t)} <span class="let">({len(lid)})</span></h2>\n        <div class="lijst">\n')
        out.extend(f'            <a href="{s["slug"]}.html" data-z="{esc((s["name"] + " " + s["sci"]).lower())}">'
                   f'{s["emoji"]} {esc(s["name"])}<span class="n">{len(s["recs"])}</span></a>\n' for s in lid)
        out.append('        </div>\n')
    out.append("""        <script>
            document.getElementById('zoek').addEventListener('input', e => {
                const q = e.target.value.trim().toLowerCase();
                document.querySelectorAll('.lijst a').forEach(a => a.style.display = !q || a.dataset.z.includes(q) ? '' : 'none');
                document.querySelectorAll('h2[id]').forEach(h => {
                    const lijst = h.nextElementSibling;
                    const zichtbaar = [...lijst.children].some(a => a.style.display !== 'none');
                    h.style.display = lijst.style.display = zichtbaar ? '' : 'none';
                });
            });
        </script>
""")
    out.append(voet(bijgewerkt))
    return "".join(out)


# ---------------------------------------------------------------------------
# Ranglijst per provincie en gemeente
# ---------------------------------------------------------------------------
GEBIEDEN_URL = "https://cartomap.github.io/nl/wgs84/{}_{}.geojson"   # CBS/PDOK-grenzen, vereenvoudigd
RANGLIJST_DAGEN = 365


def laad_gebieden(soort):
    """Grenzen van provincies of gemeenten (GeoJSON). Probeert dit en vorig jaar."""
    lokaal = os.environ.get("GEBIEDEN_DIR")
    for jaar in (date.today().year, date.today().year - 1):
        try:
            if lokaal:
                with open(os.path.join(lokaal, f"{soort}_{jaar}.geojson"), encoding="utf-8") as f:
                    d = json.load(f)
            else:
                req = urllib.request.Request(GEBIEDEN_URL.format(soort, jaar), headers={"User-Agent": "AnimalRadar"})
                with urllib.request.urlopen(req, timeout=30) as r:
                    d = json.loads(r.read().decode("utf-8"))
        except Exception:
            continue
        gebieden = []
        for ft in d.get("features", []):
            g = ft.get("geometry") or {}
            polys = g.get("coordinates", [])
            if g.get("type") == "Polygon":
                polys = [polys]
            ringen = [poly[0] for poly in polys if poly]
            if not ringen:
                continue
            xs = [x for r in ringen for x, _ in r]
            ys = [y for r in ringen for _, y in r]
            gebieden.append({"naam": ft["properties"].get("statnaam", "?"), "ringen": ringen,
                             "bbox": (min(xs), min(ys), max(xs), max(ys))})
        if gebieden:
            return gebieden
    return []


def _in_ring(x, y, ring):
    binnen, j = False, len(ring) - 1
    for i in range(len(ring)):
        xi, yi = ring[i]
        xj, yj = ring[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / ((yj - yi) or 1e-12) + xi:
            binnen = not binnen
        j = i
    return binnen


def zoek_gebied(lat, lng, gebieden):
    for g in gebieden:
        x0, y0, x1, y1 = g["bbox"]
        if x0 <= lng <= x1 and y0 <= lat <= y1 and any(_in_ring(lng, lat, r) for r in g["ringen"]):
            return g["naam"]
    return None


RANGLIJST_UITLEG = """        <p class="let">Staat je gemeente laag? Dat betekent meestal niet dat er weinig leeft, maar dat er weinig wordt gemeld.
        Help je gemeente omhoog: <a href="../index.html#melden">meld wat je ziet</a>. Ook algemene soorten tellen mee voor de natuur.</p>
        <p class="let">Hoe we tellen: alle zeldzame en opvallende waarnemingen op Animal Radar van de afgelopen 365 dagen,
        ingedeeld met de grenzen van het CBS. Waarnemingen op zee vallen onder "Noordzee en Waddenzee".
        Van kwetsbare soorten is de plek afgerond, dus een enkele waarneming kan bij de buurgemeente staan.</p>
        <script>
            document.getElementById('zoek').addEventListener('input', e => {
                const q = e.target.value.trim().toLowerCase();
                document.querySelectorAll('#gemeenten .rij').forEach(r => {
                    r.style.display = q ? (r.dataset.z.includes(q) ? '' : 'none') : (r.dataset.top === '1' ? '' : 'none');
                });
            });
        </script>
"""


def ranglijst(alle, vandaag, bijgewerkt):
    provincies, gemeenten = laad_gebieden("provincie"), laad_gebieden("gemeente")
    if not provincies or not gemeenten:
        print("Grenzen van provincies/gemeenten niet beschikbaar; ranglijst overgeslagen.")
        return None
    rang = {"Zeer Zeldzaam": 0, "Zeldzaam": 1, "Vrij Zeldzaam": 2, "Regelmatig": 3, "Opvallend": 4}
    stat = {"provincie": collections.defaultdict(lambda: {"n": 0, "soorten": {}, "zz": set(), "prov": collections.Counter()}),
            "gemeente": collections.defaultdict(lambda: {"n": 0, "soorten": {}, "zz": set(), "prov": collections.Counter()})}
    for sp in alle:
        for r in sp["recs"]:
            try:
                if (vandaag - date.fromisoformat(r["seenAt"][:10])).days > RANGLIJST_DAGEN:
                    continue
                lat, lng = float(r["lat"]), float(r["lng"])
            except Exception:
                continue
            pv = zoek_gebied(lat, lng, provincies) or "Noordzee en Waddenzee"
            gm = zoek_gebied(lat, lng, gemeenten)
            for niveau, naam in (("provincie", pv), ("gemeente", gm)):
                if not naam:
                    continue
                s = stat[niveau][naam]
                s["n"] += 1
                s["soorten"][sp["sci"]] = sp
                if r.get("rarity") == "Zeer Zeldzaam":
                    s["zz"].add(sp["sci"])
                s["prov"][pv] += 1

    def soortlinks(s, n=3):
        lijst = sorted(s["soorten"].values(), key=lambda sp: (rang.get(sp["recs"][0].get("rarity"), 5), len(sp["recs"])))
        return ", ".join(f'<a href="{x["slug"]}.html">{x["emoji"]} {esc(x["name"])}</a>' for x in lijst[:n])

    titel = "Waar zie je de meeste bijzondere dieren? Ranglijst per provincie en gemeente | Animal Radar"
    beschrijving = ("Welke provincie en welke gemeente heeft de meeste bijzondere dieren? Bekijk de ranglijst "
                    "van zeldzame en opvallende diersoorten in Nederland, en zoek je eigen gemeente op.")
    out = [kop(titel, beschrijving, "soorten/ranglijst.html")]
    out.append('        <p class="kruimel"><a href="../index.html">Animal Radar</a> › <a href="./">Soorten</a> › Ranglijst</p>\n')
    out.append('        <h1>🏆 Waar zie je de meeste bijzondere dieren?</h1>\n')
    out.append('        <p class="sci" style="font-style:normal">Aantal verschillende bijzondere diersoorten per provincie '
               'en gemeente, het afgelopen jaar.</p>\n')

    pv_lijst = sorted(stat["provincie"].items(), key=lambda kv: -len(kv[1]["soorten"]))
    hoogste = max((len(s["soorten"]) for _, s in pv_lijst), default=1) or 1
    out.append('        <h2>Provincies</h2>\n        <div class="rang">\n')
    for i, (naam, s) in enumerate(pv_lijst, 1):
        out.append(f'            <div class="rij"><span class="nr">{i}</span><div class="info"><b>{esc(naam)}</b>'
                   f'<div class="balkje"><i style="width:{round(100 * len(s["soorten"]) / hoogste)}%"></i></div>'
                   f'<small>{len(s["soorten"])} soorten · {len(s["zz"])} zeer zeldzaam · {s["n"]} waarnemingen<br>'
                   f'Toppers: {soortlinks(s)}</small></div></div>\n')
    out.append('        </div>\n')

    gm_lijst = sorted(stat["gemeente"].items(), key=lambda kv: (-len(kv[1]["soorten"]), -kv[1]["n"]))
    out.append(f'        <h2>Gemeenten</h2>\n        <p class="let">{len(gm_lijst)} gemeenten met waarnemingen. '
               'Hieronder de top 25. Zoek je eigen gemeente:</p>\n')
    out.append('        <input id="zoek" class="zoek" type="search" placeholder="🔎 Typ je gemeente, bijvoorbeeld Zwolle" autocomplete="off">\n')
    out.append('        <div class="rang" id="gemeenten">\n')
    for i, (naam, s) in enumerate(gm_lijst, 1):
        prov = s["prov"].most_common(1)[0][0] if s["prov"] else ""
        verborgen = ' style="display:none"' if i > 25 else ""
        out.append(f'            <div class="rij"{verborgen} data-z="{esc(naam.lower())}" data-top="{1 if i <= 25 else 0}">'
                   f'<span class="nr">{i}</span><div class="info"><b>{esc(naam)}</b> <span class="let">{esc(prov)}</span>'
                   f'<small>{len(s["soorten"])} soorten · {len(s["zz"])} zeer zeldzaam · {s["n"]} waarnemingen<br>'
                   f'Toppers: {soortlinks(s, 2)}</small></div></div>\n')
    out.append('        </div>\n')
    out.append(RANGLIJST_UITLEG)
    out.append(voet(bijgewerkt))
    with open(os.path.join(OUT, "ranglijst.html"), "w", encoding="utf-8") as f:
        f.write("".join(out))
    print(f"Ranglijst: {len(pv_lijst)} provincies, {len(gm_lijst)} gemeenten.")
    return "ranglijst.html"


def main():
    recs, fotos, gegenereerd = laad()
    vandaag = date.today()
    bijgewerkt = ""
    if gegenereerd:
        try:
            bijgewerkt = datum_nl(datetime.fromisoformat(gegenereerd.replace("Z", "+00:00")).date().isoformat())
        except Exception:
            pass
    weetjes = lees_weetjes()

    per_sci = collections.defaultdict(list)
    for r in recs:
        per_sci[r["sci"]].append(r)
    alle, gebruikt = [], set()
    for sci, rs in per_sci.items():
        if len(rs) < MIN_WAARNEMINGEN:
            continue
        namen = collections.Counter(r.get("name") or sci for r in rs)
        naam = namen.most_common(1)[0][0]
        naam = naam[:1].upper() + naam[1:]
        slug = slugify(naam)
        if slug in gebruikt:
            slug = f"{slug}-{slugify(sci)}"
        gebruikt.add(slug)
        alle.append({"sci": sci, "name": naam, "emoji": rs[0].get("emoji", "🐾"), "recs": rs,
                     "groep": groep_van(rs[0]), "slug": slug})
    alle.sort(key=lambda s: -len(s["recs"]))

    os.makedirs(OUT, exist_ok=True)
    nieuw = set()
    for sp in alle:
        pad, inhoud = soortpagina(sp, alle, fotos, weetjes, bijgewerkt, vandaag)
        with open(pad, "w", encoding="utf-8") as f:
            f.write(inhoud)
        nieuw.add(os.path.basename(pad))
    with open(os.path.join(OUT, "index.html"), "w", encoding="utf-8") as f:
        f.write(overzicht(alle, bijgewerkt, len(recs)))
    nieuw.add("index.html")
    try:
        r = ranglijst(alle, vandaag, bijgewerkt)
        if r:
            nieuw.add(r)
    except Exception as e:
        print(f"Ranglijst mislukt: {e}")
    # "Bijzonder deze maand": de opvallendste recente waarnemingen, één per soort
    try:
        soortinfo = json.load(open(os.path.join(DATA, "species.json"), encoding="utf-8"))
    except Exception:
        soortinfo = {}
    rang = {"Zeer Zeldzaam": 0, "Zeldzaam": 1, "Vrij Zeldzaam": 2, "Opvallend": 4}

    def dagen(r):
        try:
            return (vandaag - date.fromisoformat(r["seenAt"][:10])).days
        except Exception:
            return 99999

    hoogtepunten = []
    for venster in (30, 60, 120):
        kandidaten = []
        for sp in alle:
            recent = [r for r in sp["recs"] if dagen(r) <= venster]
            if not recent:
                continue
            r = max(recent, key=lambda x: x.get("seenAt", ""))
            nat = soortinfo.get(sp["sci"], {}).get("nat", 0) or 0
            kandidaten.append((rang.get(r.get("rarity"), 3), nat, -len(recent), sp, r, len(recent)))
        kandidaten.sort(key=lambda k: (k[0], k[1] if k[1] else 99999, k[2]))
        # Afwisseling: hoogstens 3 soorten uit dezelfde groep (anders bijvoorbeeld alleen vissen)
        per_groep, gekozen = collections.Counter(), []
        for k in kandidaten:
            if per_groep[k[3]["groep"]] < 3:
                gekozen.append(k)
                per_groep[k[3]["groep"]] += 1
        kandidaten = gekozen
        if len(kandidaten) >= 6 or venster == 120:
            for _, nat, _, sp, r, n in kandidaten[:10]:
                foto = fotos.get(sp["sci"]) or {}
                hoogtepunten.append({
                    "name": sp["name"], "sci": sp["sci"], "emoji": sp["emoji"], "slug": sp["slug"],
                    "rarity": r.get("rarity"), "date": r.get("seenAt", "")[:10], "place": nette_plek(r.get("place")),
                    "lat": r.get("lat"), "lng": r.get("lng"), "count": n, "groep": sp["groep"],
                    "credit": foto.get("credit", ""), "license": foto.get("license", ""),
                    "photo_large": foto.get("url", "").replace("/medium.", "/large.") if foto.get("url") else "",
                    "photo": foto.get("url", "").replace("/medium.", "/small.") if foto.get("url") else "",
                })
            break
    with open(os.path.join(OUT, "highlights.json"), "w", encoding="utf-8") as f:
        json.dump({"days": venster, "items": hoogtepunten}, f, ensure_ascii=False, separators=(",", ":"))

    # Ruimere keuzelijst voor de wekelijkse Instagram-post (zodat die elke week anders is):
    # alle zeldzame en opvallende soorten van de laatste 60 dagen met een bruikbare foto
    keuze = []
    for sp in alle:
        recent = [r for r in sp["recs"] if dagen(r) <= 60]
        foto = fotos.get(sp["sci"]) or {}
        if not recent or not foto.get("url"):
            continue
        r = max(recent, key=lambda x: x.get("seenAt", ""))
        if r.get("rarity") not in rang:
            continue
        nat = soortinfo.get(sp["sci"], {}).get("nat", 0) or 0
        keuze.append({
            "name": sp["name"], "sci": sp["sci"], "emoji": sp["emoji"], "slug": sp["slug"],
            "rarity": r.get("rarity"), "date": r.get("seenAt", "")[:10], "place": nette_plek(r.get("place")),
            "count": len(recent), "dagen": dagen(r), "nat": nat, "groep": sp["groep"],
            "credit": foto.get("credit", ""), "license": foto.get("license", ""),
            "photo_large": foto.get("url", "").replace("/medium.", "/large."),
            "photo": foto.get("url", "").replace("/medium.", "/small."),
        })
    keuze.sort(key=lambda k: (rang.get(k["rarity"], 3), k["dagen"] > 21, k["nat"] or 99999))
    with open(os.path.join(OUT, "kandidaten.json"), "w", encoding="utf-8") as f:
        json.dump({"items": keuze}, f, ensure_ascii=False, separators=(",", ":"))

    with open(os.path.join(OUT, "slugs.json"), "w", encoding="utf-8") as f:     # voor links vanaf de kaart
        json.dump({s["sci"]: s["slug"] for s in alle}, f, ensure_ascii=False, separators=(",", ":"))
    for oud in glob.glob(os.path.join(OUT, "*.html")):          # soorten die niet meer voorkomen opruimen
        if os.path.basename(oud) not in nieuw:
            os.remove(oud)

    # Sitemap en robots.txt
    lastmod = vandaag.isoformat()
    urls = ["", "over.html", "kids.html", "privacy.html", "soorten/"] + \
           (["soorten/ranglijst.html"] if os.path.exists(os.path.join(OUT, "ranglijst.html")) else []) + [f"soorten/{s['slug']}.html" for s in alle]
    with open("sitemap.xml", "w", encoding="utf-8") as f:
        f.write('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n')
        for u in urls:
            f.write(f"  <url><loc>{SITE}/{u}</loc><lastmod>{lastmod}</lastmod></url>\n")
        f.write("</urlset>\n")
    with open("robots.txt", "w", encoding="utf-8") as f:
        f.write(f"User-agent: *\nAllow: /\n\nSitemap: {SITE}/sitemap.xml\n")
    print(f"{len(alle)} soortpagina's gemaakt, plus soorten/index.html, sitemap.xml en robots.txt.")


if __name__ == "__main__":
    main()
