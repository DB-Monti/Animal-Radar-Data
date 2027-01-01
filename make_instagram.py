#!/usr/bin/env python3
"""
Animal Radar – Instagram-post maken

Maakt uit soorten/highlights.json een kant-en-klare Instagram-carrousel:
  instagram/1.jpg ... instagram/5.jpg   (1080 x 1350, staand formaat)
  instagram/tekst.txt                    (bijschrift met hashtags en fotovermelding)
  instagram/index.html                   (pagina om alles op je telefoon te bewaren en de tekst te kopiëren)

Foto's komen van iNaturalist en hebben een Creative Commons-licentie. Foto's met
"ND" (geen bewerkingen) gebruiken we niet, omdat we ze bijsnijden.
Nodig: Python 3 en Pillow (pip install pillow).
"""
import html
import io
import json
import os
import time
import urllib.request
from datetime import date, timedelta

from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H = 1080, 1350
UIT = "instagram"
BG = (2, 6, 23)
GROEN = (52, 211, 153)
WIT = (255, 255, 255)
GRIJS = (148, 163, 184)
KLEUR = {"Zeer Zeldzaam": (251, 191, 36), "Zeldzaam": (196, 181, 253), "Vrij Zeldzaam": (125, 211, 252),
         "Opvallend": (94, 234, 212), "Regelmatig": (52, 211, 153)}
LABEL = {"Zeer Zeldzaam": "ZEER ZELDZAAM", "Zeldzaam": "ZELDZAAM", "Vrij Zeldzaam": "VRIJ ZELDZAAM",
         "Opvallend": "OPVALLEND", "Regelmatig": "BIJZONDER"}
MAANDEN = ["januari", "februari", "maart", "april", "mei", "juni", "juli", "augustus",
           "september", "oktober", "november", "december"]
HASHTAGS = {
    "vogels": "#vogels #vogelspotten #birdwatching", "zoogdieren": "#zoogdieren #wildlife",
    "zeezoogdieren": "#zeezoogdieren #noordzee", "vleermuizen": "#vleermuizen",
    "reptielen-amfibieen": "#reptielen #amfibieen", "vissen": "#vissen #onderwaterleven",
}


# Soorten die al volop in het nieuws zijn: die laten we in de post weg, dan valt er meer te ontdekken.
MAX_HASHTAGS = 5  # limiet van Instagram
OVERSLAAN = {"Canis lupus"}
# Gewone consumptievissen: weinig gemeld, maar niet echt zeldzaam. "Zeer zeldzaam" zou op Instagram misleiden.
OVERSLAAN |= {"Gadus morhua", "Pollachius pollachius", "Pollachius virens", "Merlangius merlangus", "Melanogrammus aeglefinus",
              "Scophthalmus rhombus", "Scophthalmus maximus", "Pleuronectes platessa", "Solea solea", "Limanda limanda",
              "Platichthys flesus", "Clupea harengus", "Sprattus sprattus", "Scomber scombrus", "Trachurus trachurus",
              "Dicentrarchus labrax", "Sparus aurata", "Mullus surmuletus", "Engraulis encrasicolus", "Anguilla anguilla", "Carassius gibelio"}
# Voorkeur voor de Story-poll: dieren waarvan weinig mensen weten dat ze hier leven
POLL_VOORKEUR = ["vleermuizen", "zeezoogdieren", "reptielen-amfibieen", "vissen", "zoogdieren", "vogels"]
SH = 1920  # hoogte van een Story
# Bekende dieren: mooi voor de carrousel, maar niet verrassend genoeg voor "Wist jij dat deze in Nederland leeft?"
BEKEND = {"Haliaeetus albicilla", "Lutra lutra", "Castor fiber", "Canis lupus", "Phoca vitulina", "Halichoerus grypus",
          "Phocoena phocoena", "Ciconia ciconia", "Platalea leucorodia", "Meles meles", "Vulpes vulpes", "Cervus elaphus",
          "Capreolus capreolus", "Sus scrofa", "Alcedo atthis", "Bubo bubo", "Falco peregrinus", "Pandion haliaetus",
          "Grus grus", "Ardea alba", "Bison bonasus", "Martes foina", "Martes martes", "Lepus europaeus", "Sciurus vulgaris",
          "Erinaceus europaeus", "Tyto alba", "Accipiter gentilis", "Buteo buteo", "Cygnus cygnus", "Hippocampus hippocampus"}


