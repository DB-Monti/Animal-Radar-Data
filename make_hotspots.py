"""
Instagram-carrousel: de plekken in Nederland waar volgens de data de meeste zeldzame dieren worden gezien.

Telt per gebied het aantal verschillende zeldzame en zeer zeldzame soorten van de laatste 12 maanden
(uit data/tile_*.json), kiest de top 5 en maakt:
  instagram/hotspots/1.jpg ... 7.jpg   (voorkant met kaartje, 5 gebieden, slotdia)
  instagram/hotspots/tekst.txt         (bijschrift)
  instagram/hotspots/index.html        (om op de telefoon te bewaren en te kopiëren)

Draait in de workflow "Soortpagina's maken", na make_instagram.py.
"""

import glob
import html
import json
import os
import time
from datetime import date, timedelta

from PIL import Image, ImageDraw

import make_instagram as ig
from make_pages import laad_gebieden

UIT = os.path.join("instagram", "hotspots")
DAGEN = 365
TOP = 5

# Gebieden: (zuid, noord, west, oost). De naam is wat mensen kennen.
GEBIEDEN = {
    "Texel": (53.00, 53.20, 4.68, 4.92),
    "IJmuiden": (52.44, 52.51, 4.50, 4.66),
    "Zuid-Limburg": (50.75, 50.95, 5.65, 6.05),
    "Grevelingen": (51.68, 51.80, 3.80, 4.08),
    "Maasvlakte": (51.90, 52.00, 3.95, 4.12),
    "Borssele (Sloegebied)": (51.40, 51.46, 3.66, 3.76),
    "Terschelling": (53.35, 53.45, 5.10, 5.60),
    "Egmond & Bergen": (52.58, 52.70, 4.55, 4.68),
    "Kop van Schouwen": (51.66, 51.74, 3.65, 3.80),
    "Vlieland": (53.23, 53.31, 4.85, 5.10),
    "Lauwersmeer": (53.33, 53.42, 6.10, 6.28),
    "Biesbosch": (51.70, 51.80, 4.70, 4.90),
    "Ameland": (53.41, 53.49, 5.60, 5.95),
    "Schiermonnikoog": (53.44, 53.52, 6.07, 6.35),
    "Scheveningen": (52.08, 52.12, 4.24, 4.31),
    "Zuid-Kennemerland": (52.36, 52.43, 4.52, 4.62),
    "Oostvaardersplassen": (52.40, 52.50, 5.25, 5.45),
    "Veluwe": (52.00, 52.40, 5.70, 6.05),
    "Drents-Friese Wold": (52.85, 53.00, 6.15, 6.40),
    "De Peel": (51.30, 51.45, 5.75, 5.95),
}
# Soorten die we niet als uitschieter laten zien: te bekend, of hun 'zeldzaam' komt alleen
# doordat waarnemingen worden afgeschermd (havik, kleine plevier) of het is geen wild dier.
NIET_UITLICHTEN = ig.BEKEND | ig.OVERSLAAN | {"Accipiter gentilis", "Charadrius dubius", "Equus asinus",
                                              "Equus caballus", "Capra hircus", "Ovis gmelini", "Ovis aries"}
RANG = {"Zeer Zeldzaam": 0, "Zeldzaam": 1}


def tel():
    recs = []
    for f in glob.glob(os.path.join("data", "tile_*.json")):
        try:
            recs += json.load(open(f, encoding="utf-8"))
        except Exception:
            pass
    grens = (date.today() - timedelta(days=DAGEN)).isoformat()
    uit = {}
    for naam, (z, n, w, o) in GEBIEDEN.items():
        soorten = {}
        for r in recs:
            if r.get("rarity") not in RANG or (r.get("seenAt") or "") < grens or r.get("sci") in ig.OVERSLAAN:
                continue
            if r["sci"] in ("Equus asinus", "Equus caballus", "Capra hircus"):
                continue
            if z <= r["lat"] <= n and w <= r["lng"] <= o:
                oud = soorten.get(r["sci"])
                if not oud or RANG[r["rarity"]] < RANG[oud["rarity"]]:
                    soorten[r["sci"]] = {"sci": r["sci"], "name": r["name"], "rarity": r["rarity"], "size": r.get("size")}
        uit[naam] = list(soorten.values())
    return uit