def font(grootte, vet=True):
    namen = (["DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf"] if vet else ["DejaVuSans.ttf", "LiberationSans-Regular.ttf"])
    for map_ in ("/usr/share/fonts/truetype/dejavu", "/usr/share/fonts/truetype/liberation", "/usr/share/fonts/truetype"):
        for n in namen:
            p = os.path.join(map_, n)
            if os.path.exists(p):
                return ImageFont.truetype(p, grootte)
    try:
        return ImageFont.load_default(grootte)
    except TypeError:
        return ImageFont.load_default()


def datum_nl(iso):
    try:
        d = date.fromisoformat(iso[:10])
        return f"{d.day} {MAANDEN[d.month - 1]}"
    except Exception:
        return iso


def bruikbare_licentie(lic):
    lic = (lic or "").lower()
    return lic.startswith("cc") and "nd" not in lic


def haal_foto(url):
    if not url:
        return None
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "AnimalRadar"})
        with urllib.request.urlopen(req, timeout=30) as r:
            return Image.open(io.BytesIO(r.read())).convert("RGB")
    except Exception:
        return None


def vul(img, w, h):
    """Bijsnijden en schalen zodat de foto het vak precies vult."""
    iw, ih = img.size
    s = max(w / iw, h / ih)
    img = img.resize((max(1, round(iw * s)), max(1, round(ih * s))), Image.LANCZOS)
    x, y = (img.width - w) // 2, (img.height - h) // 2
    return img.crop((x, y, x + w, y + h))


def tekst_breed(d, xy, tekst, f, vul_kleur, max_b):
    """Tekst die te lang is wordt kleiner gemaakt tot hij past."""
    grootte = f.size if hasattr(f, "size") else 40
    while grootte > 18 and d.textlength(tekst, font=f) > max_b:
        grootte -= 2
        f = font(grootte)
    d.text(xy, tekst, font=f, fill=vul_kleur)


def verloop(img, vanaf, tot, sterkte=235):
    laag = Image.new("L", (1, tot - vanaf))
    for i in range(tot - vanaf):
        laag.putpixel((0, i), int(sterkte * (i / max(1, tot - vanaf - 1)) ** 1.4))
    laag = laag.resize((img.width, tot - vanaf))
    zwart = Image.new("RGB", (img.width, tot - vanaf), BG)
    img.paste(zwart, (0, vanaf), laag)


def verloop_boven(img, hoogte, sterkte=200):
    """Donker bovenaan, naar beneden toe doorzichtig (zodat het logo leesbaar is)."""
    laag = Image.new("L", (1, hoogte))
    for i in range(hoogte):
        laag.putpixel((0, i), int(sterkte * (1 - i / max(1, hoogte - 1)) ** 1.6))
    laag = laag.resize((img.width, hoogte))
    img.paste(Image.new("RGB", (img.width, hoogte), BG), (0, 0), laag)


def logo(d, x, y, schaal=1.0):
    r = int(12 * schaal)
    d.ellipse([x, y + int(8 * schaal), x + 2 * r, y + int(8 * schaal) + 2 * r], fill=GROEN)
    f = font(int(40 * schaal))
    d.text((x + 2 * r + int(14 * schaal), y), "ANIMAL", font=f, fill=WIT)
    d.text((x + 2 * r + int(14 * schaal) + d.textlength("ANIMAL", font=f), y), "RADAR", font=f, fill=GROEN)


def slide_soort(item, foto, nr, totaal):
    img = Image.new("RGB", (W, H), BG)
    if foto:
        img.paste(vul(foto, W, H), (0, 0))
    else:
        d0 = ImageDraw.Draw(img)
        d0.ellipse([W // 2 - 260, 300, W // 2 + 260, 820], fill=(15, 40, 45))
    verloop_boven(img, 230, 200)
    verloop(img, 700, H)
    d = ImageDraw.Draw(img)
    logo(d, 60, 56, 0.9)
    d.text((W - 60 - d.textlength(f"{nr}/{totaal}", font=font(30)), 62), f"{nr}/{totaal}", font=font(30), fill=WIT)

    kleur = KLEUR.get(item.get("rarity"), GROEN)
    label = LABEL.get(item.get("rarity"), "BIJZONDER")
    f_lab = font(30)
    bw = d.textlength(label, font=f_lab) + 44
    d.rounded_rectangle([60, 960, 60 + bw, 1012], radius=26, fill=kleur)
    d.text((82, 968), label, font=f_lab, fill=BG)
    tekst_breed(d, (60, 1030), item["name"], font(86), WIT, W - 120)
    d.text((62, 1142), f"{datum_nl(item['date'])} · {item['place']}", font=font(38, False), fill=(226, 232, 240))
    credit = item.get("credit", "")
    if foto and credit:
        kort = credit.split(",")[0].replace("(c)", "©").strip()
        d.text((62, 1262), f"Foto: {kort} · iNaturalist", font=font(22, False), fill=GRIJS)
    d.text((W - 60 - d.textlength("animalradar.nl", font=font(28)), 1258), "animalradar.nl", font=font(28), fill=GROEN)
    return img


def story_poll(item, foto):
    """Story (1080 x 1920) met een vraag; het midden blijft vrij voor de poll-sticker van Instagram."""
    img = Image.new("RGB", (W, SH), BG)
    if foto:
        img.paste(vul(foto, W, SH), (0, 0))
    verloop_boven(img, 620, 235)
    verloop(img, 1380, SH, 245)
    d = ImageDraw.Draw(img)
    logo(d, 60, 110, 0.9)
    tekst_breed(d, (60, 220), "Wist jij dat deze", font(84), WIT, W - 120)
    tekst_breed(d, (60, 320), "in Nederland leeft?", font(84), WIT, W - 120)
    kleur = KLEUR.get(item.get("rarity"), GROEN)
    label = LABEL.get(item.get("rarity"), "BIJZONDER")
    f_lab = font(30)
    bw = d.textlength(label, font=f_lab) + 44
    d.rounded_rectangle([60, 1560, 60 + bw, 1612], radius=26, fill=kleur)
    d.text((82, 1568), label, font=f_lab, fill=BG)
    tekst_breed(d, (60, 1630), item["name"], font(76), WIT, W - 120)
    d.text((62, 1730), f"Gezien op {datum_nl(item['date'])} in {item['place']}", font=font(36, False), fill=(226, 232, 240))
    credit = item.get("credit", "")
    if foto and credit:
        d.text((62, 1800), f"Foto: {credit.split(',')[0].replace('(c)', '©').strip()} · iNaturalist", font=font(24, False), fill=GRIJS)
    return img


def slide_voorkant(items, fotos, titel, ondertitel):
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    # 2 x 2 fotoraster
    vak_w, vak_h, marge, top = 470, 400, 20, 400
    for i, (item, foto) in enumerate(zip(items[:4], fotos[:4])):
        x = 60 + (i % 2) * (vak_w + marge)
        y = top + (i // 2) * (vak_h + marge)
        vak = vul(foto, vak_w, vak_h) if foto else Image.new("RGB", (vak_w, vak_h), (15, 40, 45))
        masker = Image.new("L", (vak_w, vak_h), 0)
        ImageDraw.Draw(masker).rounded_rectangle([0, 0, vak_w - 1, vak_h - 1], radius=28, fill=255)
        verloop(vak, 230, vak_h, 215)
        img.paste(vak, (x, y), masker)
        tekst_breed(d, (x + 22, y + vak_h - 92), item["name"], font(36), WIT, vak_w - 44)
        d.text((x + 22, y + vak_h - 48), LABEL.get(item.get("rarity"), ""), font=font(22), fill=KLEUR.get(item.get("rarity"), GROEN))
    logo(d, 60, 70)
    tekst_breed(d, (60, 160), titel, font(78), WIT, W - 120)
    d.text((62, 262), ondertitel, font=font(36, False), fill=(203, 213, 225))
    d.text((62, 318), "Swipe voor de details 👉".replace(" 👉", " →"), font=font(32), fill=GROEN)
    d.text((60, H - 70), "Wat je kent, daar zorg je voor.", font=font(30), fill=GROEN)
    d.text((W - 60 - d.textlength("animalradar.nl", font=font(30)), H - 70), "animalradar.nl", font=font(30), fill=WIT)
    return img


# Elke week een ander thema, zodat de posts afwisselen
THEMAS = [
    {"id": "mix", "titel": "Bijzonder deze week", "groepen": None,
     "intro": "Kijk eens wat er de afgelopen tijd allemaal in Nederland rondliep! 🤩"},
    {"id": "vogels", "titel": "Vogels van de week", "groepen": {"vogels"},
     "intro": "Verrekijkers in de aanslag, want deze zeldzame vogels lieten zich onlangs in Nederland zien! 🐦"},
    {"id": "verborgen", "titel": "Verborgen Nederland", "groepen": {"zoogdieren", "vleermuizen", "reptielen-amfibieen", "zeezoogdieren"},
     "intro": "Ze leven gewoon bij ons, maar je ziet ze bijna nooit. Deze geheimzinnige buren werden onlangs toch gespot! 🕵️"},
    {"id": "water", "titel": "Onder water", "groepen": {"vissen", "zeezoogdieren"},
     "intro": "Wat zwemt er eigenlijk in onze zee en rivieren? 🌊 Dit werd onlangs gezien:"},
]
PAUZE_WEKEN = 4          # een soort komt pas na zoveel weken opnieuw in een post
GESCHIEDENIS = os.path.join(UIT, "geschiedenis.json")


def weeknummer(d):
    j, w, _ = d.isocalendar()
    return f"{j}-W{w:02d}"


def kies_voor_week(kandidaten, thema, recent_gebruikt, n=4):
    pool = [i for i in kandidaten if i["sci"] not in recent_gebruikt and i["sci"] not in OVERSLAAN
            and bruikbare_licentie(i.get("license"))
            and (thema["groepen"] is None or i.get("groep") in thema["groepen"])]
    pool.sort(key=lambda i: (i.get("dagen", 99) > 21,))      # verse waarnemingen eerst, verder op zeldzaamheid
    gekozen, per_groep = [], {}
    max_per_groep = 2 if thema["groepen"] is None or len(thema["groepen"]) > 1 else n
    for i in pool:
        if per_groep.get(i["groep"], 0) < max_per_groep:
            gekozen.append(i)
            per_groep[i["groep"]] = per_groep.get(i["groep"], 0) + 1
        if len(gekozen) == n:
            break
    return gekozen


def main():
    try:
        kandidaten = json.load(open(os.path.join("soorten", "kandidaten.json"), encoding="utf-8"))["items"]
    except Exception as e:
        print(f"Geen keuzelijst gevonden ({e}); Instagram-post overgeslagen.")
        return
    try:
        geschiedenis = json.load(open(GESCHIEDENIS, encoding="utf-8"))
    except Exception:
        geschiedenis = {}

    vandaag = date.today()
    week = weeknummer(vandaag)
    vorige = {weeknummer(vandaag - timedelta(weeks=k)) for k in range(1, PAUZE_WEKEN + 1)}
    recent_gebruikt = {sci for w, p in geschiedenis.items() if w in vorige for sci in p.get("sci", [])}
    per_sci = {i["sci"]: i for i in kandidaten}

    # Binnen een week blijft de post hetzelfde (dan kun je hem posten wanneer het uitkomt)
    deze = geschiedenis.get(week)
    if deze and all(sci in per_sci for sci in deze.get("sci", [])):
        thema = next((t for t in THEMAS if t["id"] == deze.get("thema")), THEMAS[0])
        gekozen = [per_sci[sci] for sci in deze["sci"]]
    else:
        # Volgende thema na dat van de vorige post
        eerder = [p.get("thema") for w, p in sorted(geschiedenis.items()) if w < week]
        ids = [t["id"] for t in THEMAS]
        thema = THEMAS[(ids.index(eerder[-1]) + 1) % len(THEMAS)] if eerder and eerder[-1] in ids else THEMAS[3]
        gekozen = kies_voor_week(kandidaten, thema, recent_gebruikt)
        if len(gekozen) < 3:                       # te weinig voor dit thema: dan een gemengde post
            thema = THEMAS[0]
            gekozen = kies_voor_week(kandidaten, thema, recent_gebruikt)
        if len(gekozen) < 2:
            print("Te weinig nieuwe soorten met een bruikbare foto; Instagram-post overgeslagen.")
            return
    dagen = 30
    titel = thema["titel"]

    fotos = [haal_foto(i["photo_large"]) or haal_foto(i.get("photo", "").replace("/small.", "/medium.")) for i in gekozen]
    ondertitel = f"{len(gekozen)} bijzondere dieren in Nederland · {MAANDEN[vandaag.month - 1]} {vandaag.year}"

    os.makedirs(UIT, exist_ok=True)
    for f in os.listdir(UIT):
        if f.endswith(".jpg") and f[0].isdigit():
            os.remove(os.path.join(UIT, f))
    slides = [slide_voorkant(gekozen, fotos, titel, ondertitel)]
    slides += [slide_soort(i, f, n + 1, len(gekozen)) for n, (i, f) in enumerate(zip(gekozen, fotos))]
    for n, s in enumerate(slides, 1):
        s.save(os.path.join(UIT, f"{n}.jpg"), quality=90)

    # Story met poll: het dier waarvan de minste mensen weten dat het hier leeft
    rang = {g: n for n, g in enumerate(POLL_VOORKEUR)}
    pi = min(range(len(gekozen)), key=lambda n: (fotos[n] is None, gekozen[n]["sci"] in BEKEND,
                                                 rang.get(gekozen[n].get("groep"), 99), gekozen[n].get("nat") or 99999, n))
    poll = gekozen[pi]
    story_poll(poll, fotos[pi]).save(os.path.join(UIT, "story.jpg"), quality=90)

    # Bijschrift
    regels = [f"✨ {titel}! {thema['intro']}", ""]
    for i in gekozen:
        regels.append(f"{i.get('emoji') or '•'} {i['name']} – {LABEL.get(i.get('rarity'), '').lower()}, {datum_nl(i['date'])} in {i['place']}")
    regels += ["", "👇 Welke heb jij weleens gezien? Vertel het in de reacties, en tag iemand die dit ook moet zien!", "",
               "🏆 Zag je er zelf eentje? Zet hem op je jaarlijst op animalradar.nl en pak je punten: tot wel 100 per soort!",
               "🗺️ Kijk ook wat er bij jou in de buurt rondloopt (link in bio).",
               "📱 Zelf iets bijzonders gespot? Meld het op Waarneming.nl of met de app ObsIdentify. Zo help je de natuur een handje!", "",
               "💚 Houd afstand en blijf op de paden, dan blijft het voor de dieren ook leuk.", "",
               "📷 Foto's via iNaturalist:"]
    for i in gekozen:
        regels.append(f"{i['name']}: {i.get('credit', '').strip()}")
    # Instagram staat maximaal 5 hashtags toe: vaste tags eerst, dan die van de diergroepen
    tags = ["#animalradar", "#natuur"]
    for g in dict.fromkeys(i.get("groep") for i in gekozen):
        tags += HASHTAGS.get(g, "").split()
    tags += ["#nederland", "#wildlifenederland"]
    regels += ["", " ".join(list(dict.fromkeys(tags))[:MAX_HASHTAGS])]
    tekst = "\n".join(regels)
    with open(os.path.join(UIT, "tekst.txt"), "w", encoding="utf-8") as f:
        f.write(tekst)

    # Onthouden wat er deze week in de post staat (oudere weken dan een half jaar opruimen)
    geschiedenis[week] = {"thema": thema["id"], "sci": [i["sci"] for i in gekozen]}
    houd = {weeknummer(vandaag - timedelta(weeks=k)) for k in range(0, 27)}
    with open(GESCHIEDENIS, "w", encoding="utf-8") as f:
        json.dump({w: p for w, p in sorted(geschiedenis.items()) if w in houd}, f, ensure_ascii=False, indent=1)

    # Pagina om alles te bewaren
    v = int(time.time())   # nieuwe versie = nieuwe adressen, zodat een telefoon nooit oude plaatjes laat zien
    plaatjes = "".join(f'<a href="{n}.jpg?v={v}" download><img src="{n}.jpg?v={v}" alt="Dia {n}"></a>' for n in range(1, len(slides) + 1))
    pagina = f"""<!DOCTYPE html>
<html lang="nl"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width, initial-scale=1.0">
<meta name="robots" content="noindex"><title>Instagram-post | Animal Radar</title>
<style>body{{margin:0;background:#020617;color:#cbd5e1;font:16px/1.5 system-ui,-apple-system,sans-serif;padding:18px}}
h1{{color:#fff;font-size:22px;margin:0 0 4px}}p{{margin:6px 0 14px;color:#94a3b8;font-size:14px}}
.raster{{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:10px}}
img{{width:100%;border-radius:10px;display:block}}textarea{{width:100%;box-sizing:border-box;height:260px;background:#0f172a;color:#e2e8f0;
border:1px solid #334155;border-radius:10px;padding:12px;font:14px/1.5 system-ui}}button{{background:#34d399;color:#020617;border:0;
border-radius:10px;padding:12px 18px;font-weight:800;font-size:15px;margin:10px 0}}</style></head>
<body><h1>📸 Instagram-post van deze week</h1>
<p>1. Houd je vinger op elke foto en kies <b>Bewaar in Foto's</b> (in volgorde 1 tot {len(slides)}).<br>
2. Kopieer de tekst hieronder.<br>3. Maak in Instagram een nieuw bericht, kies de foto's als carrousel en plak de tekst.</p>
<div class="raster">{plaatjes}</div>
<button onclick="navigator.clipboard.writeText(document.getElementById('t').value).then(()=>this.textContent='✅ Gekopieerd')">📋 Kopieer tekst</button>
<textarea id="t">{html.escape(tekst)}</textarea>
<h1 style="margin-top:26px">📊 Story met poll</h1>
<p>1. Bewaar dit plaatje en plaats het als Story.<br>
2. Tik op het sticker-icoon, kies <b>Poll</b> en zet hem in het lege midden. Vraag: <b>Wist jij dit?</b> Antwoorden: <b>Ja!</b> / <b>Nee, wauw 🤯</b><br>
3. Voeg eventueel een <b>Link</b>-sticker toe naar animalradar.nl.</p>
<a href="story.jpg?v={v}" download><img src="story.jpg?v={v}" alt="Story: {html.escape(poll['name'])}" style="max-width:260px"></a>
<p style="margin-top:26px">📍 Ook klaar: <a href="hotspots/">post over de hotspots voor zeldzame dieren</a>.</p>
<p>Bijgewerkt: {vandaag.isoformat()}. Elke maandag verschijnt hier een nieuwe post met een ander thema.</p></body></html>"""
    with open(os.path.join(UIT, "index.html"), "w", encoding="utf-8") as f:
        f.write(pagina)
    print(f"Instagram-post gemaakt: {len(slides)} dia's, {sum(1 for f in fotos if f)} met foto.")


if __name__ == "__main__":
    main()