def kies_uitschieters(soorten, fotos, al_gebruikt, n=3):
    """Drie soorten om te noemen; de eerste (met bruikbare foto) wordt de achtergrond."""
    # Zeer zeldzaam eerst; zoogdieren en vogels spreken meer aan (en geven mooiere foto's) dan vissen
    groep_volgorde = {"mammal": 0, "sea": 0, "wolf": 0, "birds": 1, "herps": 1, "fish": 2}
    kandidaten = sorted((s for s in soorten if s["sci"] not in NIET_UITLICHTEN),
                        key=lambda s: (RANG[s["rarity"]], groep_volgorde.get(s.get("size"), 1), s["name"]))
    met_foto = [s for s in kandidaten if s["sci"] not in al_gebruikt
                and (fotos.get(s["sci"]) or {}).get("url") and ig.bruikbare_licentie(fotos[s["sci"]].get("license"))]
    hoofd = met_foto[0] if met_foto else None
    # Liefst uit verschillende diergroepen
    rest, groepen = [], {hoofd.get("size")} if hoofd else set()
    for s in kandidaten:
        if s is not hoofd and s.get("size") not in groepen:
            rest.append(s); groepen.add(s.get("size"))
    for s in kandidaten:
        if s is not hoofd and s not in rest:
            rest.append(s)
    rest = rest[: n - (1 if hoofd else 0)]
    return hoofd, ([hoofd] if hoofd else []) + rest


def kaart(img, gebieden, punten, box):
    """Omtrek van de provincies met genummerde stippen."""
    x0, y0, x1, y1 = box
    z, n, w, o = 50.72, 53.58, 3.30, 7.25
    # lengte/breedte-verhouding op 52 graden: 1 graad lengte ~ 0,61 graad breedte
    s = min((x1 - x0) / ((o - w) * 0.61), (y1 - y0) / (n - z))
    def xy(lng, lat):
        return (x0 + (lng - w) * 0.61 * s, y1 - (lat - z) * s)
    d = ImageDraw.Draw(img)
    if gebieden:
        for g in gebieden:
            for ring in g.get("ringen", []):
                d.polygon([xy(p[0], p[1]) for p in ring], fill=(15, 30, 40), outline=(51, 85, 105))
    for nr, (lat, lng) in enumerate(punten, 1):
        cx, cy = xy(lng, lat)
        d.ellipse([cx - 30, cy - 30, cx + 30, cy + 30], fill=ig.GROEN, outline=ig.BG, width=4)
        t = str(nr)
        f = ig.font(34)
        d.text((cx - d.textlength(t, font=f) / 2, cy - 21), t, font=f, fill=ig.BG)


def slide_voorkant(top, gebieden):
    img = Image.new("RGB", (ig.W, ig.H), ig.BG)
    punten = [((GEBIEDEN[n][0] + GEBIEDEN[n][1]) / 2, (GEBIEDEN[n][2] + GEBIEDEN[n][3]) / 2) for n, _ in top]
    kaart(img, gebieden, punten, (50, 400, 600, 1240))
    d = ImageDraw.Draw(img)
    ig.logo(d, 60, 70)
    ig.tekst_breed(d, (60, 160), "Hier spot je de meeste", ig.font(72), ig.WIT, ig.W - 120)
    ig.tekst_breed(d, (60, 245), "zeldzame dieren", ig.font(72), ig.GROEN, ig.W - 120)
    y = 470
    for nr, (naam, soorten) in enumerate(top, 1):
        d.text((640, y), f"{nr}", font=ig.font(44), fill=ig.GROEN)
        ig.tekst_breed(d, (690, y + 2), naam, ig.font(36), ig.WIT, ig.W - 690 - 50)
        d.text((690, y + 50), f"{len(soorten)} zeldzame soorten", font=ig.font(28, False), fill=(203, 213, 225))
        y += 150
    d.text((640, y + 10), "Swipe voor de details →", font=ig.font(30), fill=ig.GROEN)
    d.text((60, ig.H - 70), "Wat je kent, daar zorg je voor.", font=ig.font(30), fill=ig.GROEN)
    d.text((ig.W - 60 - d.textlength("animalradar.nl", font=ig.font(30)), ig.H - 70), "animalradar.nl",
           font=ig.font(30), fill=ig.WIT)
    return img


def slide_gebied(nr, naam, soorten, hoofd, genoemd, foto, credit):
    img = Image.new("RGB", (ig.W, ig.H), ig.BG)
    if foto:
        img.paste(ig.vul(foto, ig.W, ig.H), (0, 0))
    ig.verloop_boven(img, 300, 210)
    ig.verloop(img, 560, ig.H, 245)
    d = ImageDraw.Draw(img)
    ig.logo(d, 60, 56, 0.9)
    d.text((ig.W - 60 - d.textlength(f"{nr}/{TOP}", font=ig.font(30)), 62), f"{nr}/{TOP}", font=ig.font(30), fill=ig.WIT)
    zz = sum(1 for s in soorten if s["rarity"] == "Zeer Zeldzaam")
    d.text((60, 800), f"#{nr}", font=ig.font(64), fill=ig.GROEN)
    ig.tekst_breed(d, (60, 880), naam, ig.font(80), ig.WIT, ig.W - 120)
    ig.tekst_breed(d, (62, 985), f"{len(soorten)} zeldzame soorten in 12 maanden · {zz} zeer zeldzaam",
                   ig.font(34, False), (226, 232, 240), ig.W - 124)
    d.text((62, 1050), "O.a. gezien:", font=ig.font(30), fill=ig.GROEN)
    ig.tekst_breed(d, (62, 1092), ", ".join(s["name"] for s in genoemd), ig.font(38), ig.WIT, ig.W - 124)
    if foto and credit:
        kort = credit.split(",")[0].replace("(c)", "©").strip()
        d.text((62, 1262), f"Foto: {hoofd['name']} · {kort} · iNaturalist", font=ig.font(22, False), fill=ig.GRIJS)
    d.text((ig.W - 60 - d.textlength("animalradar.nl", font=ig.font(28)), 1258), "animalradar.nl",
           font=ig.font(28), fill=ig.GROEN)
    return img


def slide_slot():
    img = Image.new("RGB", (ig.W, ig.H), ig.BG)
    d = ImageDraw.Draw(img)
    ig.logo(d, 60, 70)
    y = 330
    for regel, kleur in [("Waar veel mensen kijken,", ig.WIT), ("wordt ook veel gezien.", ig.WIT), ("", ig.WIT),
                         ("Zeldzame dieren zitten", ig.GROEN), ("vaak dichterbij dan je denkt.", ig.GROEN)]:
        if regel:
            ig.tekst_breed(d, (60, y), regel, ig.font(64), kleur, ig.W - 120)
        y += 90
    ig.tekst_breed(d, (60, y + 60), "Bekijk wat er bij jou in de buurt is gezien:", ig.font(36, False),
                   (203, 213, 225), ig.W - 120)
    d.text((60, y + 120), "animalradar.nl", font=ig.font(72), fill=ig.GROEN)
    ig.tekst_breed(d, (60, ig.H - 190), "Houd afstand en verstoor de dieren niet. Kijk, geniet en laat de natuur heel.",
                   ig.font(30, False), ig.GRIJS, ig.W - 120)
    d.text((60, ig.H - 70), "Wat je kent, daar zorg je voor.", font=ig.font(30), fill=ig.GROEN)
    return img


def main():
    os.makedirs(UIT, exist_ok=True)
    per_gebied = tel()
    top = sorted(per_gebied.items(), key=lambda kv: -len(kv[1]))[:TOP]
    if not top or len(top[0][1]) < 5:
        print("Te weinig data voor een hotspot-post; overgeslagen.")
        return
    try:
        fotos = json.load(open(os.path.join("data", "photos.json"), encoding="utf-8"))
    except Exception:
        fotos = {}
    try:
        gebieden = laad_gebieden("provincie")
    except Exception as e:
        print(f"Provinciegrenzen niet geladen ({e}); kaartje zonder omtrek.")
        gebieden = None

    slides = [slide_voorkant(top, gebieden)]
    gebruikt, regels_gebied = set(), []
    for nr, (naam, soorten) in enumerate(top, 1):
        hoofd, genoemd = kies_uitschieters(soorten, fotos, gebruikt)
        foto, credit = None, ""
        if hoofd:
            gebruikt.add(hoofd["sci"])
            info = fotos[hoofd["sci"]]
            foto = ig.haal_foto(info["url"].replace("/medium.", "/large."))
            credit = info.get("credit", "")
        slides.append(slide_gebied(nr, naam, soorten, hoofd, genoemd, foto, credit))
        regels_gebied.append(f"{nr}. {naam}: {len(soorten)} zeldzame soorten (o.a. {', '.join(s['name'] for s in genoemd)})")
    slides.append(slide_slot())

    for f in os.listdir(UIT):
        if f.endswith(".jpg"):
            os.remove(os.path.join(UIT, f))
    for n, s in enumerate(slides, 1):
        s.save(os.path.join(UIT, f"{n}.jpg"), quality=90)

    tekst = "\n".join([
        "📍 Waar spot je in Nederland de meeste zeldzame dieren?",
        "",
        "We telden alle waarnemingen van zeldzame en zeer zeldzame soorten van de afgelopen 12 maanden. Dit is de top 5:",
        "",
        *regels_gebied,
        "",
        "Opvallend: vooral de kust en de Waddeneilanden scoren hoog. Daar trekken vogels langs en spoelt van alles aan. "
        "Maar eerlijk is eerlijk: waar veel mensen kijken, wordt ook veel gezien. Zeldzame dieren zitten vaak dichterbij dan je denkt.",
        "",
        "Welke plek mist volgens jou in dit lijstje? 👇",
        "",
        "Bekijk wat er bij jou in de buurt is gezien op animalradar.nl (link in bio)",
        "",
        "Wat je kent, daar zorg je voor. 🌿",
        "",
        "Bron: GBIF en iNaturalist. Foto's: iNaturalist (CC-licenties, maker op de foto vermeld).",
        "",
        "#animalradar #natuur #nederland #vogelen #birding #zeldzaam #natuurfotografie #texel #wadden #hotspot",
    ])
    with open(os.path.join(UIT, "tekst.txt"), "w", encoding="utf-8") as f:
        f.write(tekst)

    v = int(time.time())
    plaatjes = "".join(f'<a href="{n}.jpg?v={v}" download><img src="{n}.jpg?v={v}" alt="Dia {n}"></a>'
                       for n in range(1, len(slides) + 1))
    with open(os.path.join(UIT, "index.html"), "w", encoding="utf-8") as f:
        f.write(f"""<!DOCTYPE html><html lang="nl"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><meta name="robots" content="noindex">
<title>Instagram: hotspots – Animal Radar</title>
<style>body{{font-family:system-ui,sans-serif;background:#020617;color:#e2e8f0;margin:0;padding:20px;max-width:720px}}
img{{width:100%;border-radius:12px;margin:8px 0}}textarea{{width:100%;height:260px;background:#0f172a;color:#e2e8f0;border:1px solid #334155;border-radius:10px;padding:10px}}
button{{background:#34d399;color:#020617;border:0;border-radius:10px;padding:12px 18px;font-weight:800;font-size:16px}}a{{color:#34d399}}</style></head>
<body><h1>📍 Hotspots voor zeldzame dieren</h1>
<p>Houd een plaatje ingedrukt en kies <b>Bewaar in Foto's</b>. Plaats ze in deze volgorde als carrousel.</p>
{plaatjes}
<h2>Bijschrift</h2><textarea id="t">{html.escape(tekst)}</textarea>
<p><button onclick="navigator.clipboard.writeText(document.getElementById('t').value).then(()=>this.textContent='✅ Gekopieerd')">📋 Kopieer tekst</button></p>
<p><a href="../">← Post van deze week</a></p>
<p>Bijgewerkt: {date.today().isoformat()}.</p></body></html>""")
    print(f"Hotspot-post gemaakt: {len(slides)} dia's.")


if __name__ == "__main__":
    main()
